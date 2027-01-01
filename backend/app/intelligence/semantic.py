"""Pinned local ONNX sentence embeddings. Inference has no network capability."""

import hashlib
import json
from collections import OrderedDict
from pathlib import Path
from threading import RLock

MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_SHA = "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"
ROOT = Path(__file__).resolve().parents[3]


PINS = {
    "onnx/model_quint8_avx2.onnx": (23046789, MODEL_SHA),
    "tokenizer.json": (466247, "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"),
    "config.json": (612, "953f9c0d463486b10a6871cc2fd59f223b2c70184f49815e7efbcab5d8908b41"),
    "1_Pooling/config.json": (
        190,
        "4be450dde3b0273bb9787637cfbd28fe04a7ba6ab9d36ac48e92b11e350ffc23",
    ),
    "README.md": (10502, "dcd602d2fd35c203a247304a06fec6654a12f7941b739f9221a064fe8dc3b7f0"),
}


def verified_assets(directory):
    """Pin all bytes, including the tokenizer. The local manifest cannot add filenames."""
    root = Path(directory).absolute()
    manifest_path = root / "manifest.json"
    if manifest_path.resolve(strict=True) != manifest_path or manifest_path.stat().st_size > 8192:
        raise ValueError("embedding_manifest_path")
    manifest = json.loads(manifest_path.read_text("utf8"))
    if not isinstance(manifest, dict) or manifest.get("revision") != MODEL_REVISION:
        raise ValueError("embedding_revision_mismatch")
    if (
        manifest.get("repository") != "sentence-transformers/all-MiniLM-L6-v2"
        or manifest.get("remote_code") is not False
        or manifest.get("network_during_inference") is not False
        or manifest.get("license") != "Apache-2.0"
        or manifest.get("max_tokens") != 256
    ):
        raise ValueError("embedding_manifest_mismatch")
    entries = manifest.get("files")
    if not isinstance(entries, list) or len(entries) != len(PINS):
        raise ValueError("incomplete_embedding_manifest")
    contents = {}
    for name, (size, digest) in PINS.items():
        if {"path": name, "bytes": size, "sha256": digest} not in entries:
            raise ValueError("embedding_manifest_mismatch")
        path = root / name
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size != size:
            raise ValueError("embedding_asset_path")
        with path.open("rb") as stream:
            data = stream.read(size + 1)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("embedding_asset_integrity")
        if name in ("tokenizer.json", "onnx/model_quint8_avx2.onnx"):
            contents[name] = data
    return contents["onnx/model_quint8_avx2.onnx"], contents["tokenizer.json"]


CACHE_SIZE = 10240


class LocalEmbeddings:
    def __init__(self, directory=None):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        directory = Path(directory or ROOT / "private/models/minilm")
        graph, tokenizer = verified_assets(directory)
        ort.disable_telemetry_events()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(graph, options, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_str(tokenizer.decode("utf8"))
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
