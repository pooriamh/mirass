"""Private admin product intake. Run one worker beside Flask: python telegram_bot.py."""

import io
import json
import logging
import os
import sqlite3
import time
import uuid
import warnings
from contextlib import contextmanager
from pathlib import Path

import requests
from dotenv import load_dotenv
from PIL import Image, ImageOps, UnidentifiedImageError

from auction_schema import CATEGORIES as CATALOG_CATEGORIES
from product_catalog import add_product, load_catalog, write_catalog

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 5 * 1024 * 1024
MAX_PHOTOS = 10
TELEGRAM_CATEGORIES = {str(index): (key, label)
                       for index, (key, label, _specs) in enumerate(CATALOG_CATEGORIES, 1)}
PROMPTS = {
    "title": "نام محصول را بفرستید (حداکثر ۲۰۰ حرف).",
    "category": "دسته‌بندی را انتخاب کنید:\n" + "\n".join(
        f"{index}: {label}" for index, (_key, label, _specs) in enumerate(CATALOG_CATEGORIES, 1)),
    "price": "قیمت پایه را به تومان بفرستید؛ مثلاً ۲۵۰۰۰۰۰.",
    "description": "توضیحات محصول را بفرستید (حداکثر ۲۰۰۰ حرف).",
    "specs": "مشخصات را هرکدام در یک خط به شکل «جنس: برنج» بفرستید. برای عبور /skip بزنید.",
    "note": "اگر نظر کارشناس دارید بفرستید؛ در غیر این صورت /skip بزنید.",
    "photos": "عکس‌ها را تکی یا به‌صورت آلبوم بفرستید (۱ تا ۱۰ عکس، هر عکس حداکثر ۵ مگابایت). اولین عکس، عکس اصلی است. سپس /preview و برای ثبت در سایت /publish را بزنید.",
}
COMMANDS = {
    "start": "شروع و ادامهٔ کار", "help": "راهنمای دستورها", "new": "ثبت محصول جدید",
    "list": "فهرست محصولات سایت", "view": "مشاهدهٔ اطلاعات محصول",
    "edit": "ویرایش اطلاعات محصول", "delete": "حذف محصول با تأیید",
    "confirm": "تأیید حذف انتخاب‌شده", "preview": "پیش‌نمایش محصول جدید",
    "publish": "انتشار محصول جدید", "skip": "عبور از مرحلهٔ اختیاری",
    "cancel": "لغو عملیات جاری", "status": "وضعیت ربات و پیش‌نویس", "id": "شناسهٔ تلگرام من",
}
HELP = "\n".join(f"/{command} — {description}" for command, description in COMMANDS.items())
EDIT_FIELDS = {"1": ("title", "نام"), "2": ("price", "قیمت پایه"),
               "3": ("description", "توضیحات"), "4": ("note", "نظر کارشناس")}


def normalize_number(text):
    return text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


class TelegramError(Exception):
    pass


class Telegram:
    def __init__(self, token):
        self.base = f"https://api.telegram.org/bot{token}/"
        self.file_base = f"https://api.telegram.org/file/bot{token}/"
        self.session = requests.Session()

    def call(self, method, **payload):
        try:
            response = self.session.post(self.base + method, json=payload, timeout=(10, 45))
            response.raise_for_status()
            data = response.json()
            if not data.get("ok"):
                raise TelegramError("Telegram API rejected the request.")
            return data["result"]
        except (requests.RequestException, ValueError, KeyError) as exc:
            # requests exceptions can contain the token-bearing URL. Never log them.
            raise TelegramError("Telegram connection failed.") from None

    def download_image(self, file_id):
        info = self.call("getFile", file_id=file_id)
        if info.get("file_size", 0) > MAX_BYTES:
            raise ValueError("حجم عکس باید حداکثر ۵ مگابایت باشد.")
        try:
            with self.session.get(self.file_base + info["file_path"], stream=True, timeout=(10, 30)) as response:
                response.raise_for_status()
                raw = bytearray()
                for chunk in response.iter_content(65536):
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES:
                        raise ValueError("حجم عکس باید حداکثر ۵ مگابایت باشد.")
        except (requests.RequestException, KeyError):
            raise TelegramError("Image download failed.") from None
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(raw)) as source:
                    if source.format not in {"JPEG", "PNG", "WEBP"} or source.width * source.height > 20_000_000:
                        raise ValueError("عکس باید JPEG، PNG یا WebP و حداکثر ۲۰ مگاپیکسل باشد.")
                    image = ImageOps.exif_transpose(source).convert("RGB")
                    image.thumbnail((2400, 2400))
                    output = io.BytesIO()
                    image.save(output, format="JPEG", quality=90)
                    return output.getvalue()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise ValueError("فایل تصویر معتبر نیست یا ابعاد آن بیش از حد بزرگ است.") from None


