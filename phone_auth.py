"""Phone verification, one-use password recovery and normalized profile images."""
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
import warnings

import requests
from flask import current_app, jsonify, request, send_file, session
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.security import generate_password_hash

from accounts import bp, db, credentials, begin_session, current_user, csrf_token, public_user

OTP_LIFETIME = 300
RESEND_SECONDS = 120
MAX_ATTEMPTS = 5


def migrate_phone_auth(connection):
    if connection.execute('PRAGMA user_version').fetchone()[0] < 2:
        connection.executescript('''
            BEGIN IMMEDIATE;
            ALTER TABLE users ADD COLUMN verified_phone TEXT;
            ALTER TABLE users ADD COLUMN avatar BLOB;
            CREATE UNIQUE INDEX users_verified_phone ON users(verified_phone) WHERE verified_phone IS NOT NULL;
            CREATE TABLE phone_challenges (
                id TEXT PRIMARY KEY, purpose TEXT NOT NULL, phone TEXT NOT NULL,
                code_hash TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}', user_id INTEGER,
                expires_at INTEGER NOT NULL, sent_at INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0, status INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE otp_deliveries (phone TEXT NOT NULL, address TEXT NOT NULL, sent_at INTEGER NOT NULL);
            CREATE INDEX otp_delivery_time ON otp_deliveries(sent_at);
            PRAGMA user_version=2;
            COMMIT;
        ''')


def normalize_phone(value):
    if not isinstance(value, str):
        raise ValueError('شمارهٔ موبایل را وارد کنید.')
    phone = value.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
    if not re.fullmatch(r'09\d{9}', phone, flags=re.ASCII):
        raise ValueError('شمارهٔ موبایل باید ۱۱ رقم و با ۰۹ شروع شود؛ مثال: ۰۹۱۲۳۴۵۶۷۸۹')
    return phone


def digest_code(challenge_id, code):
    return hmac.new(current_app.secret_key.encode(), f'{challenge_id}:{code}'.encode(), hashlib.sha256).hexdigest()


def deliver_code(phone, code):
    sender = current_app.config.get('OTP_SENDER')
    if sender:
        sender(phone, code)
        return 'test'
    mode = os.getenv('SMS_MODE', 'console').strip().lower()
    if mode == 'console':
        if request.remote_addr not in {'127.0.0.1', '::1'}:
            raise RuntimeError('ارسال پیامک تنظیم نشده است؛ حالت محلی فقط روی همین دستگاه فعال است.')
        # Never return development codes through the public API or store them as plaintext.
        print(f'[LOCAL OTP - NOT SMS] {phone}: {code}', flush=True)
        return 'console'
    if mode != 'kavenegar':
        raise RuntimeError('تنظیمات سرویس پیامک معتبر نیست.')
    key, template = os.getenv('KAVENEGAR_API_KEY', ''), os.getenv('KAVENEGAR_OTP_TEMPLATE', '')
    if not key or not template:
        raise RuntimeError('کلید و قالب سرویس پیامک در سرور تنظیم نشده است.')
    try:
        response = requests.post(f'https://api.kavenegar.com/v1/{key}/verify/lookup.json',
                                 data={'receptor': phone, 'token': code, 'template': template}, timeout=(5, 15))
        response.raise_for_status()
        if response.json().get('return', {}).get('status') != 200:
            raise ValueError
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        raise RuntimeError('ارسال کد انجام نشد؛ کمی بعد دوباره تلاش کنید.') from None
    return 'sms'


def challenge_result(row, delivery):
    return jsonify(challenge_id=row['id'], phone=row['phone'], purpose=row['purpose'],
                   expires_in=max(0, row['expires_at'] - int(time.time())),
                   resend_in=max(0, row['sent_at'] + RESEND_SECONDS - int(time.time())),
                   delivery=delivery,
                   notice='حالت محلی: کد در ترمینال اجرای سرور نمایش داده می‌شود؛ پیامکی ارسال نمی‌شود.'
                   if delivery == 'console' else 'اگر شماره واجد شرایط باشد، کد تأیید برای آن ارسال می‌شود.')


