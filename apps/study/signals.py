from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.study.models import StudyStat


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_study_stat(sender, instance, created, raw, using, **kwargs):
    if created and not raw:
        StudyStat.objects.using(using).get_or_create(user=instance)
