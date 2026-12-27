# 字节跳动 Agent 日常实习一面真题与定制答法（22 题 + 手撕）

> 来源：真实字节 Agent 日常实习一面面经截图整理，答法已结合 **CareerCopilot** 真实架构与实测数据定制。

## 1. 自我介绍
- 30 秒讲清学历背景（华南理工大学 · 数据科学与大数据技术）+ 技术栈（C++ / Python / Java + AI Agent 全栈）+ 核心代表作 **CareerCopilot**（LangGraph + MCP + 混合 RAG + 经典 ML + 30 条 Eval 评测）与 **learning-mall / LanChat**，结尾点明“能把大模型能力落到可控、可观测、可测试的工程系统里”。

## 2. 云端 Agent 如何处理高并发？
- **I/O 异步化**：FastAPI + 异步 HTTP/LLM 客户端，避免网络等待阻塞线程。
- **状态外置、计算无状态**：把本地 SQLite Checkpointer 和记忆表迁移到 PostgreSQL / Redis，API 服务即可水平扩容。
- **长任务削峰解耦**：耗时工具（网页渲染、批量抓取、代码扫描）投递到消息队列（Kafka/RabbitMQ）由独立 Worker 池消费。
- **稳定性保护**：按用户/会话做令牌桶限流、上游 LLM 超时退避重试与多模型降级熔断。

## 3. Harness 框架主要包括什么？
Agent Harness 是包在大模型外部的**工程运行时框架**，核心包含 6 大模块：
1. **编排与执行循环**：Workflow 状态图 + ReAct 工具推理循环（防死循环步数上限）；
2. **工具协议与沙盒**：MCP 标准工具发现/调用、读写隔离与网络/路径安全边界；
3. **上下文与记忆管理**：分层上下文拼装、长上下文裁剪/摘要、跨会话长期记忆；
4. **权限与安全护栏（Guardrails）**：写操作人工审批中断（Human-in-the-Loop）与一次性凭据防绕过；
5. **全链路可观测性（Tracing）**：节点耗时、工具入参/出参、RAG 引用、Token 与费用追踪；
6. **自动化评测闭环（Eval）**：离线黄金集回归指标，防止改 Prompt 或工具引入退化。

## 4. 父子 Chunk（Parent-Child Chunking）
- **解决痛点**：文档切太小会丢上下文，切太大又会稀释检索相关性。
- **做法**（已在 `CareerCopilot` `backend/rag_memory/rag.py` 落地）：先按标题/语义大段切出**父 Chunk**，再把父 Chunk 细切成约 180 字的**子 Chunk**建 BM25 + TF-IDF 索引；检索时对子 Chunk 精准召回并做 RRF 融合，命中后映射回对应的**父 Chunk**去重返回给模型，兼顾召回精度与上下文完整性。

## 5. 大模型中的 Temperature 和 Top-K
- **Temperature**：对 logits 做缩放后再 Softmax。越接近 0 分布越尖锐（输出更稳定、确定，适合工具调用和代码生成）；越高分布越平滑（更具创造性但也更易发散）。
- **Top-K**：每步采样只保留概率最高的前 K 个 Token，截断低概率长尾噪声，降低胡言乱语风险（常与 Top-P 核采样配合）。

## 6–8. 工具调用节点是否返回给用户？流式输出还是汇总输出？怎么解决慢的问题？
- **实时反馈 + 全程流式**：`CareerCopilot` 通过 FastAPI `StreamingResponse` + LangGraph `stream_mode=["custom", "updates"]` 走 SSE 推送。
- 工具调用的 `running / completed` 状态、耗时与摘要实时推到前端右侧面板，让用户看到进度；模型回答也按 token 流式输出，降低首字延迟（TTFT），绝不让用户对着空白页干等最终汇总。

## 9. 了解 RAG 吗？做的是向量召回还是什么？
- 不只做单一向量召回（纯向量对专有名词、错误码、条款编号不敏感）。
- `CareerCopilot` 采用 **BM25 关键词检索 + TF-IDF 语义余弦相似度 + RRF 倒数排名融合**，并叠加**父子 Chunk**（子块召回、父块返回）与来源文件/原文溯源，显著降低幻觉。

## 10–11. 用户态和内核态 & 进程状态转换
- **用户态 vs 内核态**：CPU 通过特权级隔离保护硬件与内核内存；普通程序跑在用户态，发起 I/O、内存映射、进程创建时通过**系统调用**（或硬件中断、异常）陷入内核态。
- **五态转换**：新建 → 就绪（获得时间片）→ 运行；运行中等待 I/O/锁 → 阻塞，事件就绪 → 就绪；时间片用完 → 就绪；运行完成或异常 → 终止。上下文切换需保存/恢复 PCB 与寄存器，跨进程还涉及页表切换与 TLB 刷新开销。

## 12. 工具调用是怎么设计的？
- 采用标准 **MCP（Model Context Protocol）stdio Server/Client** 解耦业务工具与 Agent（已封装 9 个工具），模型通过 `tools/list` 发现工具。
- 严格**读写分离 + 步数上限（`MAX_STEPS=6`）**：只读工具在 ReAct 循环内自主调用；写操作（`upsert_application`、`export_interview_ics`）必须进入 `approval_gate` 触发 LangGraph `interrupt()` 暂停，用户批准后签发 SQLite 一次性参数绑定凭据，MCP 服务端原子消费凭据后才落盘，彻底防绕过与并发重放。

