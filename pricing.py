"""Two-stage, synthetic-data valuation. No claim of actual market calibration."""
from functools import lru_cache
from pathlib import Path
import math

import joblib
import numpy as np

from auction_schema import CATEGORY_MAP, validate

ROOT = Path(__file__).resolve().parent
MODEL_PATH = ROOT / "ml" / "valuation_v2.pkl"
ITEM_FEATURES = ["condition", "restoration", "authenticity", "provenance", "rarity", "signed",
                 "age", "edition", "comparable_count", "comparable_age", "has_comparables"]
DEMAND_FEATURES = ["views", "watchers", "registered", "verified", "deposit", "rating", "sales",
                   "reserve_ratio", "duration", "shipping_ratio", "fee", "live", "unique",
                   "bid_count", "velocity", "increment", "hours"]
FEATURES = list(CATEGORY_MAP) + ITEM_FEATURES + DEMAND_FEATURES
SCORES = {
    "condition": {"poor": 0, "fair": 1, "good": 2, "excellent": 3, "mint": 4},
    "restoration": {"unknown": 0, "none": 1, "minor": -0.3, "major": -1},
    "authenticity": {"unknown": 0, "seller_claim": 0.2, "documented": 1, "expert_report": 1.5},
    "provenance": {"unknown": 0, "partial": 0.5, "documented": 1},
    "rarity": {"unknown": 0, "common": 0, "limited": 0.5, "rare": 1, "unique": 1.5},
    "signed": {"unknown": 0, "no": 0, "yes": 1},
}


def features(row):
    anchor = row["comparable_price"] or row["starting_price"]
    live = row["phase"] == "live"
    item = [SCORES[key][row[key]] for key in list(SCORES)]
    item += [math.log1p(row["age_years"]), math.log1p(row["edition_size"]),
             math.log1p(row["comparable_count"]), row["comparable_age_days"] / 365,
             int(bool(row["comparable_price"]))]
    demand = [math.log1p(row[key]) for key in ["views", "watchers", "registered_bidders", "verified_bidders", "deposit_bidders"]]
    demand += [row["seller_rating"], math.log1p(row["seller_sales"]),
               min(row["reserve_price"] / anchor, 5), row["duration_days"] / 7,
               min(row["shipping_cost"] / anchor, 5), row["buyer_fee_pct"] / 100, int(live)]
    demand += [math.log1p(row[key]) if live else 0 for key in ["unique_bidders", "bid_count", "bids_last_hour"]]
    demand += [row["bid_increment_pct"] / 100 if live else 0,
               row["hours_remaining"] / 24 if live else 0]
    return np.asarray([int(row["category"] == key) for key in CATEGORY_MAP] + item + demand, dtype=float)


@lru_cache(maxsize=1)
def load_models():
    if not MODEL_PATH.exists():
        raise RuntimeError("مدل جدید آماده نیست؛ python train_valuation.py را اجرا کنید.")
    return joblib.load(MODEL_PATH)


def predict(data):
    row = validate(data)
    models = load_models()
    matrix = features(row)[None, :]
    anchor = row["comparable_price"] or row["starting_price"]
    intrinsic = anchor * math.exp(float(models["item"].predict(matrix)[0]))
    final = intrinsic * math.exp(float(models["demand"].predict(matrix)[0]))
    if row["phase"] == "live" and row["current_bid"] > 0:
        final = max(final, row["current_bid"])
    warnings = ["مدل با دادهٔ مصنوعی آموزش دیده؛ این نتیجه ارزش‌گذاری رسمی یا تضمین فروش نیست."]
    if not row["comparable_price"]:
        warnings.append("معاملهٔ مشابه وارد نشده؛ تخمین به قیمت شروع اعلام‌شده متکی است.")
    if row["authenticity"] in {"unknown", "seller_claim"}:
        warnings.append("اصالت کالا مستقل بررسی نشده است.")
    if row["phase"] == "before" and any(row[k] for k in ["unique_bidders", "bid_count", "bids_last_hour", "current_bid"]):
        warnings.append("اطلاعات پیشنهادهای حین مزایده در مرحلهٔ پیش از مزایده استفاده نشد.")
    if row["comparable_count"] and (row["comparable_count"] < 3 or row["comparable_age_days"] > 365):
        warnings.append("نمونه‌های فروش مشابه کم یا قدیمی هستند؛ قابلیت اتکای تخمین کمتر است.")
    return {
        "predicted_final_price": round(final), "estimated_item_value": round(intrinsic),
        "suggested_starting_price": round(intrinsic * 0.7),
        "scenario_range": [round(final * 0.75), round(final * 1.25)],
        "range_notice": "بازهٔ سناریویی ±۲۵٪؛ فاصلهٔ اطمینان آماری نیست.",
        "phase": row["phase"], "model": "valuation-v2-synthetic", "warnings": warnings,
        "basis": "فروش‌های مشابه اعلام‌شده" if row["comparable_price"] else "قیمت شروع اعلام‌شده",
        "inputs_used": row,
        "feature_notes": "مشخصات متنی و اختصاصی برای پرونده و بررسی انسانی‌اند؛ مدل فعلی از متن، برند یا ابعاد به‌تنهایی ارزش استخراج نمی‌کند.",
    }
