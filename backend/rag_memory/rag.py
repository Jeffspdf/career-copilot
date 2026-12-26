import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from backend.config import DATA


def tokenize(text):
    words = []
    for w in re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*(?:\+\+|#)?|[\u3400-\u9fff]+", text.casefold()):
        if w[0].isascii() or len(w) == 1:
            words.append(w)
        else:
            words.extend(w[i:i+2] for i in range(len(w)-1))
    return words


def split_sections(text):
    titles, lines = [], []
    for line in [*text.splitlines(), ""]:
        heading = re.match(r"^(#{1,6})\s+(.+)", line)
        if heading or not line.strip():
            if lines:
                body = "\n".join(lines)
                for i in range(0, len(body), 600):
                    yield "\n".join([*(t for _, t in titles), body[i:i+650]])
                lines.clear()
            if heading:
                depth = len(heading[1])
                titles = [t for t in titles if t[0] < depth] + [(depth, heading[2])]
        else:
            lines.append(line)


def category_for(name):
    if "resume" in name.lower() or "简历" in name:
        return "resume"
    if "jd" in name.lower() or "岗位" in name:
        return "jd"
    return "notes"


class HybridRAG:
    def __init__(self, directory: Path = DATA / "knowledge", repo=None):
        self.directory = directory
        self.repo = repo
        self.lock = RLock()
        self.refresh()

    def refresh(self):
        with self.lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            categories = self.repo.categories() if self.repo else {}
            docs, chunks, corpus = {}, [], []
            for p in sorted(self.directory.iterdir()):
                if p.suffix.lower() not in {".md", ".txt"} or p.is_symlink() or not p.is_file():
                    continue
                content = p.read_text(encoding="utf-8-sig")
                stat = p.stat()
                docs[p.name] = dict(filename=p.name, content=content, preview=content[:240],
                                    category=categories.get(p.name, category_for(p.name)),
                                    size_bytes=stat.st_size,
                                    updated_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat())
                for i, snippet in enumerate(split_sections(content)):
                    tokens = tokenize(snippet)
                    if tokens:
                        chunks.append(dict(source=p.name, chunk_id=f"{p.name}#{i+1}", snippet=snippet))
                        corpus.append(tokens)
            if corpus:
                bm25 = BM25Okapi(corpus)
                vectorizer = TfidfVectorizer(analyzer=tokenize, sublinear_tf=True)
                matrix = vectorizer.fit_transform(c["snippet"] for c in chunks)
                self.bm25, self.vectorizer, self.matrix = bm25, vectorizer, matrix
            self.docs, self.chunks = docs, chunks

    def items(self):
        return [{k: v for k, v in doc.items() if k != "content"} for doc in self.docs.values()]

    def retrieve(self, query, top_k=5):
        with self.lock:
            if not self.chunks or not tokenize(query):
                return []
            bm = self.bm25.get_scores(tokenize(query))
            cosine = cosine_similarity(self.vectorizer.transform([query]), self.matrix)[0]
            fused = Counter()
            for scores in (bm, cosine):
                ranked = sorted((i for i, score in enumerate(scores) if score > 0),
                                key=scores.__getitem__, reverse=True)
                for rank, i in enumerate(ranked, 1):
                    fused[i] += 1 / (60 + rank)
            return [self.chunks[i] | {"score": round(score, 8)}
                    for i, score in fused.most_common(top_k)]

    def document(self, category, hits):
        docs = [d for d in self.docs.values() if d["category"] == category]
        sources = [h["source"] for h in hits]
        return min(docs, default=None, key=lambda d: (
            d["filename"].startswith("sample_"),
            sources.index(d["filename"]) if d["filename"] in sources else len(sources)))
