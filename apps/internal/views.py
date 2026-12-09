from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.internal.permissions import HasServiceToken
from apps.internal.serializers import StealSerializer
from apps.shop.services import equipment_of
from apps.study.services import forfeit, steal, stop_study
from apps.users.models import User


class UserPresenceView(APIView):
    authentication_classes = []
    permission_classes = [HasServiceToken]

    def get(self, request, user_id):
        user = get_object_or_404(User.objects.select_related("study_stat"), pk=user_id, is_active=True)
        started_at = user.study_stat.started_at
        return Response(
            {
                "id": user.id,
                "nickname": user.nickname,
                "avatar_colors": user.avatar_colors,
                "expression": user.expression,
                "equipment": equipment_of(user),
                "studying": user.study_stat.studying,
                "study_started_at": int(started_at.timestamp() * 1000) if started_at else None,
            }
        )


class UserStudyStopView(APIView):
    authentication_classes = []
    permission_classes = [HasServiceToken]

    def post(self, request, user_id):
        user = get_object_or_404(User, pk=user_id, is_active=True)
        return Response({"stopped": stop_study(user.id) is not None})


class SurvivalStealView(APIView):
    authentication_classes = []
    permission_classes = [HasServiceToken]

    def post(self, request):
        serializer = StealSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        thief = get_object_or_404(User, pk=serializer.validated_data["thief_id"], is_active=True)
        victim = get_object_or_404(User, pk=serializer.validated_data["victim_id"], is_active=True)
        return Response(steal(thief.id, victim.id))


class SurvivalForfeitView(APIView):
    authentication_classes = []
    permission_classes = [HasServiceToken]

    def post(self, request, user_id):
        user = get_object_or_404(User, pk=user_id)
        return Response(forfeit(user.id))
