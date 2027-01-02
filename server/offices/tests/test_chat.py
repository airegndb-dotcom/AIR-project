"""The assistant: docs/CHATBOT.md. The AI service is a stand-in, see ai_service.py."""

import html
import io
import json
import logging
import re
import threading
import time
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.db import connection
from django.test import (
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)
from django.urls import reverse
from django.utils import timezone

from config import assistant as config
from offices import inspection, lease, rates
from offices.chat import answer, guides, limits, provider, tools, words
from offices.management.commands import chat_questions
from offices.models import (
    ChatTalk,
    ChatTurn,
    ChatUse,
    HistoryEntry,
    Office,
    RateSchedule,
    User,
)

from .ai_service import THINKING, Reply, Service, call, say, search, text, wrong
from .page_client import PageClient

KEY = "sk-never-shown-anywhere-1234"
ENV = {
    "APP_CHAT_KEY": KEY,
    "APP_CHAT_MODEL": "the-model",
    "APP_CHAT_PRICE_IN": "0.10",
    "APP_CHAT_PRICE_OUT": "0.50",
    "APP_CHAT_PRICE_CACHED": "0.01",
    "APP_CHAT_PRICE_KEPT": "0.125",
}


def setup(**more):
    return config.read(ENV | more)


class Asking:
    """Two offices with the assistant, their people, and the stand-in service."""

    client_class = PageClient

    def setUp(self):
        self.service = Service().__enter__()
        self.addCleanup(self.service.__exit__)
        # Every test fails when a request is not as the service wants it.
        self.addCleanup(lambda: self.assertEqual(self.service.refused, []))
        self.use(APP_CHAT_URL=self.service.url)
        beat = mock.patch.object(provider, "BEAT", 0.05)
        beat.start()
        self.addCleanup(beat.stop)
        self.addCleanup(lambda: self.assertEqual(answer.running.count(), 0))
        self.office = Office.objects.create(name="Office One", chat_on=True)
        self.other = Office.objects.create(name="Office Two", chat_on=True)
        self.people = {
            role: self.person(role, self.office)
            for role in ("officer", "staff", "viewer")
        }
        self.people["admin"] = self.person("admin", None)
        self.staff = self.people["staff"]
        self.client.force_login(self.staff)

    def use(self, **more):
        changed = override_settings(ASSISTANT=setup(**more))
        changed.enable()
        self.addCleanup(changed.disable)

    def person(self, name, office, role=None):
        return User.objects.create(
            username=f"{name}{office.pk if office else ''}",
            role=role or name,
            office=office,
            must_change_password=False,
        )

    def ask(self, question="How do I approve a lease?", client=None, **more):
        """The events of an answer."""
        page = (client or self.client).post(
            "/chat/ask/", {"question": question, **more}
        )
        self.assertEqual(page.status_code, 200, page)
        lines = b"".join(page.streaming_content).decode().split("\n\n")
        return [json.loads(x[6:]) for x in lines if x.startswith("data: ")]

    def last(self, *args, **more):
        return self.ask(*args, **more)[-1]

    def fails(self, code, *replies, **more):
        self.service.replies = list(replies)
        self.assertEqual(self.last(**more), {"type": "fail", "code": code})


