from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('study', '0002_create_existing_stats'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='studystat',
            name='debt_ms',
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddConstraint(
            model_name='studystat',
            constraint=models.CheckConstraint(condition=models.Q(('debt_ms__gte', 0)), name='study_stat_debt_ms_non_negative'),
        ),
        migrations.AddConstraint(
            model_name='studystat',
            constraint=models.CheckConstraint(condition=models.Q(('balance_ms', 0), ('debt_ms', 0), _connector='OR'), name='study_stat_balance_or_debt'),
        ),
    ]
