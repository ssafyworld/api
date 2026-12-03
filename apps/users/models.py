from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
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
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["real_name", "student_id", "campus", "class_number"]

    def clean(self):
        super().clean()
        self.nickname = self.nickname or None

    def save(self, *args, **kwargs):
        self.nickname = self.nickname or None
        super().save(*args, **kwargs)

    def __str__(self):
        return self.username
