import threading
from datetime import timedelta

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.study.models import StudyStat
from apps.study.services import FORFEIT_MS, forfeit, steal, stop_study
from apps.study.tests import make_user

HOUR_MS = 3_600_000
TOKEN = "test-realtime-token"


def set_stat(user, **values):
    StudyStat.objects.filter(user=user).update(**values)


def stat_of(user):
    stat = StudyStat.objects.get(user=user)
    return stat.total_ms, stat.balance_ms, stat.debt_ms


class DebtTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def study(self, hours):
        set_stat(self.user, started_at=timezone.now() - timedelta(hours=hours))
        return stop_study(self.user.id)

    def test_earned_time_pays_the_debt_first(self):
        set_stat(self.user, debt_ms=3 * HOUR_MS)

        elapsed = self.study(1)

        self.assertEqual(stat_of(self.user), (elapsed, 0, 3 * HOUR_MS - elapsed))

    def test_remainder_after_debt_goes_to_balance(self):
        set_stat(self.user, debt_ms=HOUR_MS)

        elapsed = self.study(2)

        self.assertEqual(stat_of(self.user), (elapsed, elapsed - HOUR_MS, 0))

    def test_balance_and_debt_cannot_both_be_positive(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            set_stat(self.user, balance_ms=1, debt_ms=1)

    def test_forfeit_takes_five_hours_from_balance(self):
        set_stat(self.user, total_ms=8 * HOUR_MS, balance_ms=8 * HOUR_MS)

        self.assertEqual(forfeit(self.user.id), {"balance_ms": 3 * HOUR_MS, "debt_ms": 0})
        self.assertEqual(stat_of(self.user), (8 * HOUR_MS, 3 * HOUR_MS, 0))

    def test_forfeit_turns_the_shortfall_into_debt_without_a_cap(self):
        set_stat(self.user, balance_ms=2 * HOUR_MS)

        self.assertEqual(forfeit(self.user.id), {"balance_ms": 0, "debt_ms": 3 * HOUR_MS})
        self.assertEqual(forfeit(self.user.id), {"balance_ms": 0, "debt_ms": 3 * HOUR_MS + FORFEIT_MS})


class StealTests(TestCase):
    def setUp(self):
        self.thief = make_user()
        self.victim = make_user(username="victim", nickname="victim")

    def test_moves_ten_percent_of_the_current_balance_rounded_down(self):
        set_stat(self.victim, total_ms=1009, balance_ms=1009)

        result = steal(self.thief.id, self.victim.id)

        self.assertEqual(
            result,
            {
                "amount_ms": 100,
                "thief": {"balance_ms": 100, "debt_ms": 0, "steal_seq": 1},
                "victim": {"balance_ms": 909, "debt_ms": 0, "steal_seq": 1},
            },
        )
        self.assertEqual(stat_of(self.victim), (1009, 909, 0))
        self.assertEqual(stat_of(self.thief), (0, 100, 0))

    def test_stolen_time_pays_the_thiefs_debt_first(self):
        set_stat(self.victim, balance_ms=1000)
        set_stat(self.thief, debt_ms=70)

        result = steal(self.thief.id, self.victim.id)
        self.assertEqual(result["amount_ms"], 100)
        self.assertEqual(result["thief"], {"balance_ms": 30, "debt_ms": 0, "steal_seq": 1})

    def test_each_steal_gives_the_victim_a_higher_sequence_number(self):
        set_stat(self.victim, balance_ms=1000)

        first = steal(self.thief.id, self.victim.id)["victim"]
        second = steal(self.thief.id, self.victim.id)["victim"]

        self.assertEqual((first["steal_seq"], second["steal_seq"]), (1, 2))
        self.assertEqual((first["balance_ms"], second["balance_ms"]), (900, 810))

    def test_victim_without_balance_loses_nothing(self):
        set_stat(self.victim, debt_ms=500)

        self.assertEqual(steal(self.thief.id, self.victim.id)["amount_ms"], 0)
        self.assertEqual(stat_of(self.victim), (0, 0, 500))


class StealConcurrencyTests(TransactionTestCase):
    def test_simultaneous_steals_never_create_or_destroy_time(self):
        victim = make_user(username="victim", nickname="victim")
        thieves = [make_user(username=f"thief{n}", nickname=f"thief{n}") for n in range(5)]
        set_stat(victim, balance_ms=100_000)
        set_stat(thieves[0], balance_ms=100_000)
        errors = []

        def run(thief_id, victim_id):
            try:
                steal(thief_id, victim_id)
            except Exception as error:
                errors.append(error)
            finally:
                connection.close()

        pairs = [(thief.id, victim.id) for thief in thieves] + [(victim.id, thieves[0].id)]
        threads = [threading.Thread(target=run, args=pair) for pair in pairs]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)

        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual(sum(StudyStat.objects.values_list("balance_ms", flat=True)), 200_000)


@override_settings(REALTIME_SERVICE_TOKEN=TOKEN)
class SurvivalEndpointTests(APITestCase):
    def setUp(self):
        self.thief = make_user()
        self.victim = make_user(username="victim", nickname="victim")
        set_stat(self.victim, balance_ms=1000)

    def post(self, url, data=None, token=TOKEN):
        return self.client.post(url, data, format="json", headers={"Authorization": f"Bearer {token}"})

    def steal(self, thief_id, victim_id, **kwargs):
        return self.post(reverse("internal-survival-steal"), {"thief_id": thief_id, "victim_id": victim_id}, **kwargs)

    def test_steal_and_forfeit(self):
        response = self.steal(self.thief.id, self.victim.id)
        self.assertEqual((response.status_code, response.json()["amount_ms"]), (200, 100))

        response = self.post(reverse("internal-survival-forfeit", args=[self.thief.id]))
        self.assertEqual((response.status_code, response.json()), (200, {"balance_ms": 0, "debt_ms": FORFEIT_MS - 100}))

    def test_rejects_wrong_token_self_steal_and_unknown_user(self):
        self.assertEqual(self.steal(self.thief.id, self.victim.id, token="wrong").status_code, 403)
        self.assertEqual(self.post(reverse("internal-survival-forfeit", args=[self.thief.id]), token="wrong").status_code, 403)
        self.assertEqual(self.steal(self.thief.id, self.thief.id).status_code, 400)
        self.assertEqual(self.steal(self.thief.id, 999999).status_code, 404)
        self.assertEqual(stat_of(self.victim), (0, 1000, 0))
