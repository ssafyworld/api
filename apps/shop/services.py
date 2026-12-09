from rest_framework.exceptions import ValidationError

from apps.shop.catalog import CATEGORIES, all_items
from apps.shop.models import OwnedItem


def equipment_of(user):
    equipment = dict.fromkeys(CATEGORIES)
    equipment.update(OwnedItem.objects.filter(user=user, equipped=True).values_list("category", "item_id"))
    return equipment


def apply_equipment(user, changes):
    for category, item_id in changes.items():
        OwnedItem.objects.filter(user=user, category=category, equipped=True).update(equipped=False)
        if item_id is None:
            continue
        owned = OwnedItem.objects.filter(user=user, category=category, item_id=item_id)
        if owned.update(equipped=True) == 0:
            raise ValidationError({category: ["보유하지 않은 아이템입니다."]})


def grant_default_items(user, using="default"):
    OwnedItem.objects.using(using).bulk_create(
        [
            OwnedItem(user=user, item_id=item.id, category=item.category, equipped=True)
            for item in all_items()
            if item.default
        ],
        ignore_conflicts=True,
    )
