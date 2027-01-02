from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.shortcuts import redirect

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


class OfficeAccessMiddleware:
    """Blocks closed offices and makes people replace a temporary password."""

    ALWAYS_ALLOWED = {"login", "logout", "password_change"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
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
