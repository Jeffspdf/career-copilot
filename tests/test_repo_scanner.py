import json
import re
from pathlib import Path

import pytest

from backend.mcp_server.client import connect_mcp
from backend.mcp_server.repo_scanner import inspect_local_repo


def write(root, path, content):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, encoding="utf-8")


@pytest.fixture
def mall(tmp_path):
    root = tmp_path / "learning-mall"
    write(root, "pom.xml", """<project><dependencies>
        <dependency><artifactId>spring-boot-starter-web</artifactId></dependency>
        <dependency><artifactId>mybatis-spring-boot-starter</artifactId></dependency>
        <dependency><artifactId>mysql-connector-j</artifactId></dependency>
        <dependency><artifactId>spring-boot-starter-data-redis</artifactId></dependency>
        </dependencies></project>""")
    write(root, "src/MallApplication.java", "@SpringBootApplication class MallApplication {}")
    write(root, "src/OrderController.java", "@RestController class OrderController {}")
    write(root, "src/OrderService.java", """@Service class OrderService {
        @Transactional public synchronized void submit() {}
        @Cacheable("orders") public Order find(long id) { return mapper.find(id); }
    }""")
    write(root, "db/orders.sql", "CREATE INDEX idx_user ON orders(user_id);")
    for path in [".env", ".env.dev.py", "id_rsa.json", "secret.yaml", "db.CREDENTIALS.json",
                 "client.pem", "client.key", "client.p12", "node_modules/package.json",
                 ".venv/entry.py", ".git/config.py", ".ssh/key.py", "target/test.py"]:
        write(root, path, "import fastapi\nAPI_KEY=sk-mall-test-only")
    write(root, "binary.py", "import fastapi\x00")
    write(root, "big.py", "import fastapi\n" + " " * 65536)
    return root


def test_mall_evidence_and_read_boundaries(mall, monkeypatch):
    before = {p: p.read_bytes() for p in mall.rglob("*") if p.is_file()}
    opened = []
    original = Path.open

    def track(path, *args, **kwargs):
        if path.is_relative_to(mall):
            opened.append(path.relative_to(mall).as_posix())
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", track)
        result = inspect_local_repo(str(mall), "Redis")
    assert result["status"] == "ok" and result["total_files_scanned"] == 5
    assert result["languages"] == {"Java": 3, "SQL": 1, "XML": 1}
    assert set(result["frameworks"]) == {"Spring Boot", "MyBatis", "MySQL", "Redis"}
    assert result["modules"] == ["db", "src"]
    assert set(opened) == {"pom.xml", "src/MallApplication.java", "src/OrderController.java",
                           "src/OrderService.java", "db/orders.sql", "binary.py"}
    assert set(result["key_files"]) == set(opened) - {"binary.py"}
    assert before == {p: p.read_bytes() for p in mall.rglob("*") if p.is_file()}
    for signal in ("缓存", "事务", "并发与锁"):
        assert result["engineering_signals"][signal] == ["src/OrderService.java"]
    assert result["engineering_signals"]["索引"] == ["db/orders.sql"]
    report = result["markdown_report"]
    assert "sk-mall-test-only" not in json.dumps(result) and ".env" not in report
    assert report.count("[请填入真实指标]") == 3
    questions = re.split(r"^### \d+\. ", report, flags=re.M)[1:]
    assert 16 <= len(questions) <= 20 and "Redis" in questions[0]
    for question in questions:
        assert "考察点" in question and "答题思路" in question
        assert any(p in question for p in result["key_files"])


def test_forbidden_and_missing_paths(mall):
    for path in ["", str(mall.anchor), str(mall / "missing"), str(mall / "pom.xml"),
                 str(mall / ".ssh"), r"\\example.invalid\share", "https://example.invalid"]:
        result = inspect_local_repo(path)
        assert set(result) == {"status", "reason"} and result["status"] == "error"
        assert "example.invalid" not in result["reason"]
    for name in ("Windows", "Program Files", ".aws", ".gnupg", "node_modules"):
        write(mall, f"{name}/src/main.py", "import fastapi")
        assert inspect_local_repo(str(mall / name / "src"))["status"] == "error"


