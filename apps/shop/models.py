from django.conf import settings
from django.db import models


class OwnedItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_items")
    item_id = models.CharField(max_length=40)
    category = models.CharField(max_length=10)
    equipped = models.BooleanField(default=False)
    purchased_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "item_id"], name="shop_owned_item_unique"),
            models.UniqueConstraint(
                fields=["user", "category"],
                condition=models.Q(equipped=True),
                name="shop_one_equipped_per_category",
            ),
        ]
