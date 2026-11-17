import unittest
from datetime import datetime, timedelta

from flask import Flask
from sqlalchemy.pool import StaticPool
import jwt

from app.extensions import db
from app.models import Alert, Setting
from app.routes.admin_routes import admin_bp
from app.routes.alert_routes import alert_bp
from app.routes.setting_routes import setting_bp
from app.services.audit import describe_operation
from config import Config


class TestThirdPartyAlertApi(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(
            TESTING=True,
            SQLALCHEMY_DATABASE_URI='sqlite://',
            SQLALCHEMY_TRACK_MODIFICATIONS=False,
            SQLALCHEMY_ENGINE_OPTIONS={
                'poolclass': StaticPool,
                'connect_args': {'check_same_thread': False},
            },
        )
        db.init_app(self.app)
        self.app.register_blueprint(alert_bp)
        self.app.register_blueprint(admin_bp)
        self.app.register_blueprint(setting_bp)
        with self.app.app_context():
            db.create_all()
            db.session.add(Setting())
            db.session.add_all([
                Alert(
                    alert_type='phone',
                    camera_name='入口摄像头',
                    message='检测到手机',
                    timestamp=datetime(2026, 1, day),
                    review_status='pending',
                )
                for day in (1, 2, 3)
            ])
            settings = Setting.query.first()
            settings.update({
                'integration_api_keys': [{
                    'id': 'test-key-id',
                    'name': 'Test key',
                    'key': 'test-integration-key',
                    'created_at': datetime(2026, 1, 1).isoformat(),
                    'created_by': 'test',
                }],
            })
            db.session.commit()
        self.client = self.app.test_client()
        self.headers = {'X-API-Key': 'test-integration-key'}
        token = jwt.encode(
            {
                'user': 'admin',
                'role': 'customer',
                'exp': datetime.utcnow() + timedelta(hours=1),
            },
            Config.SECRET_KEY,
            algorithm='HS256',
        )
        if isinstance(token, bytes):
            token = token.decode('utf-8')
        self.admin_headers = {'Authorization': f'Bearer {token}'}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def test_api_key_is_required_and_empty_key_list_fails_closed(self):
        missing = self.client.get('/api/integration/alerts')
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(
            self.client.get('/api/integration/alerts', headers={'X-API-Key': 'wrong'}).status_code,
            401,
        )

        with self.app.app_context():
            settings = Setting.query.first()
            settings.update({'integration_api_keys': []})
            db.session.commit()
        unavailable = self.client.get(
            '/api/integration/alerts',
            headers=self.headers,
        )
        self.assertEqual(unavailable.status_code, 503)

    def test_get_alerts_supports_filters_and_bounded_pagination(self):
        response = self.client.get(
            '/api/integration/alerts?review_status=pending&keyword=入口&page=1&per_page=2',
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertEqual(payload['total'], 3)
        self.assertEqual(payload['pages'], 2)
        self.assertEqual(payload['current_page'], 1)
        self.assertEqual(len(payload['items']), 2)

        invalid = self.client.get(
            '/api/integration/alerts?per_page=101',
            headers=self.headers,
        )
        self.assertEqual(invalid.status_code, 400)

    def test_review_marks_confirmed_or_false_positive_and_rejects_pending(self):
        with self.app.app_context():
            alert_ids = [alert.id for alert in Alert.query.order_by(Alert.id).all()]

        confirmed = self.client.patch(
            f'/api/integration/alerts/{alert_ids[0]}/review',
            headers=self.headers,
            json={'review_status': 'confirmed', 'review_note': '已核实'},
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.get_data(as_text=True))
        confirmed_alert = confirmed.get_json()
        self.assertEqual(confirmed_alert['review_status'], 'confirmed')
        self.assertEqual(confirmed_alert['reviewed_by'], 'third_party')
        self.assertEqual(confirmed_alert['review_note'], '已核实')
        self.assertIsNotNone(confirmed_alert['reviewed_at'])

        false_positive = self.client.post(
            f'/api/integration/alerts/{alert_ids[1]}/review',
            headers=self.headers,
            json={'status': 'false_positive'},
        )
        self.assertEqual(false_positive.status_code, 200)
        self.assertEqual(false_positive.get_json()['review_status'], 'false_positive')

        pending = self.client.patch(
            f'/api/integration/alerts/{alert_ids[2]}/review',
            headers=self.headers,
            json={'review_status': 'pending'},
        )
        self.assertEqual(pending.status_code, 400)

    def test_review_audit_identifies_third_party(self):
        operation = describe_operation(
            'PATCH',
            '/api/integration/alerts/42/review',
            {'status': 'false_positive'},
        )
        self.assertEqual(operation['username'], 'third_party')
        self.assertIn('#42', operation['summary'])

    def test_admin_can_create_view_and_revoke_keys_without_settings_leak(self):
        created = self.client.post(
            '/api/admin/integration-api-keys',
            headers=self.admin_headers,
            json={'name': 'Partner system'},
        )
        self.assertEqual(created.status_code, 201, created.get_data(as_text=True))
        key_record = created.get_json()
        self.assertEqual(key_record['name'], 'Partner system')
        self.assertTrue(key_record['key'])
        self.assertEqual(key_record['created_by'], 'admin')

        listed = self.client.get(
            '/api/admin/integration-api-keys',
            headers=self.admin_headers,
        )
        self.assertEqual(listed.status_code, 200)
        self.assertIn(key_record, listed.get_json()['items'])
        self.assertEqual(len(listed.get_json()['items']), 2)

        regular_settings = self.client.get('/api/settings', headers=self.admin_headers)
        self.assertEqual(regular_settings.status_code, 200)
        self.assertNotIn('integration_api_keys', regular_settings.get_json())

        integration_response = self.client.get(
            '/api/integration/alerts',
            headers={'X-API-Key': key_record['key']},
        )
        self.assertEqual(integration_response.status_code, 200)

        revoked = self.client.delete(
            f"/api/admin/integration-api-keys/{key_record['id']}",
            headers=self.admin_headers,
        )
        self.assertEqual(revoked.status_code, 200)
        invalid_after_revocation = self.client.get(
            '/api/integration/alerts',
            headers={'X-API-Key': key_record['key']},
        )
        self.assertEqual(invalid_after_revocation.status_code, 401)

    def test_only_admin_roles_can_manage_keys_and_invalid_names_are_rejected(self):
        viewer_token = jwt.encode(
            {
                'user': 'viewer',
                'role': 'viewer',
                'exp': datetime.utcnow() + timedelta(hours=1),
            },
            Config.SECRET_KEY,
            algorithm='HS256',
        )
        denied = self.client.get(
            '/api/admin/integration-api-keys',
            headers={'Authorization': f'Bearer {viewer_token}'},
        )
        self.assertEqual(denied.status_code, 403)

        invalid = self.client.post(
            '/api/admin/integration-api-keys',
            headers=self.admin_headers,
            json={'name': '  '},
        )
        self.assertEqual(invalid.status_code, 400)


if __name__ == '__main__':
    unittest.main()