def issue_challenge(phone, purpose, payload=None, user_id=None, previous=None):
    now = int(time.time())
    address = request.remote_addr or 'unknown'
    challenge_id = previous['id'] if previous else secrets.token_urlsafe(32)
    code = f'{secrets.randbelow(1000000):06d}'
    connection = db()
    # Serialize rate-limit checks and reservations across concurrent requests.
    connection.execute('BEGIN IMMEDIATE')
    try:
        connection.execute('DELETE FROM otp_deliveries WHERE sent_at<?', (now - 900,))
        connection.execute('DELETE FROM phone_challenges WHERE expires_at<?', (now - 86400,))
        phone_count = connection.execute('SELECT COUNT(*) FROM otp_deliveries WHERE phone=?', (phone,)).fetchone()[0]
        ip_count = connection.execute('SELECT COUNT(*) FROM otp_deliveries WHERE address=?', (address,)).fetchone()[0]
        last = connection.execute('SELECT MAX(sent_at) FROM otp_deliveries WHERE phone=?', (phone,)).fetchone()[0]
        if phone_count >= 5 or ip_count >= 20:
            connection.rollback()
            return jsonify(error='درخواست کد زیاد است؛ ۱۵ دقیقه بعد دوباره تلاش کنید.'), 429
        if last and now - last < RESEND_SECONDS:
            connection.rollback()
            return jsonify(error='برای ارسال دوبارهٔ کد، دو دقیقه صبر کنید.', retry_after=RESEND_SECONDS - (now - last)), 429
        if previous:
            # A consumed/verified challenge cannot be revived by resending.
            valid = connection.execute('SELECT status FROM phone_challenges WHERE id=?', (challenge_id,)).fetchone()
            if not valid or valid['status'] != 0:
                connection.rollback()
                return jsonify(error='این درخواست تمام شده؛ دوباره شروع کنید.'), 400
        connection.execute('INSERT INTO otp_deliveries VALUES (?,?,?)', (phone, address, now))
        connection.execute('''INSERT INTO phone_challenges(id,purpose,phone,code_hash,payload,user_id,expires_at,sent_at)
            VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET code_hash=excluded.code_hash,
            expires_at=excluded.expires_at,sent_at=excluded.sent_at,attempts=0''',
            (challenge_id, purpose, phone, digest_code(challenge_id, code), json.dumps(payload or {}), user_id,
             now + OTP_LIFETIME, now))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    try:
        delivery = deliver_code(phone, code)
    except RuntimeError as error:
        with connection:
            connection.execute('DELETE FROM phone_challenges WHERE id=?', (challenge_id,))
        return jsonify(error=str(error)), 503
    session['phone_challenge'] = challenge_id
    session.pop('reset_challenge', None)
    row = connection.execute('SELECT * FROM phone_challenges WHERE id=?', (challenge_id,)).fetchone()
    return challenge_result(row, delivery)


def start_registration(data):
    try:
        username, password = credentials(data)
        if re.search(r'[^A-Za-z0-9!@#$%^&*()_+\-=.?]', password):
            raise ValueError('رمز عبور فقط می‌تواند شامل حروف انگلیسی، اعداد و نمادهای انگلیسی باشد.')
        if data.get('confirmation') != password:
            raise ValueError('رمز عبور و تکرار آن یکسان نیستند.')
        phone = normalize_phone(data.get('phone'))
        name = data.get('name')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
            raise ValueError('نام و نام خانوادگی را تا ۱۰۰ نویسه وارد کنید.')
    except ValueError as error:
        return jsonify(error=str(error)), 400
    if db().execute('SELECT id FROM users WHERE lower(username)=?', (username,)).fetchone():
        return jsonify(error='این نام کاربری قبلاً ثبت شده است؛ نام دیگری انتخاب کنید.'), 409
    if db().execute('SELECT id FROM users WHERE verified_phone=?', (phone,)).fetchone():
        return jsonify(error='این شماره موبایل قبلاً ثبت شده است؛ وارد شوید یا شماره دیگری وارد کنید.'), 409
    return issue_challenge(phone, 'register', {'username': username, 'password_hash': generate_password_hash(password), 'name': name.strip()})


