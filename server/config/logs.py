import logging
import traceback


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
