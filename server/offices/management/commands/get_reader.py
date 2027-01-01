from django.core.management.base import BaseCommand, CommandError

from offices import reader


class Command(BaseCommand):
    help = "Downloads the Tamil text reader, so that uploads need no internet later."

    def handle(self, **options):
        if "tamil" not in reader.load_engines(download=True):
            raise CommandError(
                f"The Tamil reader could not be downloaded. Try again. {reader._problem}"
            )
        self.stdout.write("The English and Tamil text readers are ready.")