class AnswerTests(Asking, TestCase):
    def test_an_answer_comes_in_parts_and_names_its_source(self):
        """C3, C4: the source is a link inside the application."""
        said = (
            "Press **Approve and lock** [[how-approving-locking-and-reopening]]. Done."
        )
        self.service.replies = [search("approve lock lease"), say(said, size=3)]
        events = self.ask()
        shown = "".join(e["text"] for e in events if e["type"] == "text")
        self.assertEqual(shown, "Press **Approve and lock**. Done.")
        self.assertGreater(sum(e["type"] == "text" for e in events), 5)
        end = events[-1]
        self.assertEqual(
            (end["type"], end["state"], end["text"]), ("end", "done", shown)
        )
        title = "Approving, locking and reopening"
        url = "/guide/#how-approving-locking-and-reopening"
        self.assertEqual(end["sources"], [{"title": title, "url": url}])
        self.assertContains(self.client.get("/guide/"), f'id="{url.split("#")[1]}"')
        self.assertIn({"type": "step"}, events)

    def test_only_sources_that_were_found_become_links(self):
        self.service.replies = [
            say("Yes [[how-signing-in]] and [[https://evil.example]].")
        ]
        end = self.last()
        self.assertEqual((end["text"], end["sources"]), ("Yes and.", []))

    def test_what_is_sent(self):
        """Stable parts first, no names of people or offices, no setting that breaks others."""
        self.service.replies = [search("lease"), say("One."), say("Two.")]
        first = self.last("One?")
        self.service.requests.clear()
        self.last("Two?", talk=first["talk"])
        body = self.service.requests[0]
        self.assertEqual(
            set(body),
            {
                "model",
                "max_tokens",
                "system",
                "tools",
                "messages",
                "cache_control",
                "stream",
            },
        )
        self.assertEqual(body["model"], "the-model")
        everything = json.dumps(body, ensure_ascii=False)
        for private in ("Office One", self.staff.username, KEY):
            self.assertNotIn(private, everything)
        today = timezone.localdate().isoformat()
        self.assertNotIn(today, json.dumps([body["system"], body["tools"]]))
        self.assertIn(today, body["messages"][0]["content"][0]["text"])
        self.assertIn("staff", body["messages"][0]["content"][0]["text"])

    def test_the_history_is_only_appended_to(self):
        """What the service has seen comes back unchanged, thinking blocks included."""
        self.service.replies = [
            search("lease"),
            say("One. [[x]]"),
            say("Two."),
            say("Three."),
        ]
        talk = self.last("One?")["talk"]
        self.last("Two?", talk=talk)
        self.last("Three?", talk=talk)
        sent = [r["messages"] for r in self.service.requests]
        for before, after in zip(sent, sent[1:]):
            self.assertEqual(after[: len(before)], before)
        self.assertEqual(sent[1][1]["content"][0], THINKING)
        self.assertEqual(
            {json.dumps(r["system"]) for r in self.service.requests}.__len__(), 1
        )

    def test_thinking_is_left_out_after_a_change_of_the_model(self):
        self.service.replies = [search("lease"), say("One."), say("Two.")]
        talk = self.last("One?")["talk"]
        self.use(APP_CHAT_URL=self.service.url, APP_CHAT_MODEL="another")
        self.last("Two?", talk=talk)
        last = self.service.requests[-1]["messages"]
        self.assertNotIn("thinking", json.dumps(last))
        self.assertEqual(
            [m["role"] for m in last], ["user", "assistant"] * 2 + ["user"]
        )

    def test_the_effort_is_sent_only_when_it_is_set(self):
        self.use(APP_CHAT_URL=self.service.url, APP_CHAT_EFFORT="low")
        self.service.replies = [say("Yes.")]
        self.last()
        self.assertEqual(self.service.requests[0]["output_config"], {"effort": "low"})

    def test_text_before_a_search_is_not_the_answer(self):
        both = Reply([text("Let me look."), call({"words": "lease"})], stop="tool_use")
        self.service.replies = [both, say("Here it is.")]
        events = self.ask()
        self.assertIn({"type": "clear"}, events)
        self.assertEqual(events[-1]["text"], "Here it is.")

    def test_wrong_input_of_a_tool_is_told_to_the_service(self):
        """S1"""
        wrong = [
            ({"words": ""}, "search_guides"),
            ({"words": 5}, "search_guides"),
            ({"words": "x" * 201}, "search_guides"),
            ({"words": "rates", "inspection_date": "tomorrow"}, "search_guides"),
            ({"words": "rates", "office": 2}, "search_guides"),
            ({"words": "rates"}, "delete_everything"),
        ]
        calls = [call(x, name, f"t{i}") for i, (x, name) in enumerate(wrong)]
        self.service.replies = [Reply(calls, stop="tool_use"), say("No.")]
        self.last()
        results = self.service.requests[1]["messages"][-1]["content"]
        self.assertEqual([r.get("is_error") for r in results], [True] * len(wrong))
        self.assertEqual([r["tool_use_id"] for r in results], [c["id"] for c in calls])

    def test_steps_and_searches_have_a_maximum(self):
        """S5: the last request may not search any more."""
        self.service.choose = lambda body: search("lease")
        self.assertEqual(self.last(), {"type": "fail", "code": "broken"})
        self.assertEqual(len(self.service.requests), answer.STEPS + 1)
        choices = [r.get("tool_choice") for r in self.service.requests]
        self.assertEqual(choices, [None] * answer.STEPS + [{"type": "none"}])
        many = [call({"words": "lease"}, number=f"t{i}") for i in range(9)]
        self.service.choose = None
        self.service.requests.clear()
        replies = [Reply(many, stop="tool_use"), say("Yes.")]
        self.service.choose = lambda body: replies.pop(0)
        self.last()
        results = self.service.requests[1]["messages"][-1]["content"]
        self.assertEqual(sum("is_error" not in r for r in results), answer.CALLS)

    def test_letters_have_a_maximum(self):
        """S5: in, out, and for one question."""
        page = self.client.post("/chat/ask/", {"question": "x" * (answer.QUESTION + 1)})
        self.assertEqual(page.status_code, 400)
        self.assertEqual(
            self.client.post("/chat/ask/", {"question": " "}).status_code, 400
        )
        with mock.patch.object(answer, "MAX_IN", 3000):
            self.fails("too_long")
        self.assertEqual(self.service.requests, [])
        self.service.replies = [say("Yes.")]
        self.last()
        self.assertEqual(self.service.requests[0]["max_tokens"], provider.MAX_TOKENS)

    def test_every_way_to_end(self):
        """C6: each reason to stop, and what is kept of the answer."""
        self.service.replies = [say("Too long", stop="max_tokens")]
        end = self.last()
        self.assertEqual((end["state"], end["text"]), ("cut_off", "Too long"))
        paused = Reply([THINKING, text("Half ")], stop="pause_turn")
        self.service.replies = [paused, say("whole.")]
        self.assertEqual(self.last()["text"], "Half whole.")
        self.assertEqual(self.service.requests[-1]["messages"][-1]["role"], "assistant")
        self.fails("refused", say("Half of", stop="refusal"))
        self.fails("too_long", say("x", stop="model_context_window_exceeded"))
        self.fails("broken", say("x", stop="schema_enforcement_failed"))
        self.fails("broken", say("x", stop="something_new"))
        self.fails("broken", say(""))
        self.fails("broken", Reply([text("x")], stop="tool_use"))
        self.fails("cut_off", Reply([THINKING], stop="max_tokens"))
        self.assertEqual(ChatTurn.objects.count(), 2)

    def test_every_error_of_the_service_has_its_words(self):
        """C6: never what the service said, and nothing of the question or key in the log."""
        for status, error, code in (
            (400, "invalid_request_error", "setup"),
            (401, "authentication_error", "setup"),
            (402, "billing_error", "setup"),
            (403, "permission_error", "setup"),
            (404, "not_found_error", "setup"),
            (413, "request_too_large", "too_long"),
        ):
            with (
                self.subTest(status),
                self.assertLogs("offices.chat", "WARNING") as log,
            ):
                self.fails(
                    code, Reply(status=status, error=error), question="QUESTION-1"
                )
                self.assertIn(str(status), log.output[0])
                for private in ("SECRET-FROM", KEY, "QUESTION-1"):
                    self.assertNotIn(private, "".join(log.output))

    def test_the_spending_limit_at_the_service(self):
        """It comes as 429, like "busy", but waiting does not help and somebody must act."""
        spent = Reply(
            status=429, error="rate_limit_error", code="enforced_spend_limit_reached"
        )
        with self.assertLogs("offices.chat", "WARNING") as log:
            self.fails("spent", spent, say("Never"))
        self.assertEqual(len(self.service.requests), 1)
        self.assertEqual(log.records[0].levelname, "ERROR")
        self.assertIn("enforced_spend_limit_reached", log.output[0])
        self.assertEqual(ChatUse.objects.get().cost, 0)

    def test_a_request_that_is_not_accepted(self):
        """With earlier turns in it, a new chat can help. In a first question it cannot."""
        no = Reply(status=400, error="invalid_request_error")
        self.service.replies = [say("One.")]
        talk = self.last()["talk"]
        with self.assertLogs("offices.chat", "ERROR"):
            self.fails("unfit", no, talk=talk)
            self.fails("setup", no)

    def test_a_busy_service_is_asked_once_more(self):
        for status, error in (
            (429, "rate_limit_error"),
            (500, "api_error"),
            (529, "overloaded_error"),
        ):
            with self.subTest(status), self.assertLogs("offices.chat", "WARNING"):
                self.service.requests.clear()
                busy = Reply(status=status, error=error)
                self.fails("busy", busy, busy)
                self.assertEqual(len(self.service.requests), 2)
        self.assertEqual(set(ChatUse.objects.values_list("cost", flat=True)), {0})
        with self.assertLogs("offices.chat", "WARNING"):
            self.service.replies = [busy, say("After all.")]
            self.assertEqual(self.last()["text"], "After all.")

    def test_an_answer_that_breaks_off(self):
        """Counted, not asked twice, and no half answer that looks like a whole one."""
        with self.assertLogs("offices.chat", "WARNING"):
            self.fails("busy", Reply([text("Half of it")], error="overloaded_error"))
            self.assertEqual(len(self.service.requests), 1)
            self.assertGreater(ChatUse.objects.latest("pk").cost, 0)
        self.fails("broken", Reply([text("Half of it")], cut=True))
        use = ChatUse.objects.latest("pk")
        self.assertTrue(use.estimated and use.cost)
        self.assertEqual(ChatTurn.objects.count(), 0)

    def test_wrong_data_from_the_service(self):
        with self.assertLogs("offices.chat", "WARNING"):
            for raw in (
                b"",
                b"<html>hello</html>",
                b"event: message_start\ndata: {\n\n",
            ):
                with self.subTest(raw):
                    self.fails("broken", Reply(raw=raw))

        half = Reply([call('{"words": ')], stop="tool_use")
        self.service.replies = [half, say("I could not search.")]
        self.assertEqual(self.last()["type"], "end")
        result = self.service.requests[-1]["messages"][-1]["content"][0]
        self.assertTrue(result["is_error"])

    def test_no_connection_to_the_service(self):
        self.use(APP_CHAT_URL="http://127.0.0.1:9")
        with self.assertLogs("offices.chat", "WARNING"):
            self.fails("offline")
        self.assertEqual(ChatUse.objects.get().cost, 0)

    def test_a_slow_service(self):
        """S3: a limit for each wait, and one for the whole answer."""
        provider._client.cache_clear()
        self.addCleanup(provider._client.cache_clear)
        with mock.patch.object(provider, "READ", 0.3):
            with self.assertLogs("offices.chat", "WARNING"):
                self.fails("slow", say("Late", wait=1))
        provider._client.cache_clear()
        with mock.patch.object(answer, "SECONDS", 0.4):
            self.fails("slow", say("Word by word " * 20, pause=0.05))
        self.assertTrue(self.service.left.wait(3))

    def test_asking_again_replaces_only_the_last_answer(self):
        self.service.replies = [say("One."), say("Two."), say("Two, better.")]
        one = self.last("1?")
        two = self.last("2?", talk=one["talk"])
        again = self.last("2?", talk=one["talk"], instead=two["turn"])
        texts = list(ChatTurn.objects.values_list("text", flat=True))
        self.assertEqual(texts, ["One.", "Two, better."])
        self.assertNotIn("Two.", json.dumps(self.service.requests[-1]))
        self.assertEqual(again["talk"], one["talk"])
        self.fails("lost", question="1?", talk=one["talk"], instead=one["turn"])

    def test_a_failed_question_changes_nothing_in_the_chat(self):
        self.service.replies = [say("One.")]
        one = self.last("1?")
        self.fails(
            "refused", say("", stop="refusal"), talk=one["talk"], instead=one["turn"]
        )
        self.assertEqual(ChatTurn.objects.get().text, "One.")


