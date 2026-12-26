import json
import os
import re
import stat
import tokenize
from collections import Counter, defaultdict, deque
from io import StringIO
from itertools import islice
from pathlib import Path
from typing import Any

MAX_FILES = 250
MAX_BYTES = 64 * 1024
MAX_ENTRIES = 20000
SKIP = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target",
    "out", ".idea", ".vscode", ".pytest_cache", ".next", "vendor",
    ".ssh", ".aws", ".gnupg", ".azure", ".kube", ".docker", ".config", ".git-credentials",
    "windows", "program files", "program files (x86)", "programdata",
    "system volume information", "$recycle.bin",
}
SENSITIVE = re.compile(
    r"^\.env|^id_(?:rsa|dsa|ecdsa|ed25519)|secret|credential|password|private[._-]?key|"
    r"api[._-]?key|access[._-]?token|service[._-]?account|^\.netrc|^\.npmrc|^\.pypirc|^\.pgpass|"
    r"\.(?:pem|key|p12|pfx|jks|keystore|kdbx|crt|cer|der|gpg)(?:\.|$)", re.I)
TYPES = {
    ".py": "Python", ".java": "Java", ".kt": "Kotlin", ".go": "Go",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript", ".jsx": "JavaScript",
    ".mjs": "JavaScript", ".vue": "Vue", ".cpp": "C++", ".cc": "C++", ".hpp": "C++",
    ".cxx": "C++", ".c": "C", ".h": "C/C++", ".rs": "Rust", ".cs": "C#",
    ".sql": "SQL", ".xml": "XML", ".yml": "YAML", ".yaml": "YAML", ".toml": "TOML",
    ".properties": "Properties", ".gradle": "Gradle", ".kts": "Kotlin",
}
SPECIAL = {"requirements.txt": "pip", "go.mod": "Go Modules", "dockerfile": "Dockerfile",
           "nginx.conf": "Nginx", "package.json": "JSON", "tsconfig.json": "JSON"}
MANIFEST = re.compile(
    r"pom\.xml|build\.gradle(?:\.kts)?|requirements\.txt|pyproject\.toml|package\.json|go\.mod|"
    r"(?:docker-)?compose.*\.ya?ml|dockerfile|nginx\.conf|application.*\.(?:ya?ml|properties)")


def _excluded(name):
    return name.casefold() in SKIP or SENSITIVE.search(name) or any(c in name for c in "\r\n\t")


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _root(repo_path):
    if not isinstance(repo_path, str) or not repo_path.strip() or repo_path.replace("\\", "/").startswith("//"):
        raise ValueError
    path = Path(os.path.abspath(Path(repo_path).expanduser()))
    if not path.name or any(_excluded(part) for part in path.parts):
        raise ValueError
    if os.name == "nt":
        from ctypes import windll
        if path.drive.startswith("\\\\") or windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError
    elif path.parts[1] in {"etc", "proc", "sys", "dev", "boot", "usr", "bin", "sbin",
                           "lib", "lib64", "run", "root", "System", "Library", "private"}:
        raise ValueError
    for parent in [*reversed(path.parents), path]:
        info = parent.lstat()
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError
    root = path.resolve(strict=True)
    if (not root.name or root in (Path.home(), Path.home().parent)
            or any(_excluded(part) for part in root.parts)):
        raise ValueError
    return root


