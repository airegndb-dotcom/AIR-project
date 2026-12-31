"""Questions for each person each day, and spending for each office each month.

What a question can cost at most is taken off before it is sent, so that many questions at
the same moment cannot pass the limit together. What it did cost takes its place at the end.
"""

from datetime import datetime, time
from decimal import ROUND_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from ..models import ChatUse, Office, User
from . import on_for, provider

WARN = Decimal("0.8")  # of a limit


class Reached(Exception):
    def __init__(self, limit):
        super().__init__(limit)
        self.limit = limit  # "day" or "month"; "off" when switched off meanwhile


def _since(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def _today(user):
    # A question that cost nothing, because the service was busy, is not counted.
    rows = ChatUse.objects.filter(user=user, at__gte=_since(timezone.localdate()))
    return rows.filter(cost__gt=0).count()


def _this_month(office_id):
    first = _since(timezone.localdate().replace(day=1))
    rows = ChatUse.objects.filter(office_id=office_id, at__gte=first)
    return rows.aggregate(sum=Sum("cost"))["sum"] or Decimal(0)


def worst(setup, first, step, requests):
    """The most a question can cost: every request, each longer by one step."""
    letters = sum(first + i * step for i in range(requests))
    price_in = max(setup.price_in, setup.price_kept, setup.price_cached)
    tokens_in = letters // provider.LETTERS_PER_TOKEN
    out = requests * provider.MAX_TOKENS
    return _money((tokens_in * price_in + out * setup.price_out) / 1_000_000)


def _money(amount):
    return Decimal(amount).quantize(Decimal("0.000001"), rounding=ROUND_UP)


def start(user, most):
    """Takes the most it can cost off the limits, or raises Reached."""
    setup = settings.ASSISTANT
    with transaction.atomic():
        # Always in this order. Others of the office wait here for a moment.
        Office.objects.select_for_update(no_key=True).get(pk=user.office_id)
        person = User.objects.select_for_update(no_key=True, of=("self",))
        person = person.select_related("office").get(pk=user.pk)
        if not on_for(person) or not person.is_active or not person.office.active:
            raise Reached("off")
        if _today(person) >= setup.day:
            raise Reached("day")
        if _this_month(person.office_id) + most > setup.month:
            raise Reached("month")
        return ChatUse.objects.create(office=person.office, user=person, cost=most)


def finish(use, used, searches, ended):
    use.cost = _money(used.cost(settings.ASSISTANT))
    use.tokens_fresh, use.tokens_cached = used.fresh, used.cached
    use.tokens_kept, use.tokens_out = used.kept, used.out
    use.requests, use.searches = used.requests, searches
    use.estimated, use.ended, use.ended_at = used.estimated, ended, timezone.now()
    use.save()


def warning(user):
    """{"day": questions left} or {"month": True} when a limit is near, or {}."""
    setup, asked = settings.ASSISTANT, _today(user)
    if asked >= setup.day * WARN:
        return {"day": max(setup.day - asked, 0)}
    if _this_month(user.office_id) >= setup.month * WARN:
        return {"month": True}
    return {}
