from django import template
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import format_html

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


@register.simple_tag
def problem(field, error):
    """An error with the name of its field, unless it says already what to enter."""
    return error if error.startswith("Enter the ") else f"{field.label}: {error}"
