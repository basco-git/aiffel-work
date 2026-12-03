"""Optional standard-library downloader for the pinned Node model cache.

This downloads real, unmodified official model files, not generated embeddings.
The cache path follows Transformers.js FileCache for a pinned revision.
"""

import hashlib
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def main():
    config = json.loads((ROOT / "app/public/embedding-config.json").read_text(encoding="utf-8"))
    model, revision = config["modelId"], config["revision"]
    if model != "onnx-community/embeddinggemma-2-ONNX" or len(revision) != 40 or config["dtype"] != "q8":
        raise ValueError("Prefetch supports only the pinned text-only q8 contract")
    files = ["config.json", "tokenizer_config.json", "tokenizer.json",
             "onnx/model_quantized.onnx", "onnx/model_quantized.onnx_data"]
    root = ROOT / "app/.cache/models" / model / revision
    for name in files:
        path = root / name
        if path.exists():
            print(f"cached: {name} ({path.stat().st_size} bytes)", flush=True)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{model}/resolve/{revision}/{name}"
        request = Request(url, headers={"User-Agent": "LaborGuideRAG-Education/0.1"})
        temporary = path.with_suffix(path.suffix + ".part")
        with urlopen(request, timeout=180) as response, temporary.open("wb") as out:
            expected = int(response.headers.get("Content-Length", 0))
            received, last = 0, -1
            digest = hashlib.sha256()
            while block := response.read(1024 * 1024):
                out.write(block)
                digest.update(block)
                received += len(block)
                percent = int(received * 100 / expected) if expected else 0
                if percent // 20 > last:
                    print(f"download: {name} {received} bytes ({percent}%)", flush=True)
                    last = percent // 20
            if expected and received != expected:
                raise ValueError(f"Incomplete download: {name}")
        os.replace(temporary, path)
        print(f"saved: {name}; bytes={received}; sha256={digest.hexdigest()}", flush=True)


if __name__ == "__main__":
    main()
