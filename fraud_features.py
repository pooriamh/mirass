"""Feature engineering shared by fraud-model training and prediction."""

FRAUD_THRESHOLD = 0.5


def add_fraud_ratio_features(frame):
    """Add scale-independent price ratios used by the fraud classifier."""
    result = frame.copy()
    starting_price = result["starting_price"]
    final_price = result["final_price"]
    base_price = result["base_price"].clip(lower=1)

    result["starting_to_base"] = starting_price / base_price
    result["final_to_base"] = final_price / base_price
    result["final_to_starting"] = final_price / starting_price.clip(lower=1)
    return result
