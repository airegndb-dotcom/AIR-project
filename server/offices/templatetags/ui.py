from django import template
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import format_html

from ..chat import on_for, words
from ..models import DataMark

register = template.Library()


@register.simple_tag
def icon(name):
    """An icon from static/vendor/tabler-icons/icons.svg. Always next to a text."""
    return format_html(
        '<svg class="icon" aria-hidden="true"><use href="{}#{}"></use></svg>',
        static("vendor/tabler-icons/icons.svg"),
        name,
    )


@register.simple_tag(takes_context=True)
def navlink(context, name, picture, text, family=""):
    """A menu link. It is marked on its own page and on pages named family..."""
    match = getattr(context.get("request"), "resolver_match", None)
    here = match.url_name if match else ""
    current = ""
    if here == name:
        current = format_html(' aria-current="{}"', "page")
    elif family and here and here.startswith(family):
        current = format_html(' aria-current="{}"', "true")
    return format_html(
        '<a href="{}"{}>{}{}</a>', reverse(name), current, icon(picture), text
    )


@register.simple_tag(takes_context=True)
def data_mark(context):
    """Goes into every form that sends a version. See DataMark."""
    posted = context["request"].POST.get("mark")  # kept if the form is shown again
    return format_html(
        '<input type="hidden" name="mark" value="{}">', posted or DataMark.current()
    )


@register.simple_tag
def problem(field, error):
    """An error with the name of its field, unless it says already what to enter."""
    return error if error.startswith("Enter the ") else f"{field.label}: {error}"


@register.simple_tag(takes_context=True)
def assistant(context):
    """What chat.js needs, or None for people who have no assistant."""
    user = context.get("user")
    if user is None or not on_for(user):
        return None
    return {
        "user": user.pk,
        "mark": DataMark.current(),
        "language": user.chat_language,
        "words": words.for_page(),
        "urls": {
            "talks": reverse("chat"),
            "ask": reverse("chat_ask"),
            "stop": reverse("chat_stop"),
            "language": reverse("chat_language"),
            "guide": reverse("guide"),
        },
    }
