from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from offices.models import ChatTalk

DAYS = 30  # the panel and docs/USER_GUIDE.md say so


class Command(BaseCommand):
    help = f"Deletes the assistant's chats {DAYS} days after they were started."

    def handle(self, *args, **options):
        before = timezone.now() - timedelta(days=DAYS)
        count = ChatTalk.objects.filter(created_at__lt=before).count()
        ChatTalk.objects.filter(created_at__lt=before).delete()
        if options["verbosity"]:
            self.stdout.write(f"{count} chats deleted.")
