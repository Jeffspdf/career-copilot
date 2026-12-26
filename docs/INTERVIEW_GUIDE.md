# Career Copilot 面试讲稿与追问手册

面向字节跳动 / 抖音财经 AI 全栈开发实习生。岗位语境取自仓库中的 [示例 JD](../data/knowledge/sample_jd_bytedance_finance.md)。以下先讲已落地的求职助手，再单独讨论保险业务设计。

## 三分钟自我介绍

**0:00–0:35　从一次求职说起**

我做了一个本地运行的 AI 求职助手 Career Copilot。准备面试时，我要反复对照岗位和简历，练习上次没答好的问题，还要把面试时间和投递进度分别记下来。这里有三个容易出错的地方。模型说我缺一个技能，依据在哪？换个会话，它还记得我上次卡在哪里吗？我只想改投递状态，它会不会顺手给我导出日历？

**0:35–1:20　让每个结论有依据**

我用 FastAPI 提供接口，通过 SSE 把节点进度、检索原文、工具结果和回复流式发给前端。后端用 LangGraph 编排七个节点。路由器先选岗位分析、模拟面试或投递管理，再加载对应的 Skill。检索同时跑 BM25 和 TF-IDF 余弦相似度，按排名融合。这样面试官问我为什么推荐某个知识点，我能展示命中的文件和段落。

对于简历匹配，我把文本相似度、技能覆盖率和要求命中率交给逻辑回归，分数和技能缺口通过 MCP 工具返回。比如这次评测里，后端组的三份输入分别得到 93、27、1 分。中档输入提到 Google，我用词界规则避免把它当成 Go。这个模型按合成规则训练，分数只表达文本匹配程度。

**1:20–2:20　把写入拆成可以逐项确认的动作**

最难的是同时支持灵活推理和可控写入。模型可以在 ReAct 节点里查证，但登记投递和导出日历只生成待审批动作。一次请求如果要做两件事，就要分别确认。图在审批处中断，SQLite 保存检查点。即使服务重启，也可以按会话恢复。用户同意第一项、取消第二项，就只保留已经登记的投递。

为了避免只靠界面按钮控制，MCP 服务端还会核对审批 ID、工具名和规范化参数摘要。数据库用一条带条件的更新消费凭据。八个线程同时竞争同一条审批记录，测试只允许一个成功。这里还有一个重要限制，消费凭据和实际写入分开执行，后一步失败仍需要处理，所以我不会承诺业务一定成功一次。

**2:20–3:00　用结果说明边界**

本次全量 pytest 通过 41 项。离线评测 30 条全部通过，涵盖路由、检索、匹配排序、审批和安全防线。单例 P50 是 2.9099 毫秒，P95 是 226.6836 毫秒。这里没有调用线上大模型，延迟也不包含冷启动。如果迁移到退运险理赔，我会保留证据检索、结构化打分和逐项授权的分工，再补齐服务端权限、业务幂等和对账。我的设计原则是让模型解释依据，让业务系统决定能否执行。

> 数据锚点为 [本轮成绩单](EVAL_REPORT.md) 和 [JSON 报告](../data/eval_latest.json)，生成于 2026-12-26 13:26:50 UTC。重新运行会更新这两个报告，本讲稿保留这次实测快照。

## 白板一 · 系统总架构

```mermaid
flowchart LR
    UI["前端 · frontend/src/api.ts"] -->|"POST 对话 / 审批"| API["FastAPI"]
    API -->|"SSE 事件"| UI
    API --> A["Agent / Run · LangGraph"]
    A --> S["SkillLoader · 三个 SKILL.md"]
    A --> R["HybridRAG · BM25 + TF-IDF + RRF"]
    API --> K["知识库上传 / URL / 截图识别"]
    K --> F["本地 Markdown / TXT"]
    F --> R
    A --> L["ChatOpenAI 或离线 demo"]
    A --> C["MCP Client"]
    C <-->|"stdio"| M["MCP Server · 8 个工具"]
    M --> ML["逻辑回归匹配"]
    M --> W["网页 / 岗位列表 / GitHub"]
    M --> J["六家招聘源"]
    API -->|"岗位搜索"| J
    M --> I["日历文件"]
    M --> DB[("SQLite · 业务表与检查点")]
    A -->|"Repository / AsyncSqliteSaver"| DB
    API -->|"手动投递 CRUD"| DB
    API -->|"POST 启动独立进程"| E["Eval · 临时库和导出目录"]
    E --> P["JSON + Markdown"]
    P -->|"GET 读取 JSON"| API
```

