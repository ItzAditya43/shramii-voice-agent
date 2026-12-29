"""Knowledge base loader and a small BM25 retriever (LangChain BaseRetriever).

The FAQ and price list are ~20 short entries, so BM25+ keyword search is enough, needs no
embedding API, and always gives the same result (good for tests). Swapping in a vector store
(e.g. embeddings + Chroma/pgvector) only changes this file.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from rank_bm25 import BM25Plus

DATA = Path(__file__).parent / "data"
STOP = set("a an the is are am was be will would can could do does did i we you my your our me to of for in on "
           "at it this that what how much many when where which who why if or and with from please tell "
           "should there any".split())
SYNONYMS = {"charge": "cost", "charges": "cost", "fee": "cost", "fees": "cost", "price": "cost", "rate": "cost",
            "costs": "cost", "kitna": "cost", "paisa": "cost", "fridge": "refrigerator", "conditioner": "ac",
            "timing": "slot", "timings": "slot", "time": "slot", "times": "slot", "slots": "slot"}


def tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        w = SYNONYMS.get(w, w)
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def content_words(text: str) -> set[str]:
    return {w for w in tokens(text) if w not in STOP}


@lru_cache(maxsize=1)
def load_documents() -> tuple[Document, ...]:
    """Parse '## ID | question' sections from faq.md and price_list.md into Documents."""
    docs = []
    for path in sorted(DATA.glob("*.md")):
        for block in re.split(r"^## ", path.read_text(encoding="utf-8"), flags=re.M)[1:]:
            head, _, body = block.partition("\n")
            doc_id, _, question = (p.strip() for p in head.partition("|"))
            docs.append(Document(page_content=f"Q: {question}\nA: {body.strip()}",
                                 metadata={"id": doc_id, "question": question, "source": path.name}))
    return tuple(docs)


class FaqRetriever(BaseRetriever):
    """BM25 over question + answer text. Adds `score` to each document's metadata."""
    k: int = 3

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        docs = load_documents()
        bm25 = _index()
        q = [w for w in tokens(query) if w not in STOP]
        scores = bm25.get_scores(q)
        # BM25+ keeps IDF positive for common words like "cost"; drop docs sharing no word with the query.
        hits = [(s, d) for s, d in zip(scores, docs) if set(q) & content_words(d.page_content)]
        ranked = sorted(hits, key=lambda x: -x[0])[: self.k]
        return [Document(page_content=d.page_content, metadata={**d.metadata, "score": round(float(s), 3)})
                for s, d in ranked]


@lru_cache(maxsize=1)
def _index() -> BM25Plus:
    return BM25Plus([[w for w in tokens(d.page_content) if w not in STOP] for d in load_documents()])
