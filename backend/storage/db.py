import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from backend.config import database_path


def now():
    return datetime.now(timezone.utc).isoformat()


def approval_hash(tool_name: str, arguments: dict) -> str:
    if tool_name == "upsert_application":
        canonical = {
            "company": str(arguments.get("company", "")).strip(),
            "role": str(arguments.get("role", "")).strip(),
            "status": str(arguments.get("status", "")).strip(),
            "jd_url": str(arguments.get("jd_url", "")),
            "match_score": None if arguments.get("match_score") is None else float(arguments["match_score"]),
            "next_interview_at": str(arguments.get("next_interview_at", "")),
            "notes": str(arguments.get("notes", "")),
        }
    elif tool_name == "export_interview_ics":
        canonical = {
            "company": str(arguments.get("company", "")).strip(),
            "role": str(arguments.get("role", "")).strip(),
            "start_time_iso": str(arguments.get("start_time_iso", "")),
            "duration_minutes": int(arguments.get("duration_minutes", 60)),
            "location": str(arguments.get("location", "线上视频面试")),
            "notes": str(arguments.get("notes", "")),
        }
    else:
        canonical = {k: v for k, v in arguments.items() if k != "approval_token"}
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class Repository:
    def __init__(self, path: Path | None = None):
        self.path = path or database_path()

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as conn, conn:
            conn.row_factory = sqlite3.Row
            yield conn

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS applications(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT NOT NULL,
                    role TEXT NOT NULL, status TEXT NOT NULL, jd_url TEXT NOT NULL,
                    match_score REAL, next_interview_at TEXT NOT NULL, notes TEXT NOT NULL,
                    updated_at TEXT NOT NULL, UNIQUE(company, role));
                CREATE TABLE IF NOT EXISTS user_memory(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL,
                    topic TEXT NOT NULL COLLATE NOCASE, severity TEXT NOT NULL, note TEXT NOT NULL,
                    count INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL, UNIQUE(user_id, topic));
                CREATE TABLE IF NOT EXISTS traces(
                    trace_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, mode TEXT NOT NULL,
                    skill_name TEXT NOT NULL, total_duration_ms INTEGER NOT NULL,
                    prompt_tokens INTEGER NOT NULL, completion_tokens INTEGER NOT NULL,
                    status TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS knowledge_categories(
                    filename TEXT PRIMARY KEY, category TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS custom_job_sources(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
                    portal_url TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS approvals(
                    approval_id TEXT PRIMARY KEY, tool_name TEXT NOT NULL,
                    payload_hash TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL);
            """)

    def rows(self, query, args=()):
        with self.connect() as db:
            return [dict(row) for row in db.execute(query, args)]

    def custom_job_sources(self):
        return self.rows("SELECT id,name,portal_url FROM custom_job_sources ORDER BY id")

    def add_job_source(self, name, portal_url):
        return self.rows("""INSERT INTO custom_job_sources(name,portal_url,created_at)
            VALUES(?,?,?) RETURNING id,name,portal_url""", (name, portal_url, now()))[0]

    def list_applications(self, status=""):
        return self.rows("""SELECT * FROM applications WHERE ?='' OR status=?
                            ORDER BY updated_at DESC, id DESC""", (status, status))

    def upsert_application(self, company, role, status, jd_url="", match_score=None,
                           next_interview_at="", notes="", id=None):
        if not all(x.strip() for x in (company, role, status)):
            raise ValueError("公司、岗位和状态不能为空")
        values = (company.strip(), role.strip(), status.strip(), jd_url, match_score,
                  next_interview_at, notes, now())
        with self.connect() as db:
            if id is not None:
                row = db.execute("""UPDATE applications SET company=?,role=?,status=?,jd_url=?,
                    match_score=?,next_interview_at=?,notes=?,updated_at=? WHERE id=? RETURNING *""",
                                 (*values, id)).fetchone()
                if not row:
                    raise LookupError("投递不存在")
            else:
                row = db.execute("""INSERT INTO applications
                    (company,role,status,jd_url,match_score,next_interview_at,notes,updated_at)
                    VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(company,role) DO UPDATE SET
                    status=excluded.status,jd_url=COALESCE(NULLIF(excluded.jd_url,''),jd_url),
                    match_score=COALESCE(excluded.match_score,match_score),
                    next_interview_at=COALESCE(NULLIF(excluded.next_interview_at,''),next_interview_at),
                    notes=COALESCE(NULLIF(excluded.notes,''),notes),updated_at=excluded.updated_at
                    RETURNING *""", values).fetchone()
            return dict(row)

    def weaknesses(self, user_id):
        return self.rows("""SELECT id,topic,severity,note,count,updated_at FROM user_memory
            WHERE user_id=? ORDER BY count DESC, updated_at DESC""", (user_id,))

    def remember(self, user_id, topic, note):
        return self.rows("""INSERT INTO user_memory(user_id,topic,severity,note,updated_at)
            VALUES(?,?,'medium',?,?) ON CONFLICT(user_id,topic) DO UPDATE SET
            count=count+1,note=excluded.note,severity='high',updated_at=excluded.updated_at
            RETURNING id,topic,severity,note""", (user_id, topic, note, now()))[0]

    def resolve_weakness_topic(self, user_id: str, topic: str) -> bool:
        with self.connect() as db:
            return bool(db.execute(
                "DELETE FROM user_memory WHERE user_id=? AND topic=?",
                (user_id, topic),
            ).rowcount)

    def delete(self, table, row_id):
        if table not in ("applications", "user_memory", "custom_job_sources"):
            raise ValueError(table)
        with self.connect() as db:
            return bool(db.execute(f"DELETE FROM {table} WHERE id=?", (row_id,)).rowcount)

    def save_trace(self, trace):
        with self.connect() as db:
            db.execute("""INSERT INTO traces VALUES(:trace_id,:thread_id,:mode,:skill_name,
                :total_duration_ms,:prompt_tokens,:completion_tokens,:status,:created_at)
                ON CONFLICT(trace_id) DO UPDATE SET total_duration_ms=excluded.total_duration_ms,
                prompt_tokens=excluded.prompt_tokens,completion_tokens=excluded.completion_tokens,
                status=excluded.status""", trace | {"created_at": now()})

    def traces(self, limit):
        return self.rows("SELECT * FROM traces ORDER BY created_at DESC LIMIT ?", (limit,))

    def categories(self):
        return {r["filename"]: r["category"] for r in self.rows("SELECT * FROM knowledge_categories")}

    def set_category(self, filename, category):
        with self.connect() as db:
            if category is None:
                db.execute("DELETE FROM knowledge_categories WHERE filename=?", (filename,))
            else:
                db.execute("INSERT OR REPLACE INTO knowledge_categories VALUES(?,?)",
                           (filename, category))

    def issue_approval(self, approval_id: str, tool_name: str, arguments: dict):
        digest = approval_hash(tool_name, arguments)
        with self.connect() as db:
            db.execute(
                """INSERT INTO approvals(approval_id,tool_name,payload_hash,used,created_at)
                   VALUES(?,?,?,0,?) ON CONFLICT(approval_id) DO NOTHING""",
                (approval_id, tool_name, digest, now()),
            )

    def consume_approval(self, approval_id: str, tool_name: str, arguments: dict) -> bool:
        if not approval_id or not approval_id.strip():
            return False
        digest = approval_hash(tool_name, arguments)
        with self.connect() as db:
            cur = db.execute(
                """UPDATE approvals SET used=1
                   WHERE approval_id=? AND tool_name=? AND payload_hash=? AND used=0""",
                (approval_id.strip(), tool_name, digest),
            )
            return bool(cur.rowcount)
