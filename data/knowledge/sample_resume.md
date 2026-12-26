# 个人简历（示例，可在「知识库」页面替换为你的真实简历）

## 基本信息
- 学历：本科在读 · 计算机科学与技术专业（大三 / 研一）
- 求职意向：AI 全栈开发实习生 / Agent 应用研发实习生
- 核心技术栈：Python、TypeScript / React、FastAPI、LangChain / LangGraph、SQLite、Git、Docker 基础

## 核心项目经历

### 1. CareerCopilot — 个人求职与模拟面试 Agent 系统
- **项目背景**：为解决校招期间 JD 筛选低效、简历针对性不足、模拟面试缺乏记忆复盘的问题，独立开发本地全栈 AI Agent 应用。
- **核心架构**：
  - 使用 **LangGraph** 编排确定性 Workflow 与 ReAct 工具调用循环，实现意图路由、动态 Skills 加载与写操作人机审批断点（Human-in-the-Loop）。
  - 基于官方 **MCP（Model Context Protocol）** SDK 实现标准 MCP Server/Client，接入公开网页抓取（HTTP + 无头浏览器动态渲染降级）、GitHub 仓库读取、SQLite 投递管理与 `.ics` 日程导出。
  - 构建 **混合检索 RAG**（BM25 关键词 + 向量语义检索），支持原文段落级溯源防幻觉；结合 SQLite 实现会话短期记忆与用户薄弱点长期记忆。
  - 引入 **经典机器学习**（TF-IDF + 技能特征加权打分模型）量化评估简历与 JD 匹配度，并与大模型推理协同输出改写建议。
  - 设计全链路可观测性面板，实时追踪节点耗时、工具入参出参、RAG 命中原文与 Token 成本。

### 2. 校园二手交易小程序后端（课程/个人项目）
- 使用 Python + FastAPI + SQLite 实现商品发布、关键词搜索、订单状态流转与基础鉴权接口。
- 通过索引优化与分页查询，将列表接口平均响应时间从 180ms 降至 35ms。

## 技能清单
- **编程语言**：熟练 Python、熟悉 JavaScript/TypeScript、了解 C++ / Go 基础
- **AI 与数据**：熟悉 Prompt Engineering、RAG、Agent（ReAct / Workflow / MCP / Memory）、了解 scikit-learn 常用分类与回归算法
- **工程基础**：熟悉 REST API、SSE 流式通信、SQLite/MySQL、Git 协作与单元测试
