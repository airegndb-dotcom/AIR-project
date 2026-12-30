from django.conf import settings
from django.test import Client

from offices.models import DataMark


class PageClient(Client):
    """Sends what every open sheet sends along: who opened it, and the mark of the data."""

    def post(self, path, *args, headers=None, **more):
        if settings.SESSION_COOKIE_NAME in self.cookies:
            user = self.session.get("_auth_user_id", "")
            page = {"X-Sheet-User": user, "X-Sheet-Mark": DataMark.current()}
            headers = page | (headers or {})
        return super().post(path, *args, headers=headers, **more)
