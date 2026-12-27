# CareerCopilot 前后端与模块锁定契约（API_CONTRACT.md）

> 所有模块必须严格遵守本契约，不得擅自更改字段名、路由或事件类型。

## 1. 基础信息
- 后端默认地址：`http://127.0.0.1:8000`
- 前端开发地址：`http://127.0.0.1:5173`（Vite 代理 `/api` 至后端，且后端开启本地 CORS）
- 数据库路径：`data/career_copilot.db`（SQLite，含投递表、长期记忆表、Trace 记录表、LangGraph Checkpoint）
- 知识库目录：`data/knowledge/`（存放用户简历、面经、JD 的 `.md` / `.txt`）
- 导出目录：`data/exports/`（存放生成的 `.ics` 面试日程文件）

## 2. MCP 工具锁定清单（`backend/mcp_server/server.py`）
使用官方 `mcp` Python SDK（stdio 传输），对外注册 7 个工具：
1. `fetch_jd_url(url: str)`：抓取公开招聘详情页。两级策略：先 `httpx` 快速请求，若疑似前端动态渲染且正文不足则调用 Playwright（复用本机 Edge/Chrome）兜底；遇到登录墙/反爬/超时返回结构化降级提示（`status: "fallback_required"`），绝不伪造数据。
2. `fetch_public_job_board(source_url: str, keyword: str = "", limit: int = 10)`：抓取公开校招汇总页面（如 GitHub README / 公开岗位列表）并按关键词筛选岗位列表。
3. `fetch_github_repo(repo_url_or_slug: str)`：通过公开 GitHub API 拉取仓库元信息、主要语言占比与 README 摘要。
4. `score_resume_jd(resume_text: str, jd_text: str)`：调用本地轻量经典机器学习打分模块（`backend/ml/matcher.py`，TF-IDF 余弦相似度 + 技能特征加权回归/分类打分），返回 `{score, matched_skills, missing_skills, feature_breakdown, explanation}`。
5. `list_applications(status: str = "")`：查询 SQLite 投递记录列表。
6. `upsert_application(company: str, role: str, status: str, jd_url: str = "", match_score: float | None = None, next_interview_at: str = "", notes: str = "")`：**写操作（需经人工审批断点）**，新增或更新投递记录。
7. `export_interview_ics(company: str, role: str, start_time_iso: str, duration_minutes: int = 60, location: str = "线上视频面试", notes: str = "")`：**写操作（需经人工审批断点）**，在 `data/exports/` 生成标准 `.ics` 日程文件并返回下载路径 `/api/exports/<filename>`。

## 3. REST 接口契约

### 3.1 健康检查 `GET /api/health`
```json
{
  "status": "ok",
  "llm_configured": false,
  "demo_mode": false,
  "model": "deepseek-chat",
  "mcp_tools": ["fetch_jd_url", "fetch_public_job_board", "fetch_github_repo", "score_resume_jd", "list_applications", "upsert_application", "export_interview_ics"],
  "skills_loaded": ["jd-analyzer", "mock-interviewer", "app-tracker"],
  "knowledge_count": 3
}
```

### 3.2 模型设置 `GET /api/settings` & `POST /api/settings`
- `GET /api/settings` 响应（严禁返回明文 Key）：
```json
{
  "api_base_url": "https://api.deepseek.com/v1",
  "api_key_masked": "",
  "has_api_key": false,
  "model": "deepseek-chat",
  "temperature": 0.3,
  "demo_mode": false
}
```
- `POST /api/settings` 请求体（所有字段可选，仅更新非空项）：
```json
{
  "api_base_url": "https://api.deepseek.com/v1",
  "api_key": "sk-...",
  "model": "deepseek-chat",
  "temperature": 0.3,
  "demo_mode": false
}
```
持久化到本地 `.env` 并立即生效，返回同 `GET /api/settings` 结构；当 `api_base_url` 发生变更且未同时传入新 `api_key` 时，自动清空已保存的旧密钥（并覆盖系统环境变量）以防凭证泄露。

