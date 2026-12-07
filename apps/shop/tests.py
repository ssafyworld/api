from unittest import mock

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.shop.catalog import all_items, get_item, load_items
from apps.shop.models import OwnedItem
from apps.study.models import StudyStat
from apps.users.models import Campus, User

AVATAR_COLORS = ["#ffee00", "#ff9900", "#ff5500", "#cc3311"]
HOUR_MS = 3_600_000
NOTHING = {"hat": None, "glasses": None, "top": None}


def make_user(**overrides):
    fields = {
        "username": "tester",
        "password": "pw-1234-secure",
        "nickname": "tester",
        "real_name": "홍길동",
        "student_id": "1631143",
        "campus": Campus.SEOUL,
        "class_number": 3,
        "mattermost_username": f"mm-{overrides.get('username', 'tester')}",
        "avatar_colors": AVATAR_COLORS,
    }
    fields.update(overrides)
    return User.objects.create_user(**fields)


class CatalogTests(SimpleTestCase):
    def test_catalog_has_every_costume(self):
        categories = [item.category for item in all_items()]

        self.assertEqual((categories.count("hat"), categories.count("glasses"), categories.count("top")), (16, 9, 13))

    def test_rejects_invalid_entries(self):
        entry = {"id": "a", "category": "hat", "name": "a", "price_minutes": 1}
        for entries in ([entry, entry], [{**entry, "category": "shoes"}], [{**entry, "price_minutes": 0}]):
            with self.assertRaises(ValueError):
                load_items(entries)


class ShopTestCase(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.client.force_authenticate(self.user)
        self.set_balance(10 * HOUR_MS)

    def set_balance(self, balance_ms):
        StudyStat.objects.filter(user=self.user).update(balance_ms=balance_ms, total_ms=balance_ms)

    def balance(self):
        return StudyStat.objects.get(user=self.user).balance_ms

    def buy(self, item_id):
        return self.client.post(reverse("shop-purchase"), {"item_id": item_id}, format="json")

    def patch(self, **data):
        return self.client.patch(reverse("auth-appearance"), data, format="json")


class PurchaseTests(ShopTestCase):
    def test_purchase_spends_balance_and_creates_owned_item(self):
        response = self.buy("beanie")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {"item_id": "beanie", "balance_ms": 9 * HOUR_MS})
        owned = OwnedItem.objects.get(user=self.user)
        self.assertEqual((owned.item_id, owned.category, owned.equipped), ("beanie", "hat", False))
        self.assertEqual(StudyStat.objects.get(user=self.user).total_ms, 10 * HOUR_MS)

    def test_exact_balance_is_enough(self):
        self.set_balance(get_item("beanie").price_ms)

        self.assertEqual(self.buy("beanie").status_code, 201)
        self.assertEqual(self.balance(), 0)

    def test_insufficient_balance_changes_nothing(self):
        self.set_balance(get_item("beanie").price_ms - 1)

        response = self.buy("beanie")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"non_field_errors": ["공부 시간이 부족합니다."]})
        self.assertEqual(self.balance(), get_item("beanie").price_ms - 1)
        self.assertFalse(OwnedItem.objects.exists())

    def test_duplicate_purchase_rolls_back_the_charge(self):
        self.buy("beanie")

        response = self.buy("beanie")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"non_field_errors": ["이미 보유한 아이템입니다."]})
        self.assertEqual(self.balance(), 9 * HOUR_MS)
        self.assertEqual(OwnedItem.objects.count(), 1)

    def test_unknown_item_is_rejected(self):
        self.assertEqual(self.buy("jetpack").status_code, 400)
        self.assertEqual(self.balance(), 10 * HOUR_MS)

    def test_anonymous_and_avatarless_users_are_rejected(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.buy("beanie").status_code, 403)
        newbie = make_user(username="newbie", student_id="1631144", nickname=None, avatar_colors=None)
        self.client.force_authenticate(newbie)
        self.assertEqual(self.buy("beanie").status_code, 403)

    def test_owned_item_protects_the_user(self):
        self.buy("beanie")
        StudyStat.objects.filter(user=self.user).delete()

        with self.assertRaises(ProtectedError):
            self.user.delete()


