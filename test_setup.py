import os

checks = {
    "requirements.txt": os.path.exists("requirements.txt"),
    "config.py":        os.path.exists("config.py"),
    "fraud_features.py": os.path.exists("fraud_features.py"),
    "products.json":    os.path.exists("products.json"),
    "static/Mirass-2.html":   os.path.exists("static/Mirass-2.html"),
    "ml/":              os.path.isdir("ml"),
}

for name, ok in checks.items():
    print(f"{'OK' if ok else 'MISSING'} -> {name}")
