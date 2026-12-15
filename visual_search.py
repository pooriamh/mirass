"""Local CLIP image retrieval. No uploaded image is stored or sent to an API."""

import io
import threading
import warnings
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

ROOT = Path(__file__).resolve().parent
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 20_000_000
# Conservative retrieval cutoffs checked on the local alternate-view photos.
# Cosine scores are not probabilities; weak/ambiguous queries may return nothing.
MIN_SIMILARITY = 0.70
MAX_SCORE_GAP = 0.04
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def decode_image(raw):
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("عکس باید کمتر از ۵ مگابایت باشد.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("فقط عکس JPEG، PNG یا WebP پذیرفته می‌شود.")
                if source.width * source.height > MAX_PIXELS:
                    raise ValueError("ابعاد عکس بیش از حد بزرگ است؛ آن را کوچک‌تر کنید.")
                source.load()
                return ImageOps.exif_transpose(source).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("فایل تصویر معتبر نیست یا ابعاد آن بیش از حد بزرگ است.") from exc


class VisualSearch:
    def __init__(self):
        self._lock = threading.Lock()
        self._session = None
        self._index = None
        self._catalog_signature = None

    def _load(self):
        if self._session is None:
            from setup_visual_model import MODEL_PATH, verify_model
            if not MODEL_PATH.exists() or not verify_model(MODEL_PATH):
                raise RuntimeError("مدل تصویری آماده نیست؛ python setup_visual_model.py را اجرا کنید.")
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            self._session = ort.InferenceSession(str(MODEL_PATH), sess_options=options, providers=["CPUExecutionProvider"])

    def _encode(self, image):
        # CLIP's documented resize, center crop, RGB normalization and NCHW layout.
        width, height = image.size
        scale = 224 / min(width, height)
        resized = image.resize((int(width * scale), int(height * scale)), Image.Resampling.BICUBIC)
        left, top = (resized.width - 224) // 2, (resized.height - 224) // 2
        pixels = np.asarray(resized.crop((left, top, left + 224, top + 224)), dtype=np.float32) / 255.0
        pixels = (pixels - np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)) / np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
        tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
        outputs = self._session.run(None, {"pixel_values": tensor})
        names = [output.name for output in self._session.get_outputs()]
        vector = np.asarray(outputs[names.index("image_embeds")], dtype=np.float32).reshape(-1)
        return vector / max(float(np.linalg.norm(vector)), 1e-12)

    def _build_index(self, catalog):
        # Only primary images are indexed: alternate views remain held-out queries.
        rows = []
        for key, product in catalog.items():
            if product.get("imagePlaceholder"):
                continue
            image_path = ROOT / "static" / product["primaryImg"]
            if not image_path.is_file():
                continue
            raw = image_path.read_bytes()
            rows.append((key, self._encode(decode_image(raw))))
        self._index = rows

    def search(self, image, catalog):
        with self._lock:
            self._load()
            signature = tuple((key, product["primaryImg"])
                              for key, product in catalog.items()
                              if not product.get("imagePlaceholder")
                              and (ROOT / "static" / product["primaryImg"]).is_file())
            if self._index is None or signature != self._catalog_signature:
                self._build_index(catalog)
                self._catalog_signature = signature
            query = self._encode(image)
            ranked = sorted(((float(np.dot(query, vector)), key) for key, vector in self._index), reverse=True)
        matches = []
        best_score = ranked[0][0] if ranked else 0.0
        for score, key in ranked:
            if score < MIN_SIMILARITY or best_score - score > MAX_SCORE_GAP:
                continue
            product = catalog[key]
            matches.append({
                "id": key, "title": product["title"], "image": "/" + product["primaryImg"],
                "similarity": round(score, 4), "specs": product.get("specs", []),
                "explanation": "این نمونه بر اساس نزدیکی ویژگی‌های بصری استخراج‌شده از عکس شما رتبه‌بندی شده است. مشخصات زیر متعلق به نمونهٔ کاتالوگ است، نه تشخیص مشخصات عکس شما.",
            })
        return {"matches": matches, "model": "CLIP ViT-B/32 (INT8)", "catalog_size": len(catalog),
                "image_size": list(image.size),
                "notice": "امتیاز شباهت، احتمال اصالت یا تأیید هویت کالا نیست. فقط نمونه‌های دارای شباهت کافی و نزدیک به بهترین تطبیق نمایش داده می‌شوند؛ نبود نتیجه به معنی نبود نمونهٔ قابل اتکا در این کاتالوگ است.",
                "next_photos": ["یک عکس کامل با نور یکنواخت و پس‌زمینهٔ ساده", "نمای نزدیک امضا، نوشته یا شمارهٔ سریال", "نمای پشت اثر و جزئیات آسیب یا مرمت"]}


visual_search = VisualSearch()
