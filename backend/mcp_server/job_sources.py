import asyncio
import re
import time
from typing import Any

import httpx

from backend.mcp_server.fetch import fetch_public_job_board

CACHE_TTL_SECONDS = 300.0
CSRF_TTL_SECONDS = 600.0
_JOB_CACHE: dict[tuple[str, str, str, int | None], tuple[float, list[dict[str, Any]]]] = {}
_TENCENT_DETAIL_CACHE: dict[str, tuple[float, dict[str, str]]] = {}
_CSRF_CACHE: dict[str, tuple[float, str]] = {}
_CLIENT_STATE: dict[str, Any] = {"loop": None, "client": None}


def clear_cache() -> None:
    _JOB_CACHE.clear()
    _TENCENT_DETAIL_CACHE.clear()
    _CSRF_CACHE.clear()


async def _shared_client() -> httpx.AsyncClient:
    loop = asyncio.get_running_loop()
    client = _CLIENT_STATE.get("client")
    if client is not None and not client.is_closed and _CLIENT_STATE.get("loop") is loop:
        return client
    if client is not None and not client.is_closed:
        try:
            await client.aclose()
        except Exception:
            pass
    client = httpx.AsyncClient(
        timeout=10,
        headers=HEADERS,
        follow_redirects=True,
        trust_env=False,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=12),
    )
    _CLIENT_STATE["loop"] = loop
    _CLIENT_STATE["client"] = client
    return client


async def close_http_client() -> None:
    client = _CLIENT_STATE.get("client")
    _CLIENT_STATE["client"] = None
    _CLIENT_STATE["loop"] = None
    if client is not None and not client.is_closed:
        await client.aclose()

COMPANIES: list[dict[str, str]] = [
    {"key": "bytedance", "name": "字节跳动", "portal_url": "https://jobs.bytedance.com/campus/position"},
    {"key": "alibaba", "name": "阿里巴巴", "portal_url": "https://talent.alibaba.com/campus/position-list"},
    {"key": "tencent", "name": "腾讯", "portal_url": "https://join.qq.com/post.html"},
    {"key": "baidu", "name": "百度", "portal_url": "https://talent.baidu.com/jobs/list"},
    {"key": "meituan", "name": "美团", "portal_url": "https://zhaopin.meituan.com/web/campus"},
    {"key": "jd", "name": "京东", "portal_url": "https://campus.jd.com/"},
]

COMPANY_MAP = {c["key"]: c for c in COMPANIES}

RD_KEYWORDS = re.compile(
    r"研发|开发|工程师|后端|前端|全栈|算法|AI|Agent|大模型|LLM|客户端|iOS|Android|测试|测开|运维|SRE|安全|数据|架构|基础架构|系统|Java|Python|Go|C\+\+|嵌入式|内核",
    re.I,
)
NON_RD_KEYWORDS = re.compile(r"HRBP|人力资源|招聘专员|销售|市场营销|财务|法务|行政|采购|公关|文案|运营实习生|审核管理|电力设备|暖通|土建|机电", re.I)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
}


def _is_rd_job(title: str, category: str = "") -> bool:
    combined = f"{title} {category}"
    if NON_RD_KEYWORDS.search(title) and not RD_KEYWORDS.search(title):
        return False
    if any(k in category for k in ("技术", "研发", "工程", "算法")):
        return True
    return bool(RD_KEYWORDS.search(combined))


def _trim(text: Any, limit: int = 1500) -> str:
    if not text:
        return ""
    return re.sub(r"\s+\n", "\n", str(text)).strip()[:limit]


