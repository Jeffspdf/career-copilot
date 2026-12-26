# CareerCopilot — 个人求职与模拟面试 Agent 系统

一个日常真正可用、同时完整落地现代 AI Agent 工程栈的全栈个人项目。涵盖 **Workflow（LangGraph）、ReAct、Skills、MCP（Model Context Protocol）、混合检索 RAG、长短期 Memory、经典机器学习协同、Human-in-the-Loop 人工审批门禁、全链路可观测性**。

## 核心架构一览

| 概念 / 面试考点 | 项目落地点 | 说明 |
| :--- | :--- | :--- |
| **Workflow** | `backend/agent/graph.py` | 基于 LangGraph `StateGraph` 编排确定性主流程：`Router → Load Skill → RAG → ReAct & MCP → Approval Gate → Memory → Finalize`。 |
| **ReAct** | `backend/agent/graph.py` | 在核心推理节点内根据观察自主决策调用 MCP 工具、查知识库或追问，带最大步数上限防死循环。 |
| **Skills** | `backend/skills/*/SKILL.md` | 将 `jd-analyzer`、`mock-interviewer`、`app-tracker` 独立为可插拔 Markdown + YAML 技能包，按意图动态加载。 |
| **MCP** | `backend/mcp_server/server.py` & `client.py` | 基于官方 `mcp` Python SDK 实现标准 stdio MCP Server/Client，注册 7 个真实工具（公开招聘页抓取 + Edge/Chrome 动态渲染降级、公开校招源拉取、GitHub 仓库读取、ML 匹配打分、SQLite 投递读写、`.ics` 日程导出）。 |
| **RAG** | `backend/rag_memory/rag.py` | BM25 关键词 + TF-IDF 余弦相似度 RRF 混合检索，支持中英文分词与原文段落级溯源。 |
| **Memory** | `backend/storage/db.py` + LangGraph Checkpointer | 短期记忆持久化会话状态与审批断点；长期记忆自动记录模拟面试中的薄弱知识点，跨会话复测。 |
| **LLM + 经典 ML** | `backend/ml/matcher.py` | 使用 `scikit-learn` 实现简历-JD 量化匹配打分（0–100 分 + 已命中/缺失技能归因），作为 MCP 工具与大模型推理协同。 |
| **安全与可观测** | `approval_gate` + 前端右侧透视面板 | 所有写操作（写投递库、导出日程）经 LangGraph `interrupt()` 暂停待人工审批；SSE 实时推送节点耗时、Skill、MCP 参数、RAG 引用、Token 与估算成本。 |

## 快速启动

### 1. 启动后端（端口 8000）
```powershell
cd career-copilot
.\.venv\Scripts\python.exe -m backend.run
```

### 2. 启动前端（端口 5173）
```powershell
cd career-copilot\frontend
npm run dev
```
打开浏览器访问 `http://127.0.0.1:5173`。

### 3. 配置模型或体验离线演示模式
- 点击顶部导航 **「模型设置」**：
  - 填入任意 OpenAI 兼容接口（DeepSeek / 火山方舟 / 通义千问 / OpenAI）的 Base URL、API Key 与 Model，密钥仅存于本地 `.env`。
  - 若暂未填 Key，可开启 **「离线演示模式（Demo Mode）」**，依然真实跑通完整的 LangGraph Workflow、Skills 加载、MCP Server/Client、混合检索 RAG、经典 ML 打分、人工审批断点与长期记忆落库。

### 4. 运行自动化测试
```powershell
cd career-copilot
.\.venv\Scripts\pytest -v
```
