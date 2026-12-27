import asyncio
import json
import sqlite3

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessageChunk

from backend.agent import graph
from backend.api.main import create_app
from backend.config import Config
from backend.mcp_server import job_sources

TRACK = "帮我记录一条投递：公司“字节跳动-抖音财经”，岗位“AI全栈开发实习生”，状态“一面待进行”，面试时间 2026-12-30T14:00:00，并导出面试日历。"


def events(client, path, **body):
    res = client.post("/api/chat/" + path, json=body)
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/event-stream")
    assert res.text.endswith("\n\n")
    parts = res.text.strip().split("\n\n")
    assert all(p.startswith("data: ") for p in parts)
    items = [json.loads(p[6:]) for p in parts]
    assert items[-1]["type"] == "done" and items[-1]["data"]["thread_id"] == body["thread_id"]
    return items


def select(items, name):
    return [item["data"] for item in items if item["type"] == name]


def chat(client, thread_id, message, mode="auto", user_id="default"):
    items = events(client, "stream", thread_id=thread_id, message=message, mode=mode, user_id=user_id)
    assert not select(items, "error")
    return items


def approve(client, pending, approved):
    return events(client, "approve", thread_id=pending["thread_id"],
                  approval_id=pending["approval_id"], approved=approved, comment="测试")


@pytest.fixture
def demo(client):
    assert client.post("/api/settings", json={"demo_mode": True}).json()["demo_mode"]
    return client