@bp.post('/otp/request')
def request_otp():
    data = request.get_json(silent=True)
    try:
        if not isinstance(data, dict) or data.get('purpose') not in {'reset', 'phone'}:
            raise ValueError('نوع درخواست معتبر نیست.')
        phone = normalize_phone(data.get('phone'))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    if data['purpose'] == 'phone':
        user = current_user()
        if not user:
            return jsonify(error='ابتدا وارد حساب شوید.'), 401
        if db().execute('SELECT id FROM users WHERE verified_phone=? AND id!=?', (phone, user['id'])).fetchone():
            return jsonify(error='این شماره به حساب دیگری متصل است.'), 409
        return issue_challenge(phone, 'phone', user_id=user['id'])
    user = db().execute('SELECT id FROM users WHERE verified_phone=?', (phone,)).fetchone()
    if not user:
        return jsonify(error='این شماره موبایل در سامانه ثبت نشده است.'), 404
    return issue_challenge(phone, 'reset', user_id=user['id'])


def bound_challenge(data):
    challenge_id = data.get('challenge_id') if isinstance(data, dict) else None
    if not isinstance(challenge_id, str) or challenge_id != session.get('phone_challenge'):
        return None
    return db().execute('SELECT * FROM phone_challenges WHERE id=?', (challenge_id,)).fetchone()


@bp.post('/otp/resend')
def resend_otp():
    row = bound_challenge(request.get_json(silent=True))
    if not row or row['status'] != 0:
        return jsonify(error='درخواست کد معتبر نیست؛ دوباره شروع کنید.'), 400
    if row['purpose'] == 'phone':
        user = current_user()
        if not user or user['id'] != row['user_id']:
            return jsonify(error='ابتدا وارد حساب شوید.'), 401
    return issue_challenge(row['phone'], row['purpose'], json.loads(row['payload']), row['user_id'], previous=row)


@bp.post('/otp/verify')
def verify_otp():
    data = request.get_json(silent=True)
    connection = db()
    connection.execute('BEGIN IMMEDIATE')
    try:
        row = bound_challenge(data)
        if not row or row['status'] != 0 or row['expires_at'] <= int(time.time()) or row['attempts'] >= MAX_ATTEMPTS:
            connection.rollback()
            return jsonify(error='کد منقضی یا غیرفعال است؛ کد تازه درخواست کنید.'), 400
        code = data.get('code', '')
        if not isinstance(code, str):
            code = ''
        code = code.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
        if not re.fullmatch(r'[0-9]{6}', code) or not hmac.compare_digest(digest_code(row['id'], code), row['code_hash']):
            connection.execute('UPDATE phone_challenges SET attempts=attempts+1 WHERE id=?', (row['id'],))
            connection.commit()
            return jsonify(error='کد تأیید اشتباه است.', attempts_remaining=MAX_ATTEMPTS - row['attempts'] - 1), 400
        user_id = row['user_id']
        if row['purpose'] == 'register':
            pending = json.loads(row['payload'])
            result = connection.execute('''INSERT INTO users(username,password_hash,name,phone,verified_phone)
                VALUES (?,?,?,?,?)''', (pending['username'], pending['password_hash'], pending['name'], row['phone'], row['phone']))
            user_id = result.lastrowid
        elif row['purpose'] == 'phone':
            user = current_user()
            if not user or user['id'] != user_id:
                connection.rollback()
                return jsonify(error='ابتدا وارد حساب شوید.'), 401
            connection.execute('UPDATE users SET phone=?,verified_phone=? WHERE id=?', (row['phone'], row['phone'], user_id))
        elif not user_id:
            connection.execute('UPDATE phone_challenges SET status=2 WHERE id=?', (row['id'],))
            connection.commit()
            return jsonify(error='حساب قابل بازیابی پیدا نشد؛ شماره را بررسی یا ثبت‌نام کنید.'), 400
        connection.execute('UPDATE phone_challenges SET status=?,payload=\'{}\' WHERE id=?',
                           (1 if row['purpose'] == 'reset' else 2, row['id']))
        connection.commit()
    except sqlite3.IntegrityError:
        connection.rollback()
        return jsonify(error='نام کاربری یا شماره قبلاً ثبت شده؛ اطلاعات را اصلاح کنید.'), 409
    except Exception:
        connection.rollback()
        raise
    if row['purpose'] == 'reset':
        session['reset_challenge'] = row['id']
        return jsonify(reset_ready=True)
    session.pop('phone_challenge', None)
    if row['purpose'] == 'register':
        return jsonify(registration_verified=True)
    return jsonify(user=public_user(current_user()), csrf_token=csrf_token())