## 13–16. 上下文分层、跨会话记忆提取、是否伴随全程、以及与用户当前需求冲突怎么解决？
- **上下文 4 层结构**：① 全局安全规则与当前动态加载的 Skill；② 当前轮用户显式需求；③ 短期会话历史滑窗（`history[-12:]`）与 Checkpointer 断点；④ 长期记忆 + RAG 检索证据。
- **跨会话记忆提取**：模拟面试中识别到用户答错或卡壳的知识点，沉淀到 SQLite `user_memory` 表（按 `user_id` 跨 `thread_id` 存储频次与优先级）。
- **是否全程塞入**：不无脑全量注入，只在路由阶段读取 Top 优先级的薄弱项作为参考，避免挤占上下文窗口。
- **记忆冲突解决**（已在 `backend/agent/graph.py` 落地）：严格遵循 **「当前显式需求 > 短期上下文 > 长期记忆」**。当用户明确表示某知识点已掌握或要求改考其他方向时，`router` 实时检测并从 `user_memory` 清除/覆写该陈旧记忆，同时在系统提示词中要求模型无条件以当前指令为准。

## 17. Agent 功能怎么做测评（Eval）？
- 在 `CareerCopilot` 中构建了 **30 条 5 维离线黄金评测集**（`backend/eval/`），在隔离临时数据库中运行：
  1. 意图路由准确率（9/9）
  2. RAG Top-3 召回率（6/6）
  3. 经典 ML 匹配排序与技能缺口准确度（5/5）
  4. 写操作审批安全与防绕过（4/4）
  5. 安全防线：越权写操作、SSRF 与路径穿越（6/6）
- 同时输出 P50（2.9ms）/ P95（226.7ms）延迟与 Markdown/JSON 成绩单；线上还可结合 LLM-as-a-Judge 评估开放式回答质量与人工抽检。

## 18–19. 数据库索引原理 & PostgreSQL 索引底层数据结构
- **为什么用索引**：减少全表扫描与磁盘随机 I/O。
- **B+Tree（MySQL InnoDB / PostgreSQL 默认 B-Tree）**：高扇出矮树（通常 3–4 层支撑千万行），非叶子节点只存索引键，叶子节点存数据/指针并由链表串联，极适合点查与范围查询。
- **PostgreSQL 特色索引**：除 B-Tree 外，支持 **GIN（倒排索引，适合全文检索、数组、JSONB）**、**GiST（地理/范围）**，以及配合 `pgvector` 插件的 **HNSW / IVFFlat 向量索引**（AI RAG 场景常用）。

## 20. 设计过 Skills 吗？和 System Prompt 有什么区别？
- `System Prompt` 是常驻全局的静态背景指令，把所有业务规则堆进去会导致上下文过长、Token 浪费、多场景规则互相冲突。
- `Skills` 是模块化、可插拔的领域能力单元（`SKILL.md`，含 YAML 触发元数据 + 专有 SOP），采用 **按需动态加载（Progressive Disclosure）**：路由判断意图后只注入命中的那 1 个 Skill，职责边界清晰、易维护、省 Token。

## 21. 长耗时异步工具调用怎么让模型处理？
- 不能同步阻塞等待（会导致 HTTP/SSE 与 LLM 调用超时）。
- **工程模式：异步受理 + 状态回传 + 事件唤醒**：
  1. 工具立即提交后台作业并返回 `{task_id, status: "running", eta}` 给模型；
  2. 模型立刻回复用户“任务已后台启动”，期间用户可正常继续对话；
  3. 后台 Worker 执行完毕后通过回调/消息队列把结果写入会话存储，并通过 SSE 推送或重新触发 Agent 节点做结果总结与通知。

## 22. 校验功能是实时的吗？
- **是实时前置校验**：请求参数由 Pydantic（含 `StrictBool`）在入口实时拦截；外部 URL 在发起网络请求前和每次重定向/重试前实时过 SSRF 公网 IP 校验；文件读写实时过路径穿越校验；写操作在落盘前实时走 LangGraph 审批中断与 MCP 一次性凭据原子校验。

---

## 手撕：LeetCode 3 · 无重复字符的最长子串

- **思路**：滑动窗口 `[left, right]` + 哈希表记录每个字符最后一次出现的下标。当 `s[right]` 已出现且位置 `>= left` 时，将 `left` 直接跳到 `last[c] + 1`，同步更新最大长度。
- **复杂度**：时间 $O(n)$，空间 $O(|\Sigma|)$。

```python
def lengthOfLongestSubstring(s: str) -> int:
    last: dict[str, int] = {}
    left = 0
    best = 0
    for right, ch in enumerate(s):
        if ch in last and last[ch] >= left:
            left = last[ch] + 1
        last[ch] = right
        best = max(best, right - left + 1)
    return best
```

```cpp
int lengthOfLongestSubstring(const std::string& s) {
    std::array<int, 128> last;
    last.fill(-1);
    int left = 0, best = 0;
    for (int right = 0; right < static_cast<int>(s.size()); ++right) {
        unsigned char ch = static_cast<unsigned char>(s[right]);
        if (last[ch] >= left) {
            left = last[ch] + 1;
        }
        last[ch] = right;
        best = std::max(best, right - left + 1);
    }
    return best;
}
```
