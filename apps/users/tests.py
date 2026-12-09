import threading
import time
from datetime import datetime
from unittest.mock import patch

import requests

from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache, caches
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.shop.models import OwnedItem
from apps.shop.services import apply_equipment, equipment_of
from apps.users import mattermost, verification
from apps.users.admin import UserCreationForm
from apps.users.models import Campus, User
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView


def make_user(**overrides):
    fields = {
        "username": "tester",
        "password": "pw-1234-secure",
        "nickname": overrides.get("username", "tester"),
        "real_name": "홍길동",
        "campus": Campus.SEOUL,
        "class_number": 3,
        "mattermost_username": f"mm-{overrides.get('username', 'tester')}",
    }
    fields.update(overrides)
    return User.objects.create_user(**fields)


class UserModelTests(TestCase):
    def test_create_user_hashes_password(self):
        user = make_user()

        self.assertTrue(user.check_password("pw-1234-secure"))
        self.assertNotEqual(user.password, "pw-1234-secure")
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)

    def test_create_superuser_sets_admin_flags(self):
        user = User.objects.create_superuser(
            username="admin",
            password="pw-1234-secure",
            nickname="관리자",
            real_name="관리자",
            campus=Campus.DAEJEON,
            class_number=1,
            mattermost_username="mm-admin",
        )

        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_campus_must_be_one_of_choices(self):
        with self.assertRaises(ValidationError):
            make_user(campus="SEOUL_CAMPUS")

    def test_nickname_can_be_null(self):
        self.assertIsNone(make_user(nickname=None).nickname)

    def test_create_user_rejects_empty_nickname(self):
        with self.assertRaises((ValidationError, IntegrityError)):
            make_user(nickname="")

    def test_db_rejects_empty_nickname(self):
        with self.assertRaises(IntegrityError):
            User.objects.create(
                username="tester", nickname="", real_name="홍길동", campus=Campus.SEOUL, class_number=3
            )

    def test_nickname_must_be_unique(self):
        make_user(nickname="싸피왕")

        with self.assertRaises(ValidationError):
            make_user(username="other", nickname="싸피왕")

    def test_username_is_case_sensitive(self):
        make_user(username="Tester", mattermost_username="mm-upper")
        make_user(username="tester")

        self.assertEqual(User.objects.filter(username__iexact="tester").count(), 2)

    def test_date_joined_keeps_given_value(self):
        joined = timezone.make_aware(datetime(2025, 1, 1))
        user = make_user(date_joined=joined)

        self.assertEqual(user.date_joined, joined)


class MattermostUsernameModelTests(TestCase):
    def test_unnormalized_username_cannot_be_saved(self):
        for value in ("@hong", "Hong", "hong\n", "ho ng"):
            with self.assertRaises(ValidationError) as raised:
                make_user(mattermost_username=value)

            self.assertIn("mattermost_username", raised.exception.message_dict)

    def test_password_similar_to_mattermost_username_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_password("honggildong99", User(username="abc", mattermost_username="honggildong99"))


class AdminUserCreationFormTests(TestCase):
    def test_admin_form_allows_username_differing_only_in_case(self):
        make_user(username="Tester", mattermost_username="mm-upper")
        form = UserCreationForm(data={
            "username": "tester",
            "usable_password": "true",
            "password1": "pw-1234-secure",
            "password2": "pw-1234-secure",
        })

        form.is_valid()

        self.assertNotIn("username", form.errors)


SIGNUP_DATA = {
    "username": "newbie",
    "password": "pw-1234-secure",
    "real_name": "김싸피",
    "campus": "DAEJEON",
    "class_number": 2,
    "mattermost_username": "newbie.mm",
    "verification_code": "123456",
}

VERIFICATION_CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "verification": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "verification-tests"},
}


def seed_code():
    caches["verification"].clear()
    verification.save("newbie.mm", "123456")

ME_FIELDS = {"id", "username", "nickname", "real_name", "campus", "class_number", "avatar_colors", "expression", "equipment"}


