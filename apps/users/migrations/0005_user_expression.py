from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0004_nickname_nullable'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='expression',
            field=models.CharField(choices=[('default', 'Default'), ('frown', 'Frown'), ('x', 'X'), ('cry', 'Cry'), ('smile', 'Smile'), ('angry', 'Angry'), ('blank', 'Blank')], default='default', max_length=10),
        ),
    ]