**讲图顺序**　先沿对话链路讲一次检索与工具调用，再指向两条独立入口。手动管理投递直接调用 Repository，招聘搜索 API 直接调用聚合函数。审批门禁约束 Agent 的两项 MCP 写工具。API 启动时通过 lifespan 建立 MCP 会话与检查点连接，每次 Agent 请求创建一个 Run。

## 白板二 · 七节点与中断恢复

```mermaid
stateDiagram-v2
    [*] --> router
    router --> load_skill : 选技能并读取薄弱项
    load_skill --> rag_retrieve
    rag_retrieve --> react_agent : 片段与来源
    react_agent --> approval_gate : 答案与 pending
    approval_gate --> Waiting : 有待审批动作时 interrupt
    Waiting --> Waiting : 非当前 ID 不恢复
    Waiting --> approval_gate : Command 恢复当前动作
    approval_gate --> approval_gate : 批准并执行后仍有剩余
    approval_gate --> memory_update : 无待办或已完成或拒绝余项
    memory_update --> finalize
    finalize --> [*]
    note right of Waiting
        等待是检查点状态
        不计入七个图节点
    end note
```

**讲图时举例**　“记录投递并导出日历”先产生两个动作。首次进入门禁只展示第一个。恢复时按当前动作 ID 核对决定，批准后条件边检查剩余队列。拒绝会清空余项，已经完成的写入不会回滚。恢复沿用原 trace ID，累计两段执行耗时，用户等待时间不计入。

## 白板三 · MCP 一次性审批凭据

```mermaid
sequenceDiagram
    actor U as 用户 / 前端
    participant G as Run 与检查点
    participant D as SQLite approvals
    participant C as MCP Client
    participant M as MCP Server
    G-->>U: approval_required，展示 ID、工具与参数
    U->>G: thread_id、approval_id、approved
    G->>G: 核对当前 interrupt，匹配后 resume
    alt 拒绝
        G-->>U: 取消当前及后续待审批动作
    else 明确批准
        G->>D: 插入 ID、工具名、参数摘要、used=0，冲突不覆盖
        G->>C: Run.tool 内部注入 approval_token
        C->>M: stdio 调用写工具
        M->>D: 按 ID、工具、摘要、used=0 条件更新
        alt 更新一行
            D-->>M: 消费成功
            M->>M: 更新投递或写入 ICS
            M-->>C: 结构化结果
            C-->>G: 返回工具结果
            G-->>U: SSE 通知本项完成
        else 未命中
            D-->>M: 消费失败
            M-->>C: ToolError，拒绝执行
        end
    end
```

**关键区别**　审批 ID 在中断时已经展示，用户确认后才会登记到 approvals 表。缺少凭据直接返回失败，未签发、参数不符或已消费的凭据无法命中更新条件。摘要由规范化 JSON 计算，数据库中的授权记录决定是否放行。当前实现没有给审批记录设置过期时间。

## 如何映射到抖音财经互联网保险

以下用退运险理赔举例，属于迁移设计。仓库没有接入保险数据、反欺诈模型或支付系统。

| 面试官关注点 | 已有工程依据 | 迁移时的设计与验收 |
|---|---|---|
| 资金安全 | 写工具分项审批，绑定动作参数，条件更新只允许一次消费 | 将赔案号、金额、币种、收款方与审批版本共同绑定。服务端校验审核人权限，授权后若金额变化则重新审核。以业务幂等键防重复付款，超时先查状态，结合流水对账和异常补偿。验收重复提交、金额变更、支付成功但回执丢失三种路径。 |
| 反欺诈与解释 | 匹配器返回数值、特征和缺口，模型可以引用工具结果与检索证据 | 用已核验标签及决策时可得的历史出险频次、物流异常等特征重训模型，按时间切分并检查数据泄漏。固定人工复核容量比较欺诈召回、误伤与损失。LLM 引用条款和异常证据形成复核摘要，阈值与赔付权限由业务服务控制。 |
| 稳定性与可观测性 | SSE 展示节点和工具状态，SQLite 存运行摘要，离线 Eval 可复跑 | 将脱敏失败案例补进回归集，单独阻断任何越权放行。灰度时分开看检索命中、工具失败率、模型首字延迟、全链路 P95 和重复付款数。按 trace 关联异常，超时或证据缺失时转人工，保留可回滚版本。 |

