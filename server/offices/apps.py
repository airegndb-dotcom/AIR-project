from django.apps import AppConfig
from django.conf import settings
from django.core import checks


class OfficesConfig(AppConfig):
    name = "offices"


@checks.register
def assistant(app_configs, **kwargs):
    """Says why there is no assistant, as nothing on the pages does."""
    problem = settings.ASSISTANT.problem
    if not problem:
        return []
    return [
        checks.Warning(f"The office assistant is off. {problem}", id="offices.W001")
    ]
