import logging
import sys
import traceback

from django.db import Error


class PrivateFormatter(logging.Formatter):
    """Shows where an error happened and its type, but not its message.

    The message of a database error can hold a whole row, with names and addresses.
    """

    def formatException(self, exc_info):
        lines, error = [], exc_info[1]
        while error and len(lines) < 200:
            lines += traceback.format_tb(error.__traceback__)
            lines.append(f"{type(error).__module__}.{type(error).__qualname__}\n")
            hidden = error.__suppress_context__
            error = error.__cause__ or (None if hidden else error.__context__)
            if error:
                lines.append("\nCaused by:\n")
        return "".join(lines).rstrip()


def show_error(kind, error, trace):
    """Prints an error that stops manage.py. Someone may send that text to a helper."""
    seen = error
    while seen and not isinstance(seen, Error):
        seen = seen.__cause__ or seen.__context__
    if not seen:
        return sys.__excepthook__(kind, error, trace)
    print(PrivateFormatter().formatException((kind, error, trace)), file=sys.stderr)
    print(
        "The message of the database is left out, because it can quote a record.",
        file=sys.stderr,
    )