def _files(root):
    pending = deque([root])
    remaining = MAX_ENTRIES
    reads = 0
    while pending and remaining:
        directory = pending.popleft()
        try:
            with os.scandir(directory) as entries:
                batch = list(islice(entries, remaining))
        except OSError:
            if directory == root:
                raise
            continue
        remaining -= len(batch)
        for entry in sorted(batch, key=lambda e: (not MANIFEST.fullmatch(e.name.lower()), e.name)):
            name = entry.name.lower()
            if _excluded(name) or name == ".tmp_pytest":
                continue
            path = Path(entry.path)
            try:
                info = entry.stat(follow_symlinks=False)
                if _linked(info):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                    continue
                kind = SPECIAL.get(name) or TYPES.get(path.suffix.lower())
                if (not kind or not stat.S_ISREG(info.st_mode) or name.endswith(".min.js")
                        or not 0 < info.st_size <= MAX_BYTES):
                    continue
                info = path.lstat()
                if _linked(info) or info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
                    continue
                if reads >= MAX_FILES:
                    return
                reads += 1
                with path.open("rb") as source:
                    data = source.read(MAX_BYTES)
                if b"\x00" not in data:
                    yield path.relative_to(root).as_posix(), kind, data.decode("utf-8-sig")
            except (OSError, UnicodeDecodeError):
                continue


STACK = {
    "Spring Boot": r"spring-boot|org\.springframework\.boot|@SpringBootApplication",
    "MyBatis": r"\bmybatis|org\.apache\.ibatis|com\.baomidou\.mybatisplus",
    "FastAPI": r"\bfastapi\b", "LangGraph": r"\blanggraph\b", "LangChain": r"\blangchain\b",
    "Django": r"\bdjango\b", "Flask": r"\bflask\b", "Gin": r"gin-gonic/gin\b",
    "React": r"(?<![-\w])react(?:-dom)?\b", "Vue": r"\bvue\b",
    "MySQL": r"\bmysql2?\b|\bpymysql\b|ENGINE\s*=\s*InnoDB",
    "SQLite": r"\bsqlite3?\b", "PostgreSQL": r"\b(?:postgres(?:ql)?|psycopg2?|pgx)\b",
    "Redis": r"\b(?:redis|jedis|redisson|ioredis|redisTemplate|stringRedisTemplate)\b",
    "Kafka": r"\bkafka\b|@KafkaListener|KafkaTemplate",
    "RabbitMQ": r"rabbitmq|spring-boot-starter-amqp|@RabbitListener|RabbitTemplate",
    "Nginx": r"\bnginx\b", "MCP": r"\bmcp\b|@modelcontextprotocol/",
}
SIGNALS = {
    "缓存": r"@Cache(?:able|Evict|Put)|\blru_cache\b|RedisTemplate|\.setex\(|\bcache\.(?:get|set)\(",
    "事务": r"@Transactional|\b(?:begin transaction|start transaction|rollback|commit)\b|\.begin_tx\(|\.BeginTx\(",
    "并发与锁": r"\b(?:synchronized|ReentrantLock|AtomicInteger|ThreadPool\w*|R?Lock|Semaphore|WaitGroup|"
              r"Mutex|CompletableFuture)\b|asyncio\.(?:gather|create_task)|for update\b",
    "消息队列": r"@(?:Kafka|Rabbit)Listener|KafkaTemplate|RabbitTemplate|\.basic_publish\(",
    "鉴权": r"\b(?:jwt|jsonwebtoken|OAuth2\w*|SecurityFilterChain|HTTPBearer|login_required)\b|@PreAuthorize",
    "索引": r"\bcreate\s+(?:unique\s+)?index\b|\b(?:unique\s+)?(?:key|index)\s+[\w\x60]+\s*\(",
    "分库分表": r"shardingsphere|sharding-jdbc|partition\s+by\s+(?:hash|range|list)",
    "单元测试": r"@Test\b|\b(?:pytest|unittest)\b|func Test\w+\(|\b(?:it|test|describe)\s*\(",
    "可观测与日志": r"\b(?:logging|logger|slf4j|opentelemetry|prometheus|micrometer)\b|\blog\.(?:info|error|warn)\(",
    "Agent": r"\b(?:StateGraph|create_react_agent|create_agent|AgentExecutor|bind_tools)\b",
    "RAG": r"\b(?:HybridRAG|BM25Okapi|as_retriever|RetrievalQA|similarity_search)\b",
    "MCP": r"\b(?:FastMCP|MCPServer|stdio_client|MCPClient)\b|@server\.tool\(",
}
STACK = {name: re.compile(pattern, re.I) for name, pattern in STACK.items()}
SIGNALS = {name: re.compile(pattern, re.I) for name, pattern in SIGNALS.items()}
ROLES = {
    "入口": r"@SpringBootApplication|\bfunc main\(|\bFastAPI\(|\bstatic void main\(|\bcreateRoot\(|\bif __name__\s*==",
    "路由 / Controller": r"@(?:RestController|Controller|RequestMapping|GetMapping|PostMapping)\b|"
                       r"@(?:app|router)\.(?:get|post|put|delete|patch)\(|\bAPIRouter\(|\.\s*(?:GET|POST)\(",
    "Service": r"@Service\b", "Entity / Schema": r"@Entity\b|\(BaseModel\)|\bCREATE TABLE\b",
}
IMPORTS = re.compile(
    r"""(?m)^[ \t]*(?:from\s+[\w.]+|import\s+[^;\n]+|(?:\w+\s+)?"(?:github\.com|gorm\.io)/[^"]+")"""
    r"""|(?:from\s+|require\()["'][\w@./-]+["']|@(?:SpringBootApplication|KafkaListener|RabbitListener)\b"""
    r"""|\b(?:StringRedisTemplate|RedisTemplate|KafkaTemplate|RabbitTemplate|FastAPI)\s*[<(]""")