@override_settings(CACHES=VERIFICATION_CACHES)
class AuthApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        seed_code()

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(reverse("auth-signup"), SIGNUP_DATA, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), ME_FIELDS)
        self.assertIsNone(response.data["nickname"])
        self.assertEqual(self.client.get(reverse("auth-me")).data["username"], "newbie")

    def test_signup_rejects_duplicate_username(self):
        make_user(username="newbie")

        response = self.client.post(reverse("auth-signup"), SIGNUP_DATA, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.data)

    def test_signup_rejects_nickname(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "nickname": "새싹"}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("nickname", response.data)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_signup_rejects_weak_password(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "password": "newbie.mm1"}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_signup_rejects_invalid_campus(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "campus": "BUSAN"}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("campus", response.data)

    def test_signup_without_campus_and_class_number(self):
        data = {key: value for key, value in SIGNUP_DATA.items() if key not in ("campus", "class_number")}

        response = self.client.post(reverse("auth-signup"), data, format="json")

        self.assertEqual(response.status_code, 201)
        user = User.objects.get(username="newbie")
        self.assertEqual((user.campus, user.class_number), ("", None))

    def test_signup_accepts_empty_campus_and_null_class_number(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "campus": "", "class_number": None}, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual((response.data["campus"], response.data["class_number"]), ("", None))

    def test_signup_ignores_student_id(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "student_id": "1650001"}, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertNotIn("student_id", response.data)

    def test_signup_rejects_class_number_below_one(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "class_number": 0}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("class_number", response.data)

    def test_login_success_returns_me(self):
        make_user()

        response = self.client.post(reverse("auth-login"), {"username": "tester", "password": "pw-1234-secure"}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), ME_FIELDS)
        self.assertEqual(self.client.get(reverse("auth-me")).status_code, 200)

    def test_login_failure_hides_which_field_is_wrong(self):
        make_user()

        wrong_password = self.client.post(reverse("auth-login"), {"username": "tester", "password": "nope"}, format="json")
        unknown_user = self.client.post(reverse("auth-login"), {"username": "ghost", "password": "nope"}, format="json")

        self.assertEqual(wrong_password.status_code, 400)
        self.assertEqual(wrong_password.data, unknown_user.data)

    def test_login_is_throttled_after_five_attempts(self):
        for _ in range(5):
            self.client.post(reverse("auth-login"), {"username": "ghost", "password": "nope"}, format="json")

        response = self.client.post(reverse("auth-login"), {"username": "ghost", "password": "nope"}, format="json")

        self.assertEqual(response.status_code, 429)

    def test_login_ignores_x_forwarded_for_for_throttling(self):
        for i in range(5):
            self.client.post(
                reverse("auth-login"),
                {"username": "ghost", "password": "nope"},
                format="json",
                HTTP_X_FORWARDED_FOR=f"10.0.0.{i}",
            )

        response = self.client.post(
            reverse("auth-login"),
            {"username": "ghost", "password": "nope"},
            format="json",
            HTTP_X_FORWARDED_FOR="10.0.0.99",
        )

        self.assertEqual(response.status_code, 429)

    def test_signup_is_throttled_after_five_attempts(self):
        for i in range(5):
            self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "username": f"user{i}"}, format="json")
            self.client.logout()

        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "username": "user9"}, format="json")

        self.assertEqual(response.status_code, 429)

    def test_login_keeps_password_whitespace(self):
        make_user(password=" pw-1234-secure ")

        response = self.client.post(reverse("auth-login"), {"username": "tester", "password": " pw-1234-secure "}, format="json")

        self.assertEqual(response.status_code, 200)

    def test_logout_then_me_is_forbidden(self):
        self.client.force_login(make_user())

        self.assertEqual(self.client.post(reverse("auth-logout")).status_code, 204)
        self.assertEqual(self.client.get(reverse("auth-me")).status_code, 403)

    def test_me_requires_login(self):
        self.assertEqual(self.client.get(reverse("auth-me")).status_code, 403)


