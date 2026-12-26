import asyncio
import ipaddress
import re
import socket
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from playwright.async_api import Error as BrowserError, async_playwright

NETWORK_ERRORS = (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, BrowserError)
WALL = re.compile(r"登录后(?:方可|才能)?(?:查看|可见|继续)|请(?:先)?登录|安全验证|人机验证|访问过于频繁|"
                  r"access denied|captcha|(?:sign|log) in to (?:view|continue)|just a moment", re.I)


def fallback(url, reason, hint="请直接粘贴 JD 正文。"):
    return dict(status="fallback_required", url=url, reason=str(reason), hint=hint)


def _public_address(ip):
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _http_target(url: str) -> httpx.URL:
    try:
        target = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise ValueError("无效的官网链接") from exc
    if target.scheme not in ("http", "https") or not target.host or target.userinfo or "\\" in url:
        raise ValueError("仅支持公开 HTTP(S) 地址")
    return target


def validate_public_url(url: str) -> None:
    target = _http_target(url)
    if target.port == 0 or any(c.isspace() for c in url):
        raise ValueError("无效的官网链接")
    host = target.raw_host.decode("ascii").removesuffix(".").lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        labels = host.split(".")
        if (len(labels) < 2 or len(host) > 253 or labels[-1] in {"local", "localhost", "internal", "lan"}
                or re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]+)", labels[-1])
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels)):
            raise ValueError("请输入公网域名")
    else:
        if not _public_address(address):
            raise ValueError("拒绝访问本机或非公网地址")


async def public_target(url):
    target = _http_target(url)
    host = target.raw_host.decode("ascii")
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, target.port or (443 if target.scheme == "https" else 80), type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
    if not addresses or not all(map(_public_address, addresses)):
        raise ValueError("拒绝访问本机或非公网地址")
    return target, str(addresses[0])


async def get_public(url, accept="text/html,text/plain,*/*"):
    # Pin the validated address while retaining the original HTTP host and TLS identity.
    async with asyncio.timeout(12), httpx.AsyncClient(trust_env=False, timeout=8) as client:
        retried = False
        for _ in range(6):
            while True:
                target, address = await public_target(url)
                headers = {"Host": target.netloc.decode(), "Accept": accept,
                           "User-Agent": "CareerCopilot/1.0"}
                try:
                    response = await client.get(target.copy_with(host=address), headers=headers,
                                                extensions={"sni_hostname": target.raw_host.decode()})
                except (httpx.TimeoutException, httpx.ConnectError):
                    if retried:
                        raise
                else:
                    if retried or response.status_code not in (502, 503, 504):
                        break
                retried = True
                await asyncio.sleep(0.15)
            if response.has_redirect_location:
                url = urljoin(str(target), response.headers["location"])
                continue
            response.raise_for_status()
            return response, str(target)
    raise ValueError("重定向次数过多")


async def render(url):
    async def route_request(route):
        request = route.request
        if request.method != "GET" or request.resource_type not in ("document", "script", "xhr", "fetch", "stylesheet"):
            return await route.abort()
        try:
            response, _ = await get_public(request.url)
        except NETWORK_ERRORS:
            return await route.abort()
        cors = {k: v for k, v in response.headers.items() if k.startswith("access-control-")}
        await route.fulfill(status=response.status_code, body=response.content, headers=cors,
                            content_type=response.headers.get("content-type", "text/plain"))

    async with asyncio.timeout(30), async_playwright() as pw:
        for channel in ("msedge", "chrome"):
            try:
                browser = await pw.chromium.launch(channel=channel, headless=True,
                                                   args=["--disable-background-networking",
                                                         "--host-resolver-rules=MAP * ~NOTFOUND"])
            except BrowserError:
                if channel == "chrome":
                    raise
                continue
            try:
                context = await browser.new_context(service_workers="block")
                await context.route("**/*", route_request)
                await context.route_web_socket("**/*", lambda ws: ws.close())
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_function("document.body.innerText.trim().length >= 100", timeout=7000)
                return await page.locator("body").inner_text()
            finally:
                await browser.close()


