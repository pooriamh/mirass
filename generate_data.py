import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# تنظیمات برای تکرارپذیری نتایج
np.random.seed(42)
N = 2000

# دسته‌بندی‌ها با بازه قیمتی متفاوت (به تومان)
categories = {
    "خودرو کلاسیک":      (5_000_000_000, 30_000_000_000),
    "ساعت و جواهرات":     (500_000_000,  8_000_000_000),
    "نقاشی و هنر":        (200_000_000,  10_000_000_000),
    "عتیقه‌جات و مسکوکات": (50_000_000,   3_000_000_000),
}

rows = []
for i in range(N):
    cat = np.random.choice(list(categories.keys()))
    lo, hi = categories[cat]
    
    # قیمت پایه واقعی (لگ‌نرمال برای واقع‌گرایی)
    base_price = int(np.exp(np.random.uniform(np.log(lo), np.log(hi))))
    
    # ویژگی‌ها
    age_years        = int(np.random.randint(5, 200))          # قدمت
    views            = int(np.random.lognormal(6, 1))           # بازدید صفحه
    watchers         = int(views * np.random.uniform(0.02, 0.15))  # دنبال‌کننده
    seller_rating    = round(np.random.uniform(1, 5), 1)        # امتیاز فروشنده
    seller_sales     = int(np.random.randint(0, 300))           # تعداد فروش قبلی
    duration_days    = int(np.random.choice([3, 5, 7, 10, 14]))
    start_hour       = int(np.random.randint(0, 24))
    is_weekend       = int(np.random.choice([0, 1], p=[0.7, 0.3]))
    
    # اثر ویژگی‌ها روی قیمت نهایی (منطق واقعی بازار)
    multiplier = (
        1.0
        + 0.10 * np.log1p(views) / 10          # بازدید بیشتر → قیمت بالاتر
        + 0.05 * (watchers / max(views, 1))    # نسبت دنبال‌کننده بالا → رقابت بیشتر
        + 0.08 * (seller_rating - 3)           # فروشنده معتبرتر → قیمت بالاتر
        + 0.02 * min(seller_sales, 100) / 100
        + 0.03 * is_weekend                    # آخر هفته کمی بالاتر
        + np.random.normal(0, 0.12)            # نویز طبیعی بازار
    )
    multiplier = max(multiplier, 0.6)          # کف منطقی
    
    final_price   = int(base_price * multiplier)
    starting_price = int(base_price * np.random.uniform(0.55, 1.5)) # Increased max range
    
    # ساخت برچسب تقلب (قاعده‌محور + نویز)
        # Generate fraud label based on logical anomalies
    is_fraud = 0
    
    
    # Fraud 1: Starting price is way higher than the final price (fake bidding)
    if starting_price > final_price * 1.5:
        is_fraud = 1
    # Fraud 2: Final price is too low compared to base_price
    elif final_price < base_price * 0.5:
        is_fraud = 1
    # Fraud 3: Huge gap between starting price and final price
    elif final_price > starting_price * 5:
        is_fraud = 1
    
    start_date = datetime(2024, 1, 1) + timedelta(days=int(np.random.randint(0, 600)))
    
    rows.append({
        "auction_id":      f"MIR-{1000+i}",
        "category":        cat,
        "age_years":       age_years,
        "views":           views,
        "watchers":        watchers,
        "seller_rating":   seller_rating,
        "seller_sales":    seller_sales,
        "duration_days":   duration_days,
        "start_hour":      start_hour,
        "is_weekend":      is_weekend,
        "starting_price":  starting_price,
        "base_price":      base_price,
        "final_price":     final_price,
        "is_fraud":        is_fraud,
        "start_date":      start_date.date().isoformat(),
    })

df = pd.DataFrame(rows)

# ذخیره در پوشه ml
import os
os.makedirs("ml", exist_ok=True)
df.to_csv("ml/auctions.csv", index=False)

print(f"Generated {len(df)} records -> ml/auctions.csv")

# Use English labels in the terminal preview while keeping Persian categories
# in the CSV so they remain compatible with the website and trained models.
category_labels_en = {
    "خودرو کلاسیک": "Classic cars",
    "ساعت و جواهرات": "Watches and jewelry",
    "نقاشی و هنر": "Paintings and art",
    "عتیقه‌جات و مسکوکات": "Antiques and coins",
}
preview = df.head().copy()
preview["category"] = preview["category"].map(category_labels_en)
print(preview)
print("\nFraud distribution:")
print(df["is_fraud"].value_counts())
