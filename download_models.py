"""Download the pinned Granite and Gemma GGUFs into this checkout."""

import argparse
import hashlib
from pathlib import Path
import sys


MODEL_DIR = Path(__file__).resolve().parent / ".tools" / "local-model"
MODELS = {
    "granite": (
        "bartowski/granite-4.2-8b-GGUF",
        "a592100df8fe4931c7cffbac7b28e8176a1d52da",
        "granite-4.2-8b-Q3_K_XL.gguf",
    ),
    "gemma": (
        "unsloth/gemma-4-12b-it-GGUF",
        "fc034cfff751157913579611efad8462ac1be606",
        "gemma-4-12b-it-UD-Q3_K_XL.gguf",
    ),
}


def download_model(model: str) -> Path:
    repo, revision, filename = MODELS[model]
    local = MODEL_DIR / filename
    metadata = MODEL_DIR / ".cache" / "huggingface" / "download" / (filename + ".metadata")
    if local.is_file() and metadata.is_file():
        fields = metadata.read_text(encoding="utf-8").splitlines()
        if len(fields) >= 2 and fields[0] == revision:
            digest = hashlib.sha256()
            with local.open("rb") as weights:
                for chunk in iter(lambda: weights.read(8 * 1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() == fields[1]:
                return local
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise RuntimeError("Install the downloader with: python -m pip install huggingface_hub") from exc

    return Path(hf_hub_download(repo_id=repo, revision=revision, filename=filename, local_dir=MODEL_DIR))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", nargs="?", choices=["all", *MODELS], default="all")
    args = parser.parse_args()
    try:
        for model in MODELS if args.model == "all" else [args.model]:
            print(download_model(model), flush=True)
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"Download failed for {model}: {exc}")
