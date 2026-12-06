import hmac

from django.conf import settings
from rest_framework.permissions import BasePermission

BEARER_PREFIX = "Bearer "


class HasServiceToken(BasePermission):
    def has_permission(self, request, view):
        expected = settings.REALTIME_SERVICE_TOKEN
        header = request.headers.get("Authorization", "")
        if not expected or not header.startswith(BEARER_PREFIX):
            return False
        provided = header[len(BEARER_PREFIX):]
        return hmac.compare_digest(provided.encode(), expected.encode())