def _record(path, kind, text, stacks, signals, roles):
    name = Path(path).name.lower()
    stem = Path(path).stem.lower()
    manifest = MANIFEST.fullmatch(name)
    if kind == "Python":
        try:
            tokens = tokenize.generate_tokens(StringIO(text).readline)
            text = tokenize.untokenize(t for t in tokens if t.type not in (tokenize.STRING, tokenize.COMMENT))
        except (tokenize.TokenError, IndentationError, SyntaxError):
            return
    if kind == "JSON":
        try:
            package = json.loads(text)
        except (ValueError, RecursionError):
            return
        if not isinstance(package, dict) or name != "package.json":
            return
        deps = text = "\n".join(key for section in ("dependencies", "devDependencies", "peerDependencies")
                                if isinstance(package.get(section), dict) for key in package[section])
    elif kind in {"XML", "TOML", "YAML", "Properties", "Gradle", "pip", "Go Modules",
                  "Dockerfile", "Nginx", "SQL"} or manifest:
        deps = text = re.sub(r"(?m)^[ \t]*(?:#|//|--).*|(?s:<!--.*?-->)", "", text)
    else:
        if kind != "Python":
            text = re.sub(r"(?m)^[ \t]*//.*|(?s:/\*.*?\*/)", "", text)
        deps = "\n".join(IMPORTS.findall(text))
    if name == "dockerfile" or re.fullmatch(r"(?:docker-)?compose.*\.ya?ml", name):
        stacks["Docker"].append(path)
    for tech, pattern in STACK.items():
        if pattern.search(deps) or (tech == "Nginx" and name == "nginx.conf"):
            stacks[tech].append(path)
    for signal, pattern in SIGNALS.items():
        if signal == "索引" and kind not in {"SQL", "XML"}:
            continue
        if pattern.search(text):
            signals[signal].append(path)
    if manifest:
        roles["依赖与配置"].append(path)
    if stem in {"main", "app", "server", "run", "index"} or stem.endswith("application"):
        roles["入口"].append(path)
    for role, pattern in ROLES.items():
        if (re.search(pattern, text, re.I if kind == "SQL" else 0)
                or (role == "路由 / Controller" and stem.endswith(("controller", "routes", "router")))
                or (role == "Service" and stem.endswith(("service", "services", "serviceimpl")))
                or (role == "Entity / Schema" and (kind == "SQL" or stem.endswith(
                    ("entity", "schema", "schemas", "models")) or "/entity/" in path.lower()))):
            if path not in roles[role]:
                roles[role].append(path)


