"""Download pinned GGUFs into this checkout."""

import argparse
import hashlib
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from shutil import copyfileobj


MODEL_DIR = Path(__file__).resolve().parent / ".tools" / "local-model"
MODELS = {
    "granite": (
        "bartowski/granite-4.2-8b-GGUF",
        "a592100df8fe4931c7cffbac7b28e8176a1d52da",
        "granite-4.2-8b-Q3_K_XL.gguf",
        "3b327b2fa9b856deb88b36dffcac325e20e943d0194734ecdc45f35ab1d67839",
    ),
    "gemma": (
        "unsloth/gemma-4-12b-it-GGUF",
        "fc034cfff751157913579611efad8462ac1be606",
        "gemma-4-12b-it-UD-Q3_K_XL.gguf",
        "30adc491834f9e57625331b5ae2a51d59a817458d6d9406eca4fd71ff88b9295",
    ),
    "qwen35": (
        "unsloth/Qwen3.5-9B-GGUF",
        "12882f50993b7c39f492f9749ea30bd37d7d959b",
        "Qwen3.5-9B-UD-Q3_K_XL.gguf",
        "aae0879e1be99ce93f0d56217f8185a399e25ad68a8ebbc095f362706283062f",
    ),
    "qwen38": (
        "unsloth/Qwen3.8-27B-GGUF",
        "4af51b3542f775b0a8e4b310bfb3f17e01c306c9",
        "Qwen3.8-27B-UD-Q3_K_XL.gguf",
        "7b20f0679da6f5c6ec7971e241630f44fe1e123e5c99bfea90c433268b355723",
    ),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as weights:
        for chunk in iter(lambda: weights.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_pinned(url: str, destination: Path, expected_hash: str) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as tmp:
        partial = Path(tmp.name)
    try:
        print(f"Downloading {destination.name}", flush=True)
        with urlopen(url, timeout=120) as response, partial.open("wb") as output:
            copyfileobj(response, output, length=1024 * 1024)
        if sha256(partial) != expected_hash:
            raise ValueError(f"SHA-256 mismatch for {destination.name}.")
        partial.replace(destination)
    finally:
        partial.unlink(missing_ok=True)
    return destination


def download_model(model: str) -> Path:
    repo, revision, filename, expected_hash = MODELS[model]
    local = MODEL_DIR / filename
    if local.is_file() and sha256(local) == expected_hash:
        return local
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        return download_pinned(f"https://huggingface.co/{repo}/resolve/{revision}/{filename}", local, expected_hash)

    path = Path(hf_hub_download(repo_id=repo, revision=revision, filename=filename,
                                local_dir=MODEL_DIR, force_download=local.exists()))
    if sha256(path) != expected_hash:
        raise ValueError(f"SHA-256 mismatch for {filename}.")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", nargs="?", choices=["all", *MODELS], default="all")
    args = parser.parse_args()
    try:
        for model in MODELS if args.model == "all" else [args.model]:
            print(download_model(model), flush=True)
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"Download failed for {model}: {exc}")
