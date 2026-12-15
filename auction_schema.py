"""Shared catalog taxonomy and valuation input contract for Flask, UI and Telegram."""
import math

# Keep the first four identifiers stable for existing Telegram drafts and products.
CATEGORIES = [
    ("cars", "خودرو و وسایل نقلیه", ["برند", "مدل", "سال ساخت", "کارکرد کیلومتر", "وضعیت قطعات اصلی"]),
    ("horology", "ساعت", ["برند", "رفرنس", "مکانیزم", "سابقه سرویس", "جعبه و مدارک"]),
    ("art", "نقاشی و آثار هنری", ["هنرمند", "تکنیک", "ابعاد", "امضا", "مدارک انتساب"]),
    ("antiques", "عتیقه و اشیای تاریخی", ["دوره", "جنس", "ابعاد", "منشأ", "مدارک مالکیت"]),
    ("jewelry", "جواهرات و سنگ‌های قیمتی", ["فلز و عیار", "وزن", "نوع سنگ", "تراش", "گواهی آزمایشگاه"]),
    ("carpets", "فرش و منسوجات", ["محل بافت", "جنس تار و پود", "ابعاد", "رج‌شمار", "وضعیت مرمت"]),
    ("coins", "سکه، اسکناس و تمبر", ["کشور", "سال ضرب یا انتشار", "عیار", "گرید", "مرجع گواهی"]),
    ("books", "کتاب، نسخه خطی و اسناد", ["پدیدآورنده", "تاریخ چاپ یا کتابت", "زبان", "صفحات", "وضعیت جلد و اوراق"]),
    ("instruments", "ساز و تجهیزات موسیقی", ["سازنده", "مدل", "شماره سریال", "جنس", "وضعیت عملکرد"]),
    ("cameras", "دوربین و تجهیزات عکاسی", ["برند", "مدل", "لنز", "شماره سریال", "وضعیت شاتر و اپتیک"]),
    ("electronics", "الکترونیک و فناوری", ["برند", "مدل", "مشخصات فنی", "سال ساخت", "وضعیت عملکرد"]),
    ("furniture", "مبلمان و دکوراسیون", ["سازنده", "سبک", "جنس", "ابعاد", "مرمت و اتصالات"]),
    ("ceramics", "سفال، چینی و شیشه", ["سازنده یا کارگاه", "دوره", "جنس و لعاب", "ابعاد", "ترک و لب‌پریدگی"]),
    ("collectibles", "یادگاری و کلکسیونی", ["موضوع", "تولیدکننده", "سال", "شماره نسخه", "مدارک منشأ"]),
    ("fashion", "پوشاک، کیف و اکسسوری", ["برند", "مدل", "جنس", "اندازه", "شماره سریال و متعلقات"]),
    ("equipment", "ابزار و تجهیزات تخصصی", ["سازنده", "مدل", "ظرفیت", "ساعات کارکرد", "وضعیت عملکرد"]),
    ("other", "سایر کالاها", ["سازنده", "مدل", "جنس", "ابعاد", "وضعیت"]),
]
CATEGORY_MAP = {key: label for key, label, _ in CATEGORIES}
CATEGORY_ALIASES = {"classic_car": "cars", "watches": "horology", "خودرو کلاسیک": "cars",
                    "ساعت و جواهرات": "horology", "نقاشی و هنر": "art", "عتیقه‌جات و مسکوکات": "antiques"}


def number(key, label, default=0, maximum=1_000_000, minimum=0, step=1, group="demand"):
    return dict(key=key, label=label, type="number", default=default, min=minimum,
                max=maximum, step=step, group=group)


def choice(key, label, options, default, group="item"):
    return dict(key=key, label=label, type="select", options=options, default=default, group=group)


