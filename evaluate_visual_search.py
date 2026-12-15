"""Evaluate retrieval on alternate photos excluded from the primary-image index."""

import json
from product_catalog import load_catalog
from visual_search import ROOT, VisualSearch, decode_image


def main():
    catalog = load_catalog()
    engine = VisualSearch()
    results = []
    for key, product in catalog.items():
        for image_path in product.get("thumbnails", []):
            result = engine.search(decode_image((ROOT / "static" / image_path).read_bytes()), catalog)
            ranking = [match["id"] for match in result["matches"]]
            results.append({"image": image_path, "expected": key, "ranking": ranking,
                            "top1": bool(ranking) and ranking[0] == key, "top3": key in ranking})
    report = {
        "model": "CLIP ViT-B/32 INT8",
        "protocol": "Index: one primary image per product. Queries: alternate photos only. No retraining.",
        "catalog_size": len(catalog), "queries": len(results),
        "top1_accuracy": sum(row["top1"] for row in results) / len(results),
        "top3_recall": sum(row["top3"] for row in results) / len(results),
        "limitations": "Small, curated seven-product catalog; not evidence of performance on unseen products or authenticity.",
        "results": results,
    }
    (ROOT / "ml" / "visual_evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "results"}, indent=2))


if __name__ == "__main__":
    main()
