import django.core.validators
import re
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0005_user_expression"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="mattermost_username",
            field=models.CharField(
                max_length=64,
                unique=True,
                validators=[
                    django.core.validators.RegexValidator(
                        re.compile("\\A[a-z0-9][a-z0-9._-]{0,63}\\Z"),
                        "Mattermost 아이디는 @ 없이 영문 소문자, 숫자, . _ - 만 씁니다.",
                    )
                ],
            ),
        ),
    ]
