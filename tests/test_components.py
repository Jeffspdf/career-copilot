import pytest

from backend.config import DATA
from backend.mcp_server.client import connect_mcp
from backend.ml.matcher import score_resume_jd
from backend.rag_memory.rag import HybridRAG
from backend.skills.loader import SkillLoader
from backend.storage.db import Repository


def test_skill_loading_and_auto_router():
    skills = SkillLoader()
    assert len(skills.list_skills()) == 3
    for message, name in [("请匹配这个jd", "jd-analyzer"), ("记录投递", "app-tracker"),
                          ("来一场模拟面试", "mock-interviewer")]:
        assert skills.match(message) == name
        assert skills.get(name)["body"].startswith("# ")
        assert skills.get(name)["path"] == f"backend/skills/{name}/SKILL.md"


def test_hybrid_refresh_and_sources(tmp_path):
    rag = HybridRAG(tmp_path)
    assert rag.retrieve("空") == []
    (tmp_path / "中文.md").write_text("# 工程\n\n## 召回\n混合检索减少幻觉\n\n第二段", encoding="utf-8")
    (tmp_path / "test.txt").write_text("Distributed Python caching", encoding="utf-8")
    rag.refresh()
    hit = rag.retrieve("混合检索")[0]
    assert set(hit) == {"source", "chunk_id", "score", "snippet"}
    assert hit["source"] == "中文.md" and "召回" in hit["snippet"] and hit["score"] > 0
    assert rag.retrieve("DISTRIBUTED caching")[0]["source"] == "test.txt"
    (tmp_path / "test.txt").unlink()
    rag.refresh()
    assert not rag.retrieve("caching")
    assert HybridRAG(DATA / "knowledge").retrieve("RAG 混合检索")


def test_parent_child_chunk_expansion(tmp_path):
    long_section = (
        "# 架构笔记\n\n## 父子检索\n"
        "开篇背景：" + "系统在长文档问答场景中常常面临粒度权衡。" * 10
        + "核心尾句：使用特殊锚点词 ZenithParentChildToken 命中子块后返回完整父块上下文。"
    )
    (tmp_path / "long.md").write_text(long_section, encoding="utf-8")
    rag = HybridRAG(tmp_path)
    assert len(rag.parents) == 1 and len(rag.children) >= 2
    hits = rag.retrieve("ZenithParentChildToken", top_k=3)
    assert len(hits) == 1
    assert "开篇背景" in hits[0]["snippet"] and "ZenithParentChildToken" in hits[0]["snippet"]


def test_model_determinism_and_specific_skills():
    jd = "Python、FastAPI、C++、Go，熟悉 Redis"
    best = score_resume_jd(jd, jd)
    mid = score_resume_jd("Python、FastAPI、C++、Google", jd)
    poor = score_resume_jd("美术 绘画", jd)
    assert 0 <= poor["score"] < mid["score"] < best["score"] <= 100
    assert mid == score_resume_jd("Python、FastAPI、C++、Google", jd)
    assert mid["missing_skills"] == ["Go", "Redis"]
    assert mid["feature_breakdown"]["skill_coverage"] == 0.6
    assert score_resume_jd("", jd)["score"] == 0


@pytest.mark.asyncio
async def test_stdio_protocol_and_tools(tmp_path):
    db = tmp_path / "stdio.db"
    repo = Repository(db)
    repo.initialize()
    async with connect_mcp(db, tmp_path) as client:
        assert list(client.tools) == [
            "fetch_jd_url", "fetch_public_job_board", "fetch_github_repo", "search_bigtech_jobs",
            "score_resume_jd", "list_applications", "upsert_application", "export_interview_ics",
            "inspect_local_repo"]
        assert (await client.call("list_applications"))["items"] == []
        args = dict(company="星河", role="研发", status="已投递")
        with pytest.raises(RuntimeError, match="审批凭据"):
            await client.call("upsert_application", **args)
        assert (await client.call("list_applications"))["items"] == []

        repo.issue_approval("tok-1", "upsert_application", args)
        first = await client.call("upsert_application", **args, approval_token="tok-1")
        with pytest.raises(RuntimeError, match="审批凭据"):
            await client.call("upsert_application", **args, approval_token="tok-1")

        updated_args = args | {"status": "Offer"}
        repo.issue_approval("tok-2", "upsert_application", updated_args)
        edited = await client.call("upsert_application", **updated_args, approval_token="tok-2")
        assert first["id"] == edited["id"]
        assert (await client.call("list_applications", status="Offer"))["items"] == [edited]
        result = await client.call("score_resume_jd", resume_text="Python", jd_text="Python Redis")
        assert result == score_resume_jd("Python", "Python Redis")
        for name, fargs in [("fetch_jd_url", {"url": "http://127.0.0.1"}),
                            ("fetch_public_job_board", {"source_url": "file:///tmp/test"}),
                            ("fetch_github_repo", {"repo_url_or_slug": "invalid"})]:
            assert (await client.call(name, **fargs))["status"] == "fallback_required"

        ics_args = dict(company="星河", role="研发",
                        start_time_iso="2026-12-30T14:00:00", notes="细节" * 50 + ",;\n结束")
        with pytest.raises(RuntimeError, match="审批凭据"):
            await client.call("export_interview_ics", **ics_args)
        repo.issue_approval("tok-ics", "export_interview_ics", ics_args)
        ics = await client.call("export_interview_ics", **ics_args, approval_token="tok-ics")
        data = (tmp_path / ics["filename"]).read_bytes()
        assert b"DTSTART:20261230T060000Z\r\nDTEND:20261230T070000Z" in data
        assert all(len(line) <= 75 for line in data.split(b"\r\n"))
        assert r"\,\;\n结束" in data.decode().replace("\r\n ", "")
    assert Repository(db).list_applications() == [edited]