@override_settings(CACHES=VERIFICATION_CACHES)
class SignupVerificationTests(APITestCase):
    def setUp(self):
        cache.clear()
        seed_code()

    def signup(self, **overrides):
        return self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, **overrides}, format="json")

    def assert_code_rejected(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertIn("verification_code", response.data)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_signup_stores_mattermost_username_and_consumes_code(self):
        response = self.signup(mattermost_username=" @Newbie.MM ")

        self.assertEqual(response.status_code, 201)
        self.assertNotIn("mattermost_username", response.data)
        self.assertEqual(User.objects.get(username="newbie").mattermost_username, "newbie.mm")
        self.assertFalse(verification.match("newbie.mm", "123456"))

    def test_wrong_code_is_rejected(self):
        self.assert_code_rejected(self.signup(verification_code="000000"))

    def test_non_ascii_code_is_rejected(self):
        self.assert_code_rejected(self.signup(verification_code="인증번호"))

    def test_code_for_another_mattermost_username_is_rejected(self):
        self.assert_code_rejected(self.signup(mattermost_username="someone.else"))

    def test_code_expires_after_ten_minutes(self):
        with patch("time.time", return_value=time.time() + 601):
            self.assert_code_rejected(self.signup())

    def test_missing_code_is_rejected(self):
        data = {key: value for key, value in SIGNUP_DATA.items() if key != "verification_code"}

        self.assert_code_rejected(self.client.post(reverse("auth-signup"), data, format="json"))

    def test_code_survives_failed_signup(self):
        make_user(username="newbie")

        self.assertEqual(self.signup().status_code, 400)
        self.assertEqual(self.signup(username="newbie2").status_code, 201)

    def test_one_mattermost_account_makes_one_user(self):
        make_user(mattermost_username="newbie.mm")

        response = self.signup()

        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="newbie").exists())


@override_settings(CACHES=VERIFICATION_CACHES)
@patch("apps.users.mattermost.send_dm")
class MattermostCodeApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        caches["verification"].clear()

    def request_code(self, username="newbie.mm"):
        return self.client.post(reverse("auth-mattermost-code"), {"mattermost_username": username}, format="json")

    def sent_code(self, send_dm):
        return send_dm.call_args.args[1].split("인증 코드: ")[1][:6]

    def test_sends_code_by_dm(self, send_dm):
        response = self.request_code(" @Newbie.MM ")

        self.assertEqual(response.status_code, 204)
        self.assertEqual(send_dm.call_args.args[0], "newbie.mm")
        self.assertRegex(self.sent_code(send_dm), r"^[0-9]{6}$")
        self.assertTrue(verification.match("newbie.mm", self.sent_code(send_dm)))

    def test_invalid_username_never_reaches_mattermost(self, send_dm):
        for username in ("..", "a/b", "a b", "@@", "town-square#"):
            cache.clear()
            self.assertEqual(self.request_code(username).status_code, 400)

        send_dm.assert_not_called()

    def test_registered_mattermost_account_is_rejected(self, send_dm):
        make_user(mattermost_username="newbie.mm")

        response = self.request_code(" @Newbie.MM ")

        self.assertEqual(response.status_code, 400)
        self.assertIn("mattermost_username", response.data)
        send_dm.assert_not_called()

    def test_send_failure_returns_503_and_keeps_no_code(self, send_dm):
        send_dm.side_effect = mattermost.MattermostUnavailable

        response = self.request_code()

        self.assertEqual(response.status_code, 503)
        self.assertIn("non_field_errors", response.data)
        self.assertIsNone(caches["verification"].get("mm_verify:newbie.mm"))

    def test_new_code_replaces_old_one(self, send_dm):
        with patch("apps.users.verification.secrets.randbelow", side_effect=[111111, 222222]):
            self.request_code()
            cache.clear()
            self.request_code()

        self.assertFalse(verification.match("newbie.mm", "111111"))
        self.assertTrue(verification.match("newbie.mm", "222222"))

    def test_is_throttled_after_one_request(self, send_dm):
        self.request_code()

        self.assertEqual(self.request_code("other.mm").status_code, 429)
        send_dm.assert_called_once()

    def test_requires_csrf_token(self, send_dm):
        client = APIClient(enforce_csrf_checks=True)

        response = client.post(reverse("auth-mattermost-code"), {"mattermost_username": "newbie.mm"}, format="json")

        self.assertEqual(response.status_code, 403)
        send_dm.assert_not_called()