class ShopItemsTests(ShopTestCase):
    def test_lists_catalog_with_ownership_and_balance(self):
        self.buy("beanie")
        self.patch(hat="beanie")

        body = self.client.get(reverse("shop-items")).json()

        self.assertEqual(body["balance_ms"], 9 * HOUR_MS)
        self.assertEqual(len(body["items"]), 38)
        items = {item["id"]: item for item in body["items"]}
        self.assertEqual(
            items["beanie"],
            {"id": "beanie", "category": "hat", "name": "비니", "price_ms": HOUR_MS, "owned": True, "equipped": True},
        )
        self.assertFalse(items["crown"]["owned"])

    def test_ownership_of_other_users_is_not_shown(self):
        other = make_user(username="other", student_id="1631144", nickname="other")
        OwnedItem.objects.create(user=other, item_id="crown", category="hat", equipped=True)

        items = self.client.get(reverse("shop-items")).json()["items"]

        self.assertFalse(any(item["owned"] or item["equipped"] for item in items))


class EquipmentTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        for item_id in ("beanie", "ball_cap", "tshirt"):
            self.assertEqual(self.buy(item_id).status_code, 201)
        cache.clear()

    def me(self):
        return self.client.get(reverse("auth-me")).json()

    def test_me_reports_nothing_equipped_by_default(self):
        self.assertEqual(self.me()["equipment"], NOTHING)

    def test_equip_replace_and_unequip(self):
        response = self.patch(hat="beanie", top="tshirt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["equipment"], {"hat": "beanie", "glasses": None, "top": "tshirt"})

        self.assertEqual(self.patch(hat="ball_cap").json()["equipment"]["hat"], "ball_cap")
        self.assertEqual(OwnedItem.objects.filter(user=self.user, category="hat", equipped=True).count(), 1)

        self.assertEqual(self.patch(hat=None).json()["equipment"], {"hat": None, "glasses": None, "top": "tshirt"})

    def test_unowned_item_is_rejected_and_keeps_current(self):
        self.patch(hat="beanie")

        response = self.patch(hat="crown")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"hat": ["보유하지 않은 아이템입니다."]})
        self.assertEqual(self.me()["equipment"]["hat"], "beanie")

    def test_wrong_category_and_unknown_item_are_rejected(self):
        self.assertEqual(self.patch(hat="tshirt").status_code, 400)
        self.assertEqual(self.patch(top="jetpack").status_code, 400)
        self.assertEqual(self.me()["equipment"], NOTHING)

    def test_failed_equip_does_not_save_colors_or_other_slots(self):
        response = self.patch(avatar_colors=["#000000"] * 4, expression="smile", hat="beanie", top="hoodie")

        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_colors, AVATAR_COLORS)
        self.assertEqual(self.user.expression, "default")
        self.assertEqual(self.me()["equipment"], NOTHING)

    def test_conflicting_equip_returns_409(self):
        with mock.patch("apps.users.views.apply_equipment", side_effect=IntegrityError):
            response = self.patch(expression="smile", hat="beanie")

        self.assertEqual(response.status_code, 409)
        self.user.refresh_from_db()
        self.assertEqual(self.user.expression, "default")

    def test_database_allows_one_equipped_item_per_category(self):
        OwnedItem.objects.filter(user=self.user, item_id="beanie").update(equipped=True)

        with self.assertRaises(IntegrityError), transaction.atomic():
            OwnedItem.objects.filter(user=self.user, item_id="ball_cap").update(equipped=True)

    @override_settings(REALTIME_SERVICE_TOKEN="token")
    def test_presence_includes_equipment(self):
        self.patch(hat="beanie")

        response = self.client.get(
            reverse("internal-user-presence", args=[self.user.id]), headers={"Authorization": "Bearer token"}
        )

        self.assertEqual(response.json()["equipment"], {"hat": "beanie", "glasses": None, "top": None})
