from django.conf import settings
from django.db import models


class StudyStat(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        primary_key=True,
        on_delete=models.PROTECT,
        related_name="study_stat",
    )
    total_ms = models.BigIntegerField(default=0)
    balance_ms = models.BigIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(total_ms__gte=0), name="study_stat_total_ms_non_negative"),
            models.CheckConstraint(condition=models.Q(balance_ms__gte=0), name="study_stat_balance_ms_non_negative"),
        ]

    @property
    def studying(self):
        return self.started_at is not None
