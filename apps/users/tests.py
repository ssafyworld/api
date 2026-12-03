from datetime import datetime

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from apps.users.admin import UserCreationForm
from apps.users.models import Campus, User


def make_user(**overrides):
    fields = {
        "username": "tester",
        "password": "pw-1234-secure",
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

    def test_nickname_can_be_empty_for_many_users(self):
        make_user()
        make_user(username="other", student_id="1631144")

        self.assertEqual(User.objects.filter(nickname__isnull=True).count(), 2)

    def test_nickname_must_be_unique(self):
        make_user(nickname="싸피왕")

        with self.assertRaises(ValidationError):
            make_user(username="other", student_id="1631144", nickname="싸피왕")

    def test_student_id_rejects_non_ascii_digits(self):
        with self.assertRaises(ValidationError):
            make_user(student_id="١٢٣٤٥٦٧")

    def test_empty_string_nickname_is_stored_as_null(self):
        make_user(nickname="")
        make_user(username="other", student_id="1631144", nickname="")

        self.assertEqual(User.objects.filter(nickname__isnull=True).count(), 2)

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