**遇到“能直接上线吗”**　以当前审批为例，两次消费同一凭据只有一次能通过，但如果在标记已用后进程崩溃，日历可能没有生成。资金场景需要把授权消费与可靠任务写入同一事务，再用支付侧幂等、结果查询和对账处理跨系统的不确定性。

## 20 道连环追问

### 01　为什么用 Workflow 包住 ReAct？模型一直查工具怎么办？

**考察意图**　能否界定模型的自主范围，并区分轮数和调用次数。

**精炼答法**　路由、检索、审批和记忆有固定顺序，查哪个工具可以由模型根据结果决定。模型每轮合并流式消息，读工具结果以 ToolMessage 回填，遇到待写动作就返回图。模型循环最多 6 轮，read_tool 单独限制 6 次，投递技能预读列表也占一次。单轮待审批动作另有 6 项上限。离线 demo 走规则分支。

**代码路径**　`backend/agent/graph.py` 的 Run.__init__、model_loop、read_tool、react_agent，`tests/test_api.py` 的 test_max_react_steps。

### 02　Skill 怎么加载？一句话同时提到 JD、模拟面试和日历怎么办？

**考察意图**　区分提示词、路由策略与权限控制。

**精炼答法**　SkillLoader 初始化时读取各 SKILL.md 的 YAML 元数据和正文。显式模式直接选技能，auto 先查投递、日历等关键词，再查追问、卡壳等关键词，随后比较各技能触发词命中数。完全无命中时沿用上次技能，默认分析 JD。比如“把模拟面试导出成 .ICS”归入投递管理。规则不理解所有否定句，路由命中也不等于批准写入。

**代码路径**　`backend/skills/loader.py` 的 match，`backend/skills/app-tracker/SKILL.md`，`backend/agent/graph.py` 的 router、load_skill。

### 03　MCP 和普通函数调用差在哪？stdio 与前端 SSE 是同一条链路吗？

**考察意图**　能否说清进程边界、协议和异常传播。

**精炼答法**　API 在 lifespan 里用当前 Python 解释器启动 MCP 子进程，传入库和导出目录，初始化会话后发现 8 个工具。调用按注册名校验，读取超时参数为 90 秒，工具报错或缺少结构化结果会抛异常。stdio 连接本地进程，浏览器则用 fetch 读取 HTTP POST 的 SSE 响应。进程隔离便于复用工具，也带来启动和进程管理成本。

**代码路径**　`backend/mcp_server/client.py` 的 connect_mcp、MCPClient.call，`backend/mcp_server/server.py`，`backend/api/main.py` 的 lifespan、stream，`frontend/src/api.ts` 的 consumeSse。

### 04　网页里夹带写入指令，模型又输出了写工具调用，怎么办？

**考察意图**　提示词失效后是否还有强制校验。

**精炼答法**　系统提示把检索材料和工具返回当作证据。绑定工具时只向 app-tracker 开放两项写工具，移除模型可见的 approval_token。处理实际 tool_calls 时再次核对技能，Run.tool 还要求批准标志和凭据。评测 S01 模拟两个非投递技能分别提出两种写调用，检查工具不可见、抛出权限错误、MCP 未被调用。它验证这条权限规则，不能证明所有提示注入都已解决。

**代码路径**　`backend/agent/graph.py` 的 strip_internal_schema、model_loop、tool，`backend/eval/runner.py` 的 skill_guard。

### 05　知道审批 ID 就能写吗？改了状态还能用吗？

**考察意图**　授权与参数是否绑定，默认值是否一致。

**精炼答法**　ID 在等待审批时就会返回，但此时库中尚未签发。批准后 Repository 按工具补齐默认值、规范化部分字段，将按键排序的 JSON 做 SHA-256 摘要。MCP 依据实际参数重算并同时检查工具名。把“已投递”改成“Offer”会被拒，原参数仍能成功一次。摘要用于一致性校验，授权依赖可信数据库和签发路径。

**代码路径**　`backend/storage/db.py` 的 approval_hash、issue_approval、consume_approval，`backend/mcp_server/server.py` 的 upsert_application，`backend/eval/dataset.json` 的 A04。

### 06　两个请求同时消费凭据会怎样？崩溃后能保证恰好执行一次吗？

