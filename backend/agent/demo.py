import re
from datetime import datetime

from backend.ml.matcher import skills_in

INLINE_JOB = re.compile(r"^(岗位职责：.*?\n岗位要求：.*?)\n官网链接：(https?://\S+)$", re.M | re.S)


def topic_of(text):
    special = re.search(r"RRF|BM25|RAG|MCP|LangGraph|ReAct|Workflow|Redis|TCP|HTTP|索引|死锁|事务|检索|重排", text, re.I)
    if special:
        return special[0]
    skills = sorted(skills_in(text))
    return skills[0] if skills else ""


def weakness(message, history):
    incorrect = re.search(r"(RAG|MCP|BM25)\s*(?:就是|是|等于)\s*(?:一种|一个)?"
                          r"(?:大语言模型|编程语言|数据库|大模型微调)", message, re.I)
    if incorrect:
        return incorrect[1].upper()
    if re.search(r"不会|不知道|不清楚|不懂|忘了|卡壳|答错|没答上|不太会|不理解|不熟|想不起来|答不上|"
                 r"不确定|不明白|i don['’]?t know|no idea", message, re.I):
        explicit = re.search(r"(?:不会|不懂|不知道|不理解)\s*([^，。？！\n]{2,28})", message)
        return (topic_of(message) or (explicit[1] if explicit else "")
                or topic_of(history[-1]["content"] if history else "") or message[:32])
    return ""


def interview(state):
    message, memories = state["message"], state["memories"]
    job = INLINE_JOB.search(message)
    if job:
        message = job[1]
    history = state["history"]
    weak = weakness(message, history)
    explicit_switch = re.search(r"(?:改考|换考|考考我|聊聊)\s*([A-Za-z0-9\u4e00-\u9fff_+-]{2,20})", message)
    explicit_topic = topic_of(explicit_switch[1]) if explicit_switch else ""
    topic = weak or explicit_topic or (memories[0]["topic"] if memories else topic_of(message)) or "RAG"
    hit = next((h for h in state["hits"] if topic.lower() in h["snippet"].lower()), None)
    ref = f"\n参考《{hit['source']}》\n{hit['snippet'][:260]}\n" if hit else ""
    if weak:
        return (f"1/5 分。你指出了自己不确定的部分，还需要解释 {topic} 的原理与工程取舍。"
                f"建议按目标、实现步骤、失败场景来回答。{ref}再试一次，{topic} 解决了什么问题？"), weak
    if history and "下一题" not in message and "面试" not in message:
        evidence = sorted(skills_in(message))
        return (f"离线练习评分 {min(4, 1 + len(evidence))}/5（按技术要点覆盖估算）。"
                f"提到的技术点有{'、'.join(evidence) or '待补充'}，请再说明边界条件和验证方法。"
                f"{ref}如果 {topic} 在生产环境中失效，你会怎样定位原因？"), ""
    prefix = "上次你在这个知识点上遇到困难，我们先复测。" if memories else ""
    return f"{prefix}请结合一个实际项目，解释你为什么选择 {topic}，以及如何评估它的效果？", ""


def field(text, label):
    match = re.search(rf"(?:{label})\s*(?:是|为|[:：=])?\s*[“「\"']?([^，,。；;\n”」\"']+?)"
                      r"(?=\s+(?:公司|岗位|职位|状态|面试时间|时间)|[，,。；;\n”」\"']|$)", text, re.I)
    return match[1].strip() if match else ""


async def track(text, call):
    rows = (await call("list_applications", {}))["items"]
    calendar = bool(re.search(r"日历|日程|ics\b|导出|提醒", text, re.I))
    write = bool(re.search(r"记录|新增|添加|更新|登记|保存|改为|改成|录入|已投递|投递了", text))
    if not (calendar or write) or re.search(r"查看|查询|列出|显示|有哪些|看看", text):
        return "\n".join(f"{r['company']} · {r['role']} · {r['status']} · "
                         f"{r['match_score'] if r['match_score'] is not None else '未评分'} · "
                         f"{r['next_interview_at'] or '时间待定'}" for r in rows) or "暂无投递记录。", []
    company, role = field(text, "公司|企业"), field(text, "岗位|职位")
    status = field(text, "状态|改为|改成")
    match = re.search(r"准备投递|已投递|笔试中|[一二三]面待进行|HR面|Offer|已结束|待面试|已面试|面试中", text, re.I)
    if match:
        status = match[0]
    when = re.search(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)?", text)
    start = when[0] if when else ""
    if not company:
        pair = re.search(r"(?:投递(?:了|到)?|记录|登记|给|为|导出)\s*[:：]?\s*"
                         r"([^\s，,：:]+?)(?:的|\s+|，|,)([^，,。；;\n]+)", text)
        if pair:
            company = pair[1]
            role = role or re.split(r"的?面试|状态|\d{4}-|已投递", pair[2])[0].strip()
            role = re.sub(r"(?:的投递记录|的投递|岗位|职位)$", "", role).strip()
    existing = [r for r in rows if r["company"] in text and (not role or r["role"] == role)]
    if len(existing) == 1:
        row = existing[0]
        company, role = row["company"], row["role"]
        start = start or row["next_interview_at"]
    if not company or not role:
        return "请提供公司和岗位，例如“公司：星河，岗位：Python 后端”。", []
    if write and not status and "投递" in text:
        status = "已投递"
    if write and not status:
        return "请补充投递状态。", []
    if calendar and not start:
        return "请补充面试日期与时间，例如 2026-12-30T14:00:00。", []
    if start:
        try:
            datetime.fromisoformat(start)
        except ValueError:
            return "请核对面试时间。", []
    actions = []
    if write:
        args = dict(company=company, role=role, status=status)
        if start:
            args["next_interview_at"] = start
        actions.append(("upsert_application", args))
    if calendar:
        args = dict(company=company, role=role, start_time_iso=start)
        actions.append(("export_interview_ics", args))
    return "请核对以下操作并逐项确认。", actions


