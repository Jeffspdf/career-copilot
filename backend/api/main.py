import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from threading import Lock
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, Field, StrictBool

from backend.agent.graph import Agent, ThreadBusyError
from backend.config import Config, ROOT
from backend.mcp_server.client import connect_mcp
from backend.mcp_server.fetch import fetch_jd_url, validate_public_url
from backend.mcp_server.job_sources import COMPANIES, close_http_client, custom_company, search_bigtech_jobs
from backend.mcp_server.repo_scanner import inspect_local_repo
from backend.rag_memory.ocr import (
    ALLOWED_IMAGE_EXTENSIONS,
    MAX_IMAGE_BYTES,
    extract_text_vision_llm,
    extract_text_windows_ocr,
)
from backend.rag_memory.rag import HybridRAG, category_for
from backend.skills.loader import SkillLoader
from backend.storage.db import Repository


class Options(BaseModel):
    api_base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    temperature: float | None = Field(None, allow_inf_nan=False)
    demo_mode: bool | None = None


class Application(BaseModel):
    id: int | None = None
    company: str = Field(pattern=r"\S")
    role: str = Field(pattern=r"\S")
    status: str = Field(pattern=r"\S")
    jd_url: str = ""
    match_score: float | None = Field(None, ge=0, le=100)
    next_interview_at: str = ""
    notes: str = ""


class JobSource(BaseModel):
    name: str
    portal_url: str


class Document(BaseModel):
    filename: str
    content: str
    category: str
    overwrite: StrictBool = False


class CategoryUpdate(BaseModel):
    category: Literal["resume", "notes", "jd"]


class UrlImport(BaseModel):
    url: str = Field(pattern=r"\S")
    filename: str = ""
    category: str = "notes"
    overwrite: StrictBool = False


class LocalRepoImport(BaseModel):
    repo_path: str
    filename: str = ""
    focus: str = ""
    category: Literal["notes", "resume", "jd"] = "notes"
    save_to_knowledge: StrictBool = True
    overwrite: StrictBool = False


class Chat(BaseModel):
    thread_id: str = Field(pattern=r"\S")
    message: str = Field(pattern=r"\S")
    mode: Literal["auto", "app-tracker", "mock-interviewer", "jd-analyzer"] = "auto"
    user_id: str = Field("default", pattern=r"\S")


class Decision(BaseModel):
    thread_id: str = Field(pattern=r"\S")
    approval_id: str = Field(pattern=r"\S")
    approved: StrictBool
    comment: str = ""


def safe_file(directory, name, extensions):
    if (re.search(r'[\x00-\x1f<>:"/\\|?*]', name) or PureWindowsPath(name).is_reserved()
            or Path(name).suffix.lower() not in extensions or name != name.strip()):
        raise HTTPException(400, "无效文件名")
    path = directory / name
    if path.is_symlink() or path.resolve().parent != directory.resolve():
        raise HTTPException(400, "无效路径")
    return path


