import io
import sqlite3
import time
from contextlib import closing

from PIL import Image
import test_accounts


class PhoneAuthTests(test_accounts.AccountTests):
    # Inherit isolated DB/client helpers and account regression tests.
    def recover(self):
        result = self.send('otp/request', {'purpose': 'reset', 'phone': '09123456789'})
        self.assertEqual(result.status_code, 200)
        return result.json['challenge_id']

    def expire_cooldown(self):
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute('UPDATE otp_deliveries SET sent_at=?', (int(time.time()) - 121,))

    def test_signup_requires_phone_and_verification(self):
        result = self.send('register', {'username': 'alice', 'password': 'SecurePass123',
            'confirmation': 'SecurePass123', 'name': 'نام', 'phone': '۰۹۱۲۳۴۵۶۷۸۹'})
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('code', result.json)
        self.assertIsNone(self.client.get('/api/auth/session').json['user'])
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM users').fetchone()[0], 0)
            stored = connection.execute('SELECT code_hash FROM phone_challenges').fetchone()[0]
            self.assertNotEqual(stored, self.codes[-1][1])
        challenge = result.json['challenge_id']
        verified = self.send('otp/verify', {'challenge_id': challenge, 'code': self.codes[-1][1]})
        self.assertTrue(verified.json['user']['phone_verified'])
        self.assertEqual(verified.json['user']['phone'], '09123456789')
        self.assertEqual(self.send('otp/verify', {'challenge_id': challenge, 'code': self.codes[-1][1]}).status_code, 400)

    def test_password_recovery_consumes_grant_and_revokes_old_sessions(self):
        self.register()
        old_cookie = self.client.get_cookie('session').value
        self.send('logout')
        self.expire_cooldown()
        challenge = self.recover()
        data = {'challenge_id': challenge, 'password': 'NewPassword456', 'confirmation': 'NewPassword456'}
        self.assertEqual(self.send('password/reset', data).status_code, 400)
        self.assertTrue(self.send('otp/verify', {'challenge_id': challenge, 'code': self.codes[-1][1]}).json['reset_ready'])
        self.assertEqual(self.send('password/reset', {**data, 'confirmation': 'other'}).status_code, 400)
        self.assertEqual(self.send('password/reset', data).status_code, 200)
        self.assertEqual(self.send('password/reset', data).status_code, 400)
        self.assertEqual(self.send('login', {'username': 'alice', 'password': 'SecurePass123'}).status_code, 401)
        self.assertEqual(self.send('login', {'username': 'alice', 'password': 'NewPassword456'}).status_code, 200)
        replay = self.app.test_client()
        replay.set_cookie('session', old_cookie)
        self.assertIsNone(replay.get('/api/auth/session').json['user'])

    def test_otp_resend_expiry_attempts_and_session_binding(self):
        challenge = self.recover()
        correct = self.codes[-1][1]
        self.assertEqual(self.send('otp/resend', {'challenge_id': challenge}).status_code, 429)
        stranger = self.app.test_client()
        token = stranger.get('/api/auth/session').json['csrf_token']
        self.assertEqual(self.send('otp/verify', {'challenge_id': challenge, 'code': correct}, client=stranger, token=token).status_code, 400)
        wrong = '000000' if correct != '000000' else '111111'
        for _ in range(5):
            self.assertEqual(self.send('otp/verify', {'challenge_id': challenge, 'code': wrong}).status_code, 400)
        self.assertEqual(self.send('otp/verify', {'challenge_id': challenge, 'code': correct}).status_code, 400)
        self.expire_cooldown()
        self.assertEqual(self.send('otp/resend', {'challenge_id': challenge}).status_code, 200)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
            connection.execute('UPDATE phone_challenges SET expires_at=?', (int(time.time()) - 1,))
        self.assertEqual(self.send('otp/verify', {'challenge_id': challenge, 'code': self.codes[-1][1]}).status_code, 400)

    def test_phone_change_requires_ownership_and_is_unique(self):
        self.register()
        self.assertEqual(self.send('profile', {'phone': '09120000000'}, 'PATCH').status_code, 400)
        result = self.send('otp/request', {'purpose': 'phone', 'phone': '09120000000'})
        self.assertEqual(result.status_code, 200)
        data = self.send('otp/verify', {'challenge_id': result.json['challenge_id'], 'code': self.codes[-1][1]})
        self.assertEqual(data.json['user']['phone'], '09120000000')
        self.send('logout')
        self.assertEqual(self.register('bob', phone='09120000000').status_code, 409)

    def test_invalid_phone_and_request_limits(self):
        for phone in ['abc', '0912xx56789', '123', '091234567890', '+989123456789', None]:
            self.assertEqual(self.send('otp/request', {'purpose': 'reset', 'phone': phone}).status_code, 400)
        self.recover()
        for _ in range(4):
            self.expire_cooldown()
            self.recover()
        self.expire_cooldown()
        self.assertEqual(self.send('otp/request', {'purpose': 'reset', 'phone': '09123456789'}).status_code, 429)

    def test_avatar_validation_persistence_and_isolation(self):
        self.register()
        self.assertEqual(self.client.get('/api/auth/avatar').status_code, 404)
        bad = self.client.post('/api/auth/avatar', data={'image': (io.BytesIO(b'not an image'), 'x.jpg')}, headers={'X-CSRF-Token': self.token})
        self.assertEqual(bad.status_code, 400)
        image = io.BytesIO()
        Image.new('RGB', (80, 120), 'gold').save(image, format='PNG')
        image.seek(0)
        result = self.client.post('/api/auth/avatar', data={'image': (image, 'portrait.png')}, headers={'X-CSRF-Token': self.token})
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json['user']['avatar_url'])
        avatar = self.client.get(result.json['user']['avatar_url'])
        self.assertEqual(avatar.mimetype, 'image/webp')
        with Image.open(io.BytesIO(avatar.data)) as stored:
            self.assertEqual(stored.size, (512, 512))
        stranger = self.app.test_client()
        self.assertEqual(stranger.get('/api/auth/avatar').status_code, 401)
        self.assertEqual(self.send('avatar', method='DELETE').status_code, 200)
        self.assertEqual(self.client.get('/api/auth/avatar').status_code, 404)
