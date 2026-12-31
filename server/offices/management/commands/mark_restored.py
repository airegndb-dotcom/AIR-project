from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand

from offices.models import DataMark


class Command(BaseCommand):
    help = "Run this after a backup was restored. Pages open since before then stop saving."
    # Older backups also hold the sign-ins that were open then.

    def handle(self, **options):
        DataMark.renew()
        Session.objects.all().delete()
        self.stdout.write(
            "Pages that were open before the restore cannot save any more, "
            "and everybody has to sign in again."
        )
