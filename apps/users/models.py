from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
import re

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from apps.users.managers import UserManager


class Campus(models.TextChoices):
    SEOUL = "SEOUL", "서울"
    DAEJEON = "DAEJEON", "대전"
    GWANGJU = "GWANGJU", "광주"
    GUMI = "GUMI", "구미"
    BUULGYEONG = "BUULGYEONG", "부울경"


class Expression(models.TextChoices):
    DEFAULT = "default"
    FROWN = "frown"
    X = "x"
    CRY = "cry"
    SMILE = "smile"
    ANGRY = "angry"
    BLANK = "blank"


AVATAR_COLOR_COUNT = 4
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MATTERMOST_USERNAME = re.compile(r"\A[a-z0-9][a-z0-9._-]{0,63}\Z")


def validate_avatar_colors(value):
    if not (
        isinstance(value, list)
        and len(value) == AVATAR_COLOR_COUNT
        and all(isinstance(color, str) and HEX_COLOR.fullmatch(color) for color in value)
    ):
        raise ValidationError("아바타 색은 #rrggbb 형식 4개입니다.")


class User(AbstractBaseUser, PermissionsMixin):
    username = models.CharField(max_length=30, unique=True)
    nickname = models.CharField(max_length=20, unique=True, null=True, blank=True)
    real_name = models.CharField(max_length=30)
    student_id = models.CharField(
        max_length=7,
        unique=True,
        validators=[RegexValidator(r"^[0-9]{7}$", "학번은 숫자 7자리입니다.")],
    )
    campus = models.CharField(max_length=10, choices=Campus.choices)
    class_number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    mattermost_username = models.CharField(
        max_length=64,
        unique=True,
        validators=[RegexValidator(MATTERMOST_USERNAME, "Mattermost 아이디는 @ 없이 영문 소문자, 숫자, . _ - 만 씁니다.")],
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)
    avatar_colors = models.JSONField(null=True, blank=True, validators=[validate_avatar_colors])
    expression = models.CharField(max_length=10, choices=Expression.choices, default=Expression.DEFAULT)

    objects = UserManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["real_name", "student_id", "campus", "class_number", "mattermost_username"]

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~models.Q(nickname=""), name="users_user_nickname_not_empty"),
        ]

    def __str__(self):
        return self.username
