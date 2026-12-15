"""Train versioned models on explicit synthetic assumptions; keep legacy fraud data intact."""
import json
import math
import numpy as np
import joblib
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, r2_score

from auction_schema import CATEGORY_MAP, FIELDS
from pricing import ROOT, MODEL_PATH, FEATURES, features


def train():
    rng = np.random.default_rng(42)
    rows, item_targets, demand_targets = [], [], []
    for _ in range(10000):
        row = {f["key"]: f["default"] for f in FIELDS}
        row.update(category=str(rng.choice(list(CATEGORY_MAP))), starting_price=float(np.exp(rng.uniform(np.log(1e6), np.log(3e10)))))
        for f in FIELDS:
            if f["type"] == "select":
                row[f["key"]] = str(rng.choice(list(f["options"])))
        row.update(age_years=int(rng.integers(0, 500)), edition_size=int(rng.choice([0, 1, 10, 100, 1000])),
                   comparable_count=int(rng.choice([0, 1, 3, 10, 30])), comparable_age_days=int(rng.integers(0, 1095)),
                   views=int(rng.integers(0, 10001)), watchers=int(rng.integers(0, 500)),
                   registered_bidders=int(rng.integers(0, 300)), seller_rating=float(rng.uniform(1, 5)),
                   seller_sales=int(rng.integers(0, 500)), duration_days=int(rng.choice([3, 7, 14, 30])),
                   buyer_fee_pct=float(rng.uniform(0, 25)), bid_increment_pct=float(rng.uniform(0, 15)))
        row["comparable_price"] = row["starting_price"] * float(rng.uniform(0.7, 1.8)) if row["comparable_count"] else 0
        row["verified_bidders"] = int(rng.integers(0, row["registered_bidders"] + 1))
        row["deposit_bidders"] = int(rng.integers(0, row["verified_bidders"] + 1))
        row["unique_bidders"] = int(rng.integers(0, row["registered_bidders"] + 1))
        row["bid_count"] = row["unique_bidders"] * int(rng.integers(1, 8))
        row["bids_last_hour"] = int(rng.integers(0, row["bid_count"] + 1))
        row["hours_remaining"] = float(rng.uniform(0, row["duration_days"] * 24))
        row["reserve_price"] = row["starting_price"] * float(rng.uniform(0, 2))
        row["shipping_cost"] = row["starting_price"] * float(rng.uniform(0, 0.15))
        x = features(row)
        f = dict(zip(FEATURES, x))
        # These are declared simulation assumptions, not measured market effects.
        item = (0.11 * (f["condition"] - 2) + 0.07 * f["restoration"] + 0.10 * f["authenticity"]
                + 0.08 * f["provenance"] + 0.12 * f["rarity"] + 0.025 * f["signed"]
                - 0.012 * f["edition"] + 0.012 * f["age"] + rng.normal(0, 0.035))
        demand = (0.003 * f["views"] + 0.008 * f["watchers"] + 0.014 * f["registered"]
                  + 0.023 * f["verified"] + 0.04 * f["deposit"] + 0.025 * (f["rating"] - 3)
                  + 0.004 * f["sales"] - 0.03 * f["reserve_ratio"] - 0.5 * f["shipping_ratio"]
                  - 0.6 * f["fee"] + 0.004 * min(f["duration"], 2)
                  + 0.035 * f["unique"] + 0.012 * f["bid_count"] + 0.016 * f["velocity"]
                  + 0.12 * f["increment"] + rng.normal(0, 0.025))
        rows.append(x); item_targets.append(item); demand_targets.append(demand)
    X = np.asarray(rows)
    train_idx, test_idx = train_test_split(np.arange(len(X)), test_size=0.2, random_state=42)
    models, metrics = {}, {}
    for name, target in [("item", item_targets), ("demand", demand_targets)]:
        y = np.asarray(target)
        constraints = [0] * len(FEATURES)
        if name == "demand":
            for key in ["registered", "verified", "deposit", "unique", "bid_count", "velocity"]:
                constraints[FEATURES.index(key)] = 1
        allowed = list(CATEGORY_MAP) + (FEATURES[len(CATEGORY_MAP):len(CATEGORY_MAP) + 11] if name == "item" else FEATURES[len(CATEGORY_MAP) + 11:])
        # Separate feature subsets prevent future demand data from changing item value.
        columns = [FEATURES.index(key) for key in allowed]
        model = HistGradientBoostingRegressor(max_iter=180, max_leaf_nodes=15, learning_rate=0.08,
                                             l2_regularization=2, random_state=42,
                                             monotonic_cst=[constraints[i] for i in columns])
        model.fit(X[train_idx][:, columns], y[train_idx])
        pred = model.predict(X[test_idx][:, columns])
        metrics[name] = {"log_ratio_mae": float(mean_absolute_error(y[test_idx], pred)), "r2": float(r2_score(y[test_idx], pred))}
        models[name] = FeatureModel(model, columns)
    models["metadata"] = {"version": 2, "data_source": "synthetic", "rows": len(X), "metrics": metrics,
                          "limitations": "Simulation only. Text/category-specific attributes require real comparable-sale data and expert review."}
    MODEL_PATH.parent.mkdir(exist_ok=True)
    joblib.dump(models, MODEL_PATH)
    (ROOT / "ml" / "valuation_v2_report.json").write_text(json.dumps(models["metadata"], indent=2), encoding="utf-8")
    print(json.dumps(models["metadata"], indent=2))


from valuation_model import FeatureModel

if __name__ == "__main__":
    train()