FIELDS = [
    choice("phase", "مرحله تخمین", {"before": "پیش از مزایده", "live": "حین مزایده"}, "before", "auction"),
    number("age_years", "قدمت (سال)", 25, 3000, group="item"),
    choice("condition", "وضعیت سلامت", {"poor": "نیازمند تعمیر", "fair": "متوسط", "good": "خوب", "excellent": "بسیار خوب", "mint": "در حد نو"}, "good"),
    choice("restoration", "وضعیت مرمت", {"unknown": "نامشخص", "none": "بدون مرمت گزارش‌شده", "minor": "مرمت جزئی", "major": "مرمت اساسی"}, "unknown"),
    choice("authenticity", "مدارک اصالت", {"unknown": "بررسی نشده", "seller_claim": "اظهار فروشنده", "documented": "مدارک قابل بررسی", "expert_report": "گزارش کارشناس"}, "unknown"),
    choice("provenance", "سابقه مالکیت", {"unknown": "نامشخص", "partial": "بخشی مستند", "documented": "مستند"}, "unknown"),
    choice("rarity", "کمیابی اعلام‌شده", {"unknown": "نامشخص", "common": "معمول", "limited": "تولید محدود", "rare": "کمیاب", "unique": "تک‌نسخه"}, "unknown"),
    number("edition_size", "تیراژ (۰ یعنی نامشخص)", 0, group="item"),
    choice("signed", "امضا", {"unknown": "نامشخص", "no": "ندارد", "yes": "دارد"}, "unknown"),
    number("comparable_price", "میانه قیمت فروش نمونه‌های مشابه (تومان)", 0, 9e15, group="market"),
    number("comparable_count", "تعداد معاملات مشابه", 0, 10000, group="market"),
    number("comparable_age_days", "سن معاملات مشابه (روز)", 0, 3650, group="market"),
    number("views", "بازدید یکتا", 100), number("watchers", "دنبال‌کنندگان محصول", 0),
    number("registered_bidders", "ثبت‌نام‌کنندگان همین مزایده", 0),
    number("verified_bidders", "شرکت‌کنندگان احراز هویت‌شده", 0),
    number("deposit_bidders", "شرکت‌کنندگان دارای ودیعه", 0),
    number("unique_bidders", "پیشنهاددهندگان یکتا", 0),
    number("bid_count", "تعداد پیشنهادهای ثبت‌شده", 0, 10_000_000),
    number("bids_last_hour", "پیشنهادهای یک ساعت اخیر", 0, 10_000_000),
    number("bid_increment_pct", "میانگین افزایش بین پیشنهادها (درصد)", 0, 1000, step=0.1),
    number("current_bid", "آخرین پیشنهاد واقعی (تومان، ۰ یعنی ندارد)", 0, 9e15),
    number("seller_rating", "امتیاز فروشنده از ۵", 4, 5, 1, 0.1, "auction"),
    number("seller_sales", "فروش‌های قبلی فروشنده", 0, group="auction"),
    number("reserve_price", "قیمت ذخیره (تومان، ۰ یعنی تعیین نشده)", 0, 9e15, group="auction"),
    number("duration_days", "مدت مزایده (روز)", 7, 90, 1, group="auction"),
    number("hours_remaining", "زمان باقی‌مانده (ساعت)", 168, 2160, group="auction"),
    number("shipping_cost", "هزینه ارسال (تومان)", 0, 9e15, group="auction"),
    number("buyer_fee_pct", "کارمزد خریدار (درصد)", 0, 100, step=0.1, group="auction"),
]
TEXT_FIELDS = [
    dict(key="maker", label="برند، سازنده یا هنرمند"), dict(key="model", label="مدل یا رفرنس"),
    dict(key="material", label="جنس و مواد"), dict(key="dimensions", label="ابعاد یا وزن"),
    dict(key="damage_notes", label="شرح آسیب و مرمت"), dict(key="document_notes", label="شرح مدارک و منشأ"),
    dict(key="comparable_source", label="منبع و تاریخ فروش‌های مشابه"),
]


def schema():
    return {"categories": [dict(id=k, label=v, specs=s) for k, v, s in CATEGORIES],
            "fields": FIELDS, "text_fields": TEXT_FIELDS}


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("اطلاعات باید یک شیء JSON باشد.")
    category = CATEGORY_ALIASES.get(data.get("category"), data.get("category", "cars"))
    if category not in CATEGORY_MAP:
        raise ValueError("دسته‌بندی معتبر نیست.")
    result = {"category": category}
    for field in [number("starting_price", "قیمت شروع", 0, 9e15, 1)] + FIELDS:
        value = data.get(field["key"], field["default"])
        if field["type"] == "select":
            if value not in field["options"]:
                raise ValueError(f"{field['label']}: گزینه معتبر انتخاب کنید.")
        else:
            try:
                if isinstance(value, bool):
                    raise ValueError
                value = float(value)
                if not math.isfinite(value) or not field["min"] <= value <= field["max"]:
                    raise ValueError
                if field["step"] == 1:
                    if not value.is_integer():
                        raise ValueError
                    value = int(value)
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f"{field['label']}: عدد معتبر بین {field['min']:g} و {field['max']:g} وارد کنید.") from None
        result[field["key"]] = value
    for field in TEXT_FIELDS:
        text = data.get(field["key"], "")
        if not isinstance(text, str) or len(text) > 1000:
            raise ValueError(f"{field['label']}: متن حداکثر ۱۰۰۰ حرف باشد.")
        result[field["key"]] = text.strip()
    for smaller, larger in [("verified_bidders", "registered_bidders"), ("deposit_bidders", "verified_bidders"),
                            ("unique_bidders", "registered_bidders"), ("unique_bidders", "bid_count"),
                            ("bids_last_hour", "bid_count")]:
        if result[smaller] > result[larger]:
            labels = {f["key"]: f["label"] for f in FIELDS}
            raise ValueError(f"{labels[smaller]} نمی‌تواند بیشتر از {labels[larger]} باشد.")
    if bool(result["comparable_price"]) != bool(result["comparable_count"]):
        raise ValueError("قیمت و تعداد معاملات مشابه را با هم وارد کنید یا هر دو را صفر بگذارید.")
    if result["hours_remaining"] > result["duration_days"] * 24:
        raise ValueError("زمان باقی‌مانده نمی‌تواند از کل مدت مزایده بیشتر باشد.")
    return result
