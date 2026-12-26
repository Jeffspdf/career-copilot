import asyncio
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from backend.api import main
from backend.eval.runner import summarize
from backend.mcp_server import fetch
from backend.mcp_server.client import connect_mcp
from backend.storage.db import Repository

PUBLIC = "https://8.8.8.8/jobs"
PRIVATE = "http://192.168.1.10/"
APP = dict(company="星河", role="研发", status="已投递")


@pytest.mark.asyncio
async def test_mcp_approval_binding_and_calendar_replay(tmp_path):
    repo = Repository(tmp_path / "approval.db")
    repo.initialize()
    exports = tmp_path / "exports"
    async with connect_mcp(repo.path, exports) as client:
        repo.issue_approval("app", "upsert_application", APP)
        with pytest.raises(RuntimeError, match="审批凭据"):
            await client.call("upsert_application", **APP, notes="临时改动", approval_token="app")
        assert repo.list_applications() == []
        saved = await client.call("upsert_application", **APP, approval_token="app")
        assert repo.list_applications() == [saved] and saved["notes"] == ""

        args = dict(company="星河", role="研发", start_time_iso="2026-12-30T15:00:00")
        repo.issue_approval("calendar", "export_interview_ics", args)
        result = await client.call("export_interview_ics", **args, approval_token="calendar")
        path = exports / result["filename"]
        original = path.read_bytes()
        assert b"DTSTART:20261230T070000Z" in original
        with pytest.raises(RuntimeError, match="审批凭据"):
            await client.call("export_interview_ics", **args, approval_token="calendar")
        assert list(exports.iterdir()) == [path] and path.read_bytes() == original


def test_approval_atomic_consumption(tmp_path):
    repo = Repository(tmp_path / "atomic.db")
    repo.initialize()
    repo.issue_approval("shared", "upsert_application", APP)
    barrier = Barrier(8)

    def consume():
        barrier.wait(timeout=10)
        return repo.consume_approval("shared", "upsert_application", APP)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(consume) for _ in range(8)]
    assert sum(f.result() for f in futures) == 1
    repo.issue_approval("shared", "upsert_application", APP)
    assert not repo.consume_approval("shared", "upsert_application", APP)


def response(status, **headers):
    return httpx.Response(status, request=httpx.Request("GET", PUBLIC), headers=headers)


@pytest.mark.asyncio
async def test_mixed_dns_answers_block_request(monkeypatch):
    dns = AsyncMock(return_value=[(None, None, None, "", (ip, 443)) for ip in ("8.8.8.8", "10.0.0.2")])
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", dns)
    get = AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    with pytest.raises(ValueError, match="非公网"):
        await fetch.get_public("https://jobs.example/")
    get.assert_not_awaited()


@pytest.mark.asyncio
async def test_private_redirect_never_requested(monkeypatch):
    get = AsyncMock(return_value=response(307, Location=PRIVATE))
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    with pytest.raises(ValueError, match="非公网"):
        await fetch.get_public(PUBLIC)
    get.assert_awaited_once()
    assert get.await_args.args[0].host == "8.8.8.8"


@pytest.mark.asyncio
async def test_render_intercepts_subresources(monkeypatch):
    context, page, browser = AsyncMock(), AsyncMock(), AsyncMock()
    context.new_page.return_value = page
    browser.new_context.return_value = context
    page.locator = MagicMock(return_value=AsyncMock())
    page.locator.return_value.inner_text.return_value = "岗位正文"
    playwright = MagicMock()
    playwright.return_value.__aenter__.return_value.chromium.launch = AsyncMock(return_value=browser)
    monkeypatch.setattr(fetch, "async_playwright", playwright)
    get = AsyncMock(return_value=response(200))
    monkeypatch.setattr(httpx.AsyncClient, "get", get)

    async def navigate(*args, **kwargs):
        pattern, route_request = context.route.await_args.args
        assert pattern == "**/*"
        for method, url in [("GET", PRIVATE), ("POST", PUBLIC), ("GET", PUBLIC)]:
            route = AsyncMock()
            route.request = SimpleNamespace(method=method, url=url, resource_type="xhr")
            await route_request(route)
            if method == "GET" and url == PUBLIC:
                route.fulfill.assert_awaited_once()
                route.abort.assert_not_awaited()
            else:
                route.abort.assert_awaited_once()
                route.fulfill.assert_not_awaited()
                get.assert_not_awaited()

    page.goto.side_effect = navigate
    assert await fetch.render(PUBLIC) == "岗位正文"
    get.assert_awaited_once()
    browser.close.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("first", [response(502), response(503), response(504),
                                   httpx.ReadTimeout("timeout"), httpx.ConnectError("connect")])