TOPICS = {
    "Spring Boot": ("启动时哪些 Bean 会被装配？如果同一接口出现两个实现，如何定位实际注入项？",
                    "从启动类的扫描范围追到构造参数，核对条件装配、限定符和激活的配置。"),
    "MyBatis": ("选一次查询，参数如何绑定到 SQL？如何验证分页后没有引入 N+1 查询？",
                "对照 Mapper、结果映射与 SQL 日志，比较一次请求发出的语句数。"),
    "事务": ("哪一步失败必须整体回滚？内部调用或捕获异常后，回滚还能生效吗？",
             "标明事务起止和异常传播路径，用第二次写入失败的用例核对最终状态。"),
    "并发与锁": ("两个请求同时修改同一状态，哪一步可能丢更新？扩到多进程后保护还有效吗？",
                 "列出读写交错顺序和临界区，说明锁的作用域、持有时长与冲突重试上限。"),
    "Redis": ("如果用 Redis 缓存这条链路，提交后删键失败会怎样？热点键同时过期呢？",
              "先核对实际用途，再画出读写时序，比较失效重试、TTL 抖动与回源限流。"),
    "缓存": ("缓存键漏掉一个业务维度会返回谁的数据？如何避免旧值在失效后回填？",
             "列出键的组成和更新顺序，用两个读者和一个写者复现乱序，再比较版本校验与短 TTL。"),
    "MySQL": ("并发更新同一行时 MySQL 会锁住什么范围？调整隔离级别会改变什么？",
              "给出真实查询条件和索引，按两条事务时间线解释锁等待，并用执行计划验证扫描范围。"),
    "索引": ("这组索引能否同时支持过滤和排序？如果调换列顺序，哪类查询先变慢？",
             "选取具体谓词，比较选择性、扫描行数、回表与写放大，说明如何验证执行计划。"),
    "分库分表": ("按当前分片规则，热点数据会集中在哪里？扩容时如何校验迁移完整性？",
                 "从路由键分布出发，说明双读校验、增量追平和切换条件。"),
    "SQLite": ("SQLite 有长时间写事务时，另一个请求会在哪里等待？怎样缩短阻塞？",
               "核对连接生命周期和提交点，区分读写与写写冲突，设计双连接回归测试。"),
    "PostgreSQL": ("长事务会怎样影响行版本回收？如何判断慢查询来自锁等待还是扫描？",
                   "结合事务时长、活动会话和执行计划，分别给出处理办法。"),
    "Kafka": ("Kafka 消费完成但提交位点前宕机，重启后如何避免重复副作用？",
              "标出分区键、提交时机和去重依据，再追问再均衡期间的顺序保证。"),
    "RabbitMQ": ("RabbitMQ 消费者写入后未确认就断开，重投如何处理？毒消息如何隔离？",
                 "区分发布确认与消费确认，说明去重记录、重试次数和死信路径。"),
    "消息队列": ("生产速度持续高于消费速度，怎么区分热点分区和下游变慢？",
                 "按时间对齐积压、消费耗时和错误率，给出限流与扩容的触发条件。"),
    "鉴权": ("身份校验通过后，如何证明当前用户有权操作这条资源？",
             "沿身份解析、权限判断和数据过滤逐层核查，用跨用户访问构造反例。"),
    "FastAPI": ("FastAPI 的异步路由中哪一步可能阻塞事件循环？客户端断开后谁释放资源？",
                "追踪依赖注入与同步调用，区分线程池和异步等待，用并发请求验证取消行为。"),
    "Gin": ("Gin 中间件提前返回时，后续处理器还会执行吗？上下文能否跨协程复用？",
            "核对中间件顺序、Abort 和返回路径，解释请求结束后的对象生命周期。"),
    "React": ("React 页面连续发出两次请求，旧响应最后到达时如何避免覆盖新状态？",
              "跟踪状态归属、闭包与清理函数，用延迟反转验证请求取消或序号校验。"),
    "Vue": ("Vue 的响应式状态在哪里被修改？解构或异步更新时视图为何可能滞后？",
            "沿依赖收集、触发更新和渲染队列定位，给出快速切换数据的测试。"),
    "Docker": ("本地能启动而容器中失败，先核对哪些运行条件？依赖进程启动就能接流量吗？",
               "对照构建上下文、网络地址与挂载，区分进程存活和服务就绪。"),
    "Nginx": ("Nginx 转发后上游收到的路径会变吗？慢响应会在哪一层超时？",
              "用一条请求核对 location、转发路径与超时配置，比较上下游日志。"),
    "LangGraph": ("LangGraph 节点执行完但状态尚未保存时中断，恢复后哪些动作可能重复？",
                  "沿状态边界说明检查点、线程标识与副作用去重，设计中断再恢复的验证。"),
    "Agent": ("Agent 连续选择同一工具时怎样停止？怎样区别可重试错误和需要人工处理的错误？",
              "从工具选择追到状态更新，核对步数预算、错误分支和终止条件。"),
    "RAG": ("RAG 返回的片段相关却无法回答问题，怎样定位切分、召回或排序的问题？",
            "固定带证据的问题集，观察各阶段候选和来源，分别比较召回率与答案引用正确性。"),
    "MCP": ("MCP 工具调用超时后，客户端如何判断操作是否已经生效？",
            "对照参数契约与结构化返回，区分只读调用和有副作用的调用，再确定重试策略。"),
    "单元测试": ("删除哪条断言会让真实回归逃过测试？如何稳定复现一个边界故障？",
                 "选定被保护的不变量，控制外部依赖，检验失败后状态和返回值。"),
    "可观测与日志": ("用户反馈偶发慢请求，现有记录能把耗时定位到哪一步？",
                     "串联请求标识和阶段耗时，提出需要补充的分位数、错误分类与脱敏字段。"),
}

