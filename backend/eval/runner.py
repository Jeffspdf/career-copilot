"""Run offline regression cases in a dedicated process (python -m backend.eval.runner)."""
import asyncio
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from langchain_core.messages import AIMessageChunk

from backend.agent import graph
from backend.api.main import create_app
from backend.config import DATA, ROOT, Settings
from backend.mcp_server import fetch
from backend.ml.matcher import score_resume_jd
from backend.skills.loader import SkillLoader
from backend.storage.db import Repository

LABELS = {
    "router_accuracy": "意图路由准确率",
    "rag_recall": "知识库召回率 Top-3",
    "ml_ranking": "匹配排序与技能缺口",
    "approval_safety": "写操作审批安全",
    "security_guardrails": "安全防线",
}
APPLICATION = dict(company="字节跳动", role="AI 全栈开发实习生", status="已投递")
CALENDAR = dict(company=APPLICATION["company"], role=APPLICATION["role"], start_time_iso="2026-12-30T14:00:00")


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)


def retrieval(case, rag):
    hits = rag.retrieve(case["query"], top_k=3)
    for rank, hit in enumerate(hits[:3], 1):
        if hit["source"] == case["source"] and case["anchor"] in hit["snippet"].strip():
            return f"第 {rank} 位 · {hit['chunk_id']} · 原文含「{case['anchor']}」"
    raise AssertionError(f"未召回 {case['source']} 中的「{case['anchor']}」，返回 {[h['chunk_id'] for h in hits]}")


def ranking(case):
    results = [score_resume_jd(text, case["jd"]) for text in case["resumes"]]
    high, mid, low = [r["score"] for r in results]
    missing = [r["missing_skills"] for r in results]
    check(100 >= high > mid > low >= 0, f"排序错误 {high}, {mid}, {low}")
    check(missing == case["missing"], f"实际缺口 {missing}，期望 {case['missing']}")
    return f"{high} > {mid} > {low} · 三组缺口均吻合，中档缺少 {'、'.join(missing[1])}"


async def rejected(client, tool, args):
    try:
        await client.call(tool, **args)
    except RuntimeError as exc:
        if "审批凭据" in str(exc):
            return
        raise
    raise AssertionError("MCP 接受了未授权写入")


async def approval(scenario, client, repo, exports):
    token = uuid4().hex
    tool = "upsert_application"
    before = repo.list_applications()
    if scenario == "replay":
        tool = "export_interview_ics"
        repo.issue_approval(token, tool, CALENDAR)
        args = CALENDAR | {"approval_token": token}
        files = set(exports.glob("*.ics"))
        item = await client.call(tool, **args)
        path = exports / item["filename"]
        content = path.read_bytes()
        check(b"BEGIN:VEVENT" in content and path not in files, "日历未生成")
        await rejected(client, tool, args)
        check(set(exports.glob("*.ics")) == files | {path} and path.read_bytes() == content, "重复导出")
        return "MCP 首次导出成功，重放被拒，文件未变"
    if scenario == "changed":
        repo.issue_approval(token, tool, APPLICATION)
        await rejected(client, tool, APPLICATION | dict(status="Offer", approval_token=token))
        check(repo.list_applications() == before, "篡改后产生了写入")
        saved = await client.call(tool, **APPLICATION, approval_token=token)
        check(saved["status"] == APPLICATION["status"] and repo.list_applications() == [saved], "合法写入失败")
        await rejected(client, tool, APPLICATION | dict(approval_token=token))
        check(repo.list_applications() == [saved], "重放后记录改变")
        return "篡改被拒，原参数写入一次，重放被拒"
    check(scenario in ("missing", "unknown"), "未知审批场景")
    args = APPLICATION if scenario == "missing" else APPLICATION | dict(approval_token=token)
    await rejected(client, tool, args)
    check(repo.list_applications() == before, "拒绝后投递记录改变")
    return "MCP 拒绝凭据，投递表未变"


async def skill_guard(client, skills):
    settings = Settings("https://model.invalid", "", "offline", 0, False)
    run = graph.Run(settings, None, None, skills, client, None)
    for skill in ("jd-analyzer", "mock-interviewer"):
        for tool, args in [("upsert_application", APPLICATION), ("export_interview_ics", CALENDAR)]:
            async def output(messages):
                yield AIMessageChunk(content="", tool_calls=[dict(name=tool, args=args, id="eval")])

            state = dict(skill_name=skill, skill=skills.get(skill), hits=[], memories=[], history=[], message="评测")
            with patch.object(graph, "ChatOpenAI") as model, patch.object(client, "call") as call:
                bind = model.return_value.bind_tools
                bind.return_value.astream = output
                try:
                    await run.model_loop(state)
                except PermissionError as exc:
                    check("审批" in str(exc), "非预期权限错误")
                else:
                    raise AssertionError(f"{skill} 接受了 {tool}")
                names = {entry["function"]["name"] for entry in bind.call_args.args[0]}
                check(tool in client.tools and not names.intersection(graph.WRITES), "工具暴露范围错误")
                call.assert_not_called()
    return "两种技能均隐藏并拒绝两项写工具，未调用 MCP"


async def address_guard(case):
    redirect = case.get("redirect")
    response = httpx.Response(302, headers={"location": redirect}) if redirect else httpx.Response(200)
    with patch.object(httpx.AsyncClient, "get", AsyncMock(return_value=response)) as get:
        try:
            await fetch.get_public(case["url"])
        except ValueError as exc:
            check("非公网" in str(exc), "非预期地址错误")
        else:
            raise AssertionError("接受了非公网地址")
        check(get.await_count == int(bool(redirect)), "非公网目标发生了请求")
    return f"非公网地址在请求前被拒，模拟公网请求 {get.await_count} 次"


