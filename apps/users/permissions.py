from rest_framework.permissions import BasePermission


class HasAvatar(BasePermission):
    message = "아바타를 먼저 만들어야 합니다."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and user.nickname is not None and user.avatar_colors is not None
        )
