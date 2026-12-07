from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers

from apps.users.models import AVATAR_COLOR_COUNT, HEX_COLOR, Expression, User


class SignupSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False, style={"input_type": "password"})

    class Meta:
        model = User
        fields = ("username", "password", "real_name", "student_id", "campus", "class_number")

    def validate(self, attrs):
        if "nickname" in self.initial_data:
            raise serializers.ValidationError({"nickname": ["닉네임은 아바타를 만들 때 정합니다."]})
        fields = {key: value for key, value in attrs.items() if key != "password"}
        try:
            validate_password(attrs["password"], User(**fields))
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": list(error.messages)})
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                return User.objects.create_user(**validated_data)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.message_dict)
        except IntegrityError:
            raise serializers.ValidationError({"non_field_errors": ["이미 사용 중인 정보가 있습니다."]})


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False, style={"input_type": "password"})


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "nickname", "real_name", "student_id", "campus", "class_number", "avatar_colors", "expression")
        read_only_fields = fields


class AppearanceSerializer(serializers.Serializer):
    avatar_colors = serializers.ListField(
        child=serializers.RegexField(HEX_COLOR, error_messages={"invalid": "색은 #rrggbb 형식입니다."}),
        min_length=AVATAR_COLOR_COUNT,
        max_length=AVATAR_COLOR_COUNT,
        required=False,
    )
    expression = serializers.ChoiceField(choices=Expression.choices, required=False)

    def validate_avatar_colors(self, value):
        return [color.lower() for color in value]


class NicknameSerializer(serializers.Serializer):
    nickname = serializers.CharField(max_length=20)
