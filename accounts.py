"""Local accounts, revocable sessions and versioned SQLite initialization."""
import hashlib
import re
import secrets
import sqlite3
import time
from datetime import timedelta
from pathlib import Path

import click
from flask import Blueprint, current_app, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

bp = Blueprint('accounts', __name__, url_prefix='/api/auth')
PROFILE_LIMITS = {'name': 100, 'title': 200, 'phone': 30, 'address': 500,
                  'specialty': 500, 'bio': 2000}
SESSION_SECONDS = 7 * 24 * 60 * 60


def db():
    if 'accounts_db' not in g:
        g.accounts_db = sqlite3.connect(current_app.config['ACCOUNT_DATABASE'], timeout=15)
        g.accounts_db.row_factory = sqlite3.Row
        g.accounts_db.execute('PRAGMA foreign_keys=ON')
    return g.accounts_db


def init_accounts(app):
    folder = Path(app.root_path) / 'data'
    folder.mkdir(exist_ok=True)
    if not app.config.get('SECRET_KEY'):
        key_path = folder / 'session.key'
        try:
            with key_path.open('x', encoding='ascii') as output:
                output.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        app.config['SECRET_KEY'] = key_path.read_text(encoding='ascii').strip()
    app.config.setdefault('ACCOUNT_DATABASE', str(folder / 'mirass.sqlite3'))
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      PERMANENT_SESSION_LIFETIME=timedelta(seconds=SESSION_SECONDS))

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop('accounts_db', None)
        if connection is not None:
            connection.close()

    with app.app_context():
        connection = db()
        version = connection.execute('PRAGMA user_version').fetchone()[0]
        if version > 2:
            raise RuntimeError('Account database is newer than this application.')
        if version == 0:
            connection.executescript('''
                BEGIN IMMEDIATE;
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','expert','admin')),
                    name TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '',
                    specialty TEXT NOT NULL DEFAULT '', bio TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE account_sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL
                );
                CREATE INDEX account_sessions_user ON account_sessions(user_id);
                CREATE TABLE login_attempts (
                    identifier TEXT PRIMARY KEY, failures INTEGER NOT NULL,
                    window_start INTEGER NOT NULL
                );
                PRAGMA user_version=1;
                COMMIT;
            ''')
        from phone_auth import migrate_phone_auth
        migrate_phone_auth(connection)
    app.register_blueprint(bp)

    @app.cli.command('set-role')
    @click.argument('username')
    @click.argument('role', type=click.Choice(['user', 'expert', 'admin']))
    def set_role(username, role):
        """Assign roles locally; public registration always creates a regular user."""
        with db() as connection:
            result = connection.execute('UPDATE users SET role=? WHERE username=?',
                                        (role, username.lower()))
        if not result.rowcount:
            raise click.ClickException('User not found.')
        click.echo('Role updated.')


def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(32)
    return session['csrf']


@bp.before_request
def protect_mutation():
    if request.method in {'POST', 'PATCH', 'DELETE', 'PUT'}:
        limit = 3 * 1024 * 1024 + 65536 if request.endpoint == 'accounts.upload_avatar' else 16 * 1024
        if request.content_length and request.content_length > limit:
            return jsonify(error='حجم اطلاعات فرم بیش از حد مجاز است.'), 413
        supplied = request.headers.get('X-CSRF-Token', '')
        if not supplied or not secrets.compare_digest(supplied.encode(), session.get('csrf', '').encode()):
            return jsonify(error='نشست صفحه معتبر نیست؛ صفحه را تازه کنید.'), 403


@bp.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


