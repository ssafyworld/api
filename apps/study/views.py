from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.realtime import survival_block
from apps.study.models import StudyStat
from apps.study.serializers import StudyStatSerializer
from apps.study.services import stop_study

NOT_STUDYING = {"non_field_errors": ["공부 중이 아닙니다."]}


def stat_of(user):
    return StudyStat.objects.get(user=user)


class StudyStatView(APIView):
    def get(self, request):
        return Response(StudyStatSerializer(stat_of(request.user)).data)


class StudyStartView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "study"

    def post(self, request):
        blocked = survival_block(request.user.id)
        if blocked:
            return blocked
        StudyStat.objects.filter(user=request.user).update(started_at=timezone.now())
        return Response(StudyStatSerializer(stat_of(request.user)).data)


class StudyStopView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "study_stop"

    def post(self, request):
        elapsed_ms = stop_study(request.user.id)
        if elapsed_ms is None:
            return Response(NOT_STUDYING, status=status.HTTP_409_CONFLICT)
        data = StudyStatSerializer(stat_of(request.user)).data
        return Response({**data, "elapsed_ms": elapsed_ms})
