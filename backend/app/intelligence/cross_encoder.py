"""CPU-only local pair scoring. An out-of-band reviewed manifest hash is mandatory."""

import os
import threading
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from time import monotonic

from pydantic import BaseModel, ConfigDict, Field

MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
FLAG = "CAREERPILOT_RERANK_MANIFEST_SHA256"
ASSETS = Path(__file__).resolve().parents[3] / "private/models/cross-encoder"
_loading = threading.Lock()


class Pins(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model: str
    revision: str = Field(pattern="^[a-f0-9]{40}$")
    graph: str = Field(pattern="^[a-f0-9]{64}$")
    tokenizer: str = Field(pattern="^[a-f0-9]{64}$")


def read(name, pin, limit):
    path = ASSETS / name
    if (
        path.resolve(strict=True) != path
        or not path.is_file()
        or not 0 < path.stat().st_size <= limit
    ):
        raise ValueError("asset_path_or_size")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or sha256(data).hexdigest() != pin:
        raise ValueError("asset_integrity")
    return data


class Encoder:
    def __init__(self, pin):
        spec = Pins.model_validate_json(read("manifest.json", pin, 4096))
        if spec.model != MODEL:
            raise ValueError("wrong_model")
        config = read("tokenizer.json", spec.tokenizer, 8 * 1024**2)
        model = read("model.onnx", spec.graph, 128 * 1024**2)
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_str(config.decode("utf8"))
        if self.tokenizer.token_to_id("[PAD]") != 0:
            raise ValueError("wrong_padding")
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self.tokenizer.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.log_severity_level = 4
        ort.disable_telemetry_events()
        self.session = ort.InferenceSession(
            model, sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.inputs = {i.name for i in self.session.get_inputs()}
        if (
            not {"input_ids", "attention_mask"}
            <= self.inputs
            <= {"input_ids", "attention_mask", "token_type_ids"}
        ):
            raise ValueError("wrong_inputs")
        self.revision = spec.revision
        self.lock = threading.Lock()

    def predict(self, query, documents):
        import numpy as np
        import onnxruntime as ort

        if (
            not query.strip()
            or len(query) > 2000
            or not 1 <= len(documents) <= 20
            or any(len(text) > 20000 for text in documents)
        ):
            raise ValueError("rerank_limit")
        options = ort.RunOptions()
        stop = threading.Timer(5, setattr, args=(options, "terminate", True))
        if not self.lock.acquire(blocking=False):
            raise ValueError("busy")
        try:
            deadline = monotonic() + 5
            stop.start()
            result = []
            for offset in range(0, len(documents), 4):
                encoded = self.tokenizer.encode_batch(
                    [(query, t) for t in documents[offset : offset + 4]]
                )
                feeds = {
                    name: np.array([getattr(item, key) for item in encoded], dtype=np.int64)
                    for name, key in [
                        ("input_ids", "ids"),
                        ("attention_mask", "attention_mask"),
                        ("token_type_ids", "type_ids"),
                    ]
                    if name in self.inputs
                }
                raw = self.session.run(None, feeds, run_options=options)[0]
                if (
                    raw.shape != (len(encoded), 1)
                    or not np.isfinite(raw).all()
                    or monotonic() > deadline
                ):
                    raise ValueError("rerank_unavailable")
                result.extend(map(float, raw[:, 0]))
            return result
        finally:
            stop.cancel()
            self.lock.release()


@lru_cache(maxsize=1)
def load(pin):
    return Encoder(pin)


def approved():
    pin = os.getenv(FLAG, "")
    if len(pin) != 64 or any(c not in "0123456789abcdef" for c in pin):
        return None
    if not _loading.acquire(blocking=False):
        return None
    try:
        return load(pin)
    except Exception:
        # Model library failures can mention private file paths.
        return None
    finally:
        _loading.release()
