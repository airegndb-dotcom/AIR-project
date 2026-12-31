"""The office assistant (docs/CHATBOT.md has the requirements and their numbers).

provider.py  the only file that knows the AI service
guides.py    what it may answer from: guides, rules and published rates
tools.py     what it may do: only reading, each checks its own input
limits.py    questions for each day, spending for each month
answer.py    one question from start to end
words.py     every word of the panel, in English and Tamil
views.py     the addresses of the panel and the guide pages
"""

from django.conf import settings


def on_for(user):
    """Whether this person has the assistant. Nothing of it is shown otherwise."""
    if not settings.ASSISTANT.ready or not user.is_authenticated:
        return False
    return bool(
        user.office_id and user.office.chat_on and not user.must_change_password
    )