GENERAL = [
    ("架构设计", "为什么把这项职责放在这里？如果拆成独立服务，哪项约束最先改变？",
     "画出依赖方向和状态归属，再比较进程内调用与远程调用的成本。"),
    ("核心链路", "选一条真实输入，从进入系统到输出依次经过哪些步骤？在哪里第一次改变状态？",
     "用一组具体参数跟踪调用顺序，逐步列出中间结果和可见副作用。"),
    ("故障恢复", "执行到一半失败，调用方能观察到什么？重试是否安全？",
     "分别分析执行前、执行中和结果返回后中断的场景，给出恢复依据。"),
    ("接口契约", "缺字段、空值和错误类型分别在哪里被拒绝？新增字段如何兼容旧调用方？",
     "从输入类型追到校验分支，举一个向后兼容和一个破坏兼容的改动。"),
    ("数据建模", "哪些字段必须保持一致？如果同时出现两份不同的值，以哪份为准？",
     "列出数据来源、派生关系和校验点，用冲突样例说明取舍。"),
    ("容量评估", "输入规模扩大十倍时，哪个循环或调用会先成为瓶颈？",
     "拆分计算、存储与等待成本，给出可复现的基准和判定条件。"),
    ("并发边界", "如果两个调用交错执行，哪些数据会被共享？如何验证结果可重复？",
     "区分局部变量和共享资源，构造固定交错顺序并比较串行结果。"),
    ("稳定性", "最慢的一步长期不返回时，如何防止拖垮其余调用？",
     "给调用链分配时间预算，说明取消、隔离和释放资源的顺序。"),
    ("测试设计", "只能保留一个回归用例时，选哪个业务不变量？为什么？",
     "选取容易出错的分支，给出输入、预期输出和失败时必须保留的状态。"),
    ("依赖管理", "升级一个直接依赖前，怎样判断哪些行为可能发生变化？",
     "找出使用位置，固定代表性输入，在升级前后对比输出和异常。"),
    ("资源管理", "峰值期间哪些对象会一直驻留？异常退出时谁负责清理？",
     "按创建、持有、释放列出生命周期，比较正常路径和提前返回路径。"),
    ("边界条件", "空输入、重复输入和超大输入中，哪一种破坏性最大？",
     "选取边界值跟踪实际分支，说明如何限制资源消耗并保持错误可诊断。"),
    ("定位问题", "结果偶尔与预期不符，如何在不记录原始业务内容的情况下复现？",
     "选择可关联的阶段标识和摘要，逐步缩小首次出现偏差的位置。"),
    ("模块演进", "如果需要支持第二种实现，哪个变化点值得抽象？",
     "对比两种实现的输入输出与失败语义，明确最小公共接口。"),
    ("发布回滚", "怎样验证新旧版本可以短时间共存？出现错误如何退回？",
     "先检查数据与接口兼容性，再给出小流量观察指标和停止条件。"),
    ("效果验证", "如何证明一次改动确实改善体验，而非测试负载不同？",
     "固定数据和环境，分别比较延迟分布、错误率和资源消耗，说明样本局限。"),
]