### 3.3 对话流 `POST /api/chat/stream`（`text/event-stream`）
- 请求体：
```json
{
  "thread_id": "string",
  "message": "string",
  "mode": "auto | jd-analyzer | mock-interviewer | app-tracker",
  "user_id": "default"
}
```
- SSE 每行格式：`data: {"type": "...", "data": {...}}\n\n`
- 支持的 `type`：
  - `run_start`: `{trace_id, thread_id, mode}`
  - `node`: `{node, status, duration_ms, summary}`
    - `node` 取值：`router` | `load_skill` | `rag_retrieve` | `react_agent` | `approval_gate` | `memory_update` | `finalize`
    - `status` 取值：`running` | `completed` | `interrupted` | `error`
  - `skill`: `{name, title, description, path}`
  - `rag`: `{query, hits: [{source, chunk_id, score, snippet}]}`
  - `tool`: `{tool_name, via, status, duration_ms, arguments, result_preview, structured_result}`
  - `ml_score`: `{score, matched_skills, missing_skills, feature_breakdown, explanation}`
  - `memory`: `{action, items: [{id, topic, severity, note}]}`
  - `approval_required`: `{approval_id, thread_id, action_type, summary, tool_name, arguments}`
  - `token`: `{content}`
  - `trace`: `{trace_id, total_duration_ms, prompt_tokens, completion_tokens, estimated_cost_cny: number | null, is_demo}`（未知模型费率时返回 `null`）
  - `error`: `{code, message}`
  - `done`: `{thread_id, interrupted}`

### 3.4 人工审批恢复 `POST /api/chat/approve`（`text/event-stream`）
- 请求体：
```json
{
  "thread_id": "string",
  "approval_id": "string",
  "approved": true,
  "comment": ""
}
```
- SSE 复用与 `/api/chat/stream` 相同的事件格式，直到输出 `done`。

### 3.4.1 删除对话 `DELETE /api/threads/{thread_id}`
- 无请求体。成功返回 `200`：`{"deleted": true, "thread_id": "abc", "deleted_traces": 2}`。仅清理该会话的 LangGraph `checkpoints`、`writes` 和 `traces`，不删除跨会话长期记忆。重复删除或会话不存在时仍返回 `200`，`deleted_traces` 为 `0`。
- 全空白 ID 返回 `400`；会话正在执行时返回 `409`。前端经弹窗确认后先停止目标会话的生成，仅在接口成功后移除本地记录。

### 3.5 投递管理 `/api/applications`
- `GET /api/applications` -> `{"items": [{id, company, role, status, jd_url, match_score, next_interview_at, notes, updated_at}]}`
- `POST /api/applications` -> 创建或更新一条记录，返回该记录对象
- `DELETE /api/applications/{app_id}` -> `{"deleted": true, "id": app_id}`
- `GET /api/exports/{filename}` -> 返回 `.ics` 文件下载（校验文件名防路径穿越）

### 3.6 知识库管理 `/api/knowledge`
- `GET /api/knowledge` -> `{"items": [{filename, category, size_bytes, updated_at, preview}]}`
- `GET /api/knowledge/{filename}` -> `{filename, category, size_bytes, updated_at, content}`，返回阅读和编辑用的完整正文。
- `PATCH /api/knowledge/{filename}` -> JSON `{"category": "notes"}`，仅允许 `resume`（个人简历）、`notes`（面经与笔记）、`jd`（岗位 JD）。仅更新分类并刷新 RAG 索引，不改写正文。成功返回 `200` 和与列表条目同结构的 `KnowledgeItem`。非法文件名或扩展名返回 `400`，文件不存在返回 `404`，分类缺失或非法返回 `422`。本地 CORS 允许 `PATCH`。
- `POST /api/knowledge` -> 支持 JSON `{filename, content, category, overwrite?: StrictBool}`，同名文件存在且未显式传入 `overwrite: true` 时返回 `409`，确认覆盖后写入 `data/knowledge/` 并立即刷新 RAG 索引，返回新条目
- `DELETE /api/knowledge/{filename}` -> 删除文件（防路径穿越）并刷新索引

### 3.7 长期记忆 / Skills / Traces
- `GET /api/memory?user_id=default` -> `{"weaknesses": [{id, topic, severity, note, count, updated_at}]}`
- `DELETE /api/memory/{memory_id}` -> `{"deleted": true, "id": memory_id}`
- `GET /api/skills` -> `{"items": [{name, title, description, triggers, path}]}`
- `GET /api/traces?limit=20` -> `{"items": [{trace_id, thread_id, mode, skill_name, total_duration_ms, prompt_tokens, completion_tokens, status, created_at}]}`

### 3.8 岗位搜索 `GET /api/jobs/search`
- 示例：`GET /api/jobs/search?companies=tencent&keyword=后端&limit=6`。`companies` 默认 `all`，多个来源以逗号分隔；`limit` 为每个来源的条数（1–15，默认 6）；`refresh=true` 跳过列表缓存。
- 返回 `{items, sources, keyword}`。腾讯岗位的 `description` 为职责，`requirement` 为任职要求及可选的「加分项：」段落，`url` 为官网详情链接（缺少岗位 ID 时为官网入口）。
- 腾讯按 `postId` 并发补拉详情（每批最多 6 个并行请求），详情缓存 300 秒，跨关键词复用。单项请求失败或字段为空时，保留相应摘要，不影响其他岗位。打分和模拟面试首轮分别传入最多 1500 字职责、1500 字要求及独立的官网链接。
