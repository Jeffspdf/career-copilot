from unittest.mock import AsyncMock

import httpx
import pytest

from backend.mcp_server import fetch

pytestmark = pytest.mark.asyncio
URL = "https://jobs.example.com/jobs/"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://localhost", "http://127.0.0.1",
                                 "http://[::1]", "http://10.0.1.2", "http://169.254.169.254"])
async def test_only_public_hosts(url):
    result = await fetch.fetch_jd_url(url)
    assert result["status"] == "fallback_required" and "jd_text" not in result


async def test_redirect_rechecked(monkeypatch):
    async def request(self, url, **kwargs):
        assert url.host == "8.8.8.8"
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/"}, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx.AsyncClient, "get", request)
    assert (await fetch.fetch_jd_url("https://8.8.8.8"))["status"] == "fallback_required"


async def test_render_and_login_failure(monkeypatch):
    get = AsyncMock(return_value=(httpx.Response(200, text="<main>Loading</main>"), URL))
    render = AsyncMock(return_value="岗位要求 Python " * 30)
    monkeypatch.setattr(fetch, "get_public", get)
    monkeypatch.setattr(fetch, "render", render)
    assert "Python" in (await fetch.fetch_jd_url(URL))["jd_text"]
    render.assert_awaited_once_with(URL)
    get.return_value = httpx.Response(200, text="请先登录"), URL
    assert (await fetch.fetch_jd_url(URL))["status"] == "fallback_required"
    get.side_effect = httpx.ReadTimeout("timeout")
    assert (await fetch.fetch_jd_url(URL))["hint"]
    assert (await fetch.fetch_public_job_board(URL))["status"] == "fallback_required"
    assert (await fetch.fetch_github_repo("a/b"))["status"] == "fallback_required"


async def test_static_jd_and_board(monkeypatch):
    get = AsyncMock(return_value=(httpx.Response(200, text="<main>" + "Python 开发" * 30 + "</main>"), URL))
    monkeypatch.setattr(fetch, "get_public", get)
    assert (await fetch.fetch_jd_url(URL))["jd_text"] == "Python 开发" * 30
    for page in ["- [Python 开发](a)\n- [Java](b)", '<li>Python <a href="a">开发</a></li>']:
        get.return_value = httpx.Response(200, text=page), URL
        result = await fetch.fetch_public_job_board(URL, "python", 1)
        assert result["items"] == [{"title": "Python 开发", "url": URL + "a"}]


async def test_github_api(monkeypatch):
    get = AsyncMock(side_effect=[(httpx.Response(200, json={"full_name": "org/repo"}), URL),
                                 (httpx.Response(200, json={"Python": 3, "Go": 1}), URL),
                                 (httpx.Response(200, text="# README"), URL)])
    monkeypatch.setattr(fetch, "get_public", get)
    repo = await fetch.fetch_github_repo("https://github.com/org/repo")
    assert repo["languages"] == {"Python": 75.0, "Go": 25.0}
    assert repo["readme_summary"] == "# README"
    for code in (404, 403, 429):
        get.side_effect = httpx.HTTPStatusError("API error", request=httpx.Request("GET", URL),
                                                response=httpx.Response(code))
        assert (await fetch.fetch_github_repo("org/repo"))["status"] == "fallback_required"
