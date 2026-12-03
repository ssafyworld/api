from django.test import SimpleTestCase
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.settings import api_settings


class HealthTests(SimpleTestCase):
    def test_health_returns_ok(self):
        response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


class DefaultPermissionTests(SimpleTestCase):
    def test_default_permission_requires_login(self):
        self.assertEqual(api_settings.DEFAULT_PERMISSION_CLASSES, [IsAuthenticated])

    def test_only_session_authentication_is_enabled(self):
        self.assertEqual(api_settings.DEFAULT_AUTHENTICATION_CLASSES, [SessionAuthentication])