def test_health_cors_and_skills(client):
    res = client.get("/api/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert res.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    health = res.json()
    assert health["status"] == "ok" and health["knowledge_count"] == 3
    assert len(health["mcp_tools"]) == 9
    assert "inspect_local_repo" in health["mcp_tools"]
    companies = client.get("/api/jobs/companies").json()["items"]
    assert len(companies) == 6 and {c["key"] for c in companies} == {
        "bytedance", "alibaba", "tencent", "baidu", "meituan", "jd"}
    skills = client.get("/api/skills").json()["items"]
    assert set(health["skills_loaded"]) == {s["name"] for s in skills}
    assert all(set(s) == {"name", "title", "description", "triggers", "path"} for s in skills)


def test_missing_key_and_hot_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREER_COPILOT_DB_PATH", str(tmp_path / "local.db"))
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("DEMO_MODE", "false")
    with TestClient(create_app(tmp_path)) as http:
        assert not http.get("/api/settings").json()["has_api_key"]
        result = events(http, "stream", thread_id="empty", message="测试")
        assert result[0]["data"]["code"] == "LLM_NOT_CONFIGURED"
        secret = "sk-local-secret-1234"
        res = http.post("/api/settings", json={"api_key": secret, "model": "new-model",
                                               "temperature": 0, "api_base_url": "https://example.com/v1"})
        assert secret not in res.text and res.json()["api_key_masked"]
        assert http.post("/api/settings", json={"api_key": "", "model": " "}).json() == res.json()
        assert http.get("/api/settings").json() == res.json()
        health = http.get("/api/health").json()
        assert health["llm_configured"] and health["model"] == "new-model"
        monkeypatch.setenv("LLM_API_KEY", "env-stale-secret")
        switched = http.post("/api/settings", json={"api_base_url": "https://other.example/v1"}).json()
        assert not switched["has_api_key"] and switched["api_key_masked"] == ""
        assert Config(tmp_path / ".env").read().api_key == ""


def test_application_crud(client):
    path = "/api/applications"
    record = dict(company="测试公司", role="开发", status="已投递", match_score=88)
    saved = client.post(path, json=record).json()
    assert saved in client.get(path).json()["items"]
    changed = client.post(path, json=saved | {"status": "Offer"}).json()
    assert changed["id"] == saved["id"] and changed["status"] == "Offer"
    url = f"{path}/{saved['id']}"
    assert client.delete(url).json() == {"deleted": True, "id": saved["id"]}
    assert client.delete(url).status_code == 404


def test_knowledge_and_paths(client, workspace):
    path = "/api/knowledge"
    body = dict(filename="用户笔记.txt", content="知识检索 QuxIndex", category="notes")
    entry = client.post(path, json=body).json()
    assert entry["category"] == "notes" and entry["size_bytes"] == len(body["content"].encode())
    assert client.post(path, json=body | {"content": "新内容"}).status_code == 409
    assert client.post(path, json=body | {"content": "新内容", "overwrite": "yes"}).status_code == 422
    assert client.post(path, json=body | {"content": "新内容", "overwrite": 1}).status_code == 422
    overwritten = client.post(path, json=body | {"content": "知识检索 QuxIndex 更新", "overwrite": True})
    assert overwritten.status_code == 200 and "更新" in overwritten.json()["preview"]
    assert overwritten.json() in client.get(path).json()["items"]
    assert client.app.state.rag.retrieve("QuxIndex")[0]["source"] == body["filename"]
    assert client.delete(path + "/" + body["filename"]).json()["deleted"]
    assert not client.app.state.rag.retrieve("QuxIndex")
    for name in ("../outside.md", r"..\outside.md", "C:hi.md", "a.md:out.txt", "NUL.txt", "x.exe"):
        assert client.post(path, json=body | {"filename": name}).status_code == 400
    for prefix, suffix, method in [("/api/knowledge/", ".md", client.delete),
                                   ("/api/exports/", ".ics", client.get)]:
        for traversal in ("..%5C", "..%2F", "C%3A"):
            assert method(prefix + traversal + "outside" + suffix).status_code in (400, 404)
    assert not (workspace / "data" / "outside.md").exists()
    bad_img = client.post(
        "/api/knowledge/import-image",
        files={"file": ("hack.exe", b"123", "application/octet-stream")},
        data={"filename": "hack.md", "category": "notes"},
    )
    assert bad_img.status_code == 400


def test_knowledge_full_text(client, workspace):
    path = "/api/knowledge"
    for name in ("面经.md", "原文.txt"):
        body = dict(filename=name, category="jd", content="# 标题\r\n" + "正文" * 180)
        saved = client.post(path, json=body).json()
        url = f"{path}/{name}"
        assert client.get(url).json() == body | {
            "size_bytes": len(body["content"].encode()), "updated_at": saved["updated_at"]}
        assert client.delete(url).is_success
        assert client.get(url).status_code == 404
    outside = workspace / "data" / "outside.md"
    outside.write_text("private")
    try:
        for name in ("..%5Coutside.md", "..%2Foutside.md", "C%3Aoutside.md", "file.exe"):
            assert client.get(f"{path}/{name}").status_code in (400, 404)
    finally:
        outside.unlink()


@pytest.mark.parametrize("filename", ["分类.md", "分类.txt"])
def test_patch_knowledge_category(client, filename):
    path = "/api/knowledge"
    url = f"{path}/{filename}"
    body = dict(filename=filename, category="notes", content="# 原文\r\n不修改内容")
    saved = client.post(path, json=body).json()
    try:
        for category in ("jd", "resume", "notes"):
            response = client.patch(url, json={"category": category})
            assert response.status_code == 200 and response.json() == saved | {"category": category}
            assert response.json() in client.get(path).json()["items"]
            document = client.get(url).json()
            assert document["category"] == category and document["content"] == body["content"]
        for invalid in ({}, {"category": "other"}, {"category": None}):
            assert client.patch(url, json=invalid).status_code == 422
        assert client.get(url).json()["category"] == "notes"
    finally:
        client.delete(url)
    assert client.patch(url, json={"category": "jd"}).status_code == 404


def test_patch_knowledge_paths_and_cors(client):
    for name in ("..%5Coutside.md", "C%3Atest.md", "NUL.txt", "file.exe"):
        assert client.patch(f"/api/knowledge/{name}", json={"category": "jd"}).status_code == 400
    response = client.options("/api/knowledge/file.md", headers={
        "Origin": "http://127.0.0.1:5173", "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200 and "PATCH" in response.headers["access-control-allow-methods"]


def test_custom_job_sources(client):
    path = "/api/jobs/custom-sources"
    payload = dict(name="示例公司", portal_url="https://jobs.example.com/open")
    assert client.post(path, json=payload | {"name": "  "}).status_code == 400
    for url in ("ftp://example.com", "https://", "http://localhost", "http://10.0.0.1",
                "http://127.0.0.1", "http://[::1]", "http://169.254.169.254", "http://intranet",
                "https://user:password@example.com", "http://bad host.com", "https://example.org:0/jobs"):
        assert client.post(path, json=payload | {"portal_url": url}).status_code == 400
    assert client.post(path, json=payload | {"name": "腾讯"}).status_code == 409
    added = client.post(path, json=payload).json()
    assert client.post(path, json=payload | {"name": " 示例公司 "}).status_code == 409
    companies = client.get("/api/jobs/companies").json()["items"]
    assert len(companies) == 7 and all(c["custom"] is False for c in companies[:6])
    assert companies[-1] == added and added["custom"] is True and added["key"]
    url = f"{path}/{added['id']}"
    assert client.delete(url).json() == {"deleted": True, "id": added["id"]}
    assert client.delete(url).status_code == 404
    public = client.post(path, json=payload | {"portal_url": "https://8.8.8.8/jobs"})
    assert public.is_success
    assert client.delete(f"{path}/{public.json()['id']}").is_success


def test_mixed_job_search(client, monkeypatch):
    path = "/api/jobs/custom-sources"
    companies = [client.post(path, json=dict(name=name, portal_url=f"https://{name}.example.com")).json()
                 for name in ("jobs", "limited", "offline")]
    calls = []

    async def board(url, *, keyword, limit):
        calls.append((url, keyword, limit))
        if "limited" in url:
            return dict(status="fallback_required", reason="需要登录")
        if "offline" in url:
            raise TimeoutError
        return dict(status="ok", items=[dict(title="前端开发", url=url + "/1")])

    async def builtin(client, keyword, limit):
        return [{"title": "前端实习"}]

    monkeypatch.setattr(job_sources, "fetch_public_job_board", board)
    for key in job_sources.FETCHERS:
        monkeypatch.setitem(job_sources.FETCHERS, key, builtin)
    try:
        result = client.get("/api/jobs/search?keyword=前端&limit=3").json()
        assert len(result["items"]) == 7
        assert sorted(calls) == sorted((c["portal_url"], "前端", 3) for c in companies)
        assert result["items"][-1]["company_key"] == companies[0]["key"]
        assert result["sources"][-2]["error"] == "需要登录"
        for source, company in zip(result["sources"][-2:], companies[1:]):
            assert source["status"] == "error" and source["error"]
            assert source["count"] == 0 and source["portal_url"] == company["portal_url"]
        single = client.get("/api/jobs/search", params={"companies": companies[0]["key"]}).json()
        assert len(single["sources"]) == 1 and single["items"] == result["items"][-1:]
    finally:
        for company in companies:
            client.delete(f"{path}/{company['id']}")


def test_tencent_details_concurrency_and_fallback(client, monkeypatch):
    posts = [{"positionTitle": "市场营销", "postId": 99}, {"positionTitle": "前端开发"}]
    posts.extend(dict(positionTitle="后端开发", postId=index) for index in range(1, 10))
    calls = []
    active = peak = 0

    async def send(self, request, **kwargs):
        nonlocal active, peak
        if request.method == "POST":
            return httpx.Response(200, request=request, json={"data": {"positionList": posts}})
        post_id = request.url.params["postId"]
        calls.append((str(request.url), request.headers.get("Referer")))
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0)
        active -= 1
        if post_id == "2":
            raise httpx.ReadTimeout("timeout")
        data = {
            "1": dict(desc="责" * 1600, request="需" * 900, graduateBonus="论文", internBonus="开源"),
            "3": dict(desc=" ", request="熟悉 SQL", internBonus="竞赛"),
            "4": dict(desc="维护服务", request=""),
            "5": dict(desc="", request="", topicDetail="课题背景：优化器", topicRequirement="熟悉 C++", internBonus="低年级可投"),
        }.get(post_id)
        return httpx.Response(200, request=request, json={"data": data})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    job_sources.clear_cache()
    try:
        result = client.get("/api/jobs/search?companies=tencent&limit=9").json()
        assert result["sources"][0]["status"] == "ok" and peak == 6
        assert sorted(calls) == [
            (f"https://join.qq.com/api/v1/jobDetails/getJobDetailsByPostId?postId={index}", "https://join.qq.com/")
            for index in range(1, 9)]
        jobs = result["items"]
        assert len(jobs) == 9 and jobs[0]["url"] == "https://join.qq.com/post.html"
        assert jobs[1]["url"] == "https://join.qq.com/post_detail.html?postid=1"
        assert jobs[1]["description"] == "责" * 1500
        assert jobs[1]["requirement"] == "需" * 900 + "\n加分项：\n论文\n开源"
        assert jobs[2]["description"] == jobs[3]["description"] == jobs[0]["description"]
        assert jobs[2]["requirement"] == jobs[4]["requirement"] == jobs[0]["requirement"]
        assert jobs[3]["requirement"] == "熟悉 SQL\n加分项：\n竞赛"
        assert jobs[4]["description"] == "维护服务"
        assert jobs[5]["description"] == "课题背景：优化器"
        assert jobs[5]["requirement"] == "熟悉 C++\n加分项：\n低年级可投"
    finally:
        job_sources.clear_cache()


def test_tencent_short_list_cache(client, monkeypatch):
    limits = []

    async def fetch(client, keyword, limit):
        limits.append(limit)
        return [{"title": "研发"}]

    monkeypatch.setitem(job_sources.FETCHERS, "tencent", fetch)
    job_sources.clear_cache()
    try:
        for limit in (2, 2, 8):
            result = client.get(f"/api/jobs/search?companies=tencent&limit={limit}").json()
            assert result["items"] == [{"title": "研发"}]
        assert limits == [2, 8]
    finally:
        job_sources.clear_cache()


def test_tencent_detail_cache(monkeypatch):
    calls = []

    def respond(request):
        if request.method == "POST":
            data = {"positionList": [{"positionTitle": "研发", "postId": 42}]}
        else:
            calls.append(request)
            data = dict(desc=f"职责 {len(calls)}", request="要求", graduateBonus="专利")
        return httpx.Response(200, json={"data": data})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            first = await job_sources._fetch_tencent(http, "研发", 1)
            assert first[0]["requirement"] == "要求\n加分项：\n专利"
            assert await job_sources._fetch_tencent(http, "开发", 1) == first and len(calls) == 1
            monkeypatch.setattr(job_sources, "CACHE_TTL_SECONDS", 0)
            refreshed = await job_sources._fetch_tencent(http, "开发", 1)
            assert refreshed[0]["description"] == "职责 2"
            job_sources.clear_cache()
            assert not job_sources._TENCENT_DETAIL_CACHE

    job_sources.clear_cache()
    asyncio.run(check())


def test_delete_thread_empty_database(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREER_COPILOT_DB_PATH", str(tmp_path / "empty.db"))
    monkeypatch.setenv("CAREER_COPILOT_WARMUP_JOBS", "0")
    with TestClient(create_app(tmp_path)) as http:
        assert http.delete("/api/threads/%20%20").status_code == 400
        response = http.delete("/api/threads/new")
        assert response.status_code == 200
        assert response.json() == dict(deleted=True, thread_id="new", deleted_traces=0)


def test_delete_thread_isolated_and_idempotent(demo, workspace):
    for thread in ("remove", "remove", "keep"):
        chat(demo, thread, "请分析简历与岗位的匹配度", "jd-analyzer")

    def counts(thread):
        with sqlite3.connect(workspace / "test.db") as db:
            return [db.execute(f"SELECT count(*) FROM {table} WHERE thread_id=?", (thread,)).fetchone()[0]
                    for table in ("checkpoints", "writes", "traces")]

    before, other = counts("remove"), counts("keep")
    assert all(before) and all(other) and before[2] == 2
    url = "/api/threads/remove"
    demo.app.state.agent.active.add("remove")
    try:
        assert demo.delete(url).status_code == 409 and counts("remove") == before
    finally:
        demo.app.state.agent.active.remove("remove")
    with sqlite3.connect(workspace / "test.db") as db:
        db.execute(
            "CREATE TRIGGER fail_trace_delete BEFORE DELETE ON traces "
            "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END;"
        )
    try:
        with pytest.raises(sqlite3.IntegrityError):
            demo.delete(url)
        assert counts("remove") == before and counts("keep") == other
        assert "remove" not in demo.app.state.agent.active
    finally:
        with sqlite3.connect(workspace / "test.db") as db:
            db.execute("DROP TRIGGER IF EXISTS fail_trace_delete")
    for expected in (2, 0):
        response = demo.delete(url)
        assert response.status_code == 200
        assert response.json() == dict(deleted=True, thread_id="remove", deleted_traces=expected)
        assert counts("remove") == [0, 0, 0] and counts("keep") == other


def test_delete_thread_concurrent_with_trace_write(demo, workspace):
    chat(demo, "del-concurrent", "请分析简历与岗位的匹配度", "jd-analyzer")
    agent = demo.app.state.agent
    repo = agent.resources[0]

    async def run_concurrent():
        async def writer():
            await asyncio.sleep(0)
            repo.save_trace(dict(
                trace_id="concurrent-trace-1", thread_id="other-live", mode="auto",
                skill_name="jd-analyzer", total_duration_ms=10, prompt_tokens=0,
                completion_tokens=0, status="completed",
            ))

        deleted, _ = await asyncio.gather(agent.delete_thread("del-concurrent"), writer())
        return deleted

    # Run inside the app's own event loop via TestClient portal so saver.conn and writer share one loop.
    assert demo.portal.call(run_concurrent) == 1
    with sqlite3.connect(workspace / "test.db") as db:
        assert db.execute("SELECT count(*) FROM checkpoints WHERE thread_id='del-concurrent'").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM traces WHERE trace_id='concurrent-trace-1'").fetchone()[0] == 1


def test_tencent_inline_jd_scored_without_refetch(demo):
    url = "https://join.qq.com/post_detail.html?postid=42"
    jd = "岗位职责：开发 Python 服务\n岗位要求：" + "分布式" * 160 + "\n加分项：\nGo"
    result = chat(demo, "tencent-jd", f"请做 ML 匹配打分：\n{jd}\n官网链接：{url}", "jd-analyzer")
    tools = select(result, "tool")
    assert {tool["tool_name"] for tool in tools} == {"score_resume_jd"}
    assert tools[-1]["arguments"]["jd_text"] == jd
    assert url in "".join(token["content"] for token in select(result, "token"))


def test_tencent_interview_uses_requirements_not_url(demo):
    message = "请模拟面试。\n岗位职责：研发服务\n岗位要求：" + "认真" * 250 + "熟悉 Python\n官网链接：https://join.qq.com/"
    result = chat(demo, "tencent-interview", message, "mock-interviewer", user_id="tencent-candidate")
    assert select(result, "rag")[0]["query"] == message
    assert "Python" in "".join(token["content"] for token in select(result, "token"))


def test_jd_graph_and_trace(demo, workspace):
    result = chat(demo, "analysis", "对知识库里字节跳动财经 JD 和简历做匹配分析")
    assert select(result, "skill")[0]["name"] == "jd-analyzer"
    assert [n["node"] for n in select(result, "node") if n["status"] == "completed"] == [
        "router", "load_skill", "rag_retrieve", "react_agent", "approval_gate", "memory_update", "finalize"]
    assert select(result, "rag")[0]["hits"]
    ml = select(result, "ml_score")[0]
    assert select(result, "tool")[-1]["structured_result"] == ml
    assert "sample_resume.md" in "".join(t["content"] for t in select(result, "token"))
    trace = select(result, "trace")[0]
    assert trace["is_demo"] and trace["prompt_tokens"] == 0
    rows = demo.get("/api/traces?limit=1").json()["items"]
    assert len(rows) == 1 and rows[0]["trace_id"] == trace["trace_id"]
    with sqlite3.connect(workspace / "test.db") as db:
        assert db.execute("SELECT count(*) FROM checkpoints WHERE thread_id='analysis'").fetchone()[0]


def test_reject_no_side_effects_and_stale_approval(demo, workspace):
    before = demo.get("/api/applications").json()
    files = list((workspace / "data" / "exports").glob("*.ics"))
    result = chat(demo, "reject", TRACK)
    assert select(result, "done")[0]["interrupted"]
    pending = select(result, "approval_required")[0]
    assert pending["tool_name"] == "upsert_application"
    assert {t["tool_name"] for t in select(result, "tool")} == {"list_applications"}
    assert select(approve(demo, pending | {"approval_id": "wrong"}, True), "error")
    cancelled = approve(demo, pending, False)
    assert not select(cancelled, "error") and not select(cancelled, "tool")
    assert not select(cancelled, "done")[0]["interrupted"]
    assert select(approve(demo, pending, True), "error")
    assert demo.get("/api/applications").json() == before
    assert files == list((workspace / "data" / "exports").glob("*.ics"))


def test_resume_after_restart_and_two_writes(demo, workspace):
    first = chat(demo, "both", TRACK)
    pending = select(first, "approval_required")[0]
    assert pending["arguments"]["company"] == "字节跳动-抖音财经"
    assert not (workspace / "data" / "exports").exists()
    with TestClient(create_app(workspace)) as restarted:
        result = approve(restarted, pending, True)
        assert not select(result, "error")
        export = select(result, "approval_required")[0]
        assert export["tool_name"] == "export_interview_ics"
        assert not (workspace / "data" / "exports").exists()
        row = restarted.get("/api/applications").json()["items"][0]
        assert row["role"] == "AI全栈开发实习生" and row["status"] == "一面待进行"
        assert row["next_interview_at"] == "2026-12-30T14:00:00"
        finished = approve(restarted, export, True)
        assert not select(finished, "done")[0]["interrupted"]
        url = select(finished, "tool")[-1]["structured_result"]["download_url"]
        assert b"BEGIN:VEVENT" in restarted.get(url).content
        assert select(finished, "trace")[0]["trace_id"] == select(first, "trace")[0]["trace_id"]
        assert select(approve(restarted, export, True), "error")
        assert len(list((workspace / "data" / "exports").glob("*.ics"))) == 1


def test_cross_thread_memory_and_delete(demo):
    chat(demo, "mock", "请模拟面试")
    result = chat(demo, "mock", "我不会 MCP 协议")
    assert select(result, "memory")[-1]["action"] == "write"
    chat(demo, "mock", "MCP 我还是不知道")
    row = demo.get("/api/memory").json()["weaknesses"][0]
    assert row["topic"] == "MCP" and row["count"] == 2
    next_run = chat(demo, "new", "请模拟面试")
    assert select(next_run, "memory")[0]["items"][0]["id"] == row["id"]
    assert "MCP" in "".join(t["content"] for t in select(next_run, "token"))
    assert demo.get("/api/memory?user_id=other").json()["weaknesses"] == []
    assert demo.delete(f"/api/memory/{row['id']}").json()["deleted"]
    assert demo.get("/api/memory").json()["weaknesses"] == []


def test_memory_conflict_override(demo):
    chat(demo, "conflict-1", "请模拟面试", mode="mock-interviewer")
    chat(demo, "conflict-1", "我不会 MCP 协议", mode="mock-interviewer")
    assert any(w["topic"] == "MCP" for w in demo.get("/api/memory").json()["weaknesses"])
    overridden = chat(
        demo,
        "conflict-2",
        "MCP 我已经掌握了，不用再考 MCP，今天改考 Redis",
        mode="mock-interviewer",
    )
    assert all(w["topic"] != "MCP" for w in demo.get("/api/memory").json()["weaknesses"])
    reply = "".join(t["content"] for t in select(overridden, "token"))
    assert "Redis" in reply and "上次你在这个知识点上遇到困难" not in reply


def test_reject_calendar(demo, workspace):
    directory = workspace / "data" / "exports"
    before = list(directory.glob("*.ics"))
    result = chat(demo, "calendar", "导出面试日历，公司：北辰，岗位：测试，时间 2026-12-31T11:00:00")
    action = select(result, "approval_required")[0]
    assert action["tool_name"] == "export_interview_ics"
    assert not select(approve(demo, action, False), "error")
    assert list(directory.glob("*.ics")) == before


def test_model_stream_and_tool_loop(monkeypatch, client):
    requests = []

    async def provider(self, request):
        body = json.loads(request.content)
        requests.append(body)
        assert str(request.url) == "https://model.example/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer fake-model-secret"
        assert body["model"] == "test-model" and body["temperature"] == 0.4 and body["stream"]
        assert any(t["function"]["name"] == "score_resume_jd" for t in body["tools"])
        if len(requests) == 1:
            function = dict(name="score_resume_jd", arguments=json.dumps(
                dict(resume_text="Python", jd_text="Python")))
            delta = dict(role="assistant", tool_calls=[dict(index=0, id="call_1",
                                                            type="function", function=function)])
            finish = "tool_calls"
        else:
            assert body["messages"][-1]["role"] == "tool"
            assert json.loads(body["messages"][-1]["content"])["score"] > 80
            delta, finish = dict(role="assistant", content="已核实"), "stop"
        base = dict(id="chatcmpl-test", object="chat.completion.chunk", created=1, model="test-model")
        chunks = [dict(**base, choices=[dict(index=0, delta=delta, finish_reason=None)]),
                  dict(**base, choices=[dict(index=0, delta={}, finish_reason=finish)]),
                  dict(**base, choices=[], usage=dict(prompt_tokens=7, completion_tokens=3, total_tokens=10))]
        response = "".join("data: " + json.dumps(c) + "\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=httpx2.ByteStream(response.encode()))

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", provider)
    client.post("/api/settings", json={"demo_mode": False, "api_key": "fake-model-secret",
                                       "model": "test-model", "api_base_url": "https://model.example/v1",
                                       "temperature": 0.4})
    items = chat(client, "model", "分析 JD")
    assert select(items, "ml_score") and select(items, "token") == [{"content": "已核实"}]
    trace = select(items, "trace")[0]
    assert len(requests) == 2 and trace["prompt_tokens"] == 14 and not trace["is_demo"]
    assert trace["estimated_cost_cny"] is None
    assert graph.estimate_cost_cny("deepseek-chat", 1000, 500, False) == 0.006


def test_max_react_steps(monkeypatch, client):
    class RepeatingModel:
        def __init__(self, **kwargs):
            self.step = 0

        def bind_tools(self, tools):
            return self

        async def astream(self, messages):
            self.step += 1
            yield AIMessageChunk(content="", tool_calls=[
                dict(name="list_applications", id=f"call_{self.step}", args={})])

    monkeypatch.setattr(graph, "ChatOpenAI", RepeatingModel)
    client.post("/api/settings", json={"demo_mode": False, "api_key": "local-test"})
    items = events(client, "stream", thread_id="bounded", message="分析 JD")
    assert select(items, "error")[0]["code"] == "AGENT_ERROR"
    assert len([t for t in select(items, "tool") if t["status"] == "completed"]) == graph.MAX_STEPS
    assert client.get("/api/traces?limit=1").json()["items"][0]["status"] == "error"
