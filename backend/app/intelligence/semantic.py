"""Pinned local ONNX sentence embeddings. Inference has no network capability."""

import hashlib
import json
from collections import OrderedDict
from pathlib import Path
from threading import RLock

MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_SHA = "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"
ROOT = Path(__file__).resolve().parents[3]


CACHE_SIZE = 10240


class LocalEmbeddings:
    def __init__(self, directory=None):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        directory = Path(directory or ROOT / "private/models/minilm")
        manifest = json.loads((directory / "manifest.json").read_text("utf-8"))
        if manifest["revision"] != MODEL_REVISION:
            raise ValueError("embedding_revision_mismatch")
        assets = {row["path"] for row in manifest["files"]}
        if not {"onnx/model_quint8_avx2.onnx", "tokenizer.json"} <= assets:
            raise ValueError("incomplete_embedding_manifest")
        for row in manifest["files"]:
            path = (directory / row["path"]).resolve()
            if not path.is_relative_to(directory.resolve()):
                raise ValueError("embedding_asset_path")
            if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
                raise ValueError("embedding_asset_integrity")
        graph = directory / "onnx/model_quint8_avx2.onnx"
        if hashlib.sha256(graph.read_bytes()).hexdigest() != MODEL_SHA:
            raise ValueError("embedding_model_integrity")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self.revision = MODEL_REVISION
        self.cache = OrderedDict()
        self.hits = self.misses = 0
        self.lock = RLock()

    def encode(self, texts, *, scope=None):
        with self.lock:
            return self._encode(texts, scope)

    def _encode(self, texts, scope):
        if len(texts) > 200 or any(not isinstance(t, str) or len(t) > 20000 for t in texts):
            raise ValueError("embedding_input_limit")
        np = self.np
        output = []
        for offset in range(0, len(texts), 16):
            batch = texts[offset : offset + 16]
            keys = [(scope, self.revision, hashlib.sha256(t.encode()).digest()) for t in batch]
            for key in keys:
                if key in self.cache:
                    self.cache.move_to_end(key)
                    self.hits += 1
                else:
                    self.misses += 1
            missing = [(k, t) for k, t in zip(keys, batch, strict=True) if k not in self.cache]
            if missing:
                encoded = self.tokenizer.encode_batch([t for _, t in missing])
                feeds = {
                    "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
                    "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
                    "token_type_ids": np.array([e.type_ids for e in encoded], dtype=np.int64),
                }
                feeds = {i.name: feeds[i.name] for i in self.session.get_inputs()}
                hidden = self.session.run(None, feeds)[0]
                mask = feeds["attention_mask"][..., None]
                vectors = (hidden * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1)
                vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
                for (k, _), vector in zip(missing, vectors, strict=True):
                    self.cache[k] = vector.copy()
                while len(self.cache) > CACHE_SIZE:
                    self.cache.popitem(last=False)
            output.extend(self.cache[k] for k in keys)
        return np.array(output, dtype=np.float32)

    def compare(self, profile, descriptions):
        if len(descriptions) > 199:
            raise ValueError("embedding_input_limit")
        vectors = self.encode([profile, *descriptions])
        return [float(v @ vectors[0]) for v in vectors[1:]]


def hybrid(baseline, similarity, eligibility, weight=0.2):
    if not 0 <= weight <= 0.4:
        raise ValueError("semantic_weight_limit")
    return {
        "baseline_score": baseline,
        "semantic_similarity": round(similarity, 4),
        "hybrid_score": round(
            (1 - weight) * baseline + weight * 100 * max(0, min(1, similarity)), 2
        ),
        "eligibility": eligibility,
        "mandatory_qualification_proven": False,
        "submission_authorized": False,
    }
