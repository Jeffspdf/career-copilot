import re
from itertools import product

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics.pairwise import cosine_similarity

from backend.rag_memory.rag import tokenize

SKILLS = {
    name: [name] for name in (
        "Python Java JavaScript TypeScript Go C++ C# Rust SQL MySQL PostgreSQL SQLite Redis "
        "Kafka Linux Docker Kubernetes FastAPI Django Flask React Vue Git Spring PyTorch "
        "TensorFlow LangChain LangGraph Agent MCP RAG BM25 Memory LLM NLP Elasticsearch "
        "Spark Hadoop AWS HTML CSS Node.js REST GraphQL gRPC SSE scikit-learn "
        "机器学习 深度学习 算法 数据结构 高并发 微服务 分布式 向量数据库"
    ).split()
}
SKILLS["Go"].append("golang")
SKILLS["LLM"].extend(["大模型", "大语言模型"])
SKILLS["机器学习"].extend(["machine learning", "ml"])
SKILLS["scikit-learn"].append("sklearn")
SKILLS["Kubernetes"].append("k8s")
SKILLS["Prompt Engineering"] = ["prompt engineering", "提示词工程", "PE 工程"]


def skills_in(text):
    def has(alias):
        if not alias.isascii():
            return alias in text
        return re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", text, re.I)
    return {skill for skill, aliases in SKILLS.items() if any(map(has, aliases))}


def train_model():
    # Synthetic coverage examples encode a rubric, not historical hiring outcomes.
    samples = list(product((0, .25, .5, .75, 1), repeat=3))
    labels = [.3 * similarity + .45 * coverage + .25 * requirements >= .55
              for similarity, coverage, requirements in samples]
    return LogisticRegression(random_state=0).fit(samples, labels)


MODEL = train_model()


def score_resume_jd(resume_text: str, jd_text: str) -> dict:
    resume, jd = set(tokenize(resume_text)), set(tokenize(jd_text))
    similarity = 0.
    if resume and jd:
        matrix = TfidfVectorizer(analyzer=tokenize).fit_transform([resume_text, jd_text])
        similarity = float(cosine_similarity(matrix[0], matrix[1])[0, 0])
    required = skills_in(jd_text)
    matched = required & skills_in(resume_text)
    missing = sorted(required - matched)
    clauses = [set(tokenize(c)) for c in re.split(r"[；;。\n，,、!?]", jd_text)]
    clauses = [c for c in clauses if c]
    hits = sum(len(c & resume) / len(c) >= .4 for c in clauses)
    features = dict(tfidf_similarity=min(1., similarity),
                    skill_coverage=len(matched) / len(required) if required else similarity,
                    requirement_hit_rate=hits / max(1, len(clauses)))
    score = round(float(MODEL.predict_proba([list(features.values())])[0, 1]) * 100) if jd and resume else 0
    return dict(score=score, matched_skills=sorted(matched), missing_skills=missing,
                feature_breakdown={k: round(v, 4) for k, v in features.items()},
                explanation=f"文本相似度 {similarity:.0%}，命中 {len(matched)}/{len(required)} 项技能、"
                            f"{hits}/{len(clauses)} 条要求。分数按模拟样本拟合，仅表示文本匹配度。")