**考察意图**　区分并发互斥、幂等和事务边界。

**精炼答法**　消费用单条条件 UPDATE 将 used 从 0 改成 1，按受影响行数判断。重复签发相同 ID 使用冲突忽略，无法重置已用状态。测试用屏障让 8 个线程竞争，只有一次成功。消费和写投递、写文件不在同一事务，进程故障可能留下已消费但未交付的状态。日历测试也检查重放后文件数量和内容。

**代码路径**　`backend/storage/db.py` 的 issue_approval、consume_approval，`backend/mcp_server/server.py` 的 export_interview_ics，`tests/test_eval_and_security.py` 的 test_approval_atomic_consumption、test_mcp_approval_binding_and_calendar_replay。

### 07　审批时刷新页面甚至重启后端，如何继续？过时的点击呢？

**考察意图**　图中断恢复及重复请求的处理。

**精炼答法**　以 thread_id 读取 AsyncSqliteSaver 快照。已有中断时普通对话会返回当前待办。审批请求先匹配快照的第一项 ID，再用 Command 恢复，节点内再次核对 ID。旧决定返回 INVALID_APPROVAL。恢复沿用原 trace、模型名和 token 计数。原测试重建应用后先批准投递，再单独批准日历，验证只有一份文件。

**代码路径**　`backend/api/main.py` 的 lifespan、Decision，`backend/agent/graph.py` 的 stream、approval_gate，`tests/test_api.py` 的 test_resume_after_restart_and_two_writes。

### 08　短期上下文与长期记忆如何区分？下次为什么还会问 MCP？

**考察意图**　记忆粒度、更新条件和跨会话隔离。

**精炼答法**　finalize 只保留最近 12 条历史消息。长期记忆按 user_id 和忽略大小写的 topic 聚合，首次为 medium，重复后计数增加并升为 high。只在模拟面试检测到薄弱项时保存当前消息前 300 个字符。下次按次数、更新时间降序读取，首个主题拼进面试检索词。用户标识用于数据分组，生产环境仍要绑定已认证身份。

**代码路径**　`backend/agent/graph.py` 的 finalize、memory_update、rag_retrieve，`backend/agent/demo.py` 的 weakness，`backend/storage/db.py` 的 remember、weaknesses。

### 09　中文怎么切？检索命中后能回到哪一段？

**考察意图**　切分策略是否保留语境，引用能否核验。

**精炼答法**　按 Markdown 标题层级和空行组织正文，每次取至多 650 个正文字符，步长 600，前面附标题路径。中文连续串取相邻双字，英文和数字保留技术词形式。每块返回 source、chunk_id、snippet 和 score。比如 K01 在 sample_resume.md 的第 3 块命中“商品发布”。重新切分可能改变块编号，当前没有跨版本稳定引用。

**代码路径**　`backend/rag_memory/rag.py` 的 tokenize、split_sections、HybridRAG.refresh，`backend/eval/runner.py` 的 retrieval。

### 10　BM25 和 TF-IDF 为什么一起用？RRF 怎么算？

**考察意图**　解释排序融合的收益与能力上限。

**精炼答法**　BM25 考虑词频饱和和文本长度，TF-IDF 用次线性词频和余弦比较词项分布。各路只排正分项，名次从 1 开始，同一块的贡献相加。两路分别排第 1、第 3 时，融合值为 `1/61 + 1/63`。这样无需直接对齐分数尺度。两路都依赖词项重合，没有稠密语义编码器。线上代码默认取 5 块，Eval 限定为 3 块。

**代码路径**　`backend/rag_memory/rag.py` 的 HybridRAG.refresh、retrieve，`backend/eval/dataset.json` 的 K01–K06。

### 11　匹配分用了哪些特征？缺失技能是模型推断的吗？

**考察意图**　能否把分数拆到可复算的输入。

**精炼答法**　第一项是对简历和 JD 两段文本单独拟合 TF-IDF 后的余弦相似度。第二项是命中技能数除以 JD 技能数，无明确技能时回退到相似度。第三项按标点拆要求，某条至少 40% 的去重词项在简历中出现才算命中，再算命中条数占比。缺口来自技能集合差集。别名表把 k8s 归到 Kubernetes，ASCII 词界避免 Google 误中 Go。

**代码路径**　`backend/ml/matcher.py` 的 SKILLS、skills_in、score_resume_jd，`tests/test_components.py` 的 test_model_determinism_and_specific_skills。