async def test_one_retry_revalidates_target(monkeypatch, first):
    get = AsyncMock(side_effect=[first, response(200)])
    target = AsyncMock(wraps=fetch.public_target)
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr(fetch, "public_target", target)
    result, url = await fetch.get_public(PUBLIC)
    assert result.status_code == 200 and url == PUBLIC
    assert get.await_count == target.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("status, requests", [(429, 1), (500, 1), (503, 3)])
async def test_retry_budget_across_redirects(monkeypatch, status, requests):
    get = AsyncMock(side_effect=[response(status), response(302, Location="/next"), response(status)])
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    with pytest.raises(httpx.HTTPStatusError) as exc:
        await fetch.get_public(PUBLIC)
    assert exc.value.response.status_code == status
    assert get.await_count == requests


@pytest.mark.asyncio
async def test_total_timeout_includes_retry_backoff(monkeypatch):
    deadline = asyncio.timeout(None)
    timeout = MagicMock(return_value=deadline)
    monkeypatch.setattr(fetch, "asyncio", SimpleNamespace(timeout=timeout, sleep=asyncio.sleep,
                                                          get_running_loop=asyncio.get_running_loop))

    async def transient(*args, **kwargs):
        deadline.reschedule(asyncio.get_running_loop().time())
        return response(503)

    get = AsyncMock(side_effect=transient)
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    with pytest.raises(TimeoutError):
        await fetch.get_public(PUBLIC)
    timeout.assert_called_once_with(12)
    get.assert_awaited_once()


@pytest.mark.asyncio
async def test_retry_stops_if_resolution_changes(monkeypatch):
    dns = AsyncMock(side_effect=[[(None, None, None, "", (ip, 443))] for ip in ("8.8.8.8", "10.0.0.2")])
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", dns)
    get = AsyncMock(return_value=response(503))
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    with pytest.raises(ValueError, match="非公网"):
        await fetch.get_public("https://jobs.example/")
    get.assert_awaited_once()


def test_full_eval_and_api_mutex(client, workspace, monkeypatch):
    latest = "/api/eval/latest"
    run = "/api/eval/run"
    assert client.get(latest).json() == {"available": False, "report": None}
    before = (workspace / "test.db").read_bytes()
    entered, release = Event(), Event()

    def launch(*args, **kwargs):
        entered.set()
        assert release.wait(15)
        return subprocess.run(*args, **kwargs)

    monkeypatch.setattr(main, "subprocess", SimpleNamespace(run=launch))
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.post, run)
        try:
            assert entered.wait(15)
            conflict = client.post(run)
            assert conflict.status_code == 409 and "稍候" in conflict.json()["detail"]
        finally:
            release.set()
        result = pending.result(timeout=120)
    assert result.status_code == 200
    payload = result.json()
    assert payload["available"] is True and client.get(latest).json() == payload
    report = payload["report"]
    assert json.loads((workspace / "data/eval_latest.json").read_text(encoding="utf-8")) == report
    markdown = (workspace / "docs/EVAL_REPORT.md").read_text(encoding="utf-8")
    assert report["generated_at"] in markdown
    assert datetime.fromisoformat(report["generated_at"]).utcoffset() == timedelta(0)
    assert (workspace / "test.db").read_bytes() == before
    assert not (workspace / "data/exports").exists()
    assert set(report) == {"generated_at", "overall_score", "passed_cases", "total_cases",
                           "p50_ms", "p95_ms", "dimensions", "cases"}
    cases = report["cases"]
    assert 25 <= len(cases) == report["total_cases"] == len({c["id"] for c in cases}) <= 30
    assert not [c for c in cases if not c["passed"]]
    assert report["passed_cases"] == len(cases) and report["overall_score"] == 100
    assert 0 <= report["p50_ms"] <= report["p95_ms"] <= max(c["duration_ms"] for c in cases)
    for c in cases:
        assert set(c) == {"id", "dimension", "name", "passed", "duration_ms", "detail"}
        assert c["duration_ms"] >= 0 and c["detail"] and c["id"] in markdown
    minimum = dict(router_accuracy=8, rag_recall=6, ml_ranking=5, approval_safety=4, security_guardrails=4)
    assert {d["key"] for d in report["dimensions"]} == set(minimum)
    for d in report["dimensions"]:
        assert set(d) == {"key", "label", "score", "passed", "total", "avg_ms"}
        assert d["score"] == 100 and d["avg_ms"] >= 0
        assert d["passed"] == d["total"] == sum(c["dimension"] == d["key"] for c in cases) >= minimum[d["key"]]

    partial = summarize([cases[0] | {"passed": False}, *cases[1:]])
    assert partial["overall_score"] == round((len(cases) - 1) * 100 / len(cases), 2)
    assert next(d for d in partial["dimensions"] if d["key"] == cases[0]["dimension"])["score"] < 100