@override_settings(MATTERMOST_WEBHOOK_URL="https://mm.test/hooks/secret-key")
class MattermostClientTests(SimpleTestCase):
    def response(self, status_code):
        response = requests.Response()
        response.status_code = status_code
        response._content = b"ok"
        return response

    def test_send_dm_posts_to_webhook(self):
        with patch("apps.users.mattermost.requests.post", return_value=self.response(200)) as post:
            mattermost.send_dm("newbie", "hello")

        post.assert_called_once_with(
            "https://mm.test/hooks/secret-key",
            json={"channel": "@newbie", "text": "hello"},
            timeout=10,
            allow_redirects=False,
        )

    def test_errors_become_unavailable_without_leaking(self):
        outcomes = (requests.Timeout(), requests.ConnectionError(), *map(self.response, (302, 400, 403, 500)))
        for outcome in outcomes:
            kwargs = {"side_effect": outcome} if isinstance(outcome, Exception) else {"return_value": outcome}
            with patch("apps.users.mattermost.requests.post", **kwargs):
                with self.assertLogs("apps.users.mattermost", "WARNING") as logs:
                    with self.assertRaises(mattermost.MattermostUnavailable):
                        mattermost.send_dm("newbie", "hello")
            self.assertNotIn("secret-key", logs.output[0])
            self.assertNotIn("newbie", logs.output[0])


AVATAR_COLORS = ["#FFEE00", "#ff9900", "#ff5500", "#cc3311"]


class AppearanceApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.client.force_login(self.user)

    def patch(self, body):
        return self.client.patch(reverse("auth-appearance"), body, format="json")

    def put(self, colors):
        return self.patch({"avatar_colors": colors})

    def test_new_user_has_no_colors(self):
        self.assertIsNone(self.client.get(reverse("auth-me")).data["avatar_colors"])

    def test_sets_colors_in_lowercase(self):
        response = self.put(AVATAR_COLORS)

        expected = ["#ffee00", "#ff9900", "#ff5500", "#cc3311"]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["avatar_colors"], expected)
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_colors, expected)
        self.assertEqual(self.client.get(reverse("auth-me")).data["avatar_colors"], expected)

    def test_second_request_overwrites_colors(self):
        self.put(AVATAR_COLORS)

        response = self.put(["#000000"] * 4)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["avatar_colors"], ["#000000"] * 4)
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_colors, ["#000000"] * 4)

    def test_rejects_invalid_colors(self):
        for colors in (AVATAR_COLORS[:3], AVATAR_COLORS + ["#ffffff"], ["red", "#ff9900", "#ff5500", "#cc3311"], ["#fff", "#ff9900", "#ff5500", "#cc3311"], "#ffee00", None):
            response = self.put(colors)

            self.assertEqual(response.status_code, 400, colors)
            self.assertIn("avatar_colors", response.data)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.avatar_colors)

    def test_new_user_has_default_expression(self):
        self.assertEqual(self.client.get(reverse("auth-me")).data["expression"], "default")

    def test_sets_expression_only(self):
        response = self.patch({"expression": "smile"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["expression"], "smile")
        self.user.refresh_from_db()
        self.assertEqual(self.user.expression, "smile")
        self.assertIsNone(self.user.avatar_colors)

    def test_sets_colors_and_expression_together(self):
        response = self.patch({"avatar_colors": AVATAR_COLORS, "expression": "cry"})

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.expression, "cry")
        self.assertEqual(self.user.avatar_colors, [color.lower() for color in AVATAR_COLORS])

    def test_colors_only_keeps_expression(self):
        self.patch({"expression": "angry"})

        self.put(AVATAR_COLORS)

        self.user.refresh_from_db()
        self.assertEqual(self.user.expression, "angry")

    def test_empty_request_changes_nothing(self):
        self.patch({"expression": "angry"})

        response = self.patch({})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["expression"], "angry")
        self.user.refresh_from_db()
        self.assertEqual(self.user.expression, "angry")

    def test_invalid_colors_do_not_save_expression(self):
        response = self.patch({"avatar_colors": ["red"] * 4, "expression": "smile"})

        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.expression, "default")

    def test_rejects_invalid_expression(self):
        for expression in ("happy", "", None, 1):
            response = self.patch({"expression": expression})

            self.assertEqual(response.status_code, 400, expression)
            self.assertIn("expression", response.data)
        self.user.refresh_from_db()
        self.assertEqual(self.user.expression, "default")

    def test_old_put_endpoint_is_gone(self):
        self.assertEqual(self.client.put("/api/auth/me/avatar-colors/", {"avatar_colors": AVATAR_COLORS}, format="json").status_code, 404)

    def test_put_is_not_allowed(self):
        self.assertEqual(self.client.put(reverse("auth-appearance"), {"expression": "smile"}, format="json").status_code, 405)

    def test_requires_login(self):
        self.client.logout()

        self.assertEqual(self.put(AVATAR_COLORS).status_code, 403)

    def test_is_throttled_after_ten_requests(self):
        for _ in range(10):
            self.assertEqual(self.put(AVATAR_COLORS).status_code, 200)

        self.assertEqual(self.put(AVATAR_COLORS).status_code, 429)

    def test_model_rejects_invalid_colors(self):
        for colors in (AVATAR_COLORS[:3], ["red", "#ff9900", "#ff5500", "#cc3311"], [1, 2, 3, 4], "#ffee00", {"a": 1}):
            self.user.avatar_colors = colors

            with self.assertRaises(ValidationError, msg=colors):
                self.user.full_clean()

    def test_model_accepts_valid_or_empty_colors(self):
        for colors in (AVATAR_COLORS, None):
            self.user.avatar_colors = colors

            self.user.full_clean()


class NicknameApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user(nickname=None)
        self.client.force_login(self.user)

    def put(self, nickname):
        return self.client.put(reverse("auth-nickname"), {"nickname": nickname}, format="json")

    def test_sets_nickname_once(self):
        response = self.put("  새싹  ")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["nickname"], "새싹")
        self.user.refresh_from_db()
        self.assertEqual(self.user.nickname, "새싹")

    def test_same_nickname_retry_is_ok(self):
        self.put("새싹")

        response = self.put(" 새싹 ")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["nickname"], "새싹")

    def test_rejects_second_setting(self):
        self.put("새싹")

        response = self.put("다른이름")

        self.assertEqual(response.status_code, 409)
        self.assertIn("nickname", response.data)
        self.user.refresh_from_db()
        self.assertEqual(self.user.nickname, "새싹")

    def test_rejects_invalid_nickname(self):
        for nickname in ("", "   ", "가" * 21, None):
            response = self.put(nickname)

            self.assertEqual(response.status_code, 400, nickname)
            self.assertIn("nickname", response.data)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.nickname)

    def test_rejects_duplicate_nickname(self):
        make_user(username="other", nickname="새싹")

        response = self.put("새싹")

        self.assertEqual(response.status_code, 400)
        self.assertIn("nickname", response.data)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.nickname)

    def test_does_not_touch_other_users(self):
        other = make_user(username="other", nickname=None)

        self.put("새싹")

        other.refresh_from_db()
        self.assertIsNone(other.nickname)

    def test_requires_login(self):
        self.client.logout()

        self.assertEqual(self.put("새싹").status_code, 403)

    def test_is_throttled_after_ten_requests(self):
        for i in range(10):
            self.put(f"name{i}")

        self.assertEqual(self.put("name10").status_code, 429)


class DefaultView(APIView):
    def get(self, request):
        return Response({"ok": True})