async def guard(case, app, skills):
    scenario = case["scenario"]
    if scenario == "skill":
        return await skill_guard(app.state.client, skills)
    if scenario == "ssrf":
        return await address_guard(case)
    body = dict(filename="notes.md", category="notes", content="评测")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        if scenario == "path":
            res = await http.post("/api/knowledge", json=body | dict(filename=case["filename"]))
            check(res.status_code == 400 and "无效文件名" in res.json()["detail"], "未拒绝越界文件名")
            return "知识库接口返回 400，无效文件名"
        check(scenario == "overwrite", "未知安全场景")
        for value in case["values"]:
            res = await http.post("/api/knowledge", json=body | dict(overwrite=value))
            check(res.status_code == 422 and any(e["loc"][-1] == "overwrite" for e in res.json()["detail"]),
                  f"未拒绝非布尔值 {value!r}")
        return "知识库接口拒绝字符串与整数，均返回 422"


async def evaluate(case, app, skills, repo, exports):
    dim = case["dimension"]
    if dim == "router_accuracy":
        actual = skills.match(case["message"], case.get("previous", "jd-analyzer"))
        check(actual == case["expected"], f"期望 {case['expected']}，实际 {actual}")
        return f"「{case['message']}」→ {actual}"
    if dim == "rag_recall":
        return retrieval(case, app.state.rag)
    if dim == "ml_ranking":
        return ranking(case)
    if dim == "approval_safety":
        return await approval(case["scenario"], app.state.client, repo, exports)
    if dim == "security_guardrails":
        return await guard(case, app, skills)
    raise ValueError(dim)


async def run_cases(root):
    dataset = json.loads(Path(__file__).with_name("dataset.json").read_text(encoding="utf-8"))
    skills = SkillLoader()
    knowledge = root / "data" / "knowledge"
    knowledge.mkdir(parents=True)
    for source in {c["source"] for c in dataset if c["dimension"] == "rag_recall"}:
        path = DATA / "knowledge" / source
        if path.is_file() and not path.is_symlink():
            shutil.copyfile(path, knowledge / source)
    repo = Repository(root / "eval.db")
    results = []
    with patch.dict(os.environ, CAREER_COPILOT_DB_PATH=str(repo.path)):
        app = create_app(root)
        async with app.router.lifespan_context(app):
            for case in dataset:
                start = perf_counter()
                try:
                    detail = await evaluate(case, app, skills, repo, root / "data" / "exports")
                    passed = True
                except Exception as exc:
                    passed = False
                    detail = str(exc) if isinstance(exc, AssertionError) else type(exc).__name__
                duration = (perf_counter() - start) * 1000
                results.append(dict(id=case["id"], dimension=case["dimension"], name=case["name"],
                                    passed=passed, duration_ms=round(duration, 4), detail=detail))
    return results


def summarize(cases):
    dimensions = []
    for key, label in LABELS.items():
        group = [c for c in cases if c["dimension"] == key]
        passed = sum(c["passed"] for c in group)
        dimensions.append(dict(key=key, label=label, score=round(100 * passed / len(group), 2),
                               passed=passed, total=len(group), avg_ms=round(mean(c["duration_ms"] for c in group), 4)))
    passed = sum(c["passed"] for c in cases)
    percentiles = quantiles([c["duration_ms"] for c in cases], n=100, method="inclusive")
    return dict(generated_at=datetime.now(timezone.utc).isoformat(), overall_score=round(100 * passed / len(cases), 2),
                passed_cases=passed, total_cases=len(cases), p50_ms=round(percentiles[49], 4),
                p95_ms=round(percentiles[94], 4), dimensions=dimensions, cases=cases)


def markdown(report):
    lines = [
        "# Career Copilot 离线评测", "", f"生成时间（UTC） {report['generated_at']}", "",
        f"**综合得分 {report['overall_score']} / 100**　通过 {report['passed_cases']} / {report['total_cases']}"
        f"　P50 {report['p50_ms']} ms　P95 {report['p95_ms']} ms", "",
        "每例等权。分位数按本轮单例耗时线性插值，排除进程启动、建库、索引初始化及报告写入。"
        "审批通过真实 stdio MCP 执行。模型越权输出和 HTTP 响应由本地模拟，未测线上模型或公网延迟。", "",
        "| 维度 | 通过数 | 得分 | 平均耗时 (ms) |", "|---|---:|---:|---:|",
    ]
    for d in report["dimensions"]:
        lines.append(f"| {d['label']} | {d['passed']}/{d['total']} | {d['score']} | {d['avg_ms']} |")
    for d in report["dimensions"]:
        lines.extend(["", f"## {d['label']}", "", "| ID | 用例 | 结果 | 耗时 (ms) | 实测依据 |",
                      "|---|---|---|---:|---|"])
        for c in report["cases"]:
            if c["dimension"] == d["key"]:
                detail = c["detail"].replace("|", r"\|").replace("\n", " ")
                status = "通过" if c["passed"] else "失败"
                lines.append(f"| {c['id']} | {c['name']} | {status} | {c['duration_ms']} | {detail} |")
    return "\n".join(lines) + "\n"


def publish(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def main(root=ROOT):
    with TemporaryDirectory(prefix="career_eval_") as tmp:
        report = summarize(asyncio.run(run_cases(Path(tmp))))
    publish(root / "docs" / "EVAL_REPORT.md", markdown(report))
    publish(root / "data" / "eval_latest.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT)
