import pandas as pd
import numpy as np
import joblib
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score

# Load dataset
df = pd.read_csv("ml/auctions.csv")

# Define features and target (predicting final price)
features = [
    "category", "age_years", "views", "watchers",
    "seller_rating", "seller_sales", "duration_days",
    "start_hour", "is_weekend", "starting_price",
]
target = "final_price"

X = df[features]
y = df[target]

# Preprocessing pipeline
cat_cols = ["category"]
num_cols = [c for c in features if c not in cat_cols]

preprocessor = ColumnTransformer([
    ("cat", OneHotEncoder(handle_unknown="ignore"), cat_cols),
    ("num", StandardScaler(), num_cols),
])

# Train/Test Split
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42
)

# Define models to compare
models = {
    "Ridge": Pipeline([
        ("prep", preprocessor),
        ("model", Ridge(alpha=1.0)),
    ]),
    "RandomForest": Pipeline([
        ("prep", preprocessor),
        ("model", RandomForestRegressor(
            n_estimators=200, max_depth=12, random_state=42, n_jobs=-1
        )),
    ]),
}

results = {}
for name, pipe in models.items():
    pipe.fit(X_train, y_train)
    pred = pipe.predict(X_test)
    mae = mean_absolute_error(y_test, pred)
    r2  = r2_score(y_test, pred)
    results[name] = (pipe, mae, r2)
    print(f"{name}: MAE = {mae:,.0f} Tooman | R2 = {r2:.3f}")

# Select and save the best model
best_name = min(results, key=lambda k: results[k][1])
best_pipe, best_mae, best_r2 = results[best_name]
joblib.dump(best_pipe, "ml/model_price.pkl")
print(f"\nBest Model: {best_name} (MAE={best_mae:,.0f}, R2={best_r2:.3f})")
print("Saved to: ml/model_price.pkl")