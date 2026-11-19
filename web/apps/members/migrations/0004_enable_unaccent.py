from django.contrib.postgres.operations import UnaccentExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("members", "0003_member_referred_by"),
    ]

    operations = [
        UnaccentExtension(),
    ]