class StopTests(Asking, TransactionTestCase):
    """S4, S6, C3: with real connections to the database, as in the server."""

    def start(self, reply, client=None):
        self.service.replies = [reply]
        page = (client or self.client).post("/chat/ask/", {"question": "Tell me"})
        parts = iter(page.streaming_content)
        while b'"text"' not in next(parts):
            pass
        return page, parts

    def test_closing_the_page_ends_the_work_and_counts_it(self):
        page, _ = self.start(say("Word by word " * 100, pause=0.03))
        page.close()
        self.assertTrue(self.service.left.wait(3))
        use = ChatUse.objects.get()
        self.assertEqual(
            (use.ended, use.estimated, use.tokens_fresh), ("left", True, 1000)
        )
        self.assertGreater(use.cost, 0)
        self.assertEqual(ChatTurn.objects.get().state, "stopped")

    def test_the_stop_button(self):
        _, parts = self.start(say("Word by word " * 100, pause=0.03))
        self.assertEqual(self.client.post("/chat/stop/").json(), {"stopped": True})
        end = json.loads(list(parts)[-1][6:])
        self.assertEqual((end["type"], end["state"]), ("end", "stopped"))
        self.assertTrue(self.service.left.wait(3))
        # The next question knows only what the person saw.
        self.service.replies = [say("Yes.")]
        self.last(talk=end["talk"])
        before = self.service.requests[-1]["messages"][1]
        self.assertEqual(before["content"], [{"type": "text", "text": end["text"]}])

    def test_stop_works_while_nothing_comes(self):
        self.service.replies = [say("Never", wait=20)]
        page = self.client.post("/chat/ask/", {"question": "Tell me"})
        parts = iter(page.streaming_content)
        self.assertEqual(next(parts), b": \n\n")
        began = time.monotonic()
        self.client.post("/chat/stop/")
        self.assertIn(b"stopped", list(parts)[-1])
        self.assertLess(time.monotonic() - began, 2)

    def test_stop_ends_the_connection_of_a_silent_service(self):
        """Without waiting for its next word, which may never come."""
        page, _ = self.start(say("One word, then nothing", pause=0, size=3, hang=20))
        page.close()
        until = time.monotonic() + 3
        while time.monotonic() < until and self.reading():
            time.sleep(0.02)
        self.assertFalse(self.reading())

    def reading(self):
        return [t for t in threading.enumerate() if t.name == "assistant"]

    def test_a_few_at_once_and_one_for_each_person(self):
        slow = say("Word by word " * 100, pause=0.03)
        open_pages = [self.start(slow)[0]]
        self.assertEqual(self.last(), {"type": "fail", "code": "already"})
        for i in range(answer.AT_ONCE - 1):
            client = PageClient()
            client.force_login(self.person(f"p{i}", self.office, "staff"))
            open_pages.append(self.start(slow, client)[0])
        client = PageClient()
        client.force_login(self.people["viewer"])
        self.assertEqual(self.last(client=client), {"type": "fail", "code": "many"})
        for page in open_pages:
            page.close()
        self.service.replies = [say("Now.")]
        self.assertEqual(self.last(client=client)["text"], "Now.")

    def test_an_answer_that_nobody_reads_holds_nothing(self):
        page = self.client.post("/chat/ask/", {"question": "Tell me"})
        page.close()
        self.assertEqual((answer.running.count(), ChatUse.objects.count()), (0, 0))

    # A database in memory is never closed, so only PostgreSQL can show this.
    @skipUnlessDBFeature("has_select_for_update")
    def test_no_connection_to_the_database_during_an_answer(self):
        page, _ = self.start(say("Word by word " * 50, pause=0.02))
        self.addCleanup(page.close)
        self.assertIsNone(connection.connection)

    def test_an_unexpected_error_leaves_no_question_in_the_log(self):
        broken = mock.patch.object(limits, "start", side_effect=ValueError("QUESTION"))
        with broken, self.assertLogs("offices.chat", "ERROR") as log:
            self.assertEqual(self.last(), {"type": "fail", "code": "broken"})
        self.assertNotIn("QUESTION", "".join(log.output))

    def test_a_database_that_fails_at_the_end_gives_words(self):
        self.service.replies = [say("Yes.")]
        broken = mock.patch.object(limits, "finish", side_effect=ValueError("QUESTION"))
        with broken, self.assertLogs("offices.chat", "ERROR") as log:
            self.assertEqual(self.last(), {"type": "fail", "code": "broken"})
        self.assertNotIn("QUESTION", "".join(log.output))