async def analyze(state, rag, call):
    message = state["message"]
    job = INLINE_JOB.search(message)
    url = re.search(r"https?://[^\s，。；）)]+", message)
    repo = re.search(r"(?:github\.com/|仓库\s*[:：]?\s*|github\s+)([\w.-]+/[\w.-]+)", message, re.I)
    if repo and not job:
        result = await call("fetch_github_repo", {"repo_url_or_slug": repo[1]})
        if result["status"] != "ok":
            return result["reason"] + "。" + result["hint"]
        return (f"{result['full_name']} 的语言占比为 {result['languages']}（%）。\n"
                f"{result['readme_summary']}\n建议准备项目入口、请求生命周期、并发处理与测试方法。")
    jd = ""
    source = "用户提供的 JD"
    if job:
        jd, source = job.groups()
    elif url:
        source = url[0]
        if re.search("列表|汇总|多个岗位|校招合集", message):
            result = await call("fetch_public_job_board", {"source_url": source,
                                                          "keyword": field(message, "关键词")})
            if result["status"] != "ok":
                return result["reason"] + "。" + result["hint"]
            return "\n".join(f"{r['title']} {r['url']}" for r in result["items"]) or "未找到符合关键词的岗位。"
        result = await call("fetch_jd_url", {"url": source})
        if result["status"] != "ok":
            return result["reason"] + "。" + result["hint"]
        jd = result["jd_text"]
    resume_doc = rag.document("resume", state["hits"])
    jd_doc = rag.document("jd", state["hits"])
    pasted = re.search(r"(?:JD|岗位要求|职位要求)\s*[:：]\s*(.+?)(?=简历\s*[:：]|$)", message, re.I | re.S)
    resume = re.search(r"简历\s*[:：]\s*(.+?)(?=JD\s*[:：]|$)", message, re.I | re.S)
    if not jd:
        if pasted:
            jd = pasted[1]
        elif jd_doc and ("知识库" in message or "示例" in message or not skills_in(message)):
            jd, source = jd_doc["content"], jd_doc["filename"]
        else:
            jd = message
    if not resume and not resume_doc:
        return "请先上传简历或直接粘贴简历正文。"
    resume_text = resume[1] if resume else resume_doc["content"]
    resume_source = "用户粘贴的简历" if resume else resume_doc["filename"]
    result = await call("score_resume_jd", dict(resume_text=resume_text, jd_text=jd))
    matched = "、".join(result["matched_skills"]) or "暂无"
    missing = "、".join(result["missing_skills"]) or "未识别出明确缺口"
    requirements = [line.strip() for line in jd.splitlines() if line.strip() and skills_in(line)]
    core = [line for line in requirements if not re.search("优先|加分", line)]
    bonus = [line for line in requirements if line not in core]
    return (f"匹配度 {result['score']}/100（{resume_source} 与 {source}）。\n命中技能：{matched}。"
            f"缺口：{missing}。\n{result['explanation']}\n"
            f"核心考点：{'；'.join(core[:2]) or '请核对岗位原文'}\n加分项：{'；'.join(bonus[:2]) or '未明确列出'}\n"
            "简历改写模板（请填入真实数据）\n"
            "1. 面对[业务瓶颈]，我用[已掌握的技术]改进[模块]，使[指标]从[基线]变为[结果]。\n"
            "2. 为达到[目标]，我负责[任务]，通过[验证方法]确认[实际效果]。\n"
            "面试追问\n1. 你如何选择技术方案？\n2. 如何验证改进有效？\n3. 遇到故障时如何回退？")