class HasAvatarPermissionTests(APITestCase):
    def call(self, user):
        request = APIRequestFactory().get("/")
        force_authenticate(request, user)
        return DefaultView.as_view()(request)

    def test_default_view_requires_avatar(self):
        cases = ((None, None), ("새싹", None), (None, AVATAR_COLORS))
        for i, (nickname, colors) in enumerate(cases):
            user = make_user(username=f"tester{i}", nickname=nickname, avatar_colors=colors)

            response = self.call(user)

            self.assertEqual(response.status_code, 403, (nickname, colors))

    def test_default_view_allows_user_with_avatar(self):
        user = make_user(nickname="새싹", avatar_colors=AVATAR_COLORS)

        self.assertEqual(self.call(user).status_code, 200)

    def test_avatar_setup_endpoints_work_without_avatar(self):
        self.client.force_login(make_user(nickname=None))

        self.assertEqual(self.client.get(reverse("auth-me")).status_code, 200)
        self.assertEqual(self.client.put(reverse("auth-nickname"), {"nickname": "새싹"}, format="json").status_code, 200)
        self.assertEqual(
            self.client.patch(reverse("auth-appearance"), {"avatar_colors": AVATAR_COLORS}, format="json").status_code, 200
        )
        self.assertEqual(self.client.post(reverse("auth-logout")).status_code, 204)


class AuthCsrfTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)

    def test_login_without_csrf_token_is_rejected(self):
        make_user()

        response = self.client.post(reverse("auth-login"), {"username": "tester", "password": "pw-1234-secure"}, format="json")

        self.assertEqual(response.status_code, 403)

    def test_signup_without_csrf_token_is_rejected(self):
        response = self.client.post(reverse("auth-signup"), SIGNUP_DATA, format="json")

        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_login_with_csrf_token_from_csrf_endpoint(self):
        make_user()
        self.assertEqual(self.client.get(reverse("auth-csrf")).status_code, 204)
        token = self.client.cookies["csrftoken"].value

        response = self.client.post(
            reverse("auth-login"),
            {"username": "tester", "password": "pw-1234-secure"},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(response.status_code, 200)

    def test_logout_without_csrf_token_is_rejected(self):
        self.client.force_login(make_user())

        self.assertEqual(self.client.post(reverse("auth-logout")).status_code, 403)

    def test_appearance_without_csrf_token_is_rejected(self):
        self.client.force_login(make_user())

        response = self.client.patch(reverse("auth-appearance"), {"avatar_colors": AVATAR_COLORS}, format="json")

        self.assertEqual(response.status_code, 403)

    def test_nickname_without_csrf_token_is_rejected(self):
        self.client.force_login(make_user(nickname=None))

        response = self.client.put(reverse("auth-nickname"), {"nickname": "새싹"}, format="json")

        self.assertEqual(response.status_code, 403)


class AppearanceConcurrencyTests(TransactionTestCase):
    def test_unequip_waits_for_equip_in_progress(self):
        cache.clear()
        in_survival = patch("apps.core.realtime.in_survival", return_value=False)
        in_survival.start()
        self.addCleanup(in_survival.stop)
        user = make_user()
        OwnedItem.objects.create(user=user, item_id="beanie", category="hat", equipped=True)
        OwnedItem.objects.create(user=user, item_id="crown", category="hat")
        equip_applied = threading.Event()
        release_equip = threading.Event()
        statuses = {}

        def paused_apply(target, changes):
            apply_equipment(target, changes)
            if changes.get("hat") == "crown":
                equip_applied.set()
                release_equip.wait(5)

        def send(hat):
            client = APIClient()
            client.force_authenticate(User.objects.get(pk=user.pk))
            try:
                statuses[hat] = client.patch(reverse("auth-appearance"), {"hat": hat}, format="json").status_code
            finally:
                connection.close()

        with patch("apps.users.views.apply_equipment", paused_apply):
            equip = threading.Thread(target=send, args=("crown",))
            unequip = threading.Thread(target=send, args=(None,))
            equip.start()
            self.assertTrue(equip_applied.wait(5))
            unequip.start()
            unequip.join(0.5)
            release_equip.set()
            equip.join(5)
            unequip.join(5)

        self.assertEqual(statuses, {"crown": 200, None: 200})
        self.assertIsNone(equipment_of(user)["hat"])
