from django.db import migrations, models


def never_published(apps, schema_editor):
    """The drafts that 0006 put aside. Nobody published them."""
    rows = apps.get_model("offices", "RateSchedule").objects
    rows.filter(published_by=None, withdrawn_at__isnull=False).update(published_at=None)


class Migration(migrations.Migration):
    dependencies = [("offices", "0006_rate_withdrawal")]

    operations = [
        migrations.RemoveConstraint(
            model_name="rateschedule", name="only_published_rates_withdrawn"
        ),
        migrations.RemoveConstraint(model_name="rateschedule", name="one_rate_draft"),
        migrations.RunPython(never_published, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="rateschedule",
            constraint=models.UniqueConstraint(
                models.Value(1),
                condition=models.Q(published_at__isnull=True, withdrawn_at__isnull=True),
                name="one_rate_draft",
            ),
        ),
    ]
