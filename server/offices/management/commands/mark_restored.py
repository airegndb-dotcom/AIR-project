from django.core.management.base import BaseCommand

from offices.models import DataMark


class Command(BaseCommand):
    help = "Run this after a backup was restored. Pages open since before then stop saving."

    def handle(self, **options):
        DataMark.renew()
        self.stdout.write("Pages that were open before the restore cannot save any more.")
