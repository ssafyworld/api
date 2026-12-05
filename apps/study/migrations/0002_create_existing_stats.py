from django.conf import settings
from django.db import migrations


def create_missing_stats(apps, schema_editor):
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    StudyStat = apps.get_model("study", "StudyStat")
    db = schema_editor.connection.alias
    StudyStat.objects.using(db).bulk_create(
        [StudyStat(user_id=pk) for pk in User.objects.using(db).filter(study_stat__isnull=True).values_list("pk", flat=True)]
    )


class Migration(migrations.Migration):

    dependencies = [
        ("study", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_missing_stats, migrations.RunPython.noop),
    ]
