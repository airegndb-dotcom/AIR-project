"""The settings of the office assistant, from environment variables.

server/README.md has the list. Without a key, a model name and the prices there is no
assistant, and nothing of it is shown. A mistake here never stops the application.
"""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

EFFORTS = ("low", "medium", "high", "xhigh", "max")
DAY, MONTH = 40, Decimal(5)
ZERO = Decimal(0)


@dataclass(frozen=True)
class Assistant:
    key: str = field(default="", repr=False)  # never in a log or an error page
    model: str = ""
    effort: str = ""  # left to the service when empty
    url: str = ""  # the service's own address when empty
    # Prices for a million tokens, in the money that the service bills.
    price_in: Decimal = ZERO
    price_out: Decimal = ZERO
    price_cached: Decimal = ZERO  # input that the service still had
    price_kept: Decimal = ZERO  # input that it keeps for the next request
    day: int = DAY  # questions for each person each day
    month: Decimal = MONTH  # spending for each office each month
    problem: str = ""  # why there is no assistant although something is set

    @property
    def ready(self):
        return bool(self.key and self.model and not self.problem)


class Wrong(ValueError):
    pass


def _amount(env, name, otherwise=None):
    text = env.get(name, "").strip()
    if not text:
        if otherwise is None:
            raise Wrong(f"{name} is missing.")
        return otherwise
    try:
        amount = Decimal(text)
    except InvalidOperation:
        amount = None
    if amount is None or not amount.is_finite() or not 0 < amount < 100000:
        raise Wrong(f"{name} must be a number above 0, like 0.25.")
    return amount


def _key(env):
    if env.get("APP_CHAT_KEY", "").strip():
        return env["APP_CHAT_KEY"].strip()
    file = env.get("APP_CHAT_KEY_FILE", "").strip()
    if not file:
        return ""
    try:
        key = Path(file).read_text("utf-8").strip()
    except (OSError, ValueError):
        raise Wrong("The file in APP_CHAT_KEY_FILE cannot be read.") from None
    if not key:
        raise Wrong("The file in APP_CHAT_KEY_FILE is empty.")
    return key


def _url(env):
    """The key goes to this address, so it must be encrypted or stay on this computer."""
    url = env.get("APP_CHAT_URL", "").strip()
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        here = parts.hostname in ("127.0.0.1", "localhost", "::1")
        good = parts.hostname and (
            parts.scheme == "https" or here and parts.scheme == "http"
        )
    except ValueError:
        good = False
    if not good:
        raise Wrong("APP_CHAT_URL must start with https://, or be on this computer.")
    return url


def read(env):
    try:
        key, model = _key(env), env.get("APP_CHAT_MODEL", "").strip()
        if not key and not model:
            return Assistant()
        if not key:
            raise Wrong("APP_CHAT_KEY is missing.")
        if not model:
            raise Wrong("APP_CHAT_MODEL is missing.")
        if not (key + model).isascii() or len((key + model).split()) != 1:
            raise Wrong("APP_CHAT_KEY and APP_CHAT_MODEL must be one word each.")
        effort = env.get("APP_CHAT_EFFORT", "").strip().lower()
        if effort and effort not in EFFORTS:
            raise Wrong("APP_CHAT_EFFORT must be one of: " + ", ".join(EFFORTS) + ".")
        price_in = _amount(env, "APP_CHAT_PRICE_IN")
        day = _amount(env, "APP_CHAT_DAY", Decimal(DAY))
        if day % 1:
            raise Wrong("APP_CHAT_DAY must be a whole number.")
        return Assistant(
            key=key,
            model=model,
            effort=effort,
            url=_url(env),
            price_in=price_in,
            price_out=_amount(env, "APP_CHAT_PRICE_OUT"),
            # What is not known is counted in full, or a little more: never too low.
            price_cached=_amount(env, "APP_CHAT_PRICE_CACHED", price_in),
            price_kept=_amount(env, "APP_CHAT_PRICE_KEPT", price_in * Decimal("1.25")),
            day=int(day),
            month=_amount(env, "APP_CHAT_MONTH", MONTH),
        )
    except Wrong as error:
        return Assistant(problem=str(error))