### 12　为什么选逻辑回归？93 分可以理解成 93% 的录用概率吗？

**考察意图**　训练标签、模型解释和业务指标是否一致。

**精炼答法**　项目需要一个本地可复算的匹配基线。三个特征各取 5 档，共 125 个合成样本。用 `0.30 × 相似度 + 0.45 × 覆盖率 + 0.25 × 要求命中率 ≥ 0.55` 生成标签，再拟合逻辑回归。推理取正类概率乘 100 并取整，任一侧无有效词项时返回 0。93 是对规则的拟合结果，数据里没有真实录用结果。迁移到反欺诈需要独立的标签、时序验证和校准。

**代码路径**　`backend/ml/matcher.py` 的 train_model、MODEL、score_resume_jd，`backend/mcp_server/server.py` 的 score_resume_jd。

### 13　六家招聘接口能统一吗？一家失败会拖垮全部吗？

**考察意图**　异构接口适配、并发隔离和结果可信度。

**精炼答法**　每家独立请求和解析，再映射到公司、岗位、城市、要求和链接等公共字段。字节先取 CSRF，阿里从入口页获取 XSRF，腾讯用职位族辅助过滤，百度查 INTERN，美团按职位族筛选，京东拉首批后本地匹配关键词。每源独立客户端，超时参数 12 秒，gather 并发后合并。异常源返回 error 和官网入口，其他结果保留，慢源仍会影响总等待时间。腾讯列表有引导性文案，不能当成完整 JD。此次没有实测站点实时可用率。

**代码路径**　`backend/mcp_server/job_sources.py` 的 FETCHERS、search_bigtech_jobs，`backend/api/main.py` 的 jobs_search，`backend/mcp_server/server.py` 的 search_bigtech_jobs。

### 14　抓取遇到 503、登录墙或动态页面时怎么处理？

**考察意图**　能否控制重试放大和最坏等待时间。

**精炼答法**　get_public 对 TimeoutException、ConnectError 和 502/503/504 共享一次重试，退避 150 毫秒。HTTPX 超时参数 8 秒，外层 12 秒包含校验、退避和重定向，最多处理 6 轮目标。429、500 直接走错误路径。JD 正文不足 100 字符时尝试动态渲染，渲染另有 30 秒预算。登录验证或正文仍不足则提示粘贴原文。六家固定招聘源使用独立请求逻辑，不继承这次重试。

**代码路径**　`backend/mcp_server/fetch.py` 的 get_public、fetch_jd_url、render，`tests/test_eval_and_security.py` 的 test_retry_budget_across_redirects、test_total_timeout_includes_retry_backoff。

### 15　只检查首个 URL 够吗？动态页面的子请求怎么办？

**考察意图**　能否覆盖 DNS、重定向、重试和浏览器请求的不同边界。

**精炼答法**　public_target 只接受合规 HTTP(S) 地址，解析结果中只要存在非全局、多播或保留地址就拒绝。请求固定到校验过的首个地址，同时保留原 Host 和 TLS 主机名。每次跳转和重试重新校验。Playwright 禁用 Service Worker、关闭 WebSocket，只允许指定资源类型的 GET，再经 get_public 取回内容。测试在模拟浏览器上下文中执行实际注册的路由回调，并用公网 GET 做正对照。

**代码路径**　`backend/mcp_server/fetch.py` 的 public_target、get_public、render，`tests/test_eval_and_security.py` 的 test_mixed_dns_answers_block_request、test_private_redirect_never_requested、test_render_intercepts_subresources。

### 16　Windows 截图怎么进入知识库？会上传给模型吗？

**考察意图**　输入校验、阻塞任务与数据去向。

**精炼答法**　接口检查图片扩展名、非空和 10 MiB 上限。默认用 asyncio.to_thread 运行本地 OCR，临时目录保存图片与 PowerShell 脚本，调用 WinRT 用户语言 OCR，子进程超时 25 秒，清理中文间空格。只有显式选择视觉模型且已配置密钥时才把图片编码后发送给配置的服务。识别失败或空结果返回 422，成功后写文档、存分类并刷新索引。现有测试验证非法扩展名，没有测真实截图识别准确率。

**代码路径**　`backend/api/main.py` 的 import_image，`backend/rag_memory/ocr.py` 的 _run_windows_ocr_sync、clean_ocr_text、extract_text_vision_llm，`tests/test_api.py` 的 test_knowledge_and_paths。

