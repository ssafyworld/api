from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from apps.study.models import StudyStat


def stop_study(user_id):
    started_at = StudyStat.objects.get(user_id=user_id).started_at
    if started_at is None:
        return None
    elapsed_ms = max(0, (timezone.now() - started_at) // timedelta(milliseconds=1))
    updated = StudyStat.objects.filter(user_id=user_id, started_at=started_at).update(
        total_ms=F("total_ms") + elapsed_ms,
        balance_ms=F("balance_ms") + elapsed_ms,
        started_at=None,
    )
    return elapsed_ms if updated else None