class LimitTests(Asking, TransactionTestCase):
    """M2"""

    def test_questions_for_each_day(self):
        self.use(APP_CHAT_URL=self.service.url, APP_CHAT_DAY="5")
        self.service.choose = lambda body: say("Yes.")
        near = [self.last()["near"] for _ in range(5)]
        self.assertEqual(near, [{}, {}, {}, {"day": 1}, {"day": 0}])
        self.fails("day")
        client = PageClient()
        client.force_login(self.people["viewer"])
        self.assertEqual(self.last(client=client)["type"], "end")
        ChatUse.objects.update(at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.last()["type"], "end")

    def test_spending_for_each_month_and_office(self):
        self.service.choose = lambda body: say("Yes.")
        self.last()
        use = ChatUse.objects.get()
        # 1000 letters-tokens in and 100 out at the prices above
        self.assertEqual(use.cost, Decimal("0.00015"))
        ChatUse.objects.update(cost=Decimal("4.2"))
        self.assertEqual(self.last()["near"], {"month": True})
        ChatUse.objects.update(cost=Decimal("4.99"))
        self.fails("month")
        client = PageClient()
        client.force_login(self.person("staff", self.other))
        self.assertEqual(self.last(client=client)["near"], {})
        ChatUse.objects.update(at=timezone.now() - timedelta(days=32))
        self.assertEqual(self.last()["type"], "end")

    def test_every_kind_of_input_has_its_price(self):
        usage = {
            "input_tokens": 1000,
            "output_tokens": 2000,
            "cache_read_input_tokens": 100_000,
            "cache_creation_input_tokens": 8000,
        }
        self.service.replies = [search("lease", usage=usage), say("Yes.", usage=usage)]
        self.last()
        use = ChatUse.objects.get()
        self.assertEqual(use.cost, Decimal("0.0062"))  # twice 0.0001+0.001+0.001+0.001
        self.assertEqual((use.requests, use.searches), (2, 1))
        self.assertEqual((use.tokens_cached, use.tokens_out), (200_000, 4000))

    @skipUnlessDBFeature("has_select_for_update")
    def test_questions_at_the_same_moment_cannot_pass_the_limit(self):
        self.use(APP_CHAT_URL=self.service.url, APP_CHAT_MONTH="0.05")
        first = limits.worst(settings.ASSISTANT, 10_000, answer.STEP, 5)
        fit = int(Decimal("0.05") // first)
        self.assertTrue(0 < fit < 6)
        people = [self.person(f"p{i}", self.office, "staff") for i in range(6)]
        got, gate = [], threading.Barrier(6)

        def one(person):
            gate.wait()
            try:
                limits.start(person, first)
                got.append("yes")
            except limits.Reached as error:
                got.append(error.limit)
            finally:
                connection.close()

        threads = [threading.Thread(target=one, args=(p,)) for p in people]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(got), ["month"] * (6 - fit) + ["yes"] * fit)

    def test_the_most_is_never_less_than_what_it_costs(self):
        """A question that uses every step and all of its letters."""
        out = {"input_tokens": 0, "output_tokens": provider.MAX_TOKENS}

        def costly(body):
            size = provider.letters(body) // 3
            return search("lease stamp duty rates", usage=out | {"input_tokens": size})

        self.service.choose = costly
        most, start = [], limits.start
        with mock.patch.object(limits, "start") as spy:
            spy.side_effect = lambda user, x: most.append(x) or start(user, x)
            self.last()
        self.assertLess(ChatUse.objects.get().cost, most[0])

    def test_a_tamil_letter_counts_as_a_whole_token(self):
        self.assertEqual(provider.tokens("a" * 98), 50)  # and its two marks
        self.assertEqual(provider.tokens("க" * 98), 99)
        most = []
        with mock.patch.object(limits, "start", side_effect=ValueError) as spy:
            for question in ("a" * 2000, "க" * 2000):
                with self.assertLogs("offices.chat", "ERROR"):
                    self.last(question)
                most.append(spy.call_args[0][1])
        more = 1000 * (answer.STEPS + 1) * settings.ASSISTANT.price_kept / 1_000_000
        self.assertAlmostEqual(most[1] - most[0], more, places=5)

    def test_switched_off_between_the_page_and_the_question(self):
        person = User.objects.select_related("office").get(pk=self.staff.pk)
        Office.objects.filter(pk=self.office.pk).update(chat_on=False)
        events = list(answer.Answer(person, "Tell me").events())
        self.assertEqual(events, [{"type": "fail", "code": "off"}])