@contextmanager
def worker_lock(path):
    """Only one polling worker may write this catalog, including on Windows."""
    with path.open("a+b") as handle:
        handle.seek(0)
        handle.write(b"0")
        handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Another Telegram worker is already running.") from None
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


class ProductBot:
    def __init__(self, telegram, admins, database, image_dir=None):
        self.telegram = telegram
        self.admins = admins
        self.db = sqlite3.connect(database)
        self.image_dir = image_dir or ROOT / "static" / "images" / "telegram"
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS drafts (user_id INTEGER PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS cursor (id INTEGER PRIMARY KEY CHECK(id=1), offset INTEGER NOT NULL);
            INSERT OR IGNORE INTO cursor VALUES (1, 0);
            CREATE TABLE IF NOT EXISTS operations (user_id INTEGER PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS deleted_products
                (operation_id TEXT PRIMARY KEY, product_id TEXT NOT NULL, body TEXT NOT NULL);
        """)

    @property
    def offset(self):
        return self.db.execute("SELECT offset FROM cursor WHERE id=1").fetchone()[0]

    def save(self, user_id, draft):
        self.db.execute("INSERT OR REPLACE INTO drafts VALUES (?, ?)",
                        (user_id, json.dumps(draft, ensure_ascii=False)))

    def save_operation(self, user_id, operation):
        self.db.execute("INSERT OR REPLACE INTO operations VALUES (?, ?)",
                        (user_id, json.dumps(operation, ensure_ascii=False)))

    def manage(self, user_id, command, argument, text, draft):
        catalog = load_catalog()
        row = self.db.execute("SELECT body FROM operations WHERE user_id=?", (user_id,)).fetchone()
        operation = json.loads(row[0]) if row else None
        if command == "/status":
            return (f"ربات فعال است.\nمحصولات سایت: {len(catalog)}\n"
                    f"پیش‌نویس: {PROMPTS[draft['step']] if draft else 'ندارید'}\n"
                    f"عملیات مدیریت: {operation['action'] if operation else 'ندارید'}")
        if command == "/list":
            return self.product_list(catalog)
        if command in {"/view", "/edit", "/delete"}:
            if draft and command != "/view":
                return "ابتدا محصول جدید را منتشر کنید یا با /cancel پیش‌نویس را لغو کنید."
            action = command[1:]
            operation = {"action": action, "choices": list(catalog), "created": time.time()}
            self.save_operation(user_id, operation)
            if not argument:
                return self.product_list(catalog) + "\nشماره یا شناسهٔ محصول را بفرستید. /cancel لغو می‌کند."
            text = argument
        elif command == "/confirm":
            if not operation or operation.get("stage") != "confirm":
                return "حذفی در انتظار تأیید نیست. ابتدا /delete را بزنید."
        elif command or not operation:
            return None
        if not operation:
            return None
        if time.time() - operation["created"] > 600:
            self.db.execute("DELETE FROM operations WHERE user_id=?", (user_id,))
            return "مهلت عملیات تمام شده است. دوباره /view، /edit یا /delete را بزنید."
        if "key" not in operation:
            key = text.strip()
            numeric = normalize_number(key)
            if key not in catalog and numeric.isascii() and numeric.isdigit() and len(numeric) < 10:
                index = int(numeric) - 1
                if 0 <= index < len(operation["choices"]):
                    key = operation["choices"][index]
            if key not in catalog:
                return "محصول پیدا نشد. شماره یا شناسهٔ یکی از محصولات فهرست را بفرستید."
            operation["key"] = key
            operation["original"] = catalog[key]
            if operation["action"] == "view":
                self.db.execute("DELETE FROM operations WHERE user_id=?", (user_id,))
                product = catalog[key]
                return (f"شناسه: {key}\nنام: {product['title']}\nقیمت پایه: {product['basePrice']:,} تومان\n"
                        f"توضیحات: {product.get('listing', {}).get('summary', '')}\n"
                        + "\n".join(f"{s['label']}: {s['value']}" for s in product.get('specs', []))
                        + f"\nنظر کارشناس: {product.get('expertNote') or 'ثبت نشده'}\n"
                        f"تعداد عکس‌ها: {1 + len(product.get('thumbnails', []))}")
            operation["stage"] = "confirm" if operation["action"] == "delete" else "field"
            self.save_operation(user_id, operation)
            if operation["stage"] == "confirm":
                return (f"محصول «{catalog[key]['title']}» از سایت حذف شود؟\n"
                        "برای تأیید /confirm و برای انصراف /cancel را بزنید.\nنسخهٔ اطلاعات و عکس‌ها برای بازیابی دستی حفظ می‌شود.")
            return "کدام بخش ویرایش شود؟\n" + "\n".join(f"{n}: {label}" for n, (_, label) in EDIT_FIELDS.items())
        key = operation["key"]
        if operation["stage"] == "confirm" and command != "/confirm":
            return "برای تأیید حذف /confirm و برای انصراف /cancel را بزنید."
        if operation["stage"] == "field":
            field = normalize_number(text)
            if field not in EDIT_FIELDS:
                return "شمارهٔ بخش را از ۱ تا ۴ بفرستید."
            operation["field"] = EDIT_FIELDS[field][0]
            operation["stage"] = "value"
            self.save_operation(user_id, operation)
            return f"مقدار جدید «{EDIT_FIELDS[field][1]}» را بفرستید. برای انصراف /cancel بزنید."
        if catalog.get(key) != operation["original"]:
            self.db.execute("DELETE FROM operations WHERE user_id=?", (user_id,))
            return "این محصول حذف یا توسط مدیر دیگری تغییر کرده است. دوباره محصول را انتخاب کنید."
        if operation["stage"] == "confirm":
            # Archive durably before changing the separate JSON catalog.
            archive_id = f"{user_id}-{operation['created']}"
            self.db.execute("INSERT OR IGNORE INTO deleted_products VALUES (?, ?, ?)",
                            (archive_id, key, json.dumps(catalog[key], ensure_ascii=False)))
            self.db.commit()
            del catalog[key]
            write_catalog(catalog)
            result = "محصول از سایت حذف شد. صفحهٔ سایت را تازه کنید."
        else:
            field = operation["field"]
            limit = {"title": 200, "description": 2000, "note": 1000, "price": 30}[field]
            if not text or len(text) > limit:
                return f"مقدار باید بین ۱ تا {limit} حرف باشد."
            product = catalog[key]
            if field == "price":
                value = normalize_number(text).replace(",", "").replace("٬", "").replace(" ", "")
                if not value.isascii() or not value.isdigit() or not 0 < int(value) <= 9_000_000_000_000_000:
                    return "قیمت باید عدد صحیح مثبت به تومان باشد."
                product["basePrice"] = int(value)
                product["currentBid"] = max([int(value)] + [bid["amount"] for bid in product.get("bids", [])])
            elif field == "description":
                product.setdefault("listing", {})["summary"] = text
                if product["listing"].get("featured"):
                    product["listing"]["featured"]["summary"] = text
            else:
                product["title" if field == "title" else "expertNote"] = text
            write_catalog(catalog)
            result = "تغییرات در سایت ذخیره شد. صفحهٔ سایت را تازه کنید."
        self.db.execute("DELETE FROM operations WHERE user_id=?", (user_id,))
        return result

    def product_list(self, catalog):
        if not catalog:
            return "هنوز محصولی در سایت نیست. با /new محصول بسازید."
        return "محصولات سایت:\n" + "\n\n".join(
            f"{index}. {product['title']}\nشناسه: {key}"
            for index, (key, product) in enumerate(catalog.items(), 1))

    def summary(self, draft):
        category = TELEGRAM_CATEGORIES[draft["category"]][1]
        specs = "\n".join(f"{item['label']}: {item['value']}" for item in draft.get("specs", []))
        return (f"نام: {draft['title']}\nدسته: {category}\nقیمت پایه: {draft['price']:,} تومان\n"
                f"توضیحات: {draft['description']}\n{specs}\n"
                f"نظر کارشناس: {draft.get('note') or 'ثبت نشده'}\nعکس‌ها: {len(draft['photos'])}\n"
                "برای انتشار /publish و برای لغو /cancel را بزنید.")

    def process(self, update):
        """Commit state and cursor together before sending replies; retries are idempotent."""
        if update["update_id"] < self.offset:
            return None
        with self.db:
            result = self.handle(update)
            self.db.execute("UPDATE cursor SET offset=? WHERE id=1", (update["update_id"] + 1,))
        return result

    def handle(self, update):
        message = update.get("message", {})
        user_id = message.get("from", {}).get("id")
        chat = message.get("chat", {})
        if chat.get("type") != "private" or not user_id or message.get("from", {}).get("is_bot"):
            return None
        text = message.get("text", "").strip()
        command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        if command == "/id":
            return chat["id"], f"شناسهٔ تلگرام شما: {user_id}"
        if user_id not in self.admins:
            return chat["id"], "دسترسی ثبت محصول ندارید. با /id شناسهٔ خود را ببینید و به مدیر سایت بدهید."
        row = self.db.execute("SELECT body FROM drafts WHERE user_id=?", (user_id,)).fetchone()
        draft = json.loads(row[0]) if row else None
        reply = lambda content: (chat["id"], content)
        if command in {"/start", "/help"}:
            return reply(HELP + ("\n\n" + PROMPTS[draft["step"]] if draft else ""))
        if command == "/cancel":
            pending = self.db.execute("SELECT 1 FROM operations WHERE user_id=?", (user_id,)).fetchone()
            if pending:
                self.db.execute("DELETE FROM operations WHERE user_id=?", (user_id,))
                return reply("عملیات مدیریت لغو شد.")
            self.clean_photos(draft)
            self.db.execute("DELETE FROM drafts WHERE user_id=?", (user_id,))
            return reply("پیش‌نویس لغو شد. برای شروع /new را بزنید.")
        if command == "/new":
            self.db.execute("DELETE FROM operations WHERE user_id=?", (user_id,))
            if draft:
                return reply("یک پیش‌نویس باز دارید. برای ادامه /start یا برای لغو /cancel را بزنید.")
            draft = {"id": "tg-" + uuid.uuid4().hex, "step": "title", "photos": []}
            self.save(user_id, draft)
            return reply(PROMPTS["title"])
        argument = text.partition(" ")[2].strip() if command else ""
        management_reply = self.manage(user_id, command, argument, text, draft)
        if management_reply is not None:
            return reply(management_reply)
        if not draft:
            return reply("برای ثبت محصول /new را بزنید.")
        if command in {"/preview", "/publish"}:
            if draft["step"] != "photos" or not draft["photos"]:
                return reply("اطلاعات و حداقل یک عکس لازم است.\n" + PROMPTS[draft["step"]])
            if command == "/preview":
                return reply(self.summary(draft))
            category, label = TELEGRAM_CATEGORIES[draft["category"]]
            product = {
                "id": draft["id"], "title": draft["title"],
                "lotNumber": "کالای جدید • " + label,
                "listing": {"categories": [category], "tag": label,
                            "summary": draft["description"], "remainingTime": "تازه اضافه شده"},
                "primaryImg": draft["photos"][0], "thumbnails": draft["photos"][1:],
                "basePrice": draft["price"], "currentBid": draft["price"],
                "specs": draft.get("specs", []), "expertNote": draft.get("note", ""),
                "bids": [],
            }
            add_product(product)
            self.db.execute("DELETE FROM drafts WHERE user_id=?", (user_id,))
            return reply(f"محصول «{draft['title']}» در سایت منتشر شد. صفحهٔ سایت را تازه کنید.\nبرای محصول بعدی /new را بزنید.")
        if command and command != "/skip":
            return reply("دستور شناخته نشد.\n" + PROMPTS[draft["step"]])
        step = draft["step"]
        if command == "/skip" and step not in {"specs", "note"}:
            return reply("این مرحله قابل رد کردن نیست.\n" + PROMPTS[step])
        try:
            if step == "photos":
                photo = (message.get("photo") or [None])[-1] or message.get("document")
                if not photo:
                    return reply(PROMPTS[step])
                if len(draft["photos"]) >= MAX_PHOTOS:
                    return reply("حداکثر ۱۰ عکس مجاز است. /preview یا /publish را بزنید.")
                if photo.get("file_size", 0) > MAX_BYTES:
                    raise ValueError("حجم عکس باید حداکثر ۵ مگابایت باشد.")
                raw = self.telegram.download_image(photo["file_id"])
                self.image_dir.mkdir(parents=True, exist_ok=True)
                filename = f"{draft['id']}-{update['update_id']}.jpg"
                (self.image_dir / filename).write_bytes(raw)
                draft["photos"].append("images/telegram/" + filename)
                self.save(user_id, draft)
                return reply(f"عکس {len(draft['photos'])} دریافت شد. عکس بعدی را بفرستید یا /preview و /publish را بزنید.")
            if not text:
                return reply("در این مرحله متن بفرستید.\n" + PROMPTS[step])
            if step == "title":
                if not 1 <= len(text) <= 200:
                    raise ValueError("نام باید بین ۱ تا ۲۰۰ حرف باشد.")
                draft["title"], draft["step"] = text, "category"
            elif step == "category":
                value = normalize_number(text)
                if value not in TELEGRAM_CATEGORIES:
                    raise ValueError(PROMPTS[step])
                draft["category"], draft["step"] = value, "price"
            elif step == "price":
                value = normalize_number(text).replace(",", "").replace("٬", "").replace(" ", "")
                if not value.isascii() or not value.isdigit() or not 0 < int(value) <= 9_000_000_000_000_000:
                    raise ValueError("قیمت باید عدد صحیح مثبت به تومان باشد.")
                draft["price"], draft["step"] = int(value), "description"
            elif step == "description":
                if len(text) > 2000:
                    raise ValueError("توضیحات حداکثر ۲۰۰۰ حرف باشد.")
                draft["description"], draft["step"] = text, "specs"
            elif step == "specs":
                specs = []
                if command != "/skip":
                    for line in text.splitlines():
                        label, sep, value = line.partition(":")
                        if not sep or not label.strip() or not value.strip() or len(label) > 60 or len(value) > 200:
                            raise ValueError("هر مشخصه را به شکل «جنس: برنج» بنویسید؛ نام حداکثر ۶۰ و مقدار حداکثر ۲۰۰ حرف.")
                        specs.append({"label": label.strip(), "value": value.strip()})
                    if len(specs) > 10:
                        raise ValueError("حداکثر ۱۰ مشخصه وارد کنید.")
                draft["specs"], draft["step"] = specs, "note"
            elif step == "note":
                if len(text) > 1000:
                    raise ValueError("نظر کارشناس حداکثر ۱۰۰۰ حرف باشد.")
                draft["note"], draft["step"] = ("" if command == "/skip" else text), "photos"
            self.save(user_id, draft)
            return reply(PROMPTS[draft["step"]])
        except ValueError as exc:
            return reply(str(exc))

    def clean_photos(self, draft):
        if not draft:
            return
        # A crash after catalog publication must never remove published images.
        from product_catalog import load_catalog
        if draft["id"] in load_catalog():
            return
        for photo in draft["photos"]:
            (self.image_dir / Path(photo).name).unlink(missing_ok=True)


def main():
    load_dotenv(ROOT / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    try:
        admins = {int(value.strip()) for value in os.getenv("TELEGRAM_ADMIN_IDS", "").split(",") if value.strip()}
        if any(value <= 0 for value in admins):
            raise ValueError
    except ValueError:
        raise SystemExit("TELEGRAM_ADMIN_IDS must contain positive numeric user IDs separated by commas.")
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in the local .env file.")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    telegram = Telegram(token)
    try:
        with worker_lock(data_dir / "telegram.lock"):
            # Do not silently remove an existing webhook configured by the owner.
            webhook = telegram.call("getWebhookInfo")
            if webhook.get("url"):
                raise SystemExit("This bot has a webhook. Remove it or use a new BotFather bot for polling.")
            bot = ProductBot(telegram, admins, data_dir / "telegram.sqlite3")
            logging.info("Telegram worker started. %d admin(s) configured. Use /id to find your user ID.", len(admins))
            try:
                while True:
                    try:
                        updates = telegram.call("getUpdates", offset=bot.offset, timeout=30, allowed_updates=["message"])
                        for update in updates:
                            result = bot.process(update)
                            if result:
                                try:
                                    for start in range(0, len(result[1]), 3900):
                                        telegram.call("sendMessage", chat_id=result[0], text=result[1][start:start + 3900])
                                except TelegramError:
                                    logging.warning("Reply delivery failed; saved progress is available via /start.")
                    except (TelegramError, OSError, sqlite3.Error):
                        logging.warning("Request or storage operation failed; retrying in 3 seconds.")
                        time.sleep(3)
            finally:
                bot.db.close()
    except (TelegramError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
