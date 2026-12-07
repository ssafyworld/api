import threading
from datetime import datetime
from unittest.mock import patch

from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.shop.models import OwnedItem
from apps.shop.services import apply_equipment, equipment_of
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
        "student_id": "1631143",
        "campus": Campus.SEOUL,
        "class_number": 3,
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
            student_id="1600000",
            campus=Campus.DAEJEON,
            class_number=1,
        )

        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_student_id_must_be_unique(self):
        make_user()

        with self.assertRaises((ValidationError, IntegrityError)):
            make_user(username="other")

    def test_student_id_must_be_seven_digits(self):
        with self.assertRaises(ValidationError):
            make_user(student_id="12345")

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
                username="tester", nickname="", real_name="홍길동", student_id="1631143", campus=Campus.SEOUL, class_number=3
            )

    def test_nickname_must_be_unique(self):
        make_user(nickname="싸피왕")

        with self.assertRaises(ValidationError):
            make_user(username="other", student_id="1631144", nickname="싸피왕")

    def test_student_id_rejects_non_ascii_digits(self):
        with self.assertRaises(ValidationError):
            make_user(student_id="١٢٣٤٥٦٧")

    def test_username_is_case_sensitive(self):
        make_user(username="Tester")
        make_user(username="tester", student_id="1631144")

        self.assertEqual(User.objects.filter(username__iexact="tester").count(), 2)

    def test_date_joined_keeps_given_value(self):
        joined = timezone.make_aware(datetime(2025, 1, 1))
        user = make_user(date_joined=joined)

        self.assertEqual(user.date_joined, joined)


class PasswordValidationTests(TestCase):
    def test_password_similar_to_student_id_is_rejected(self):
        user = User(username="tester", real_name="홍길동", student_id="1631143", campus=Campus.SEOUL, class_number=1)

        with self.assertRaises(ValidationError):
            validate_password("1631143a", user)


class AdminUserCreationFormTests(TestCase):
    def test_admin_form_allows_username_differing_only_in_case(self):
        make_user(username="Tester")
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
    "student_id": "1650001",
    "campus": "DAEJEON",
    "class_number": 2,
}

ME_FIELDS = {"id", "username", "nickname", "real_name", "student_id", "campus", "class_number", "avatar_colors", "expression", "equipment"}


class AuthApiTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(reverse("auth-signup"), SIGNUP_DATA, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), ME_FIELDS)
        self.assertIsNone(response.data["nickname"])
        self.assertEqual(self.client.get(reverse("auth-me")).data["username"], "newbie")

    def test_signup_rejects_duplicate_username_and_student_id(self):
        make_user(username="newbie", student_id="1650001")

        response = self.client.post(reverse("auth-signup"), SIGNUP_DATA, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.data)
        self.assertIn("student_id", response.data)

    def test_signup_rejects_nickname(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "nickname": "새싹"}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("nickname", response.data)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_signup_rejects_weak_password(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "password": "1650001a"}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_signup_rejects_invalid_campus(self):
        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "campus": "BUSAN"}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("campus", response.data)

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
            self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "username": f"user{i}", "student_id": f"170000{i}"}, format="json")
            self.client.logout()

        response = self.client.post(reverse("auth-signup"), {**SIGNUP_DATA, "username": "user9", "student_id": "1700009"}, format="json")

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
        make_user(username="other", student_id="1631144", nickname="새싹")

        response = self.put("새싹")

        self.assertEqual(response.status_code, 400)
        self.assertIn("nickname", response.data)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.nickname)

    def test_does_not_touch_other_users(self):
        other = make_user(username="other", student_id="1631144", nickname=None)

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
            user = make_user(username=f"tester{i}", student_id=f"163114{i}", nickname=nickname, avatar_colors=colors)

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
