import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    confusion_matrix,
    roc_auc_score,
)
from fraud_features import FRAUD_THRESHOLD, add_fraud_ratio_features

# Load dataset
df = add_fraud_ratio_features(pd.read_csv("ml/auctions.csv"))

features = [
    "category", "age_years", "views", "watchers",
    "seller_rating", "seller_sales",
    "starting_price", "final_price", "base_price",
    "starting_to_base", "final_to_base", "final_to_starting",
]
target = "is_fraud"

X = df[features]
y = df[target]

cat_cols = ["category"]
num_cols = [c for c in features if c not in cat_cols]

preprocessor = ColumnTransformer([
    ("cat", OneHotEncoder(handle_unknown="ignore"), cat_cols),
    ("num", StandardScaler(), num_cols),
])

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

# Using RandomForest which is great for non-linear rules like "price > x"
clf = Pipeline([
    ("prep", preprocessor),
    ("model", RandomForestClassifier(
        n_estimators=300, max_depth=10, random_state=42, class_weight="balanced"
    )),
])
clf.fit(X_train, y_train)

proba = clf.predict_proba(X_test)[:, 1]
pred = (proba >= FRAUD_THRESHOLD).astype(int)

print("=== RandomForest Classifier (Fraud Detection) ===")
print(classification_report(
    y_test, pred, target_names=["Safe", "Suspicious"], zero_division=0
))
print(f"AUC: {roc_auc_score(y_test, proba):.3f}")
print(f"Average precision: {average_precision_score(y_test, proba):.3f}")
print("Confusion matrix (rows=true, columns=predicted; Safe, Suspicious):")
print(confusion_matrix(y_test, pred, labels=[0, 1]))

# Keep the report based on the held-out test set, then train the saved model on
# all available rows for deployment.
clf.fit(X, y)
joblib.dump(clf, "ml/model_fraud.pkl")
print("\nSaved full-data model to: ml/model_fraud.pkl")
