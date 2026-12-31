import json
from dataclasses import replace
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import override_settings

from offices.chat import answer, limits
from offices.models import ChatUse, Office, User

FILE = settings.BASE_DIR / "offices/tests/chat_questions.json"


class Command(BaseCommand):
    help = (
        "Asks the real AI service the test questions and shows the answers. This costs "
        "money, so it says how much and asks first. Run it on a copy, not on the real "
        "server: nothing is kept, but the database is busy until it ends."
    )

    def add_arguments(self, parser):
        parser.add_argument("--only", choices=["en", "ta"])
        parser.add_argument("--first", type=int, help="only the first ones")

    def handle(self, *args, **options):
        setup = settings.ASSISTANT
        if not setup.ready:
            raise CommandError("There is no assistant. " + setup.problem)
        questions = json.loads(FILE.read_text("utf-8"))
        only, first = options["only"], options["first"]
        questions = [q for q in questions if only in (None, q["language"])][:first]
        most = limits.worst(setup, 8000, answer.STEP_LETTERS, answer.STEPS + 1)
        self.stdout.write(
            f"{len(questions)} questions go to {setup.url or 'the AI service'}, model "
            f"{setup.model}.\nThey cost at most {most * len(questions):.2f}, in the money "
            "of the prices that are set, and usually much less."
        )
        if input('Type "yes" to spend it: ').strip() != "yes":
            self.stdout.write("Nothing was asked.")
            return
        # No limit of an office is in the way, and none is used up.
        free = replace(setup, day=100_000, month=Decimal(100_000))
        with override_settings(ASSISTANT=free), transaction.atomic():
            good = self.ask(questions)
            spent = sum(
                ChatUse.objects.filter(user=self.person).values_list("cost", flat=True)
            )
            transaction.set_rollback(True)
        self.stdout.write(
            f"\n{good} of {len(questions)} as expected. It cost {spent:.4f}."
        )
        self.stdout.write(
            "Read the answers too: only a person can say whether they are right."
        )

    def ask(self, questions):
        office = Office.objects.create(name="Test questions", chat_on=True)
        self.person = User.objects.create(
            username="test-questions",
            office=office,
            role=User.STAFF,
            must_change_password=False,
        )
        good = 0
        for number, asked in enumerate(questions, 1):
            *_, end = answer.Answer(self.person, asked["question"]).events()
            wrong = self.problems(asked, end)
            good += not wrong
            self.stdout.write(f"\n{number}. {asked['question']}")
            self.stdout.write(end.get("text") or f"No answer: {end.get('code')}")
            for source in end.get("sources", ()):
                self.stdout.write(f"   Source: {source['title']}")
            for problem in wrong:
                self.stdout.write(f"   CHECK: {problem}")
        return good

    def problems(self, asked, end):
        if end["type"] != "end" or end["state"] != "done":
            return ["there is no whole answer"]
        wrong = [f"“{w}” is missing" for w in asked["words"] if w not in end["text"]]
        named = [s["url"].split("#")[1] for s in end["sources"]]
        wanted = asked["sources"]
        if wanted and not any(n.startswith(w) for w in wanted for n in named):
            wrong.append("the expected source is not named")
        tamil = any("\u0b80" <= x <= "\u0bff" for x in end["text"])
        if tamil != (asked["language"] == "ta"):
            wrong.append("the language is not that of the question")
        return wrong
