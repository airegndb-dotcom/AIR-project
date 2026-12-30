from axes.utils import reset
from django.core.management.base import BaseCommand, CommandError

from offices.models import User
from offices.views import new_password


class Command(BaseCommand):
    help = "Creates an administrator for the admin portal, or resets their password."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, username, **options):
        username = User.normalize_username(username)
        user = User.objects.filter(username=username).first()
        if user and not user.is_admin:
            raise CommandError("That username belongs to an office login.")
        user = user or User(username=username, role=User.ADMIN)
        password = new_password()
        user.set_password(password)
        user.must_change_password = True
        user.save()
        reset(username=username)  # ends a lock from wrong attempts
        self.stdout.write(f"Administrator: {username}")
        self.stdout.write(f"Temporary password: {password}")
        self.stdout.write("It must be changed at the first sign-in.")
