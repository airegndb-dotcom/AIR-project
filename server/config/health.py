import logging

from django.http import HttpResponse

from offices.models import DataMark

logger = logging.getLogger(__name__)


class HealthMiddleware:
    """Answers /health/ for monitoring: only "ok" or "fails", without a login.

    It comes first, so that it needs no session, no HTTPS and no host name.
    An open sheet also asks it now and then, to notice that a backup was restored
    (see DataMark). With a login, that would keep the person signed in.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info != "/health/":
            return self.get_response(request)
        headers = {"Cache-Control": "no-store"}
        try:
            headers["X-Sheet-Mark"] = DataMark.current()
            text, status = "ok", 200
        except Exception as error:
            logger.error("Health check: no database (%s)", type(error).__name__)
            text, status = "fails", 503
        return HttpResponse(
            text,
            status=status,
            content_type="text/plain",
            headers=headers,
        )
