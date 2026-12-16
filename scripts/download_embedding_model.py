"""Explicit download of a pinned public ONNX graph; never called during inference."""

import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
REPOSITORY = "sentence-transformers/all-MiniLM-L6-v2"
FILES = (
    "onnx/model_quint8_avx2.onnx",
    "tokenizer.json",
    "config.json",
    "1_Pooling/config.json",
    "README.md",
)
MODEL_HASH = "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"
HOSTS = {
    "huggingface.co",
    "cas-bridge.xethub.hf.co",
    "cdn-lfs.huggingface.co",
    "cdn-lfs-us-1.hf.co",
    "us.aws.cdn.hf.co",
}


def main():
    directory = ROOT / "private/models/minilm"
    directory.mkdir(parents=True, exist_ok=True)
    if (directory / "manifest.json").exists():
        print("Pinned model already installed; no download.")
        return
    records = []
    start = time.monotonic()
    with httpx.Client(trust_env=False, timeout=30, follow_redirects=False) as client:
        for name in FILES:
            url = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}"
            for _ in range(6):
                p = urlsplit(url)
                if p.scheme != "https" or p.hostname not in HOSTS or p.username or p.port:
                    raise ValueError("unapproved_model_download_host")
                with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as r:
                    if r.is_redirect:
                        url = str(r.url.join(r.headers["Location"]))
                        continue
                    r.raise_for_status()
                    body = bytearray()
                    for chunk in r.iter_bytes(65536):
                        body.extend(chunk)
                        if len(body) > 32 * 1024 * 1024 or time.monotonic() - start > 180:
                            raise ValueError("model_download_budget")
                    sha = hashlib.sha256(body).hexdigest()
                    if name.endswith(".onnx") and sha != MODEL_HASH:
                        raise ValueError("model_checksum_mismatch")
                    target = directory / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    temp = target.with_suffix(".tmp")
                    temp.write_bytes(body)
                    temp.replace(target)
                    records.append({"path": name, "sha256": sha, "bytes": len(body)})
                    break
            else:
                raise ValueError("redirect_budget")
    manifest = {
        "repository": REPOSITORY,
        "revision": REVISION,
        "license": "Apache-2.0",
        "files": records,
        "remote_code": False,
        "network_during_inference": False,
        "max_tokens": 256,
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"revision": REVISION, "bytes": sum(r["bytes"] for r in records), "files": len(records)}
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Model download failed: " + type(exc).__name__, file=sys.stderr)
        sys.exit(1)
