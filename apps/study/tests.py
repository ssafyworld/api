from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.db.models import ProtectedError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.core.realtime import RealtimeUnavailable
from apps.study.models import StudyStat
from apps.users import verification
from apps.users.models import Campus, User

AVATAR_COLORS = ["#ffee00", "#ff9900", "#ff5500", "#cc3311"]
BASE = timezone.now()


def make_user(**overrides):
    fields = {
        "username": "tester",
        "password": "pw-1234-secure",
        "nickname": "tester",
        "real_name": "홍길동",
        "campus": Campus.SEOUL,
        "class_number": 3,
        "mattermost_username": f"mm-{overrides.get('username', 'tester')}",
        "avatar_colors": AVATAR_COLORS,
    }
    fields.update(overrides)
    return User.objects.create_user(**fields)


def at(seconds):
    return mock.patch("apps.study.views.timezone.now", return_value=BASE + timedelta(seconds=seconds))


class StudyStatCreationTests(APITestCase):
    def test_create_user_creates_stat(self):
        user = make_user()

        stat = StudyStat.objects.get(user=user)
        self.assertEqual((stat.total_ms, stat.balance_ms, stat.started_at), (0, 0, None))

    def test_create_superuser_creates_stat(self):
        user = User.objects.create_superuser(
            username="admin",
            password="pw-1234-secure",
            real_name="관리자",
            campus=Campus.DAEJEON,
            class_number=1,
            mattermost_username="mm-admin",
        )

        self.assertTrue(StudyStat.objects.filter(user=user).exists())

    @override_settings(CACHES={**settings.CACHES, "verification": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
    def test_signup_creates_stat(self):
        cache.clear()
        verification.save("newbie", "123456")
        response = self.client.post(
            reverse("auth-signup"),
            {
                "username": "newbie",
                "password": "pw-1234-secure",
                "real_name": "김싸피",
                "campus": Campus.SEOUL,
                "class_number": 1,
                "mattermost_username": "newbie",
                "verification_code": "123456",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(StudyStat.objects.filter(user__username="newbie").exists())

    def test_user_created_without_manager_gets_stat(self):
        user = User.objects.create(
            username="plain",
            real_name="김싸피",
            campus=Campus.SEOUL,
            class_number=1,
        )

        self.assertTrue(StudyStat.objects.filter(user=user).exists())

    def test_saving_existing_user_keeps_stat(self):
        user = make_user()
        StudyStat.objects.filter(user=user).update(total_ms=5000)

        user.nickname = "changed"
        user.save()

        self.assertEqual(StudyStat.objects.get(user=user).total_ms, 5000)

    def test_user_with_stat_cannot_be_deleted(self):
        user = make_user()

        with self.assertRaises(ProtectedError):
            user.delete()


class StudyApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.client.force_login(self.user)
        in_survival = mock.patch("apps.core.realtime.in_survival", return_value=False)
        self.in_survival = in_survival.start()
        self.addCleanup(in_survival.stop)

    def stat(self):
        return StudyStat.objects.get(user=self.user)

    def start(self, seconds=0):
        with at(seconds):
            return self.client.post(reverse("study-start"))

    def stop(self, seconds):
        with at(seconds):
            return self.client.post(reverse("study-stop"))

    def test_get_returns_stat_without_private_fields(self):
        response = self.client.get(reverse("study-stat"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"total_ms": 0, "balance_ms": 0, "debt_ms": 0, "studying": False})

    def test_start_marks_studying(self):
        response = self.start()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["studying"])
        self.assertEqual(self.stat().started_at, BASE)

    def test_start_is_blocked_during_survival(self):
        self.in_survival.return_value = True

        response = self.start()

        self.assertEqual(response.status_code, 409)
        self.assertIsNone(self.stat().started_at)
        self.in_survival.assert_called_once_with(self.user.id)

    def test_start_is_rejected_when_realtime_is_unavailable(self):
        self.in_survival.side_effect = RealtimeUnavailable

        response = self.start()

        self.assertEqual(response.status_code, 503)
        self.assertIsNone(self.stat().started_at)

    def test_start_again_discards_open_session(self):
        self.start(0)
        self.start(100)

        response = self.stop(105)

        self.assertEqual(response.data["elapsed_ms"], 5000)
        self.assertEqual(self.stat().total_ms, 5000)

    def test_stop_adds_elapsed_to_total_and_balance(self):
        self.start(0)

        response = self.stop(90.5)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data, {"total_ms": 90500, "balance_ms": 90500, "debt_ms": 0, "studying": False, "elapsed_ms": 90500}
        )
        stat = self.stat()
        self.assertEqual((stat.total_ms, stat.balance_ms, stat.started_at), (90500, 90500, None))

    def test_stop_keeps_millisecond_precision(self):
        self.start(0)

        response = self.stop(1.001)

        self.assertEqual(response.data["elapsed_ms"], 1001)

    def test_stop_accumulates_across_sessions(self):
        self.start(0)
        self.stop(10)
        self.start(20)
        self.stop(50)

        self.assertEqual(self.stat().total_ms, 40000)

    def test_stop_without_start_is_conflict(self):
        response = self.stop(10)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.stat().total_ms, 0)

    def test_second_stop_is_conflict_and_does_not_add_twice(self):
        self.start(0)
        self.stop(10)

        response = self.stop(20)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.stat().total_ms, 10000)

    def test_stop_losing_race_is_conflict(self):
        self.start(0)
        original = StudyStat.objects.filter

        def concurrent_stop(*args, **kwargs):
            if "started_at" in kwargs:
                original(user=self.user).update(started_at=None, total_ms=7000)
            return original(*args, **kwargs)

        with mock.patch.object(StudyStat.objects, "filter", side_effect=concurrent_stop):
            response = self.stop(10)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.stat().total_ms, 7000)

    def test_clock_going_backwards_adds_nothing(self):
        self.start(10)

        response = self.stop(0)

        self.assertEqual(response.data["elapsed_ms"], 0)
        self.assertEqual(self.stat().total_ms, 0)

    def test_stats_are_per_user(self):
        other = make_user(username="other", nickname="other")
        self.start(0)
        self.stop(10)

        self.assertEqual(StudyStat.objects.get(user=other).total_ms, 0)

    def test_requires_login(self):
        self.client.logout()

        for name in ("study-stat", "study-start", "study-stop"):
            method = self.client.get if name == "study-stat" else self.client.post
            self.assertEqual(method(reverse(name)).status_code, 403, name)

    def test_requires_avatar(self):
        user = make_user(username="noavatar", nickname=None, avatar_colors=None)
        self.client.force_login(user)

        self.assertEqual(self.client.get(reverse("study-stat")).status_code, 403)
        self.assertEqual(self.client.post(reverse("study-start")).status_code, 403)

    def test_is_throttled_after_thirty_requests(self):
        for _ in range(30):
            self.client.post(reverse("study-start"))

        self.assertEqual(self.client.post(reverse("study-start")).status_code, 429)

    def test_stop_is_not_blocked_by_start_throttle(self):
        for _ in range(31):
            self.client.post(reverse("study-start"))

        self.assertEqual(self.client.post(reverse("study-stop")).status_code, 200)

    def test_stop_is_throttled_after_its_own_limit(self):
        for _ in range(120):
            self.client.post(reverse("study-stop"))

        self.assertEqual(self.client.post(reverse("study-stop")).status_code, 429)


class StudyCsrfTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)
        self.user = make_user()
        self.client.force_login(self.user)

    def test_start_without_csrf_token_is_rejected(self):
        self.assertEqual(self.client.post(reverse("study-start")).status_code, 403)
        self.assertIsNone(StudyStat.objects.get(user=self.user).started_at)

    def test_stop_without_csrf_token_is_rejected(self):
        StudyStat.objects.filter(user=self.user).update(started_at=timezone.now())

        self.assertEqual(self.client.post(reverse("study-stop")).status_code, 403)
        self.assertIsNotNone(StudyStat.objects.get(user=self.user).started_at)
