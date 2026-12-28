from django.core.management.base import BaseCommand, CommandError

from offices.reader import load_engines


class Command(BaseCommand):
    help = "Downloads the Tamil text reader, so that uploads need no internet later."

    def handle(self, **options):
        if "tamil" not in load_engines():
            raise CommandError("The Tamil reader could not be downloaded. Try again.")
        self.stdout.write("The English and Tamil text readers are ready.")
