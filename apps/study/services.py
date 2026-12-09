from datetime import timedelta

from django.db import transaction
from django.db.models import BigIntegerField, F, Value
from django.db.models.functions import Greatest
from django.utils import timezone

from apps.study.models import StudyStat

STEAL_PERCENT = 10
FORFEIT_MS = 5 * 3_600_000


def credit(amount):
    zero = Value(0, output_field=BigIntegerField())
    value = Value(amount, output_field=BigIntegerField())
    return {
        "debt_ms": Greatest(F("debt_ms") - value, zero),
        "balance_ms": F("balance_ms") + Greatest(value - F("debt_ms"), zero),
    }


def stop_study(user_id):
    started_at = StudyStat.objects.get(user_id=user_id).started_at
    if started_at is None:
        return None
    elapsed_ms = max(0, (timezone.now() - started_at) // timedelta(milliseconds=1))
    updated = StudyStat.objects.filter(user_id=user_id, started_at=started_at).update(
        total_ms=F("total_ms") + elapsed_ms,
        started_at=None,
        **credit(elapsed_ms),
    )
    return elapsed_ms if updated else None


def steal(thief_id, victim_id):
    with transaction.atomic():
        locked = StudyStat.objects.select_for_update().filter(user_id__in=[thief_id, victim_id]).order_by("user_id")
        stats = {stat.user_id: stat for stat in locked}
        if thief_id not in stats or victim_id not in stats:
            raise StudyStat.DoesNotExist
        amount = stats[victim_id].balance_ms * STEAL_PERCENT // 100
        StudyStat.objects.filter(user_id=victim_id).update(
            balance_ms=F("balance_ms") - amount, steal_seq=F("steal_seq") + 1
        )
        StudyStat.objects.filter(user_id=thief_id).update(**credit(amount), steal_seq=F("steal_seq") + 1)
        balances = StudyStat.objects.values("balance_ms", "debt_ms", "steal_seq")
        thief = balances.get(user_id=thief_id)
        victim = balances.get(user_id=victim_id)
    return {"amount_ms": amount, "thief": thief, "victim": victim}


def forfeit(user_id):
    with transaction.atomic():
        stat = StudyStat.objects.select_for_update().get(user_id=user_id)
        taken = min(stat.balance_ms, FORFEIT_MS)
        stat.balance_ms -= taken
        stat.debt_ms += FORFEIT_MS - taken
        stat.save(update_fields=["balance_ms", "debt_ms"])
    return {"balance_ms": stat.balance_ms, "debt_ms": stat.debt_ms}