def current_user():
    token = session.get('account_token')
    if not token:
        return None
    return db().execute('''SELECT users.* FROM users JOIN account_sessions
        ON users.id=account_sessions.user_id WHERE token_hash=? AND expires_at>?''',
        (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()


def public_user(user):
    result = {key: user[key] for key in ['id', 'username', 'role', *PROFILE_LIMITS]}
    result['phone_verified'] = bool(user['verified_phone'])
    result['avatar_url'] = '/api/auth/avatar?v=' + hashlib.sha256(user['avatar']).hexdigest()[:16] if user['avatar'] else None
    return result


def end_session():
    token = session.get('account_token')
    if token:
        with db() as connection:
            connection.execute('DELETE FROM account_sessions WHERE token_hash=?',
                               (hashlib.sha256(token.encode()).hexdigest(),))
    session.clear()


def begin_session(user_id):
    end_session()
    token = secrets.token_urlsafe(32)
    with db() as connection:
        connection.execute('DELETE FROM account_sessions WHERE expires_at<=?', (int(time.time()),))
        connection.execute('INSERT INTO account_sessions VALUES (?,?,?)',
                           (hashlib.sha256(token.encode()).hexdigest(), user_id,
                            int(time.time()) + SESSION_SECONDS))
    session.permanent = True
    session['account_token'] = token


@bp.get('/session')
def get_session():
    user = current_user()
    return jsonify(user=public_user(user) if user else None, csrf_token=csrf_token())


def credentials(data):
    if not isinstance(data, dict):
        raise ValueError('اطلاعات فرم معتبر نیست.')
    username, password = data.get('username'), data.get('password')
    if not isinstance(username, str) or not re.fullmatch(r'[a-zA-Z0-9_]{3,32}', username.strip()):
        raise ValueError('نام کاربری باید ۳ تا ۳۲ حرف انگلیسی، عدد یا زیرخط باشد.')
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise ValueError('رمز عبور باید حداقل 8 کاراکتر باشد.')
    return username.strip().lower(), password


@bp.get('/username/check')
def check_username_availability():
    username = request.args.get('username', '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_]{3,32}', username):
        return jsonify(valid=False, available=False,
                       message='نام کاربری باید ۳ تا ۳۲ حرف انگلیسی، عدد یا زیرخط باشد.'), 400
    exists = db().execute('SELECT 1 FROM users WHERE lower(username)=?',
                          (username.lower(),)).fetchone()
    return jsonify(valid=True, available=not bool(exists))


@bp.post('/register')
def register():
    from phone_auth import start_registration
    return start_registration(request.get_json(silent=True))


@bp.post('/login')
def login():
    try:
        username, password = credentials(request.get_json(silent=True))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    now = int(time.time())
    identifier = hashlib.sha256(f'{request.remote_addr}:{username}'.encode()).hexdigest()
    with db() as connection:
        connection.execute('DELETE FROM login_attempts WHERE window_start<?', (now - 900,))
    attempt = db().execute('SELECT * FROM login_attempts WHERE identifier=?', (identifier,)).fetchone()
    if attempt and attempt['failures'] >= 10:
        return jsonify(error='تلاش ناموفق زیاد است؛ ۱۵ دقیقه بعد دوباره امتحان کنید.'), 429
    user = db().execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
    if not user or not check_password_hash(user['password_hash'], password):
        with db() as connection:
            connection.execute('''INSERT INTO login_attempts VALUES (?,1,?)
                ON CONFLICT(identifier) DO UPDATE SET failures=failures+1''', (identifier, now))
        return jsonify(error='نام کاربری یا رمز عبور اشتباه است.'), 401
    with db() as connection:
        connection.execute('DELETE FROM login_attempts WHERE identifier=?', (identifier,))
    begin_session(user['id'])
    return jsonify(user=public_user(current_user()), csrf_token=csrf_token())


@bp.post('/logout')
def logout():
    end_session()
    return jsonify(user=None, csrf_token=csrf_token())


@bp.get('/username-availability')
def username_availability():
    user = current_user()
    if not user:
        return jsonify(error='ابتدا وارد حساب شوید.'), 401
    username = request.args.get('username', '').strip().lower()
    if not re.fullmatch(r'[a-zA-Z0-9_]{3,32}', username):
        return jsonify(error='نام کاربری باید ۳ تا ۳۲ حرف انگلیسی، عدد یا زیرخط باشد.'), 400
    if username == user['username'].lower():
        return jsonify(available=True)
    exists = db().execute('SELECT 1 FROM users WHERE username=? LIMIT 1', (username,)).fetchone()
    return jsonify(available=exists is None)


@bp.patch('/profile')
def update_profile():
    user = current_user()
    if not user:
        return jsonify(error='ابتدا وارد حساب شوید.'), 401
    data = request.get_json(silent=True)
    allowed_fields = PROFILE_LIMITS.keys() | {'username'}
    if not isinstance(data, dict) or not data or set(data) - allowed_fields:
        return jsonify(error='فیلدهای پروفایل معتبر نیستند.'), 400
    values = {}
    for key, value in data.items():
        limit = 32 if key == 'username' else PROFILE_LIMITS[key]
        if not isinstance(value, str) or len(value.strip()) > limit:
            return jsonify(error='طول یا نوع اطلاعات پروفایل معتبر نیست.'), 400
        values[key] = value.strip()
    if 'name' in values and not values['name']:
        return jsonify(error='نام نمی‌تواند خالی باشد.'), 400
    if 'username' in values:
        values['username'] = values['username'].lower()
        if not re.fullmatch(r'[a-zA-Z0-9_]{3,32}', values['username']):
            return jsonify(error='نام کاربری باید ۳ تا ۳۲ حرف انگلیسی، عدد یا زیرخط باشد.'), 400
    if 'phone' in values and values['phone'] != user['phone']:
        return jsonify(error='برای تغییر شماره، از فرایند تأیید شماره استفاده کنید.'), 400
    columns = ', '.join(f'{key}=?' for key in values)
    try:
        with db() as connection:
            connection.execute(f'UPDATE users SET {columns} WHERE id=?', (*values.values(), user['id']))
    except sqlite3.IntegrityError:
        return jsonify(error='این نام کاربری قبلاً انتخاب شده است.'), 409
    return jsonify(user=public_user(current_user()))
