import json
import re
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path, PureWindowsPath
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, Field, StrictBool

from backend.agent.graph import Agent
from backend.config import Config, ROOT
from backend.mcp_server.client import connect_mcp
from backend.rag_memory.rag import HybridRAG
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


class Document(BaseModel):
    filename: str
    content: str
    category: str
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
    config = Config(root / ".env")
    repo = Repository()
    skills = SkillLoader()

    @asynccontextmanager
    async def lifespan(app):
        repo.initialize()
        app.state.rag = HybridRAG(knowledge, repo)
        async with (AsyncSqliteSaver.from_conn_string(str(repo.path)) as saver,
                    connect_mcp(repo.path, exports) as client):
            app.state.client = client
            app.state.agent = Agent(config, repo, app.state.rag, skills, client, saver)
            yield

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])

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

    return app


app = create_app()
