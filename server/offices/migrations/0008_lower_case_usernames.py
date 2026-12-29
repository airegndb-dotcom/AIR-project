from django.db import migrations


def lower(apps, schema_editor):
    """The sign-in page now looks for names in small letters only."""
    User = apps.get_model("offices", "User")
    for user in User.objects.order_by("pk"):
        name = user.username.strip().lower()
        if name == user.username:
            continue
        if User.objects.filter(username=name).exists():
            name = f"{name}-{user.pk}"  # the office page shows the new name
        user.username = name
        user.save(update_fields=["username"])


class Migration(migrations.Migration):
    dependencies = [("offices", "0007_discarded_drafts")]
    operations = [migrations.RunPython(lower, migrations.RunPython.noop)]
