from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers

from apps.shop.catalog import get_item
from apps.shop.services import equipment_of
from apps.users import verification
from apps.users.models import AVATAR_COLOR_COUNT, HEX_COLOR, MATTERMOST_USERNAME, Expression, User


class MattermostUsernameField(serializers.CharField):
    default_error_messages = {"invalid": "Mattermost 아이디 형식이 아닙니다."}

    def to_internal_value(self, data):
        value = super().to_internal_value(data).lstrip("@").lower()
        if not MATTERMOST_USERNAME.match(value):
            self.fail("invalid")
        return value


class MattermostCodeSerializer(serializers.Serializer):
    mattermost_username = MattermostUsernameField()


class SignupSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False, style={"input_type": "password"})
    mattermost_username = MattermostUsernameField(write_only=True)
    verification_code = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = (
            "username",
            "password",
            "real_name",
            "campus",
            "class_number",
            "mattermost_username",
            "verification_code",
        )

    def validate(self, attrs):
        if "nickname" in self.initial_data:
            raise serializers.ValidationError({"nickname": ["닉네임은 아바타를 만들 때 정합니다."]})
        code = attrs.pop("verification_code")
        fields = {key: value for key, value in attrs.items() if key != "password"}
        try:
            validate_password(attrs["password"], User(**fields))
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": list(error.messages)})
        if not verification.match(attrs["mattermost_username"], code):
            raise serializers.ValidationError({"verification_code": ["인증 코드가 올바르지 않거나 만료되었습니다."]})
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                user = User.objects.create_user(**validated_data)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.message_dict)
        except IntegrityError:
            raise serializers.ValidationError({"non_field_errors": ["이미 사용 중인 정보가 있습니다."]})
        verification.discard(user.mattermost_username)
        return user


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False, style={"input_type": "password"})


class MeSerializer(serializers.ModelSerializer):
    equipment = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "nickname", "real_name", "campus", "class_number", "avatar_colors", "expression", "equipment")
        read_only_fields = fields

    def get_equipment(self, user):
        return equipment_of(user)


class AppearanceSerializer(serializers.Serializer):
    avatar_colors = serializers.ListField(
        child=serializers.RegexField(HEX_COLOR, error_messages={"invalid": "색은 #rrggbb 형식입니다."}),
        min_length=AVATAR_COLOR_COUNT,
        max_length=AVATAR_COLOR_COUNT,
        required=False,
    )
    expression = serializers.ChoiceField(choices=Expression.choices, required=False)

    hat = serializers.CharField(required=False, allow_null=True)
    glasses = serializers.CharField(required=False, allow_null=True)
    top = serializers.CharField(required=False, allow_null=True)
    weapon = serializers.CharField(required=False)

    def validate_avatar_colors(self, value):
        return [color.lower() for color in value]

    def validate_hat(self, value):
        return self._validate_item("hat", value)

    def validate_glasses(self, value):
        return self._validate_item("glasses", value)

    def validate_top(self, value):
        return self._validate_item("top", value)

    def validate_weapon(self, value):
        return self._validate_item("weapon", value)

    def _validate_item(self, category, value):
        if value is None:
            return None
        item = get_item(value)
        if item is None or item.category != category:
            raise serializers.ValidationError("없는 아이템입니다.")
        return value


class NicknameSerializer(serializers.Serializer):
    nickname = serializers.CharField(max_length=20)