class WhoTests(Asking, TestCase):
    """C7, M1, M4, M5: roles and offices."""

    ADDRESSES = ("/chat/", "/chat/ask/", "/chat/stop/", "/chat/language/")

    def shown(self):
        page = self.client.get("/dashboard/").content.decode()
        found = ["chat.js" in page, 'id="ask"' in page, "chat-start" in page]
        self.assertIn(found, ([True] * 3, [False] * 3))
        return found[0]

    def test_everybody_in_an_office_has_it(self):
        self.service.choose = lambda body: say("Yes.")
        for role in ("officer", "staff", "viewer"):
            with self.subTest(role):
                self.client.force_login(self.people[role])
                self.assertTrue(self.shown())
                self.assertEqual(self.last()["type"], "end")

    def nothing(self):
        for address in self.ADDRESSES:
            for send in (self.client.get, self.client.post):
                self.assertIn(send(address).status_code, (403, 404), address)

    def test_nothing_is_there_without_the_switch(self):
        """C7: off by default, and for one office only."""
        self.assertFalse(Office.objects.create(name="New").chat_on)
        self.office.chat_on = False
        self.office.save()
        self.assertFalse(self.shown())
        self.nothing()
        guide = self.client.get("/guide/")
        self.assertNotContains(guide, "office assistant")
        self.client.force_login(self.person("staff", self.other))
        self.assertTrue(self.shown())
        self.assertContains(self.client.get("/guide/"), "The office assistant")

    def test_nothing_is_there_without_the_settings(self):
        """C7: also when only one of them is missing."""
        for missing in ("KEY", "MODEL", "PRICE_IN", "PRICE_OUT"):
            with self.subTest(missing):
                self.use(**{f"APP_CHAT_{missing}": ""})
                self.assertFalse(self.shown())
                self.nothing()

    def test_administrators_have_only_the_switch(self):
        self.client.force_login(self.people["admin"])
        self.assertNotContains(self.client.get("/admin/"), "chat.js")
        self.nothing()
        self.assertEqual(self.client.get("/guide/").status_code, 403)

    def test_signed_out(self):
        self.client.logout()
        page = self.client.post("/chat/ask/", {"question": "x"})
        self.assertRedirects(page, "/login/", fetch_redirect_response=False)

    def test_a_temporary_password_comes_first(self):
        User.objects.filter(pk=self.staff.pk).update(must_change_password=True)
        self.assertNotContains(self.client.get("/password/"), "chat.js")

    def test_the_page_of_another_login_or_from_before_a_restore(self):
        for headers, status in (
            ({"X-Sheet-User": "0"}, 403),
            ({"X-Sheet-Mark": "x"}, 412),
        ):
            page = self.client.post("/chat/ask/", {"question": "x"}, headers=headers)
            self.assertEqual(page.status_code, status)
        self.assertEqual(self.service.requests, [])

    def test_chats_are_private(self):
        """M4: also from officers and administrators, for reading, asking and deleting."""
        self.service.choose = lambda body: say("Only for me.")
        end = self.last("SECRET-QUESTION")
        talk = f"/chat/{end['talk']}/"
        self.assertEqual(
            self.client.get(talk).json()["turns"][0]["text"], "Only for me."
        )
        self.assertIn("SECRET", self.client.get("/chat/").json()["talks"][0]["title"])
        asked = len(self.service.requests)
        others = [*self.people.values(), self.person("officer", self.other)]
        for person in others:
            if person == self.staff:
                continue
            with self.subTest(person.username):
                self.client.force_login(person)
                self.assertIn(self.client.get(talk).status_code, (403, 404))
                self.client.post(f"{talk}delete/")
                if not person.is_admin:
                    self.assertEqual(self.client.get("/chat/").json(), {"talks": []})
                    self.fails("lost", talk=end["talk"])
        # Nothing of it went to the service for somebody else either.
        self.assertEqual(len(self.service.requests), asked)
        self.assertEqual(ChatTurn.objects.count(), 1)
        for role, address in (("officer", "/history/"), ("officer", "/dashboard/")):
            self.client.force_login(self.people[role])
            self.assertNotContains(self.client.get(address), "SECRET-QUESTION")

    def test_a_chat_can_be_deleted(self):
        """M4: what it used stays counted."""
        self.service.replies = [say("Yes.")]
        end = self.last()
        self.client.post(f"/chat/{end['talk']}/delete/")
        self.assertEqual((ChatTalk.objects.count(), ChatTurn.objects.count()), (0, 0))
        self.assertEqual(ChatUse.objects.count(), 1)

    def test_a_chat_deleted_during_the_answer_stays_deleted(self):
        self.service.replies = [say("Yes.")]
        talk = self.last()["talk"]

        def delete(body):
            ChatTalk.objects.all().delete()
            return say("Too late.")

        with mock.patch.object(
            tools, "run", lambda *a: delete(None) and tools.Result("x")
        ):
            self.fails("lost", search("lease"), say("Too late."), talk=talk)
        self.assertEqual(ChatTalk.objects.count(), 0)

    def test_chats_are_removed_after_30_days(self):
        self.service.choose = lambda body: say("Yes.")
        old, new = self.last()["talk"], self.last()["talk"]
        for talk, days in ((old, 30), (new, 29)):
            at = timezone.now() - timedelta(days=days, minutes=5)
            ChatTalk.objects.filter(pk=talk).update(created_at=at)
        call_command("chat_cleanup", verbosity=0)
        self.assertEqual(str(ChatTalk.objects.get().pk), new)
        self.assertEqual(ChatUse.objects.count(), 2)

    def test_the_history_says_who_and_what_was_read(self):
        """M5: never what was asked or answered."""
        self.service.replies = [search("approve lock"), say("ANSWER-TEXT")]
        self.last("QUESTION-TEXT")
        entry = HistoryEntry.objects.get(action="Asked the assistant")
        self.assertEqual(entry.office, self.office)
        self.assertIn(self.staff.username, entry.who)
        self.assertIn("Approving, locking and reopening", entry.detail)
        for private in ("QUESTION-TEXT", "ANSWER-TEXT"):
            self.assertNotIn(private, entry.detail)
        self.client.force_login(self.people["officer"])
        seen = "Asked the assistant</b>"
        self.assertContains(self.client.get("/history/"), seen)
        self.assertNotContains(self.client.get("/history/?action=work"), seen)

    def test_the_language_of_the_panel_is_kept(self):
        self.client.post("/chat/language/", {"language": "ta"})
        self.assertContains(self.client.get("/dashboard/"), '"language": "ta"')
        page = self.client.post("/chat/language/", {"language": "xx"})
        self.assertEqual(page.status_code, 400)


class SwitchTests(Asking, TestCase):
    """M1"""

    def setUp(self):
        super().setUp()
        Office.objects.update(chat_on=False)
        self.page = f"/admin/office/{self.office.pk}/"
        self.client.force_login(self.people["admin"])

    def on(self):
        return Office.objects.get(pk=self.office.pk).chat_on

    def test_it_needs_the_agreement_of_the_office(self):
        self.assertContains(self.client.get(self.page), "agreed in writing")
        self.client.post(self.page + "assistant/", {"on": "1"})
        self.assertFalse(self.on())
        self.client.post(self.page + "assistant/", {"on": "1", "agreed": "1"})
        self.assertTrue(self.on())
        self.assertFalse(Office.objects.get(pk=self.other.pk).chat_on)
        entry = HistoryEntry.objects.get(action="Assistant switched on")
        self.assertIn("agreed in writing", entry.detail)
        self.assertEqual(entry.office, self.office)

    def test_off_works_at_once_and_without_the_settings(self):
        Office.objects.update(chat_on=True)
        self.use(APP_CHAT_KEY="")
        self.assertContains(self.client.get(self.page), "Switch off")
        self.client.post(self.page + "assistant/", {"on": "0"})
        self.assertFalse(self.on())
        self.assertNotContains(self.client.get(self.page), "Assistant")
        send = {"on": "1", "agreed": "1"}
        self.assertEqual(
            self.client.post(self.page + "assistant/", send).status_code, 404
        )

    def test_only_administrators(self):
        for role in ("officer", "staff", "viewer"):
            self.client.force_login(self.people[role])
            page = self.client.post(
                self.page + "assistant/", {"on": "1", "agreed": "1"}
            )
            self.assertEqual(page.status_code, 403)
        self.assertFalse(self.on())