def test_scan_limit_and_hard_links(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    write(tmp_path, ".env", "import fastapi")
    (root / "alias.py").hardlink_to(tmp_path / ".env")
    for i in range(255):
        write(root, f"mod{i}.py", "x = 1")
    result = inspect_local_repo(str(root))
    assert result["total_files_scanned"] == 250
    assert result["frameworks"] == []


def test_multi_stack(tmp_path):
    write(tmp_path, "api/main.py", "from fastapi import FastAPI\napp = FastAPI()\nimport sqlite3")
    write(tmp_path, "api/pyproject.toml", '[project]\ndependencies = ["langgraph>=0.2"]')
    write(tmp_path, "web/package.json", '{"description":"mysql demo","dependencies":{"react":"19","vue":"3"}}')
    write(tmp_path, "web/index.tsx", "import React from 'react'")
    write(tmp_path, "worker/go.mod", "require github.com/gin-gonic/gin v1.9.1")
    write(tmp_path, "worker/main.go", "package main\nfunc main() { var mu sync.Mutex }")
    write(tmp_path, "native/core.cpp", "int main() {}")
    write(tmp_path, "docker-compose.dev.yml", "services:\n  queue:\n    image: rabbitmq:3")
    write(tmp_path, "Dockerfile", "FROM nginx:alpine")
    write(tmp_path, "build.gradle", "implementation 'org.springframework.kafka:spring-kafka'")
    write(tmp_path, "sample.py", '# import redis\nnote = "import django"\nfor key in (1, 2): pass')
    result = inspect_local_repo(str(tmp_path))
    assert set(result["frameworks"]) == {
        "FastAPI", "LangGraph", "SQLite", "React", "Vue", "Gin", "Docker", "Nginx", "RabbitMQ", "Kafka"}
    assert {"Go", "C++", "Python", "TypeScript"} <= result["languages"].keys()
    assert "worker/main.go" in result["engineering_signals"]["并发与锁"]
    assert "索引" not in result["engineering_signals"]


def test_import_local_repo(client, workspace, mall):
    url = "/api/knowledge/import-local-repo"
    body = {"repo_path": str(mall), "focus": "Redis"}
    knowledge = workspace / "data" / "knowledge" / "repo_learning-mall_面经.md"
    assert client.post(url, json={"repo_path": str(mall / "missing")}).status_code == 400
    for extra in [{"overwrite": "yes"}, {"overwrite": 1}, {"save_to_knowledge": "false"}, {"category": "bad"}]:
        assert client.post(url, json=body | extra).status_code == 422
    assert client.post(url, json=body | {"filename": "../outside.md"}).status_code == 400
    preview = client.post(url, json=body | {"save_to_knowledge": False}).json()
    assert preview["item"] is None and not knowledge.exists()
    response = client.post(url, json=body)
    assert response.status_code == 200
    saved = response.json()
    assert saved["analysis"] == preview["analysis"]
    assert saved["item"]["filename"] == knowledge.name and saved["item"]["category"] == "notes"
    assert knowledge.read_text(encoding="utf-8") == saved["analysis"]["markdown_report"]
    hit = client.app.state.rag.retrieve("learning-mall Redis 热点键同时过期")[0]
    assert hit["source"] == knowledge.name and "答题思路" in hit["snippet"]
    update = body | {"focus": "事务", "category": "resume"}
    assert client.post(url, json=update).status_code == 409
    assert knowledge.read_text(encoding="utf-8") == saved["analysis"]["markdown_report"]
    overwritten = client.post(url, json=update | {"overwrite": True})
    assert overwritten.status_code == 200 and overwritten.json()["item"]["category"] == "resume"
    assert "侧重方向：事务" in knowledge.read_text(encoding="utf-8")
    assert client.post(url, json=body | {"filename": "商城"}).json()["item"]["filename"] == "商城.md"


@pytest.mark.asyncio
async def test_inspect_local_repo_stdio(tmp_path, mall):
    async with connect_mcp(tmp_path / "stdio.db", tmp_path) as client:
        result = await client.call("inspect_local_repo", repo_path=str(mall), focus="事务")
        assert result["status"] == "ok" and result == inspect_local_repo(str(mall), "事务")
        assert "事务" in result["markdown_report"].split("### 1. ")[1].split("### 2. ")[0]
        assert (await client.call("inspect_local_repo", repo_path=str(mall / ".ssh")))["status"] == "error"