def create_app(root: Path = ROOT):
    knowledge, exports = root / "data" / "knowledge", root / "data" / "exports"
    eval_path = root / "data" / "eval_latest.json"
    eval_lock = Lock()
    config = Config(root / ".env")
    repo = Repository()
    skills = SkillLoader()

    @asynccontextmanager
    async def lifespan(app):
        repo.initialize()
        app.state.rag = HybridRAG(knowledge, repo)
        warmup = None
        async with (AsyncSqliteSaver.from_conn_string(str(repo.path)) as saver,
                    connect_mcp(repo.path, exports) as client):
            app.state.client = client
            app.state.agent = Agent(config, repo, app.state.rag, skills, client, saver)
            if os.getenv("CAREER_COPILOT_WARMUP_JOBS", "1") == "1":
                warmup = asyncio.create_task(search_bigtech_jobs(limit_per_company=10))
            try:
                yield
            finally:
                if warmup and not warmup.done():
                    warmup.cancel()
                await close_http_client()

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"])

    @app.get("/api/health")
    def health():
        opts = config.read()
        return dict(status="ok", llm_configured=bool(opts.api_key), demo_mode=opts.demo_mode,
                    model=opts.model, mcp_tools=list(app.state.client.tools),
                    skills_loaded=list(skills.skills), knowledge_count=len(app.state.rag.docs))

    @app.get("/api/settings")
    def settings():
        return config.read().public()

    @app.post("/api/settings")
    def update(body: Options):
        return config.update(body.model_dump(exclude_none=True)).public()

    def stream(body):
        async def generate():
            async for item in app.state.agent.stream(body.model_dump()):
                yield "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"
        return StreamingResponse(generate(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/chat/stream")
    async def chat(body: Chat):
        return stream(body)

    @app.post("/api/chat/approve")
    async def approve(body: Decision):
        return stream(body)

    @app.delete("/api/threads/{thread_id}")
    async def delete_thread(thread_id: str):
        if not thread_id.strip():
            raise HTTPException(400, "会话 ID 不能为空")
        try:
            count = await app.state.agent.delete_thread(thread_id)
        except ThreadBusyError:
            raise HTTPException(409, "该会话仍在执行中，请停止生成后重试。")
        return dict(deleted=True, thread_id=thread_id, deleted_traces=count)

    @app.get("/api/applications")
    def applications():
        return {"items": repo.list_applications()}

    @app.post("/api/applications")
    def upsert(body: Application):
        try:
            return repo.upsert_application(**body.model_dump())
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "相同公司和岗位的投递已存在") from exc

    def remove(table, row_id):
        if not repo.delete(table, row_id):
            raise HTTPException(404, "记录不存在")
        return {"deleted": True, "id": row_id}

    @app.delete("/api/applications/{app_id}")
    def delete_application(app_id: int):
        return remove("applications", app_id)

    @app.get("/api/exports/{filename}")
    def download(filename: str):
        path = safe_file(exports, filename, {".ics"})
        if not path.is_file():
            raise HTTPException(404, "日历不存在")
        return FileResponse(path, media_type="text/calendar", filename=filename)

    @app.get("/api/knowledge")
    def documents():
        return {"items": app.state.rag.items()}

    @app.get("/api/knowledge/{filename}")
    def get_document(filename: str):
        path = safe_file(knowledge, filename, {".md", ".txt"})
        with app.state.rag.lock:
            if not path.is_file():
                raise HTTPException(404, "文档不存在")
            stat = path.stat()
            return dict(filename=filename, category=repo.categories().get(filename, category_for(filename)),
                        content=path.read_bytes().decode("utf-8-sig"), size_bytes=stat.st_size,
                        updated_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat())

    @app.patch("/api/knowledge/{filename}")
    def update_category(filename: str, body: CategoryUpdate):
        path = safe_file(knowledge, filename, {".md", ".txt"})
        rag = app.state.rag
        with rag.lock:
            if not path.is_file():
                raise HTTPException(404, "文档不存在")
            repo.set_category(filename, body.category)
            rag.refresh()
            return next(item for item in rag.items() if item["filename"] == filename)

    @app.post("/api/knowledge")
    def upload(body: Document):
        path = safe_file(knowledge, body.filename, {".md", ".txt"})
        rag = app.state.rag
        with rag.lock:
            if path.exists() and not body.overwrite:
                raise HTTPException(409, f"文档 {body.filename} 已存在，请确认是否覆盖原文件")
            path.write_text(body.content, encoding="utf-8", newline="")
            repo.set_category(body.filename, body.category)
            rag.refresh()
            return next(d for d in rag.items() if d["filename"] == body.filename)

    @app.post("/api/knowledge/import-local-repo")
    def import_local_repo(body: LocalRepoImport):
        analysis = inspect_local_repo(body.repo_path, body.focus)
        if analysis["status"] != "ok":
            raise HTTPException(400, analysis["reason"])
        item = None
        if body.save_to_knowledge:
            filename = body.filename.strip() or f"repo_{analysis['repo_name']}_面经.md"
            if not filename.lower().endswith(".md"):
                filename += ".md"
            item = upload(Document(filename=filename, content=analysis["markdown_report"],
                                   category=body.category, overwrite=body.overwrite))
        return {"analysis": analysis, "item": item}

    @app.post("/api/knowledge/import-image")
    async def import_image(
        file: UploadFile = File(...),
        filename: str = Form(""),
        category: str = Form("notes"),
        overwrite: bool = Form(False),
        use_vision_llm: bool = Form(False),
    ):
        orig_name = file.filename or "screenshot.png"
        suffix = Path(orig_name).suffix.lower()
        if suffix not in ALLOWED_IMAGE_EXTENSIONS:
            raise HTTPException(400, "仅支持 PNG / JPG / WEBP / BMP 截图文件")
        data = await file.read()
        if not data or len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(400, "图片为空或超过 10MB 限制")

        target_name = filename.strip() or f"{Path(orig_name).stem}.md"
        if not target_name.lower().endswith((".md", ".txt")):
            target_name += ".md"
        path = safe_file(knowledge, target_name, {".md", ".txt"})

        if path.exists() and not overwrite:
            raise HTTPException(409, f"文档 {target_name} 已存在，请确认是否覆盖原文件")

        engine = "windows_ocr"
        opts = config.read()
        try:
            if use_vision_llm and opts.api_key:
                mime = file.content_type or "image/png"
                extracted = await extract_text_vision_llm(data, mime, opts.api_base_url, opts.api_key, opts.model)
                engine = "vision_llm"
            else:
                extracted = await extract_text_windows_ocr(data, suffix)
        except Exception as exc:
            raise HTTPException(422, f"截图识别失败：{exc}") from exc

        if not extracted.strip():
            raise HTTPException(422, "未从截图中识别出文字，请确认图片清晰度。")

        md_content = f"# {Path(target_name).stem}\n\n> 来源：截图识别（{engine}）\n\n{extracted}\n"
        rag = app.state.rag
        with rag.lock:
            if path.exists() and not overwrite:
                raise HTTPException(409, f"文档 {target_name} 已存在，请确认是否覆盖原文件")
            path.write_text(md_content, encoding="utf-8", newline="")
            repo.set_category(target_name, category)
            rag.refresh()
            item = next(d for d in rag.items() if d["filename"] == target_name)
        return {"item": item, "ocr_engine": engine, "extracted_text": extracted}

    @app.post("/api/knowledge/import-url")
    async def import_url(body: UrlImport):
        result = await fetch_jd_url(body.url.strip())
        if result.get("status") != "ok":
            raise HTTPException(422, f"{result.get('reason', '网页抓取失败')}。{result.get('hint', '')}")
        default_stem = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff_-]+", "_", body.url.strip())[:48].strip("_") or "web_note"
        target_name = body.filename.strip() or f"{default_stem}.md"
        if not target_name.lower().endswith((".md", ".txt")):
            target_name += ".md"
        path = safe_file(knowledge, target_name, {".md", ".txt"})
        md_content = f"# {Path(target_name).stem}\n\n> 来源：{body.url.strip()}\n\n{result['jd_text']}\n"
        rag = app.state.rag
        with rag.lock:
            if path.exists() and not body.overwrite:
                raise HTTPException(409, f"文档 {target_name} 已存在，请确认是否覆盖原文件")
            path.write_text(md_content, encoding="utf-8", newline="")
            repo.set_category(target_name, body.category)
            rag.refresh()
            item = next(d for d in rag.items() if d["filename"] == target_name)
        return {"item": item}

    def custom_companies():
        return [custom_company(row) for row in repo.custom_job_sources()]

    @app.get("/api/jobs/companies")
    def job_companies():
        return {"items": [c | {"custom": False} for c in COMPANIES] + custom_companies()}

    @app.post("/api/jobs/custom-sources")
    def add_job_source(body: JobSource):
        name, url = body.name.strip(), body.portal_url.strip()
        if not name:
            raise HTTPException(400, "公司名称不能为空")
        try:
            validate_public_url(url)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if any(c["name"] == name for c in COMPANIES):
            raise HTTPException(409, "公司已存在")
        try:
            return custom_company(repo.add_job_source(name, url))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "公司已存在") from exc

    @app.delete("/api/jobs/custom-sources/{source_id}")
    def delete_job_source(source_id: int):
        return remove("custom_job_sources", source_id)

    @app.get("/api/jobs/search")
    async def jobs_search(
        companies: str = "all",
        keyword: str = "",
        limit: int = Query(6, ge=1, le=15),
        refresh: bool = False,
    ):
        selected = None if not companies or companies.strip().lower() == "all" else [
            c.strip().lower() for c in companies.split(",") if c.strip()
        ]
        return await search_bigtech_jobs(selected, keyword=keyword, limit_per_company=limit,
                                         custom_sources=custom_companies(), force_refresh=refresh)

    @app.delete("/api/knowledge/{filename}")
    def delete_document(filename: str):
        path = safe_file(knowledge, filename, {".md", ".txt"})
        rag = app.state.rag
        with rag.lock:
            if not path.is_file():
                raise HTTPException(404, "文档不存在")
            path.unlink()
            repo.set_category(filename, None)
            rag.refresh()
        return {"deleted": True}

    @app.get("/api/memory")
    def memory(user_id: str = "default"):
        return {"weaknesses": repo.weaknesses(user_id)}

    @app.delete("/api/memory/{memory_id}")
    def delete_memory(memory_id: int):
        return remove("user_memory", memory_id)

    @app.get("/api/skills")
    def list_skills():
        return {"items": skills.list_skills()}

    @app.get("/api/traces")
    def traces(limit: int = Query(20, ge=1)):
        return {"items": repo.traces(limit)}

    @app.get("/api/eval/latest")
    def latest_eval():
        if not eval_path.is_file():
            return {"available": False, "report": None}
        return {"available": True, "report": json.loads(eval_path.read_text(encoding="utf-8"))}

    @app.post("/api/eval/run")
    def run_eval():
        if not eval_lock.acquire(blocking=False):
            raise HTTPException(409, "评测正在运行，请稍候再试")
        try:
            # Keep the evaluator's model and network fixtures out of live requests.
            subprocess.run([sys.executable, "-X", "utf8", "-m", "backend.eval.runner", str(root.resolve())],
                           cwd=ROOT, check=True)
            return latest_eval()
        finally:
            eval_lock.release()

    return app


app = create_app()
