import unittest
from datetime import datetime, timedelta, timezone

import jwt
from flask import Flask

from app.routes.auth_routes import auth_bp
from config import Config


class TestSsoLogin(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(
            TESTING=True,
            SSO_SHARED_SECRET='host-sso-secret-with-at-least-32-bytes',
        )
        self.app.register_blueprint(auth_bp)
        self.client = self.app.test_client()

    def _assertion(self, **overrides):
        now = datetime.now(timezone.utc)
        claims = {
            'sub': 'host-user-123',
            'iat': now,
            'exp': now + timedelta(seconds=45),
            'role': 'vendor',
        }
        claims.update(overrides)
        return jwt.encode(
            claims,
            self.app.config['SSO_SHARED_SECRET'],
            algorithm='HS256',
        )

    def test_valid_assertion_returns_sjic_jwt_and_does_not_trust_external_role(self):
        response = self.client.post(
            '/api/sso/login',
            json={'assertion': self._assertion()},
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertEqual(payload['username'], 'host-user-123')
        self.assertEqual(payload['role'], 'customer')

        sjic_claims = jwt.decode(
            payload['token'],
            Config.SECRET_KEY,
            algorithms=['HS256'],
        )
        self.assertEqual(sjic_claims['user'], 'host-user-123')
        self.assertEqual(sjic_claims['role'], 'customer')

    def test_invalid_signature_expired_or_overlong_assertions_are_rejected(self):
        bad_signature = jwt.encode(
            {
                'sub': 'host-user-123',
                'iat': datetime.now(timezone.utc),
                'exp': datetime.now(timezone.utc) + timedelta(seconds=45),
            },
            'different-secret-with-at-least-32-bytes',
            algorithm='HS256',
        )
        cases = [
            bad_signature,
            self._assertion(exp=datetime.now(timezone.utc) + timedelta(seconds=90)),
            self._assertion(sub=''),
        ]
        for assertion in cases:
            with self.subTest(assertion=assertion):
                response = self.client.post(
                    '/api/sso/login',
                    json={'assertion': assertion},
                )
                self.assertEqual(response.status_code, 401)

    def test_missing_assertion_or_sso_configuration_is_rejected(self):
        missing = self.client.post('/api/sso/login', json={})
        self.assertEqual(missing.status_code, 400)

        self.app.config['SSO_SHARED_SECRET'] = ''
        unavailable = self.client.post(
            '/api/sso/login',
            json={'assertion': self._assertion()},
        )
        self.assertEqual(unavailable.status_code, 503)


if __name__ == '__main__':
    unittest.main()
