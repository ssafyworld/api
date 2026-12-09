from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.shop.services import grant_default_items


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def grant_defaults_to_new_user(sender, instance, created, raw, using, **kwargs):
    if created and not raw:
        grant_default_items(instance, using)
