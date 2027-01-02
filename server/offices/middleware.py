from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.http import HttpResponse
from django.shortcuts import redirect
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import format_html

# Everything comes from this server: no outside scripts, styles or images.
CSP = (
    "default-src 'self'; frame-ancestors 'none'; form-action 'self'; "
    "base-uri 'none'; object-src 'none'"
)


class PlainTextMiddleware:
    """PostgreSQL refuses some text, and people would see an error page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # A request can name other letters, and some of those can write half an emoji.
        request.encoding = "utf-8"
        request.COOKIES = {k: v for k, v in request.COOKIES.items() if "\0" not in v}
        return self.get_response(request)


SIGN_IN_AGAIN = "You were signed out. Sign in again."
SIGNED_OUT = "You were signed out. Nothing was changed. Sign in again."


class SignInFirstMiddleware(LoginRequiredMiddleware):
    """After signing in, people get the page they asked for, but no button is repeated."""

    def handle_no_permission(self, request, view_func):
        if request.method in ("GET", "HEAD"):
            # The browser still has the key of a session that was ended here. Why is not said,
            # so this does not tell anybody whether a login exists.
            had = settings.SESSION_COOKIE_NAME in request.COOKIES
            if had and not request.session.session_key:
                messages.info(request, SIGN_IN_AGAIN)
            return super().handle_no_permission(request, view_func)
        # The full sheet saves by itself, and says so on its own page.
        if "X-Sheet-User" not in request.headers:
            messages.error(request, SIGNED_OUT)
        return redirect("login")


def leave_frame(answer):
    """The sheet is in a frame, where no other page may be shown: it would stay empty.

    So the whole window opens the sheet again, and there the person can sign in, choose a
    new password or read why not. What the sheet has set aside stays in the browser.
    """
    if answer.status_code in (302, 403, 404):  # any other could go on for ever
        answer = HttpResponse(
            format_html(
                '<!doctype html><title>Full sheet</title><a href="{}" target="_top">'
                'Open the sheet again</a><script src="{}"></script>',
                reverse("sheet"),
                static("leave-frame.js"),
            ),
            status=404 if answer.status_code == 404 else 403,
        )
    answer["Cache-Control"] = "no-store"
    answer["X-Frame-Options"] = "SAMEORIGIN"
    answer["Content-Security-Policy"] = CSP.replace("ancestors 'none'", "ancestors 'self'")
    return answer


class OfficeAccessMiddleware:
    """Blocks closed offices and makes people replace a temporary password."""

    ALWAYS_ALLOWED = {"login", "logout", "password_change"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        page = request.resolver_match
        if page and page.url_name == "sheet_file" and request.method == "GET":
            if response.status_code != 200:
                response = leave_frame(response)
        # Only the full sheet sets its own, looser policy.
        response.headers.setdefault("Content-Security-Policy", CSP)
        if "no-store" in response.get("Cache-Control", ""):
            pass  # the assistant's answer, which also must not be packed on the way
        elif request.user.is_authenticated:
            response["Cache-Control"] = "no-store"
        return response

    def process_view(self, request, view, args, kwargs):
        user = request.user
        if not user.is_authenticated:
            return None
        if user.office and not user.office.active:
            logout(request)
            messages.info(request, SIGN_IN_AGAIN)
            return redirect("login")
        name = request.resolver_match.url_name
        if user.must_change_password and name not in self.ALWAYS_ALLOWED:
            return redirect("password_change")
        return None
