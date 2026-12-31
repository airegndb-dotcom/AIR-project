"""The addresses of the panel and of the guide pages. All but the guide need the switch."""

import json
import uuid
from functools import wraps

from django.db import transaction
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST

from .. import rates
from ..models import ChatTalk, User
from ..sheetstore import storable
from ..views import member, same_person
from . import answer, guides, on_for

TALKS = 50  # in the list of earlier chats


def assistant(view):
    """Where it is off, there is nothing at these addresses."""

    @member
    @wraps(view)
    def checked(request, *args, **kwargs):
        if not on_for(request.user):
            raise Http404
        return view(request, *args, **kwargs)

    return checked


def _own(user):
    """The only way chats are read."""
    return ChatTalk.objects.filter(owner=user)


@assistant
@require_GET
def talks(request):
    found = []
    for talk in _own(request.user).prefetch_related("turns")[:TALKS]:
        turns = talk.turns.all()
        if turns:
            title = " ".join(turns[0].question.split())[:80]
            found.append({"id": str(talk.pk), "title": title, "at": talk.created_at})
    return JsonResponse({"talks": found})


@assistant
@require_GET
def talk(request, pk):
    turns = get_object_or_404(_own(request.user), pk=pk).turns.all()
    return JsonResponse({"turns": [answer.shown(turn) for turn in turns]})


@assistant
@require_POST
@same_person
def delete(request, pk):
    _own(request.user).filter(pk=pk).delete()
    return JsonResponse({})


@assistant
@require_POST
@same_person
def language(request):
    chosen = request.POST.get("language")
    if chosen not in ("en", "ta"):
        return JsonResponse({"code": "wrong"}, status=400)
    User.objects.filter(pk=request.user.pk).update(chat_language=chosen)
    return JsonResponse({})


@assistant
@require_POST
@same_person
def stop(request):
    return JsonResponse({"stopped": answer.running.stop(request.user.pk)})


def _asked(request):
    """(question, talk, turn to replace), or None if it is not what the page sends."""
    question = storable(request.POST.get("question", "")).strip()
    try:
        in_talk = request.POST.get("talk") or None
        in_talk = in_talk and uuid.UUID(in_talk)
        instead = request.POST.get("instead") or None
        instead = instead and int(instead[:18])
    except ValueError:
        return None
    if not 0 < len(question) <= answer.QUESTION or instead and not in_talk:
        return None
    return question, in_talk, instead


def _lines(events):
    try:
        for event in events:
            yield f"data: {json.dumps(event)}\n\n" if event else ": \n\n"
    finally:
        events.close()


# No transaction: the answer comes after this function has returned, and takes long.
@transaction.non_atomic_requests
@assistant
@require_POST
@same_person
def ask(request):
    asked = _asked(request)
    if not asked:
        return JsonResponse({"code": "wrong"}, status=400)
    question, in_talk, instead = asked
    # The person itself, not something that reads it again later.
    user = User.objects.select_related("office").get(pk=request.user.pk)
    events = answer.Answer(user, question, in_talk, instead).events()
    # Only with this type does Caddy pass on every line at once (docs/HOSTING.md).
    response = StreamingHttpResponse(_lines(events), content_type="text/event-stream")
    response["Cache-Control"] = "no-store, no-transform"
    response["X-Accel-Buffering"] = "no"  # the same for nginx
    return response


# ---- The guide, for everybody in an office ----


@member
@require_GET
def guide(request):
    groups = [
        (
            name,
            [
                (s, guides.as_html(s.text))
                for s in sections
                if s.id != guides.ABOUT_ITSELF or on_for(request.user)
            ],
        )
        for name, sections in guides.written().items()
    ]
    return render(request, "guide.html", {"groups": groups})


@member
@require_GET
def guide_rates(request, pk=0):
    """The published rates, to read. Only administrators have the pages that change them."""
    schedule = guides.schedule(pk)
    if not schedule:
        raise Http404
    return render(
        request,
        "guide_rates.html",
        {"s": schedule, "types": rates.table(schedule.rates), "all": rates.published()},
    )