STAR = {
    "事务": ("界定多步写入的原子性边界", "回滚条件与异常传播", "异常场景数据一致性"),
    "并发与锁": ("控制共享状态的并发访问", "临界区划分与竞争处理", "并发负载下的等待时间"),
    "缓存": ("平衡缓存命中率与数据时效", "缓存键设计与失效时机", "命中率和回源量"),
    "索引": ("降低目标查询的扫描成本", "查询条件与索引列顺序", "同数据量下的查询耗时"),
    "鉴权": ("落实资源访问边界", "身份校验与权限判断", "越权用例验证结果"),
    "FastAPI": ("明确请求处理边界", "参数校验与异常返回", "接口回归结果"),
    "Spring Boot": ("明确服务职责", "组件装配与依赖关系", "业务链路验收结果"),
    "React": ("保持页面状态与数据一致", "状态归属与更新时机", "交互回归结果"),
    "Agent": ("控制工具调用流程", "状态流转与终止条件", "任务完成率"),
    "RAG": ("提升检索相关性", "文档切分与候选排序", "固定问题集上的召回率"),
    "MCP": ("统一工具调用契约", "参数约束与错误处理", "调用成功率"),
}


def _refs(paths):
    return "、".join(f"`{p}`" for p in dict.fromkeys(paths))


