from datetime import timedelta

from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.study.models import StudyStat
from apps.study.serializers import StudyStatSerializer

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
        StudyStat.objects.filter(user=request.user).update(started_at=timezone.now())
        return Response(StudyStatSerializer(stat_of(request.user)).data)


class StudyStopView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "study_stop"

    def post(self, request):
        started_at = stat_of(request.user).started_at
        if started_at is None:
            return Response(NOT_STUDYING, status=status.HTTP_409_CONFLICT)
        elapsed_ms = max(0, (timezone.now() - started_at) // timedelta(milliseconds=1))
        updated = StudyStat.objects.filter(user=request.user, started_at=started_at).update(
            total_ms=F("total_ms") + elapsed_ms,
            balance_ms=F("balance_ms") + elapsed_ms,
            started_at=None,
        )
        if updated == 0:
            return Response(NOT_STUDYING, status=status.HTTP_409_CONFLICT)
        data = StudyStatSerializer(stat_of(request.user)).data
        return Response({**data, "elapsed_ms": elapsed_ms})
