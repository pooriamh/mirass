"""Create the three fictional MIRASS UX persona accounts in the local SQLite database.

Run from the project root:
    python scripts/create_persona_accounts.py

Passwords are prompted locally and are never written to this script or printed.
"""
import getpass
import sqlite3
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from werkzeug.security import generate_password_hash


ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "data" / "mirass.sqlite3"

PERSONAS = [
    {
        "username": "arman_rezaei",
        "name": "آرمان رضایی",
        "role": "user",
        "title": "برنامه‌نویس و خریدار کلکسیونی",
        "address": "تهران، ایران",
        "specialty": "جمع‌آوری آثار خاص، ساعت‌های کلکسیونی و بررسی اصالت و ارزش آثار",
        "bio": "۲۷ ساله و علاقه‌مند به فناوری و کلکسیون‌داری. پیش از خرید، مشخصات فنی، اصالت، سابقه مالکیت و ارزش بلندمدت هر اثر را با دقت بررسی می‌کند. تجربه کار با پلتفرم‌های آنلاین را دارد و به اطلاعات شفاف و مستند اهمیت می‌دهد.",
        "avatar": ROOT / "static" / "images" / "personas" / "arman.jpg",
    },
    {
        "username": "kamran_naderi",
        "name": "کامران نادری",
        "role": "user",
        "title": "مدیر کسب‌وکار و سرمایه‌گذار",
        "address": "تهران، ایران",
        "specialty": "سرمایه‌گذاری در آثار ارزشمند، ارزیابی ریسک و خرید دارایی‌های کلکسیونی",
        "bio": "۴۳ ساله و مدیر یک کسب‌وکار. آثار خاص را علاوه بر جنبه هنری، از نظر ارزش اقتصادی، کمیابی، نقدشوندگی و ظرفیت رشد در بلندمدت ارزیابی می‌کند. ترجیح می‌دهد فرایند مزایده روشن، قابل اعتماد و همراه با اطلاعات کامل باشد.",
        "avatar": ROOT / "static" / "images" / "personas" / "kamran.jpg",
    },
    {
        "username": "negar_ahmadi",
        "name": "نگار احمدی",
        "role": "expert",
        "title": "گالری‌دار و متخصص آثار خاص",
        "address": "تهران، ایران",
        "specialty": "معرفی، مستندسازی و ارزیابی آثار هنری و کلکسیونی",
        "bio": "۳۴ ساله و صاحب گالری. در شناسایی، معرفی و ارائه آثار خاص فعالیت می‌کند و برای مستندات، پیشینه تاریخی، وضعیت نگهداری و توضیحات دقیق هر اثر اهمیت زیادی قائل است. به دنبال بستری حرفه‌ای برای معرفی آثار و ارتباط با خریداران جدی است.",
        "avatar": ROOT / "static" / "images" / "personas" / "negar.jpg",
    },
]


def prepare_avatar(path):
    if not path.is_file():
        raise FileNotFoundError(f"تصویر پرسونا پیدا نشد: {path}")
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image = ImageOps.fit(image, (512, 512), method=Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format="WEBP", quality=85)
        return output.getvalue()


def ask_password(username):
    while True:
        password = getpass.getpass(f"رمز عبور برای {username}: ")
        confirmation = getpass.getpass("تکرار رمز عبور: ")
        if password != confirmation:
            print("رمزها یکسان نیستند؛ دوباره تلاش کن.")
            continue
        if not 8 <= len(password) <= 128:
            print("رمز عبور باید بین ۸ تا ۱۲۸ نویسه باشد.")
            continue
        if any(not (char.isascii() and (char.isalnum() or char in "!@#$%^&*()_+-=.?")) for char in password):
            print("فقط از حروف انگلیسی، اعداد و نمادهای مجاز انگلیسی استفاده کن.")
            continue
        return generate_password_hash(password)


def main():
    if not DATABASE.is_file():
        raise SystemExit(
            f"دیتابیس محلی پیدا نشد: {DATABASE}\n"
            "مطمئن شو پروژه را قبلاً اجرا کرده‌ای و مسیر دیتابیس درست است."
        )

    avatars = {p["username"]: prepare_avatar(p["avatar"]) for p in PERSONAS}
    password_hashes = {
        p["username"]: ask_password(p["username"]) for p in PERSONAS
    }

    connection = sqlite3.connect(DATABASE, timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version != 2:
            raise RuntimeError(
                f"نسخه ساختار دیتابیس {version} است؛ نسخه مورد انتظار 2 است. "
                "هیچ تغییری اعمال نشد."
            )

        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(users)")
        }
        required = {
            "username", "password_hash", "role", "name", "title", "phone",
            "address", "specialty", "bio", "verified_phone", "avatar",
        }
        if not required.issubset(columns):
            raise RuntimeError("ساختار جدول users با نسخه مورد انتظار مطابقت ندارد.")

        connection.execute("BEGIN IMMEDIATE")
        usernames = [p["username"] for p in PERSONAS]
        placeholders = ",".join("?" for _ in usernames)
        existing = connection.execute(
            f"SELECT username FROM users WHERE username IN ({placeholders})",
            usernames,
        ).fetchall()
        if existing:
            names = ", ".join(row["username"] for row in existing)
            raise RuntimeError(
                f"این نام کاربری از قبل وجود دارد: {names}. "
                "برای جلوگیری از بازنویسی حساب‌ها، هیچ تغییری اعمال نشد."
            )

        for persona in PERSONAS:
            connection.execute(
                """
                INSERT INTO users (
                    username, password_hash, role, name, title, phone,
                    address, specialty, bio, verified_phone, avatar
                ) VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, NULL, ?)
                """,
                (
                    persona["username"],
                    password_hashes[persona["username"]],
                    persona["role"],
                    persona["name"],
                    persona["title"],
                    persona["address"],
                    persona["specialty"],
                    persona["bio"],
                    avatars[persona["username"]],
                ),
            )

        connection.commit()
        print("\nهر سه حساب با موفقیت در دیتابیس لوکال ساخته شدند:")
        for persona in PERSONAS:
            print(f"- {persona['name']} | {persona['username']} | نقش: {persona['role']}")
        print("شماره موبایل برای هر سه حساب خالی و تأییدنشده است.")
        print("رمزها فقط همان‌هایی هستند که هنگام اجرا وارد کردی؛ آن‌ها را امن نگه دار.")
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    main()
