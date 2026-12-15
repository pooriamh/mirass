"""Download the pinned CLIP vision encoder and verify its published SHA-256."""

import hashlib
from pathlib import Path
import requests

MODEL_PATH = Path(__file__).resolve().parent / "ml" / "clip-vision-int8.onnx"
MODEL_URL = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/onnx/vision_model_int8.onnx"
MODEL_SHA256 = "0ab0c1b3ace708e539633af1744d5a95247fe4e14d3e08ff197ef82a6cb9bd93"


def verify_model(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == MODEL_SHA256


def main():
    MODEL_PATH.parent.mkdir(exist_ok=True)
    if MODEL_PATH.exists() and verify_model(MODEL_PATH):
        print("CLIP model already installed and verified.")
        return
    temporary = MODEL_PATH.with_suffix(".download")
    try:
        with requests.get(MODEL_URL, stream=True, timeout=(20, 120)) as response:
            response.raise_for_status()
            with temporary.open("wb") as destination:
                for chunk in response.iter_content(1024 * 1024):
                    destination.write(chunk)
        if not verify_model(temporary):
            raise RuntimeError("CLIP model checksum mismatch.")
        temporary.replace(MODEL_PATH)
        print("CLIP vision model installed; SHA-256 verified.")
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
