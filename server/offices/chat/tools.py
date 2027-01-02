"""What the assistant can do. Every tool only reads, and checks its own input.

A new tool is one more Tool in TOOLS. It gets the person who asks, and must look for data in
the same way as the pages do for that person.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from . import guides


class Refused(ValueError):
    """Wrong input. The text goes back to the service, so that it can try again."""


@dataclass
class Result:
    text: str
    # {id: {"title", "url"}} of what the answer may name as its source.
    sources: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    properties: dict
    required: tuple
    run: Callable  # (user, input) -> Result

    def spec(self):
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": self.properties,
                "required": list(self.required),
                "additionalProperties": False,
            },
        }


def _search(user, given):
    words, day = given.get("words"), given.get("inspection_date", "")
    if not isinstance(words, str) or not words.strip() or len(words) > 200:
        raise Refused("words must be a text of 1 to 200 letters.")
    when = guides.day_from(day) if day else None
    if day and when is None:
        raise Refused("inspection_date must be a date like 2026-04-30.")
    found = guides.search(words, when)
    if not found:
        return Result(
            "Nothing was found. Try other English words, or say it is not known."
        )
    text = "\n\n".join(f"[[{s.id}]] {s.title}\n{s.text}" for s in found)
    return Result(text, {s.id: {"title": s.title, "url": s.url} for s in found})


TOOLS = {
    tool.name: tool
    for tool in (
        Tool(
            "search_guides",
            "Searches the user guide, the rules and percentages the application uses, and "
            "the published building rates. Gives up to four sections, each with its id. "
            "Use it before every answer about the application, a rule, a percentage or a "
            "rate, also when an earlier answer spoke of it only in part. It cannot see "
            "records, leases or any other data of the office.",
            {
                "words": {
                    "type": "string",
                    "description": "Two to eight English words, also for a question in "
                    "Tamil, such as: approve lease reopen reason",
                },
                "inspection_date": {
                    "type": "string",
                    "description": "Only for building rates of another day than today: "
                    "the date of inspection as YYYY-MM-DD",
                },
            },
            ("words",),
            _search,
        ),
    )
}


def specs():
    return [tool.spec() for tool in TOOLS.values()]


def run(user, name, given):
    tool = TOOLS.get(name)
    if tool is None:
        raise Refused("There is no such tool.")
    if not isinstance(given, dict) or set(given) - set(tool.properties):
        raise Refused("Only these can be given: " + ", ".join(tool.properties))
    return tool.run(user, given)
