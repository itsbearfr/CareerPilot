"""Optional local retrieval over the admitted pool. No model acquisition or remote calls."""

import math
import os
from typing import Protocol

from app.workbench.constraints import POLICY

BATCH = 64
MAX_POOL = 10000


class CrossEncoder(Protocol):
    """Internal adapter only. A request cannot load an encoder or choose a model path."""

    def predict(self, query: str, texts: list[str]) -> list[float]: ...


def checked(values, n):
    scores = list(map(float, values))
    if len(scores) != n or not all(math.isfinite(s) for s in scores):
        raise ValueError("invalid_scores")
    return scores


def reciprocal(left, right, ids):
    result = [0.0] * len(ids)
    for scores in (left, right):
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], ids[i]))
        for pos, i in enumerate(order, 1):
            result[i] += 30.5 / (60 + pos)
    return result


def retrieve(pool, query, method, revision, report):
    from app.workbench.ranking import available, model, retrieval, tokens

    docs = [text for _, text in pool]
    report.update(requested=method, method=method)
    if method in ("keyword", "bm25"):
        return retrieval(docs, query, method)

    def fallback(reason):
        report.update(method="keyword", fallback=reason)
        return retrieval(docs, query, "keyword")

    if not query.strip() or not docs:
        return fallback("empty_query_or_pool")
    if len(docs) > MAX_POOL or any(len(text) > 20000 for text in docs):
        return fallback("local_input_limit")
    if method not in available():
        return fallback(
            "assets_missing"
            if os.getenv("CAREERPILOT_LOCAL_MINILM") == "1"
            else "local_model_disabled"
        )
    from app.dashboard.ownership import revalidate

    owner = revalidate()
    try:
        encoder = model()
        scope = (owner, encoder.revision, POLICY)
        vector = encoder.encode([query], scope=(*scope, "query", revision))[0]
        semantic = []
        for start in range(0, len(docs), BATCH):
            batch = docs[start : start + BATCH]
            encoded = encoder.encode(batch, scope=(*scope, "listing"))
            semantic.extend(checked((x @ vector for x in encoded), len(batch)))
    except Exception:
        # Runtime libraries use their own exception families. Never echo model inputs.
        return fallback("local_inference_failed")
    revalidate(owner)
    report["revision"] = encoder.revision
    if method == "minilm":
        return semantic
    if method == "hybrid":
        denom = max(1, len(set(tokens(query))))
        return [
            0.8 * x / denom + 0.2 * y
            for x, y in zip(retrieval(docs, query, "keyword"), semantic, strict=True)
        ]
    return reciprocal(retrieval(docs, query, "bm25"), semantic, [uid for uid, _ in pool])


def rerank(items, query, documents, k, encoder: CrossEncoder | None, report):
    if not k:
        return
    if encoder is None or not query.strip() or not items:
        report["rerankFallback"] = "no_approved_encoder_or_empty_input"
        return
    top = items[: min(20, k)]
    texts = [documents[i["key"]] for i in top]
    if any(len(t) > 20000 for t in texts):
        report["rerankFallback"] = "local_input_limit"
        return
    try:
        scores = checked(encoder.predict(query, texts), len(top))
    except Exception:
        report["rerankFallback"] = "local_rerank_failed"
        return
    for row, score in zip(top, scores, strict=True):
        row["assessment"]["rerankScore"] = score
    items[: len(top)] = sorted(
        top, key=lambda r: (-r["assessment"]["rerankScore"], r["canonicalId"], r["key"])
    )
    report.update(reranked=len(top), reranker="cross_encoder")