class SafetyTests(Asking, TestCase):
    """S2, S3, M6"""

    def test_the_key_goes_only_to_the_service(self):
        self.service.replies = [say("Yes.")]
        page = self.client.post("/chat/ask/", {"question": "x"})
        body = b"".join(page.streaming_content).decode()
        self.assertIn(KEY, json.dumps(self.service.headers[0]))
        pages = [
            self.client.get(a).content.decode() for a in ("/dashboard/", "/guide/")
        ]
        self.client.force_login(self.people["admin"])
        pages.append(
            self.client.get(f"/admin/office/{self.office.pk}/").content.decode()
        )
        for text_ in (body, str(page.headers), repr(settings.ASSISTANT), *pages):
            self.assertNotIn(KEY, text_)
            self.assertNotIn("the-model", text_.replace(repr(settings.ASSISTANT), ""))

    def test_the_browser_speaks_only_to_this_server(self):
        for address in ("/dashboard/", "/sheet/", "/guide/"):
            policy = self.client.get(address)["Content-Security-Policy"]
            self.assertIn("default-src 'self'", policy)
            self.assertNotIn("http", policy)
            self.assertNotIn("unsafe", policy)

    def test_the_answer_is_not_kept_or_packed_on_the_way(self):
        self.service.replies = [say("Yes.")]
        page = self.client.post("/chat/ask/", {"question": "x"})
        self.assertEqual(page["Content-Type"], "text/event-stream")
        self.assertEqual(page["Cache-Control"], "no-store, no-transform")
        list(page.streaming_content)

    def test_the_page_never_reads_an_answer_as_html(self):
        code = open(finders.find("chat.js"), encoding="utf-8").read()
        for way in (
            "innerHTML",
            "outerHTML",
            "insertAdjacent",
            "eval(",
            "createContextual",
        ):
            self.assertNotIn(way, code)
        self.assertNotIn("localStorage", code)
        self.assertLessEqual(max(map(len, code.splitlines())), 120)  # a diff can be read

    def test_the_library_writes_no_questions_to_the_log(self):
        self.service.replies = [say("Yes.")]
        with self.assertNoLogs("anthropic", "DEBUG"):
            with mock.patch.dict("os.environ", {"ANTHROPIC_LOG": "debug"}):
                provider._client.cache_clear()
                self.last("QUESTION-TEXT")
        self.assertEqual(logging.getLogger("anthropic").level, logging.CRITICAL)

    def test_letters_that_the_database_cannot_take(self):
        self.service.replies = [say("Yes \0 it is.")]
        end = self.last("What\0 is this?")
        self.assertEqual(ChatTurn.objects.get().question, "What is this?")
        self.assertNotIn("\0", end["text"])


class StandInTests(SimpleTestCase):
    """The stand-in refuses what the documented service refuses."""

    def body(self, messages, **more):
        return {"model": "m", "max_tokens": 9, "messages": messages} | more

    def test_what_it_refuses(self):
        ask = {"role": "user", "content": [text("?")]}
        calls = [THINKING, call({"words": "x"}, number="t1")]
        does = {"role": "assistant", "content": calls}
        result = {"type": "tool_result", "tool_use_id": "t1", "content": "x"}
        gives = {"role": "user", "content": [result]}
        says = {"role": "assistant", "content": [text("Yes.")]}
        kept = {"type": "ephemeral"}
        good = self.body([ask, does, gives], stream=True, cache_control=kept)
        self.assertEqual(wrong(good, [calls]), "")
        self.assertEqual(wrong(self.body([ask, does, gives, says, ask]), [calls]), "")

        changed = {"role": "assistant", "content": [{**THINKING, "thinking": "x"}]}
        changed["content"].append(calls[1])
        without = {"role": "assistant", "content": calls[1:]}
        marks = [{**text("?"), "cache_control": kept} for _ in range(5)]
        for why, body in (
            ("unknown", self.body([ask], temperatur=1)),
            ("max_tokens", self.body([ask], max_tokens=0)),
            ("order", self.body([says, ask])),
            ("order", self.body([ask, ask])),
            ("order", self.body([{**ask, "role": "system"}])),
            ("last message", self.body([ask, says])),
            ("without its result", self.body([ask, does, ask])),
            ("without its result", self.body([ask, says, gives])),
            ("without its result", self.body([ask, does])),
            (
                "first",
                self.body([ask, does, {**gives, "content": [text("x"), result]}]),
            ),
            ("same number", self.body([ask, does, gives, does, gives])),
            ("modified", self.body([ask, changed, gives])),
            ("modified", self.body([ask, without, gives])),
            ("cache marks", self.body([{**ask, "content": marks}])),
            ("empty", self.body([{**ask, "content": [text(" ")]}])),
            ("fields of text", self.body([{**ask, "content": [{**text("x"), "y": 1}]}])),
        ):
            with self.subTest(why):
                self.assertIn(why, wrong(body, [calls]))


class QuestionTests(Asking, TestCase):
    """The questions for the real service, which are asked by hand."""

    def test_half_of_them_are_tamil_and_their_sources_exist(self):
        asked = json.loads(chat_questions.FILE.read_text("utf-8"))
        tamil = [q for q in asked if q["language"] == "ta"]
        self.assertGreaterEqual(len(asked), 30)
        self.assertEqual(len(tamil) * 2, len(asked))
        known = {s.id for s in guides.fixed()} | {"rates-"}
        for q in asked:
            self.assertLessEqual(set(q["sources"]), known)

    def run_it(self, typed):
        out = io.StringIO()
        with mock.patch("builtins.input", return_value=typed):
            call_command("chat_questions", "--first", "2", stdout=out)
        return out.getvalue()

    def test_nothing_is_asked_without_a_yes(self):
        self.assertIn("Nothing was asked", self.run_it("y"))
        self.assertEqual(self.service.requests, [])

    def test_it_asks_checks_and_keeps_nothing(self):
        good = "Press **Approve and lock**. [[how-approving-locking-and-reopening]]"
        self.service.replies = [search("approve lock lease"), say(good), say("Hm.")]
        seen = self.run_it("yes")
        self.assertIn("1 of 2 as expected", seen)
        self.assertIn("CHECK: the language", seen)
        self.assertEqual((ChatUse.objects.count(), ChatTurn.objects.count()), (0, 0))
        self.assertFalse(Office.objects.filter(name="Test questions").exists())


