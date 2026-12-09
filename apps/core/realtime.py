import requests
from django.conf import settings
from rest_framework import status
from rest_framework.response import Response

TIMEOUT_SECONDS = 1
IN_SURVIVAL = {"non_field_errors": ["서바이벌 중에는 사용할 수 없습니다."]}
UNAVAILABLE = {"non_field_errors": ["지금은 처리할 수 없습니다. 잠시 후 다시 시도해 주세요."]}


class RealtimeUnavailable(Exception):
    pass


def in_survival(user_id):
    try:
        response = requests.get(
            f"{settings.REALTIME_INTERNAL_URL}/internal/survival/users/{user_id}",
            headers={"Authorization": f"Bearer {settings.REALTIME_SERVICE_TOKEN}"},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return bool(response.json()["in_survival"])
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        raise RealtimeUnavailable from error


def survival_block(user_id):
    try:
        if in_survival(user_id):
            return Response(IN_SURVIVAL, status=status.HTTP_409_CONFLICT)
    except RealtimeUnavailable:
        return Response(UNAVAILABLE, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return None
