from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('study', '0003_debt'),
    ]

    operations = [
        migrations.AddField(
            model_name='studystat',
            name='steal_seq',
            field=models.BigIntegerField(default=0),
        ),
    ]
