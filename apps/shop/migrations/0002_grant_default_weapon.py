from django.conf import settings
from django.db import migrations


def grant_club(apps, schema_editor):
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    OwnedItem = apps.get_model("shop", "OwnedItem")
    db = schema_editor.connection.alias
    OwnedItem.objects.using(db).bulk_create(
        [
            OwnedItem(user_id=pk, item_id="club", category="weapon", equipped=True)
            for pk in User.objects.using(db).values_list("pk", flat=True)
        ],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("shop", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(grant_club, migrations.RunPython.noop),
    ]