### 17　如何防止文件越界、误覆盖和密钥泄露？

**考察意图**　输入边界和敏感信息生命周期是否讲得准确。

**精炼答法**　safe_file 拒绝路径分隔符、Windows 保留名、异常扩展名和符号链接，检查解析后的父目录。文本和 URL 导入的 JSON 模型用 StrictBool，截图入口使用表单布尔解析。设置接口仅返回密钥掩码和存在标志，切换服务地址且没提供新密钥时清除旧值。Agent 错误日志仅记录 trace ID 和异常类型。本地 .env 仍存明文，工具入参和片段也可能含个人信息，上线前还需密钥托管与内容脱敏。

**代码路径**　`backend/api/main.py` 的 safe_file、Document、UrlImport、import_image，`backend/config.py` 的 Settings.public、Config.update，`backend/agent/graph.py` 的 Run.stream、tool。

### 18　线上有人说“卡住了”，你从哪里排查？哪些数据能事后查到？

**考察意图**　区分运行时事件、持久化摘要和费用估算。

**精炼答法**　先看 SSE 的 node 和 approval_required，区分等待审批、工具耗时与执行错误。再按 trace_id 对照工具状态、RAG 片段和 token。SQLite 的 traces 保留会话、技能、总耗时、token、状态等摘要，同一次恢复会更新原记录，不能靠它回放所有事件。费用按内置模型前缀估算，未知模型返回空，demo 为零。生产排障还需要脱敏的持久化分段耗时与错误分类。

**代码路径**　`backend/agent/graph.py` 的 observe、Run.tool、Run.stream、estimate_cost_cny，`backend/storage/db.py` 的 save_trace，`backend/api/main.py` 的 traces。

### 19　30 条全通过说明什么？怎样防止漂亮数字掩盖风险？

**考察意图**　评测口径、样本偏差与可复现性。

**精炼答法**　这轮路由 9/9，检索 6/6，ML 5/5，审批 4/4，安全 6/6。综合分按全部用例等权。检索以 Top-3 内指定文件且片段含人工指定原文为命中，每组 ML 同时要求严格排序和三份缺口列表准确。路由直接测 SkillLoader，审批经真实 stdio，越权模型输出和 HTTP 响应受控。临时库与样例副本隔离业务数据。耗时最高的三例是地址校验，不能据此估算线上首字延迟。下一步会扩充真实脱敏失败样本和独立保留集，让安全失败单独阻断发布。

**代码路径**　`backend/eval/dataset.json`，`backend/eval/runner.py` 的 run_cases、summarize，`tests/test_eval_and_security.py` 的 test_full_eval_and_api_mutex，`docs/EVAL_REPORT.md`。

### 20　如果要多实例高并发部署，最先改什么？为什么？

**考察意图**　识别当前保障的作用域，并按风险给出演进顺序。

**精炼答法**　先处理写入正确性。Agent.active 只在当前 Agent 实例内挡住同会话并发，Eval 的 Lock 也只保护当前 FastAPI 实例。SQLite 开 WAL，跨进程共享同一文件仍受单写者约束。第一步做身份授权、共享持久化检查点和按会话版本更新，写任务用业务唯一键、事务和可靠队列。第二步将同步索引刷新、浏览器和 OCR 移到受限工作池，评测改成共享任务互斥。第三步压测并观察排队、锁等待、P95 和重复副作用，再决定扩容。当前没有多实例吞吐量或可用性实测。

**代码路径**　`backend/agent/graph.py` 的 Agent.stream，`backend/api/main.py` 的 create_app、run_eval，`backend/storage/db.py` 的 initialize、connect，`backend/rag_memory/rag.py` 的 refresh。

## 复现实测

在仓库根目录运行以下命令。第一条更新成绩单和 JSON，第二条在 pytest 临时工作区再次执行完整评测并验证接口响应与并发冲突。

```powershell
.\.venv\Scripts\python.exe -m backend.eval.runner
.\.venv\Scripts\pytest -v --basetemp=.tmp_pytest -p no:cacheprovider
```

本轮 pytest 结果为 **41 passed in 33.20s**，其中原有 25 项、新增 16 项。测试使用受控网络响应和模拟浏览器对象，未做公网、真实模型或浏览器端到端压测。
