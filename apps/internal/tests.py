from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.study.models import StudyStat
from apps.users.models import Campus, User

TOKEN = "test-realtime-token"
AVATAR_COLORS = ["#ffee00", "#ff9900", "#ff5500", "#cc3311"]
PASSWORD = "pw-1234-secure"


def make_user(**overrides):
    fields = {
        "username": "tester",
        "password": PASSWORD,
        "nickname": "tester",
        "real_name": "홍길동",
        "campus": Campus.SEOUL,
        "class_number": 3,
        "mattermost_username": f"mm-{overrides.get('username', 'tester')}",
        "avatar_colors": AVATAR_COLORS,
    }
    fields.update(overrides)
    return User.objects.create_user(**fields)


def url_of(user_id):
    return reverse("internal-user-presence", args=[user_id])


@override_settings(REALTIME_SERVICE_TOKEN=TOKEN)
class ServiceTokenTests(APITestCase):
    def setUp(self):
        self.user = make_user()

    def test_missing_token_is_forbidden(self):
        response = self.client.get(url_of(self.user.id))

        self.assertEqual(response.status_code, 403)

    def test_wrong_token_is_forbidden(self):
        response = self.client.get(url_of(self.user.id), headers={"Authorization": "Bearer wrong"})

        self.assertEqual(response.status_code, 403)

    def test_other_scheme_is_forbidden(self):
        response = self.client.get(url_of(self.user.id), headers={"Authorization": f"Token {TOKEN}"})

        self.assertEqual(response.status_code, 403)

    def test_bare_token_without_scheme_is_forbidden(self):
        response = self.client.get(url_of(self.user.id), headers={"Authorization": TOKEN})

        self.assertEqual(response.status_code, 403)

    def test_user_session_does_not_grant_access(self):
        self.client.force_login(self.user)

        response = self.client.get(url_of(self.user.id))

        self.assertEqual(response.status_code, 403)

    def test_token_does_not_unlock_other_api_endpoints(self):
        response = self.client.get(reverse("study-stat"), headers={"Authorization": f"Bearer {TOKEN}"})

        self.assertEqual(response.status_code, 403)

    @override_settings(REALTIME_SERVICE_TOKEN="")
    def test_empty_configured_token_rejects_everything(self):
        for header in ("Bearer ", "Bearer", ""):
            with self.subTest(header=header):
                response = self.client.get(url_of(self.user.id), headers={"Authorization": header})

                self.assertEqual(response.status_code, 403)


@override_settings(REALTIME_SERVICE_TOKEN=TOKEN)
class UserPresenceTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.headers = {"Authorization": f"Bearer {TOKEN}"}

    def get(self, user_id):
        return self.client.get(url_of(user_id), headers=self.headers)

    def test_returns_presence(self):
        response = self.get(self.user.id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "id": self.user.id,
                "nickname": "tester",
                "avatar_colors": AVATAR_COLORS,
                "expression": "default",
                "equipment": {"hat": None, "glasses": None, "top": None, "weapon": "club"},
                "studying": False,
                "study_started_at": None,
            },
        )

    def test_returns_saved_expression(self):
        self.user.expression = "smile"
        self.user.save(update_fields=["expression"])

        self.assertEqual(self.get(self.user.id).json()["expression"], "smile")

    def test_studying_is_true_while_a_session_is_open(self):
        started_at = timezone.now()
        StudyStat.objects.filter(user=self.user).update(started_at=started_at)

        response = self.get(self.user.id)

        self.assertTrue(response.json()["studying"])
        self.assertEqual(response.json()["study_started_at"], int(started_at.timestamp() * 1000))

    def test_response_hides_private_fields(self):
        response = self.get(self.user.id)

        self.assertEqual(set(response.json()), {"id", "nickname", "avatar_colors", "expression", "equipment", "studying", "study_started_at"})
        for private in ("campus", "class_number", "real_name", "홍길동", "username"):
            self.assertNotIn(private, response.content.decode())

    def test_user_without_avatar_returns_nulls(self):
        user = make_user(username="newbie", nickname=None, avatar_colors=None)

        response = self.get(user.id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["nickname"], None)
        self.assertEqual(response.json()["avatar_colors"], None)

    def test_unknown_user_is_not_found(self):
        response = self.get(self.user.id + 1000)

        self.assertEqual(response.status_code, 404)

    def test_inactive_user_is_not_found(self):
        User.objects.filter(pk=self.user.id).update(is_active=False)

        response = self.get(self.user.id)

        self.assertEqual(response.status_code, 404)

    def test_post_is_not_allowed(self):
        response = self.client.post(url_of(self.user.id), headers=self.headers)

        self.assertEqual(response.status_code, 405)


@override_settings(REALTIME_SERVICE_TOKEN=TOKEN)
class UserStudyStopTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.headers = {"Authorization": f"Bearer {TOKEN}"}

    def stop(self, user_id, headers=None):
        url = reverse("internal-user-study-stop", args=[user_id])
        return self.client.post(url, headers=self.headers if headers is None else headers)

    def stat(self):
        return StudyStat.objects.get(user=self.user)

    def test_stops_an_open_session_and_adds_elapsed_time(self):
        StudyStat.objects.filter(user=self.user).update(started_at=timezone.now() - timedelta(minutes=5))

        response = self.stop(self.user.id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"stopped": True})
        self.assertIsNone(self.stat().started_at)
        self.assertGreaterEqual(self.stat().total_ms, 300_000)
        self.assertEqual(self.stat().balance_ms, self.stat().total_ms)

    def test_does_nothing_when_not_studying(self):
        response = self.stop(self.user.id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"stopped": False})
        self.assertEqual(self.stat().total_ms, 0)

    def test_second_stop_does_not_add_twice(self):
        StudyStat.objects.filter(user=self.user).update(started_at=timezone.now() - timedelta(minutes=5))
        self.stop(self.user.id)
        total_ms = self.stat().total_ms

        response = self.stop(self.user.id)

        self.assertEqual(response.json(), {"stopped": False})
        self.assertEqual(self.stat().total_ms, total_ms)

    def test_requires_the_service_token(self):
        StudyStat.objects.filter(user=self.user).update(started_at=timezone.now())
        self.client.force_login(self.user)

        response = self.stop(self.user.id, headers={})

        self.assertEqual(response.status_code, 403)
        self.assertIsNotNone(self.stat().started_at)

    def test_unknown_user_is_not_found(self):
        self.assertEqual(self.stop(self.user.id + 1000).status_code, 404)