@bp.post('/password/reset')
def reset_password():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='اطلاعات معتبر نیست.'), 400
    password, confirmation = data.get('password'), data.get('confirmation')
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        return jsonify(error='رمز عبور باید حداقل 8 کاراکتر باشد.'), 400
    if re.search(r'[^A-Za-z0-9!@#$%^&*()_+=.?-]', password):
        return jsonify(error='رمز عبور فقط می‌تواند شامل حروف انگلیسی، اعداد و نمادهای انگلیسی باشد.'), 400
    if password != confirmation:
        return jsonify(error='تکرار رمز عبور یکسان نیست.'), 400
    password_hash = generate_password_hash(password)
    connection = db()
    connection.execute('BEGIN IMMEDIATE')
    row = bound_challenge(data)
    if not row or row['id'] != session.get('reset_challenge') or row['purpose'] != 'reset' or row['status'] != 1 or row['expires_at'] <= int(time.time()):
        connection.rollback()
        return jsonify(error='اجازهٔ بازیابی معتبر نیست؛ شماره را دوباره تأیید کنید.'), 400
    result = connection.execute('UPDATE users SET password_hash=? WHERE id=? AND verified_phone=?',
                                (password_hash, row['user_id'], row['phone']))
    if not result.rowcount:
        connection.rollback()
        return jsonify(error='شمارهٔ حساب تغییر کرده؛ بازیابی را دوباره شروع کنید.'), 400
    connection.execute('DELETE FROM account_sessions WHERE user_id=?', (row['user_id'],))
    connection.execute('UPDATE phone_challenges SET status=2 WHERE user_id=? OR id=?', (row['user_id'], row['id']))
    connection.commit()
    session.clear()
    return jsonify(message='رمز عبور تغییر کرد؛ با رمز جدید وارد شوید.', csrf_token=csrf_token())


@bp.post('/avatar')
def upload_avatar():
    user = current_user()
    if not user:
        return jsonify(error='ابتدا وارد حساب شوید.'), 401
    upload = request.files.get('image')
    if not upload:
        return jsonify(error='عکس پروفایل را انتخاب کنید.'), 400
    raw = upload.stream.read(3 * 1024 * 1024 + 1)
    if len(raw) > 3 * 1024 * 1024:
        return jsonify(error='عکس باید حداکثر ۳ مگابایت باشد.'), 413
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in {'JPEG', 'PNG', 'WEBP'} or source.width * source.height > 20_000_000:
                    raise ValueError
                image = ImageOps.exif_transpose(source).convert('RGB')
                image = ImageOps.fit(image, (512, 512), method=Image.Resampling.LANCZOS)
                output = io.BytesIO()
                image.save(output, format='WEBP', quality=85)
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return jsonify(error='عکس معتبر JPEG، PNG یا WebP با حداکثر ۲۰ مگاپیکسل انتخاب کنید.'), 400
    with db() as connection:
        connection.execute('UPDATE users SET avatar=? WHERE id=?', (output.getvalue(), user['id']))
    return jsonify(user=public_user(current_user()))


@bp.get('/avatar')
def get_avatar():
    user = current_user()
    if not user:
        return jsonify(error='ابتدا وارد حساب شوید.'), 401
    if not user['avatar']:
        return jsonify(error='عکس پروفایل ثبت نشده است.'), 404
    return send_file(io.BytesIO(user['avatar']), mimetype='image/webp', download_name='avatar.webp')


@bp.delete('/avatar')
def delete_avatar():
    user = current_user()
    if not user:
        return jsonify(error='ابتدا وارد حساب شوید.'), 401
    with db() as connection:
        connection.execute('UPDATE users SET avatar=NULL WHERE id=?', (user['id'],))
    return jsonify(user=public_user(current_user()))