def _label(value: Any, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip() or default
    if isinstance(value, dict):
        for key in ("zh_cn", "i18n", "name", "label", "en_us"):
            v = value.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return default
    if isinstance(value, list):
        parts = [_label(item) for item in value]
        clean = [p for p in parts if p]
        return " · ".join(dict.fromkeys(clean[:3])) or default
    return str(value).strip() or default


async def _bytedance_token(client: httpx.AsyncClient, portal_url: str, force: bool = False) -> str:
    now = time.monotonic()
    cached = _CSRF_CACHE.get("bytedance")
    if not force and cached and now - cached[0] < CSRF_TTL_SECONDS:
        return cached[1]
    csrf_resp = await client.post(
        "https://jobs.bytedance.com/api/v1/csrf/token",
        headers={"Referer": portal_url},
    )
    tok = ((csrf_resp.json().get("data") or {}).get("token", "")) if csrf_resp.status_code == 200 else ""
    if tok:
        _CSRF_CACHE["bytedance"] = (now, tok)
    return tok


async def _fetch_bytedance(client: httpx.AsyncClient, keyword: str, limit: int) -> list[dict[str, Any]]:
    meta = COMPANY_MAP["bytedance"]
    query = keyword.strip() or "软件研发"
    payload = {
        "keyword": query,
        "limit": min(25, max(limit * 2, 10)),
        "offset": 0,
        "job_category_id_list": [],
        "location_code_list": [],
        "subject_id_list": [],
        "recruitment_id_list": [],
        "portal_type": 3,
        "portal_entrance": 1,
    }
    tok = await _bytedance_token(client, meta["portal_url"])
    r = await client.post(
        "https://jobs.bytedance.com/api/v1/search/job/posts",
        json=payload,
        headers={"Referer": meta["portal_url"], "x-csrf-token": tok, "website-path": "campus"},
    )
    if r.status_code in (401, 403):
        tok = await _bytedance_token(client, meta["portal_url"], force=True)
        r = await client.post(
            "https://jobs.bytedance.com/api/v1/search/job/posts",
            json=payload,
            headers={"Referer": meta["portal_url"], "x-csrf-token": tok, "website-path": "campus"},
        )
    r.raise_for_status()
    posts = (r.json().get("data") or {}).get("job_post_list") or []
    items = []
    for p in posts:
        title = _label(p.get("title"))
        cat = _label((p.get("job_category") or {}).get("name") or p.get("job_category"))
        if not title or not _is_rd_job(title, cat):
            continue
        city = _label((p.get("city_info") or {}).get("name") or p.get("city_info"))
        if not city and isinstance(p.get("city_list"), list):
            city = _label(p["city_list"])
        recruit_obj = p.get("recruit_type") or {}
        recruit_label = _label(recruit_obj.get("name") if isinstance(recruit_obj, dict) else recruit_obj, "校招/实习")
        subject_obj = p.get("job_subject") or {}
        dept_label = _label(subject_obj.get("name") if isinstance(subject_obj, dict) else subject_obj)
        items.append({
            "id": f"bytedance:{p.get('id')}",
            "company": meta["name"],
            "company_key": "bytedance",
            "title": title,
            "category": cat or "研发",
            "city": city or "多地",
            "department": dept_label,
            "recruit_type": recruit_label,
            "description": _trim(p.get("description")),
            "requirement": _trim(p.get("requirement")),
            "url": f"https://jobs.bytedance.com/campus/position/{p.get('id')}/detail",
            "portal_url": meta["portal_url"],
        })
        if len(items) >= limit:
            break
    return items


async def _fetch_tencent(client: httpx.AsyncClient, keyword: str, limit: int) -> list[dict[str, Any]]:
    meta = COMPANY_MAP["tencent"]
    r = await client.post(
        "https://join.qq.com/api/v1/position/searchPosition",
        json={
            "pageIndex": 1,
            "pageSize": min(25, max(limit * 2, 10)),
            "keyword": keyword.strip(),
            "projectIdList": [1, 2, 14],
        },
        headers={"Referer": meta["portal_url"]},
    )
    r.raise_for_status()
    posts = (r.json().get("data") or {}).get("positionList") or []
    items = []
    by_post: dict[str, list[dict[str, Any]]] = {}
    for p in posts:
        title = str(p.get("positionTitle") or "").strip()
        is_tech_family = p.get("positionFamily") in (2, "2")
        if not title or (not is_tech_family and not _is_rd_job(title)):
            continue
        post_id = str(p.get("postId") or p.get("id") or "").strip()
        bgs = str(p.get("bgs") or "").strip()
        items.append({
            "id": f"tencent:{post_id}",
            "company": meta["name"],
            "company_key": "tencent",
            "title": title,
            "category": "技术/研发",
            "city": str(p.get("workCities") or "多地").strip(),
            "department": bgs,
            "recruit_type": str(p.get("recruitLabelName") or p.get("projectName") or "校招/实习"),
            "description": f"事业群：{bgs or '腾讯技术事业群'} · 项目：{p.get('projectName') or '校招/实习'}",
            "requirement": "点击官网链接可查看完整岗位要求，或导入对话让 Agent 结合你的简历进行模拟面试。",
            "url": f"https://join.qq.com/post_detail.html?postid={post_id}" if post_id else meta["portal_url"],
            "portal_url": meta["portal_url"],
        })
        if post_id:
            by_post.setdefault(post_id, []).append(items[-1])
        if len(items) >= limit:
            break

    semaphore = asyncio.Semaphore(6)

    async def enrich(post_id: str, jobs: list[dict[str, Any]]) -> None:
        cached = _TENCENT_DETAIL_CACHE.get(post_id)
        if cached and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
            detail = cached[1]
        else:
            try:
                async with semaphore:
                    response = await client.get(
                        "https://join.qq.com/api/v1/jobDetails/getJobDetailsByPostId",
                        params={"postId": post_id}, headers={"Referer": "https://join.qq.com/"},
                    )
                    response.raise_for_status()
                    data = response.json()["data"]
                detail = {
                    "desc": _trim(data.get("desc") or data.get("topicDetail")),
                    "request": _trim(data.get("request") or data.get("topicRequirement")),
                    "graduateBonus": _trim(data.get("graduateBonus")),
                    "internBonus": _trim(data.get("internBonus")),
                }
            except Exception:
                return
            if any(detail.values()):
                _TENCENT_DETAIL_CACHE[post_id] = (time.monotonic(), detail)
        bonuses = dict.fromkeys(filter(None, (detail["graduateBonus"], detail["internBonus"])))
        for job in jobs:
            job["description"] = detail["desc"] or job["description"]
            job["requirement"] = detail["request"] or job["requirement"]
            if bonuses:
                job["requirement"] += "\n加分项：\n" + "\n".join(bonuses)

    await asyncio.gather(*(enrich(post_id, jobs) for post_id, jobs in by_post.items()))
    return items


async def _alibaba_xsrf(client: httpx.AsyncClient, force: bool = False) -> str:
    now = time.monotonic()
    cached = _CSRF_CACHE.get("alibaba")
    if not force and cached and now - cached[0] < CSRF_TTL_SECONDS:
        return cached[1]
    await client.get("https://talent.alibaba.com/campus/position-list?lang=zh")
    xsrf = next((ck.value for ck in client.cookies.jar if ck.name == "XSRF-TOKEN" and "talent.alibaba.com" in ck.domain), "")
    if xsrf:
        _CSRF_CACHE["alibaba"] = (now, xsrf)
    return xsrf


async def _fetch_alibaba(client: httpx.AsyncClient, keyword: str, limit: int) -> list[dict[str, Any]]:
    meta = COMPANY_MAP["alibaba"]
    query = keyword.strip() or "软件研发"
    payload = {
        "channel": "group_official_site",
        "language": "zh",
        "batchId": "",
        "categories": "",
        "deptCodes": [],
        "key": query,
        "pageIndex": 1,
        "pageSize": min(25, max(limit * 2, 10)),
        "regions": "",
        "subCategories": "",
    }
    xsrf = await _alibaba_xsrf(client)
    r = await client.post(
        f"https://talent.alibaba.com/position/search?_csrf={xsrf}",
        json=payload,
        headers={"Referer": "https://talent.alibaba.com/campus/position-list?lang=zh", "X-XSRF-TOKEN": xsrf},
    )
    if r.status_code in (401, 403):
        xsrf = await _alibaba_xsrf(client, force=True)
        r = await client.post(
            f"https://talent.alibaba.com/position/search?_csrf={xsrf}",
            json=payload,
            headers={"Referer": "https://talent.alibaba.com/campus/position-list?lang=zh", "X-XSRF-TOKEN": xsrf},
        )
    r.raise_for_status()
    posts = (r.json().get("content") or {}).get("datas") or []
    items = []
    for p in posts:
        title = str(p.get("name") or "").strip()
        cats = " ".join(p.get("categories") or []) if isinstance(p.get("categories"), list) else str(p.get("categoryName") or "")
        if not title or not _is_rd_job(title, cats):
            continue
        locs = p.get("workLocations") or []
        city = " / ".join(str(x) for x in locs[:3]) if isinstance(locs, list) else str(locs)
        rel_url = str(p.get("positionUrl") or "")
        full_url = f"https://talent.alibaba.com{rel_url}" if rel_url.startswith("/") else (rel_url or meta["portal_url"])
        items.append({
            "id": f"alibaba:{p.get('id')}",
            "company": meta["name"],
            "company_key": "alibaba",
            "title": title,
            "category": cats or "技术类",
            "city": city or "杭州/北京",
            "department": str(p.get("department") or ""),
            "recruit_type": str(p.get("batchName") or "官网热招"),
            "description": _trim(p.get("description")),
            "requirement": _trim(p.get("requirement")),
            "url": full_url,
            "portal_url": meta["portal_url"],
        })
        if len(items) >= limit:
            break
    return items


async def _fetch_baidu(client: httpx.AsyncClient, keyword: str, limit: int) -> list[dict[str, Any]]:
    meta = COMPANY_MAP["baidu"]
    r = await client.post(
        "https://talent.baidu.com/httservice/getPostListNew",
        data={
            "recruitType": "INTERN",
            "pageSize": min(25, max(limit * 2, 10)),
            "keyWord": keyword.strip() or "研发",
            "curPage": 1,
        },
        headers={"Referer": meta["portal_url"]},
    )
    r.raise_for_status()
    posts = (r.json().get("data") or {}).get("list") or []
    items = []
    for p in posts:
        title = str(p.get("name") or "").strip()
        post_type = str(p.get("postType") or "")
        if not title or not _is_rd_job(title, post_type):
            continue
        post_id = str(p.get("postId") or "")
        items.append({
            "id": f"baidu:{post_id}",
            "company": meta["name"],
            "company_key": "baidu",
            "title": title,
            "category": post_type or "技术",
            "city": str(p.get("workPlace") or "北京"),
            "department": str(p.get("orgName") or ""),
            "recruit_type": "日常/暑期实习",
            "description": _trim(p.get("workContent")),
            "requirement": _trim(p.get("serviceCondition")),
            "url": f"https://talent.baidu.com/jobs/detail/INTERN/{post_id}" if post_id else meta["portal_url"],
            "portal_url": meta["portal_url"],
        })
        if len(items) >= limit:
            break
    return items


async def _fetch_meituan(client: httpx.AsyncClient, keyword: str, limit: int) -> list[dict[str, Any]]:
    meta = COMPANY_MAP["meituan"]
    r = await client.post(
        "https://zhaopin.meituan.com/api/official/job/getJobList",
        json={
            "page": {"pageNo": 1, "pageSize": min(25, max(limit * 2, 12))},
            "jobShareType": "1",
            "keywords": keyword.strip() or "开发",
        },
        headers={"Referer": meta["portal_url"]},
    )
    r.raise_for_status()
    posts = (r.json().get("data") or {}).get("list") or []
    items = []
    for p in posts:
        title = _label(p.get("name"))
        family = _label(p.get("jobFamily"))
        if not title or not _is_rd_job(title, family):
            continue
        city = _label(p.get("cityList"), "北京/上海")
        uid = str(p.get("jobUnionId") or "")
        items.append({
            "id": f"meituan:{uid}",
            "company": meta["name"],
            "company_key": "meituan",
            "title": title,
            "category": family or "技术类",
            "city": city,
            "department": _label(p.get("department")) or _label(p.get("jobFamilyGroup")),
            "recruit_type": _label(p.get("projectName"), "校招/热招"),
            "description": _trim(p.get("jobDuty") or p.get("desc")),
            "requirement": _trim(p.get("jobRequirement")),
            "url": f"https://zhaopin.meituan.com/web/position/detail?jobUnionId={uid}&highlightType=campus" if uid else meta["portal_url"],
            "portal_url": meta["portal_url"],
        })
        if len(items) >= limit:
            break
    return items


async def _fetch_jd(client: httpx.AsyncClient, keyword: str, limit: int) -> list[dict[str, Any]]:
    meta = COMPANY_MAP["jd"]
    r = await client.post(
        "https://campus.jd.com/api/wx/position/page?type=present",
        json={"pageSize": 40, "pageIndex": 1, "parameter": {}},
        headers={"Referer": meta["portal_url"]},
    )
    r.raise_for_status()
    posts = (r.json().get("body") or {}).get("items") or []
    kw = keyword.strip().casefold()
    items = []
    for p in posts:
        title = str(p.get("positionName") or "").strip()
        direction = f"{p.get('jobDirection') or ''} {p.get('jobCategory') or ''}".strip()
        if not title or not _is_rd_job(title, direction):
            continue
        blob = f"{title} {direction} {p.get('workContent') or ''} {p.get('qualification') or ''}".casefold()
        if kw and kw not in blob:
            continue
        pub_id = str(p.get("publishId") or "")
        items.append({
            "id": f"jd:{pub_id}",
            "company": meta["name"],
            "company_key": "jd",
            "title": title,
            "category": direction or "技术方向",
            "city": str(p.get("workCity") or "北京"),
            "department": str(p.get("planName") or ""),
            "recruit_type": str(p.get("planName") or "京东校招"),
            "description": _trim(p.get("workContent")),
            "requirement": _trim(p.get("qualification")),
            "url": f"https://campus.jd.com/#/jobs?publishId={pub_id}" if pub_id else meta["portal_url"],
            "portal_url": meta["portal_url"],
        })
        if len(items) >= limit:
            break
    return items


FETCHERS = {
    "bytedance": _fetch_bytedance,
    "alibaba": _fetch_alibaba,
    "tencent": _fetch_tencent,
    "baidu": _fetch_baidu,
    "meituan": _fetch_meituan,
    "jd": _fetch_jd,
}


def custom_company(row: dict) -> dict:
    return row | {"key": f"custom-{row['id']}", "custom": True}


async def search_bigtech_jobs(
    companies: list[str] | None = None,
    keyword: str = "",
    limit_per_company: int = 6,
    custom_sources: list[dict] | None = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    available = COMPANY_MAP | {c["key"]: c for c in custom_sources or []}
    selected = [c for c in (companies or []) if c in available] or list(available)
    limit = max(1, min(limit_per_company, 15))
    kw_norm = keyword.strip().casefold()
    now = time.monotonic()

    async def run_one(key: str):
        meta = available[key]
        source = dict(company=meta["name"], company_key=key, portal_url=meta["portal_url"])
        cache_key = (key, meta["portal_url"], kw_norm, limit if key == "tencent" else None)
        if not force_refresh:
            cached = _JOB_CACHE.get(cache_key)
            if cached and now - cached[0] < CACHE_TTL_SECONDS:
                jobs = cached[1][:limit]
                return jobs, dict(**source, status="ok", count=len(jobs), error="")

        error = ""
        jobs = []
        try:
            if key in FETCHERS:
                client = await _shared_client()
                fetch_limit = limit if key == "tencent" else max(limit, 10)
                fetched = await FETCHERS[key](client, keyword, fetch_limit)
                _JOB_CACHE[cache_key] = (time.monotonic(), fetched)
                jobs = fetched[:limit]
            else:
                board = await fetch_public_job_board(meta["portal_url"], keyword=keyword, limit=limit)
                if board["status"] != "ok":
                    error = (board.get("reason") or "无法读取岗位列表")[:100]
                else:
                    jobs = [
                        dict(**source, id=f"{key}:{item['url']}", title=item["title"], url=item["url"],
                             category="", city="", department="", recruit_type="", description="", requirement="")
                        for item in board["items"]
                    ]
                    _JOB_CACHE[cache_key] = (time.monotonic(), jobs)
        except Exception as exc:
            error = f"拉取失败（{type(exc).__name__}）"
        return jobs, dict(**source, status="error" if error else "ok", count=len(jobs), error=error)

    results = await asyncio.gather(*(run_one(k) for k in selected))
    all_items: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    for jobs, src in results:
        all_items.extend(jobs)
        sources.append(src)
    return {"items": all_items, "sources": sources, "keyword": keyword}
