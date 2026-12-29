from django.db import migrations, models
from django.db.models import F


def fill(apps, schema_editor):
    # Nothing tells which versions were approvals, so all count as changes, as before.
    apps.get_model("offices", "SheetItem").objects.update(content_version=F("version"))


class Migration(migrations.Migration):
    dependencies = [("offices", "0004_rate_schedule")]

    operations = [
        migrations.AddField(
            model_name="leasecase",
            name="form_key",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="sheetitem",
            name="content_version",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
