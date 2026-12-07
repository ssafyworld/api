import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0006_user_mattermost_username'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='user',
            name='student_id',
        ),
        migrations.AlterField(
            model_name='user',
            name='campus',
            field=models.CharField(blank=True, choices=[('SEOUL', '서울'), ('DAEJEON', '대전'), ('GWANGJU', '광주'), ('GUMI', '구미'), ('BUULGYEONG', '부울경')], default='', max_length=10),
        ),
        migrations.AlterField(
            model_name='user',
            name='class_number',
            field=models.PositiveSmallIntegerField(blank=True, null=True, validators=[django.core.validators.MinValueValidator(1)]),
        ),
    ]
