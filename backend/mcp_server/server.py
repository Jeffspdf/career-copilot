import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from backend.config import DATA
from backend.mcp_server.fetch import fetch_github_repo, fetch_jd_url, fetch_public_job_board
from backend.mcp_server.job_sources import search_bigtech_jobs as _search_bigtech_jobs
from backend.mcp_server.repo_scanner import inspect_local_repo as _inspect_local_repo
from backend.storage.db import Repository

server = MCPServer("career-copilot", log_level="WARNING")
for fetch in (fetch_jd_url, fetch_public_job_board, fetch_github_repo):
    server.tool()(fetch)


@server.tool()
async def search_bigtech_jobs(companies: str = "all", keyword: str = "", limit_per_company: int = 4) -> dict[str, Any]:
    """实时检索字节跳动、阿里巴巴、腾讯、百度、美团、京东官方校招/研发岗位。companies 可填 all 或逗号分隔的 bytedance,alibaba,tencent,baidu,meituan,jd。"""
    selected = None if not companies or companies.strip().lower() == "all" else [
        c.strip().lower() for c in companies.split(",") if c.strip()
    ]
    return await _search_bigtech_jobs(selected, keyword=keyword, limit_per_company=limit_per_company)


@server.tool()
def score_resume_jd(resume_text: str, jd_text: str) -> dict[str, Any]:
    """用本地 ML 模型计算简历与 JD 的匹配分、技能命中与缺口。"""
    from backend.ml.matcher import score_resume_jd as score
    return score(resume_text, jd_text)


@server.tool()
def list_applications(status: str = "") -> dict[str, Any]:
    """按状态列出投递记录，留空列出全部。"""
    return {"items": Repository().list_applications(status)}


@server.tool()
def upsert_application(company: str, role: str, status: str, jd_url: str = "",
                       match_score: float | None = None, next_interview_at: str = "",
                       notes: str = "", approval_token: str = "") -> dict[str, Any]:
    """经审批后新建或更新一项投递。"""
    repo = Repository()
    payload = dict(company=company, role=role, status=status, jd_url=jd_url,
                   match_score=match_score, next_interview_at=next_interview_at, notes=notes)
    if not repo.consume_approval(approval_token, "upsert_application", payload):
        raise ToolError("写操作缺少有效审批凭据，必须经人工审批确认")
    return repo.upsert_application(**payload)


def escape(text):
    return (text.replace("\\", "\\\\").replace("\r\n", "\n").replace("\r", "\n")
            .replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;"))


def fold(line):
    data = line.encode("utf-8")
    while len(data) > 75:
        end = 75
        while data[end] & 0xC0 == 0x80:
            end -= 1
        yield data[:end]
        data = b" " + data[end:]
    yield data


@server.tool()
def export_interview_ics(company: str, role: str, start_time_iso: str, duration_minutes: int = 60,
                         location: str = "线上视频面试", notes: str = "",
                         approval_token: str = "") -> dict[str, Any]:
    """经审批后导出面试日历，无时区时间按北京时间处理。"""
    if duration_minutes <= 0 or not company.strip() or not role.strip() or not any(
            sep in start_time_iso for sep in ("T", " ")):
        raise ValueError("请提供公司、岗位、完整面试时间和正数时长")
    repo = Repository()
    payload = dict(company=company, role=role, start_time_iso=start_time_iso,
                   duration_minutes=duration_minutes, location=location, notes=notes)
    if not repo.consume_approval(approval_token, "export_interview_ics", payload):
        raise ToolError("写操作缺少有效审批凭据，必须经人工审批确认")
    start = datetime.fromisoformat(start_time_iso)
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone(timedelta(hours=8)))
    start = start.astimezone(timezone.utc)
    end = start + timedelta(minutes=duration_minutes)
    uid = uuid4().hex
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//CareerCopilot//Interview//CN",
        "BEGIN:VEVENT", f"UID:{uid}@career-copilot.local",
        f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}",
        f"DTSTART:{start:%Y%m%dT%H%M%SZ}", f"DTEND:{end:%Y%m%dT%H%M%SZ}",
        f"SUMMARY:{escape(company)} - {escape(role)} 面试",
        f"LOCATION:{escape(location)}", f"DESCRIPTION:{escape(notes)}",
        "END:VEVENT", "END:VCALENDAR",
    ]
    directory = Path(os.getenv("CAREER_COPILOT_EXPORT_DIR") or DATA / "exports")
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"interview-{uid}.ics"
    (directory / filename).write_bytes(b"".join(part + b"\r\n" for line in lines for part in fold(line)))
    return {"filename": filename, "download_url": f"/api/exports/{filename}"}


@server.tool()
def inspect_local_repo(repo_path: str, focus: str = "") -> dict[str, Any]:
    """只读扫描本地项目，根据源码和依赖证据生成 STAR 简历骨架与面试追问。focus 可指定侧重点。"""
    return _inspect_local_repo(repo_path, focus)


if __name__ == "__main__":
    Repository().initialize()
    server.run(transport="stdio")
