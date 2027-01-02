from uuid import UUID

from django.conf import settings
from django.test import Client
from django.urls import reverse

from offices.models import DataMark


def address(page, number=1):
    """The address of an entry of urlpatterns, about the row with this number."""
    if "<" not in str(page.pattern):
        return reverse(page.name)
    if "<uuid:" in str(page.pattern):
        number = UUID(int=number % 2**128)
    return reverse(page.name, args=[number])


class PageClient(Client):
    """Sends what every open sheet sends along: who opened it, and the mark of the data."""

    def post(self, path, *args, headers=None, **more):
        if settings.SESSION_COOKIE_NAME in self.cookies:
            user = self.session.get("_auth_user_id", "")
            page = {"X-Sheet-User": user, "X-Sheet-Mark": DataMark.current()}
            headers = page | (headers or {})
        return super().post(path, *args, headers=headers, **more)
