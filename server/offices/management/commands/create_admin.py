from axes.utils import reset
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from offices.models import User, record
from offices.views import locked, new_password


class Command(BaseCommand):
    help = "Creates an administrator for the admin portal, or resets their password."

    def add_arguments(self, parser):
        parser.add_argument("username")

    @transaction.atomic
    def handle(self, username, **options):
        username = User.normalize_username(username)
        user = locked(User).filter(username=username).first()
        if user and not user.is_admin:
            raise CommandError("That username belongs to an office login.")
        user = user or User(username=username, role=User.ADMIN)
        password = new_password()
        user.set_password(password)
        user.must_change_password = True
        user.wrong_passwords = 0
        user.save()
        record(user, "Password set on the server", detail="create_admin")
        reset(username=username)  # ends a lock from wrong attempts
        self.stdout.write(f"Administrator: {username}")
        self.stdout.write(f"Temporary password: {password}")
        self.stdout.write("It must be changed at the first sign-in.")