def _report(name, files, languages, stacks, signals, roles, focus):
    def source_rank(path):
        return (bool(re.search(r"(^|/)(tests?/|test_)", path)),
                path in roles.get("依赖与配置", []) or ".config." in path)

    for paths in [*stacks.values(), *signals.values()]:
        paths.sort(key=source_rank)
    tree = defaultdict(set)
    for path in files:
        parts = path.split("/")
        if len(parts) > 1:
            tree[parts[0]].add(parts[1] + ("/" if len(parts) > 2 else ""))
    lines = [f"# {name} 项目深挖与面试题", "", "## 项目概览与模块树",
             f"扫描 {len(files)} 个文件。" + "、".join(f"{k} × {v}" for k, v in languages.items()),
             "", "```text", f"{name}/"]
    for module, children in sorted(tree.items()):
        lines.append(f"  {module}/")
        lines.extend(f"    {child}" for child in sorted(children))
    lines.extend(f"  {p}" for p in files if "/" not in p)
    lines.append("```")
    for heading, mapping in [("技术栈与中间件", stacks), ("关键文件", roles), ("工程信号", signals)]:
        lines.extend(["", f"## {heading}"])
        lines.extend(f"- {tag}：{_refs(paths[:4])}" for tag, paths in mapping.items() if paths)
        if not any(mapping.values()):
            lines.append("扫描范围内未发现明确证据。")

    evidence = stacks | signals
    keywords = re.findall(r"[a-z0-9+#]+|[\u4e00-\u9fff]+", focus[:120].casefold())
    if "ai" in keywords:
        keywords.extend(["agent", "rag", "mcp", "langgraph"])
    keywords.extend(re.findall(r"(?=([\u4e00-\u9fff]{2}))", focus[:120]))

    def priority(tag):
        label = tag.casefold()
        return any(word in label or label in word for word in keywords)

    topics = [tag for tag in TOPICS if tag in evidence]
    topics.sort(key=priority, reverse=True)
    primary = list(dict.fromkeys(p for role in ("路由 / Controller", "Service", "入口", "Entity / Schema")
                                 for p in roles.get(role, [])))
    anchors = primary or list(files)
    stories = [tag for tag in topics if tag in STAR]
    stories.sort(key=lambda tag: (not priority(tag), source_rank(evidence[tag][0])))
    lines.extend(["", "## STAR 简历改写骨架", ""])
    for i, default in enumerate([
        ("理清核心流程", "模块分工与接口取舍", "交付效果"),
        ("解决瓶颈", "耗时定位与方案对比", "同负载下的耗时变化"),
        ("降低失败风险", "复现步骤与回归验证", "故障或回归数据"),
    ]):
        if i < len(stories):
            tech = stories[i]
            anchor = evidence[tech][0]
            goal, action, metric = STAR[tech]
        else:
            anchor = anchors[i % len(anchors)]
            tech = next((t for t, paths in evidence.items() if anchor in paths), files[anchor])
            goal, action, metric = default
        lines.append(f"{i+1}. **S** 针对 {name} 的[真实业务场景]，**T** 负责{goal}。"
                     f"**A** 围绕 `{anchor}`（{tech}）的{action}，完成[本人实际改动]。"
                     f"**R** {metric}：[请填入真实指标]。")

    questions = []
    for tag in topics:
        paths = evidence[tag]
        related = next((p for p in anchors if p not in paths), paths[0])
        question, hint = TOPICS[tag]
        questions.append((tag, f"从 `{paths[0]}` 看，{question}", hint, [*paths[:2], related]))
    general = []
    for i, (tag, question, hint) in enumerate(GENERAL):
        path = anchors[i % len(anchors)]
        related = anchors[(i + 1) % len(anchors)]
        tech = next((tag for tag, paths in evidence.items() if path in paths), files[path])
        general.append((tag, f"结合 `{path}`（{tech}），{question}", hint, [path, related]))
    selected = general[:3] + questions[:15] + general[3:]
    selected.sort(key=lambda q: (priority(q[0]), priority(Path(q[3][0]).stem)), reverse=True)
    lines.extend(["", "## 面试连环追问"])
    if focus.strip():
        lines.append("侧重方向：" + " ".join(focus.split())[:120])
    for i, (tag, question, hint, paths) in enumerate(selected[:18], 1):
        lines.extend(["", f"### {i}. {question}", f"- 考察点：{tag}",
                      f"- 建议结合：{_refs(paths)}", f"- 答题思路：{hint}"])
    return sorted(tree), "\n".join(lines) + "\n"


def inspect_local_repo(repo_path: str, focus: str = "") -> dict[str, Any]:
    """只读识别本地项目的技术证据，生成简历骨架和面试追问。"""
    files = {}
    stacks, signals, roles = defaultdict(list), defaultdict(list), defaultdict(list)
    try:
        root = _root(repo_path)
        for path, kind, text in _files(root):
            files[path] = kind
            _record(path, kind, text, stacks, signals, roles)
    except (OSError, ValueError, RuntimeError):
        return {"status": "error", "reason": "请提供存在且允许读取的本地项目目录"}
    if not files:
        return {"status": "error", "reason": "未找到可安全读取的源码或配置文件"}
    languages = dict(Counter(files.values()).most_common())
    modules, report = _report(root.name, files, languages, stacks, signals, roles, focus)
    return dict(status="ok", repo_name=root.name, repo_path=str(root), total_files_scanned=len(files),
                languages=languages, frameworks=list(stacks), modules=modules,
                key_files=list(dict.fromkeys(p for paths in roles.values() for p in paths)),
                engineering_signals=dict(signals), markdown_report=report)
