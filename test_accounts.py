"""Exercise accounts against an isolated database, never real user records."""
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

from flask import Flask
from accounts import init_accounts


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.codes = []
        self.folder = tempfile.TemporaryDirectory()
        self.path = str(Path(self.folder.name) / 'accounts.sqlite3')
        self.app = self.make_app()
        self.client = self.app.test_client()
        self.token = self.client.get('/api/auth/session').json['csrf_token']

    def tearDown(self):
        self.folder.cleanup()

    def make_app(self):
        app = Flask(__name__)
        app.config.update(TESTING=True, SECRET_KEY='test-only-secret', ACCOUNT_DATABASE=self.path)
        app.config['OTP_SENDER'] = lambda phone, code: self.codes.append((phone, code))
        init_accounts(app)
        return app

    def send(self, path, data=None, method='POST', client=None, token=None):
        response = (client or self.client).open('/api/auth/' + path, method=method, json=data,
            headers={'X-CSRF-Token': token or self.token})
        if response.is_json and response.json.get('csrf_token') and client is None:
            self.token = response.json['csrf_token']
        return response

    def register(self, username='alice', **extra):
        response = self.send('register', {'username': username, 'password': 'SecurePass123',
                            'confirmation': 'SecurePass123', 'phone': '09123456780' if username == 'bob' else '09123456789',
                            'name': 'کاربر آزمایشی', **extra})
        if response.status_code != 200:
            return response
        return self.send('otp/verify', {'challenge_id': response.json['challenge_id'], 'code': self.codes[-1][1]})

    def test_registration_hash_and_duplicate(self):
        response = self.register(role='admin')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['user']['role'], 'user')
        self.assertNotIn('password_hash', response.json['user'])
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            hashed = connection.execute('SELECT password_hash FROM users').fetchone()[0]
        self.assertNotIn('SecurePass123', hashed)
        self.assertEqual(self.register('ALICE').status_code, 409)

    def test_persistence_isolation_and_clearing(self):
        self.register()
        self.assertEqual(self.send('profile', {'name': 'نام تازه', 'bio': 'متن'}, 'PATCH').status_code, 200)
        self.send('logout')
        self.register('bob')
        self.assertEqual(self.client.get('/api/auth/session').json['user']['bio'], '')
        self.send('logout')
        # Reload application and database; data remains available after restart.
        self.app = self.make_app()
        self.client = self.app.test_client()
        self.token = self.client.get('/api/auth/session').json['csrf_token']
        response = self.send('login', {'username': 'alice', 'password': 'SecurePass123'})
        self.assertEqual(response.json['user']['name'], 'نام تازه')
        self.assertEqual(response.json['user']['bio'], 'متن')
        self.assertEqual(self.send('profile', {'bio': ''}, 'PATCH').json['user']['bio'], '')

    def test_csrf_permissions_and_validation(self):
        self.assertEqual(self.client.post('/api/auth/register', json={}).status_code, 403)
        self.assertEqual(self.send('profile', {'name': 'test'}, 'PATCH').status_code, 401)
        for payload in [None, [], {'username': "a' OR 1=1", 'password': 'SecurePass123'},
                        {'username': 'alice', 'password': 'short'}]:
            self.assertEqual(self.send('register', payload).status_code, 400)
        self.register()
        for payload in [{'role': 'admin'}, {'id': 2}, {'name': ''}, {'bio': 'x' * 2001}]:
            self.assertEqual(self.send('profile', payload, 'PATCH').status_code, 400)

    def test_login_case_sensitivity_logout_and_expiry(self):
        self.register()
        stolen_cookie = self.client.get_cookie('session').value
        self.send('logout')
        replay = self.app.test_client()
        replay.set_cookie('session', stolen_cookie)
        self.assertIsNone(replay.get('/api/auth/session').json['user'])
        self.assertEqual(self.send('login', {'username': 'alice', 'password': 'securepass123'}).status_code, 401)
        self.assertEqual(self.send('login', {'username': 'ALICE', 'password': 'SecurePass123'}).status_code, 200)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute('UPDATE account_sessions SET expires_at=?', (int(time.time()) - 1,))
        self.assertIsNone(self.client.get('/api/auth/session').json['user'])

    def test_rate_limit_and_local_role_command(self):
        self.register()
        self.send('logout')
        for _ in range(10):
            self.assertEqual(self.send('login', {'username': 'alice', 'password': 'WrongPass123'}).status_code, 401)
        self.assertEqual(self.send('login', {'username': 'alice', 'password': 'WrongPass123'}).status_code, 429)
        result = self.app.test_cli_runner().invoke(args=['set-role', 'alice', 'admin'])
        self.assertEqual(result.exit_code, 0)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            self.assertEqual(connection.execute('SELECT role FROM users').fetchone()[0], 'admin')


if __name__ == '__main__':
    unittest.main()