class ServerFileTests(SimpleTestCase):
    """What deploy/ says about the assistant."""

    DEPLOY = settings.BASE_DIR / "deploy"

    def test_the_cleanup_timer_removes_chats(self):
        self.assertIn(
            "manage.py chat_cleanup",
            (self.DEPLOY / "airoffice-cleanup.service").read_text(),
        )

    def test_the_way_out_is_closed_until_somebody_opens_it(self):
        caddy = (self.DEPLOY / "Caddyfile").read_text()
        address = "http://127.0.0.1:8100"
        self.assertIn(f"#{address} {{", caddy)
        self.assertNotIn(f"\n{address}", caddy)
        env = (self.DEPLOY / "env.example").read_text()
        self.assertIn(f"# APP_CHAT_URL={address}", env)
        self.assertNotRegex(env, "(?m)^APP_CHAT")
        named, known = (
            set(re.findall("APP_CHAT_[A-Z_]+", x))
            for x in (env, open(config.__file__).read())
        )
        self.assertEqual(known - named, {"APP_CHAT_KEY_FILE"})
        self.assertEqual(named - known, set())


class SettingTests(SimpleTestCase):
    """M6: what is wrong switches it off, says so, and never stops the server."""

    def test_nothing_set(self):
        self.assertEqual(config.read({}), config.Assistant())
        self.assertFalse(config.read({}).ready)

    def test_all_set(self):
        good = setup(APP_CHAT_DAY="7")
        self.assertTrue(good.ready)
        self.assertEqual((good.key, good.day, good.effort), (KEY, 7, ""))
        self.assertNotIn(KEY, repr(good))
        self.assertEqual(setup(APP_CHAT_EFFORT="low").effort, "low")
        plain = config.read(
            {k: v for k, v in ENV.items() if "CACHED" not in k and "KEPT" not in k}
        )
        self.assertEqual(plain.price_cached, plain.price_in)
        self.assertGreater(plain.price_kept, plain.price_in)

    def test_what_is_wrong_is_said_without_the_key(self):
        for name, value in (
            ("APP_CHAT_KEY", ""),
            ("APP_CHAT_MODEL", ""),
            ("APP_CHAT_MODEL", "two words"),
            ("APP_CHAT_PRICE_IN", ""),
            ("APP_CHAT_PRICE_OUT", "free"),
            ("APP_CHAT_PRICE_OUT", "0"),
            ("APP_CHAT_PRICE_OUT", "NaN"),
            ("APP_CHAT_EFFORT", "very"),
            ("APP_CHAT_DAY", "2.5"),
            ("APP_CHAT_MONTH", "-1"),
            ("APP_CHAT_URL", "http://example.com"),
            ("APP_CHAT_URL", "http://127.0.0.1.example.com"),
            ("APP_CHAT_URL", "example.com"),
        ):
            with self.subTest(name=name, value=value):
                wrong = setup(**{name: value})
                self.assertFalse(wrong.ready)
                self.assertIn(name, wrong.problem)
                self.assertNotIn(KEY, wrong.problem + repr(wrong))
        gone = setup(APP_CHAT_KEY="", APP_CHAT_KEY_FILE="/nowhere/key")
        self.assertIn("cannot be read", gone.problem)

    def test_the_check_says_why(self):
        from offices.apps import assistant

        with override_settings(ASSISTANT=setup(APP_CHAT_PRICE_IN="")):
            self.assertIn("APP_CHAT_PRICE_IN", assistant(None)[0].msg)
        with override_settings(ASSISTANT=setup()):
            self.assertEqual(assistant(None), [])


class WordTests(SimpleTestCase):
    """C2, C6"""

    def test_every_word_in_both_languages(self):
        for name, (english, tamil) in (words.PANEL | words.FAILED).items():
            with self.subTest(name):
                self.assertTrue(english and tamil)
                self.assertTrue(any("\u0b80" <= x <= "\u0bff" for x in tamil))
                self.assertFalse(any("\u0b80" <= x <= "\u0bff" for x in english))
                self.assertEqual("{n}" in english, "{n}" in tamil)

    def test_every_word_that_the_page_uses_exists_and_is_used(self):
        code = open(finders.find("chat.js"), encoding="utf-8").read()
        for name in words.PANEL:
            stem = re.sub("_[0-9]$|^was_.*", "", name)
            self.assertTrue(f"'{stem}" in code or name.startswith("was_"), name)
        for name in re.findall(r"word\('([a-z_]+)'", code):
            if not name.endswith("_"):
                self.assertIn(name, words.PANEL)

    def test_every_failure_has_words(self):
        kinds = {provider.BUSY, provider.OFFLINE, provider.SLOW, provider.SETUP}
        kinds |= {
            provider.REFUSED,
            provider.CUT_OFF,
            provider.TOO_LONG,
            provider.BROKEN,
            provider.SPENT,
            provider.UNFIT,
        }
        kinds |= {"many", "already", "day", "month", "off", "lost", "stopped", "wrong"}
        kinds |= {"no_connection", "signed_out", "other_person", "restored"}
        self.assertEqual(kinds, set(words.FAILED))