def visible_text(html):
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select("script,style,noscript,nav,footer"):
        node.decompose()
    return (soup.select_one("main,article,[class*=job-detail]") or soup).get_text("\n", strip=True)


async def fetch_jd_url(url: str) -> dict[str, Any]:
    """抓取公开招聘详情，失败时提示粘贴正文。"""
    try:
        response, target = await get_public(url)
        text = visible_text(response.text)
        if WALL.search(text):
            return fallback(url, "需要登录或通过访问验证")
        if len(text) < 100:
            text = (await render(target)).strip()
        if len(text) < 100 or WALL.search(text):
            return fallback(url, "页面受限或岗位正文不足")
        return dict(status="ok", url=url, jd_text=text)
    except ValueError as exc:
        return fallback(url, str(exc))
    except NETWORK_ERRORS as exc:
        return fallback(url, f"页面访问失败（{type(exc).__name__}）")


def board_entries(html, base):
    soup = BeautifulSoup(html, "html.parser")
    for link in soup.select("a[href]"):
        row = link.find_parent(["tr", "li", "article"]) or link
        title = row.get_text(" ", strip=True)
        if title:
            yield title, urljoin(base, link["href"])
    for line in soup.get_text("\n").splitlines():
        for match in re.finditer(r"\[([^\]]+)\]\(([^)\s]+)\)", line):
            title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).strip(" -|*")
            yield title, urljoin(base, match[2])


async def fetch_public_job_board(source_url: str, keyword: str = "", limit: int = 10) -> dict[str, Any]:
    """按关键词筛选公开岗位列表或 Markdown 招聘汇总。"""
    hint = "请提供可公开访问的岗位列表或粘贴原文。"
    try:
        response, target = await get_public(source_url)
        if WALL.search(visible_text(response.text)):
            return fallback(source_url, "页面需要登录或验证", hint)
        entries = {}
        for title, link in board_entries(response.text, target):
            if urlsplit(link).scheme in ("http", "https"):
                entries.setdefault(link, title)
        if not entries:
            return fallback(source_url, "未找到公开岗位链接", hint)
        items = [dict(title=t, url=u) for u, t in entries.items() if keyword.casefold() in t.casefold()]
        return dict(status="ok", source_url=source_url, items=items[:max(0, limit)])
    except NETWORK_ERRORS as exc:
        return fallback(source_url, f"无法读取岗位列表（{type(exc).__name__}）", hint)


async def fetch_github_repo(repo_url_or_slug: str) -> dict[str, Any]:
    """读取 GitHub 公开仓库的元数据、语言占比和 README 摘要。"""
    hint = "请核对公开仓库地址或稍后重试。"
    match = re.fullmatch(r"(?:https?://github\.com/)?([a-zA-Z0-9_-]+/[\w.-]+)/?", repo_url_or_slug.strip())
    if not match or match[1].split("/")[1] in {".", ".."}:
        return fallback(repo_url_or_slug, "仓库格式应为 owner/repo", hint)
    base = "https://api.github.com/repos/" + match[1].removesuffix(".git")
    try:
        meta_response, _ = await get_public(base, "application/vnd.github+json")
        meta = meta_response.json()
        languages, _ = await get_public(base + "/languages", "application/vnd.github+json")
        sizes = languages.json()
        total = sum(sizes.values())
        try:
            readme, _ = await get_public(base + "/readme", "application/vnd.github.raw+json")
            summary = readme.text.strip()[:1200]
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            summary = ""
        return dict(status="ok", full_name=meta["full_name"], description=meta.get("description"),
                    url=meta.get("html_url"), stars=meta.get("stargazers_count"),
                    languages={k: round(v * 100 / total, 2) for k, v in sizes.items()} if total else {},
                    readme_summary=summary)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        reason = {404: "仓库不存在或非公开", 403: "访问受限或限流", 429: "API 限流"}.get(code, f"HTTP {code}")
        return fallback(repo_url_or_slug, reason, hint)
    except (*NETWORK_ERRORS, KeyError, TypeError, AttributeError) as exc:
        return fallback(repo_url_or_slug, f"GitHub API 请求失败（{type(exc).__name__}）", hint)
