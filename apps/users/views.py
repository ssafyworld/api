from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError, transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.realtime import survival_block
from apps.shop.catalog import CATEGORIES
from apps.shop.services import apply_equipment
from apps.users import mattermost, verification
from apps.users.models import User
from apps.users.serializers import (
    AppearanceSerializer,
    LoginSerializer,
    MattermostCodeSerializer,
    MeSerializer,
    NicknameSerializer,
    SignupSerializer,
)


class CsrfEnforcedMixin:
    def initial(self, request, *args, **kwargs):
        SessionAuthentication().enforce_csrf(request)
        super().initial(request, *args, **kwargs)


@method_decorator(ensure_csrf_cookie, name="get")
class CsrfView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(status=status.HTTP_204_NO_CONTENT)


class MattermostCodeView(CsrfEnforcedMixin, APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "mattermost_code"

    def post(self, request):
        serializer = MattermostCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["mattermost_username"]
        if User.objects.filter(mattermost_username=username).exists():
            return Response(
                {"mattermost_username": ["이미 가입된 Mattermost 계정입니다."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            verification.send_code(username)
        except mattermost.MattermostUnavailable:
            return Response(
                {"non_field_errors": ["코드를 보내지 못했습니다. 아이디를 확인하고 다시 시도하세요."]},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class SignupView(CsrfEnforcedMixin, APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "signup"

    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        login(request, user)
        return Response(MeSerializer(user).data, status=status.HTTP_201_CREATED)


class LoginView(CsrfEnforcedMixin, APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(request, **serializer.validated_data)
        if user is None:
            return Response(
                {"non_field_errors": ["아이디 또는 비밀번호가 올바르지 않습니다."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        login(request, user)
        return Response(MeSerializer(user).data)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(MeSerializer(request.user).data)


class AppearanceView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "appearance"

    def patch(self, request):
        serializer = AppearanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        equipment = {category: changes.pop(category) for category in CATEGORIES if category in changes}
        if equipment:
            blocked = survival_block(request.user.id)
            if blocked:
                return blocked
        try:
            with transaction.atomic():
                if equipment:
                    User.objects.select_for_update().get(pk=request.user.pk)
                if changes:
                    for field, value in changes.items():
                        setattr(request.user, field, value)
                    request.user.save(update_fields=list(changes))
                apply_equipment(request.user, equipment)
        except IntegrityError:
            return Response(
                {"non_field_errors": ["착용 상태가 바뀌었습니다. 다시 시도해 주세요."]},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(MeSerializer(request.user).data)


class NicknameView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "nickname"

    def put(self, request):
        serializer = NicknameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        nickname = serializer.validated_data["nickname"]
        try:
            with transaction.atomic():
                updated = User.objects.filter(pk=request.user.pk, nickname__isnull=True).update(nickname=nickname)
        except IntegrityError:
            return Response({"nickname": ["이미 사용 중인 닉네임입니다."]}, status=status.HTTP_400_BAD_REQUEST)
        request.user.refresh_from_db(fields=["nickname"])
        if updated == 0 and request.user.nickname != nickname:
            return Response({"nickname": ["닉네임은 이미 설정되었습니다."]}, status=status.HTTP_409_CONFLICT)
        return Response(MeSerializer(request.user).data)