class GuideTests(TestCase):
    """C4: what the assistant knows is what the application says."""

    def text(self, word):
        found = [s for s in guides.fixed() if word in s.title]
        self.assertEqual(len(found), 1, word)
        return found[0].text

    def test_every_source_is_there(self):
        titles = [s.title for s in guides.fixed()]
        self.assertEqual(len(titles), len({s.id for s in guides.fixed()}))
        for section in guides.fixed():
            self.assertGreater(len(section.text), 80, section.title)
        for title in (*guides.FROM_README.values(), *guides.RULES):
            self.assertIn(title, titles)
        self.assertIn(guides.ABOUT_ITSELF, {s.id for s in guides.fixed()})

    def test_every_link_opens_a_section(self):
        office = Office.objects.create(name="One")
        person = User.objects.create(
            username="v", office=office, role="viewer", must_change_password=False
        )
        self.client.force_login(person)
        for section in guides.fixed() + guides.rate_sections():
            address, anchor = section.url.split("#")
            if section.id != guides.ABOUT_ITSELF:
                self.assertContains(self.client.get(address), f'id="{anchor}"')

    def test_the_buttons_of_the_guide_are_in_the_application(self):
        """The names that the guide gives are those on the screen."""
        import html

        root = guides.ROOT
        files = [
            *root.glob("src/*.html"),
            *root.glob("server/offices/templates/**/*.html"),
        ]
        files += [root / "server/offices/static/sheet-store.js"]
        files += [
            root / "server/offices/static/doc-reader.js",
            root / "server/offices/chat/words.py",
        ]
        seen = " ".join(html.unescape(f.read_text("utf-8")) for f in files)
        # Names in the menu, and a button that the script of the sheet writes.
        menu = re.findall(r'navlink "\w+" "[\w-]+" "([^"]+)"', seen)
        seen = re.sub(r"\s+", " ", re.sub(r"<[^>]*>|\{%[^%]*%\}", " ", seen))
        seen += " Draft Approved " + " ".join(menu)
        for name in re.findall(
            r"\*\*(.+?)\*\*", guides.USER_GUIDE.read_text("utf-8"), re.S
        ):
            name = " ".join(name.split())
            if name != "bold":
                self.assertIn(name, seen)

    def test_the_guide_has_every_tab_of_the_sheet(self):
        """Also the smaller tabs inside them, and those of the inspection page."""
        sheet = (guides.ROOT / "src/sheet.html").read_text("utf-8")
        inner = (guides.ROOT / "src/building-inspection.html").read_text("utf-8")
        kinds = {
            r'<button class="tab-btn[^>]*>([^<]+)<': 9,
            r'class="(?:subtab|dc-sub)-btn[^>]*>([^<]+)<': 6,
            r"data-act=[^>]*>([^<]+)<": 1,
        }
        names = []
        for pattern, number in kinds.items():
            found = re.findall(pattern, sheet)
            self.assertEqual(len(found), number, found)
            names += found
        found = re.findall(r'<button class="tab[ "][^>]*>([^<]+)<', inner)
        self.assertEqual(len(found), 3, found)
        guide = " ".join(guides.USER_GUIDE.read_text("utf-8").split())
        for name in names + found:
            with self.subTest(name):
                self.assertIn(f"**{html.unescape(name).strip()}**", guide)

    def test_rules_come_from_the_calculation(self):
        with mock.patch.object(lease, "BANK_GUARANTEE_RATE", Decimal("0.09")):
            self.assertIn("9%", guides._lease_rules())
        self.assertIn("₹ 40,000", self.text("Lease rules"))
        # Each slab as the calculation has it, just below and above its ends.
        lines = [x for x in self.text("Lease rules").splitlines() if "slab" in x or "- " in x]
        for line, years in zip(lines, ((1, 29.99), (30, 99), (99.01, 100))):
            for y in years:
                name, rate = lease.slab(y)
                self.assertIn(f"{lease.percent(rate)}%", line)
                self.assertIn(name, line)
        sale = inspection.NATURES["sale"]
        self.assertIn(
            f"Sale deed: stamp duty {sale[0]}%", self.text("nature of document")
        )
        self.assertEqual(set(guides.NATURES), set(inspection.NATURES))
        page = (guides.ROOT / "src/building-inspection.html").read_text("utf-8")
        for name in guides.NATURES.values():
            self.assertIn(name, page)

    def test_nothing_for_developers_or_administrators(self):
        for section in guides.fixed():
            self.assertNotRegex(section.text, r"manage\.py|\.py\b|APP_|/etc/|```")
            self.assertNotRegex(section.text, r"Building rates → New|modelscope|GB of mem")

    def test_a_date_before_the_first_rates(self):
        """The page uses the first rates then. The assistant must say that they are not its own."""
        first = inspection.BUILT_IN
        for days, said in ((-1, True), (0, False)):
            text_ = guides.rate_sections(first.start + timedelta(days=days))[0].text
            self.assertEqual("before the first published rates" in text_, said)
            self.assertNotIn("No rates are published", text_)
        late = guides.rate_sections(first.end + timedelta(days=1))[0].text
        self.assertIn("No rates are published for", late)
        self.assertNotIn("No rates", guides.rate_sections(first.end)[0].text)
        self.assertIn("before the first", self.text("Building value rules"))

    def test_other_words_for_the_same_thing(self):
        for asked, title in (
            ("approval of a lease", "Approving, locking and reopening"),
            ("permission role", "Who may do what"),
            ("user roles and rights", "Who may do what"),
            ("unlock approved lease", "Approving, locking and reopening"),
            ("charge for registration of a sale deed", "Stamp duty and registration fee"),
            ("குத்தகை முத்திரைத்தீர்வை", "Lease rules"),
            ("கடவுச்சொல் மறந்துவிட்டது", "Signing in"),
            ("ஒப்புதல் அளிப்பது யார்", "Approving, locking and reopening"),
            ("வாரிசுகளின் பங்கு", "Legal heirs and their shares"),
            ("கட்டிடத்தின் தேய்மானம்", "Building value rules"),
            ("யாருக்கு அனுமதி", "Who may do what"),
            ("தரவு சேமிக்கப்படவில்லை", "Saving, and the message NOT SAVED"),
        ):
            with self.subTest(asked):
                found = [s.title for s in guides.search(asked)[:2]]
                self.assertTrue(any(t.startswith(title) for t in found), found)

    def test_published_rates_only(self):
        office = Office.objects.create(name="One")
        person = User.objects.create(username="o", office=office, role="officer")
        first = inspection.BUILT_IN
        new = {k: [[r + 1 for r in p] for p in v] for k, v in first.rates.items()}
        s = RateSchedule.objects.create(
            start=first.end + timedelta(days=1),
            end=first.end + timedelta(days=365),
            rates=new,
            created_by=person,
        )
        day = first.end + timedelta(days=30)
        ids = [x.id for x in guides.rate_sections(day)]
        self.assertTrue(ids[0].startswith("rates-0-"))
        self.assertIsNone(guides.schedule(s.pk))
        RateSchedule.objects.filter(pk=s.pk).update(published_at=timezone.now())
        found = guides.rate_sections(day)
        self.assertTrue(found[0].id.startswith(f"rates-{s.pk}-"))
        self.assertIn(f"₹ {new['rcc'][0][0]}", found[0].text)
        self.assertEqual(
            found[0].url, reverse("guide_rates_of", args=[s.pk]) + "#rates-1"
        )
        self.assertEqual(len(found), len(rates.NAMES))

    def test_search_finds_the_right_section_first(self):
        for asked, title in (
            ("approve lock lease", "Approving, locking and reopening"),
            ("forgot password locked", "Signing in"),
            ("NOT SAVED red message", "Saving, and the message NOT SAVED"),
            ("stamp duty lease term 30 years", "Lease rules"),
            (
                "registration fee sale deed percent",
                "Stamp duty and registration fee by nature",
            ),
            ("depreciation building age", "Building value rules"),
            ("undo clear tab", "Clear, undo and backup"),
            ("godown building rate", "Building rates 16.08.2025"),
            ("legal heir shares", "Legal heirs and their shares"),
            ("word report", "Word report of a lease"),
        ):
            with self.subTest(asked):
                found = guides.search(asked)
                self.assertIn(title, [s.title[: len(title)] for s in found[:2]])
                self.assertLessEqual(
                    sum(len(s.text) for s in found), guides.LETTERS + 60
                )
        self.assertEqual(guides.search("zzzz qqqq"), [])

    def test_the_guide_page_escapes(self):
        self.assertEqual(
            guides.as_html("**<b>** `<i>`\n\n- a & b"),
            "<p><b>&lt;b&gt;</b> <b>&lt;i&gt;</b></p><ul><li>a &amp; b</li></ul>",
        )
