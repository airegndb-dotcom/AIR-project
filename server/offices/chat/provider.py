"""The AI service: one request, streamed. The only file that knows it.

Another service can take its place by giving write() the same behaviour. Everything here is
as the service documents it: thinking is left as the model has it by default, content blocks
are read by their type and given back unchanged, and nothing is kept there between requests.
"""

import json
import logging
import queue
import socket
import threading
from dataclasses import dataclass
from functools import lru_cache

logger = logging.getLogger(__name__)

BEAT = 0.5  # seconds after which the caller gets a turn, although no text has come
# The service sends a sign of life at least every 30 seconds.
CONNECT, READ, SEND = 5, 45, 15
MAX_TOKENS = 4000  # of one request, and thinking counts too

# What went wrong. words.py has the words for each.
BUSY, OFFLINE, SLOW, SETUP = "busy", "offline", "slow", "setup"
SPENT, UNFIT = "spent", "unfit"
REFUSED, CUT_OFF, TOO_LONG, BROKEN = "refused", "cut_off", "too_long", "broken"


class Failed(Exception):
    """Holds one of the words above and never what the service said."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


@dataclass
class Used:
    """What a question used, in tokens."""

    fresh: int = 0
    cached: int = 0
    kept: int = 0
    out: int = 0
    requests: int = 0
    estimated: bool = False

    def cost(self, setup):
        total = (
            self.fresh * setup.price_in
            + self.cached * setup.price_cached
            + self.kept * setup.price_kept
            + self.out * setup.price_out
        )
        return total / 1_000_000


@dataclass(frozen=True)
class Reply:
    content: list  # goes back into the history as it is
    text: str
    calls: list  # [(id, name, input)]
    again: bool = False  # the service paused: send the same history with this reply


@lru_cache(maxsize=2)
def _client(key, url):
    # Slow to load, and only needed with an assistant.
    import anthropic

    # Loading it can switch on notes that hold the whole question.
    for name in ("anthropic", "httpx2"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    return anthropic.Anthropic(
        api_key=key,
        base_url=url or "https://api.anthropic.com",
        timeout=anthropic.Timeout(READ, connect=CONNECT, write=SEND),
        # answer.py tries again itself, because only it knows that the person has left.
        max_retries=0,
        open_telemetry=False,
    )


def request(setup, system, tools, messages, use_tools=True):
    """What is sent. The parts that never change come first, so the service can keep them."""
    kept = {"type": "ephemeral"}
    sent = {
        "model": setup.model,
        "max_tokens": MAX_TOKENS,
        "system": [{"type": "text", "text": system, "cache_control": kept}],
        "tools": tools,
        "messages": messages,
        "cache_control": kept,
    }
    if setup.effort:
        sent["output_config"] = {"effort": setup.effort}
    if not use_tools:
        sent["tool_choice"] = {"type": "none"}
    return sent


def letters(sent):
    return len(json.dumps(sent, ensure_ascii=False))


def tokens(sent):
    """How many a text or request can be at most: a Tamil letter can be one, two others are."""
    text = json.dumps(sent, ensure_ascii=False)
    plain = sum(x.isascii() for x in text)
    return len(text) - plain + plain // 2


class _Job:
    """A request in its own thread, so that waiting for the service never blocks the rest."""

    def __init__(self):
        self.pieces = queue.SimpleQueue()
        self.stopped = threading.Event()
        self.usage = None  # what the service has counted so far
        self.written = 0  # letters that came
        self.billed = True  # not after an answer that says there was none
        self.complete = False
        self._lock = threading.Lock()
        self._response = None

    @property
    def answered(self):
        return self._response is not None

    def opened(self, response):
        with self._lock:
            self._response = response
        if self.stopped.is_set():
            self.stop()

    def stop(self):
        """Ends the connection now, also when the thread is waiting for the next words."""
        self.stopped.set()
        with self._lock:
            response = self._response
        try:
            stream = response.extensions["network_stream"]
            stream.get_extra_info("socket").shutdown(socket.SHUT_RDWR)
        except (AttributeError, KeyError, OSError):
            pass  # not open yet, or closed already. The thread looks at `stopped` too.


def _read(client, sent, job):
    try:
        with client.messages.stream(**sent) as stream:
            job.opened(stream.response)
            for event in stream:
                if job.stopped.is_set():
                    return
                if event.type in ("message_start", "message_delta"):
                    job.usage = stream.current_message_snapshot.usage
                elif event.type == "text" and isinstance(event.text, str):
                    job.written += len(event.text)
                    job.pieces.put(event.text)
                elif event.type in ("input_json", "thinking"):
                    more = getattr(event, "partial_json", "") or getattr(
                        event, "thinking", ""
                    )
                    job.written += len(more)
            message = stream.get_final_message()
            job.usage = message.usage
        job.pieces.put(_reply(message, job))
    except Exception as error:
        job.pieces.put(
            error if isinstance(error, Failed) else Failed(_kind(error, job))
        )


def _reply(message, job):
    """Only a reply that ended as it should. The others are a Failed with its reason."""
    why = message.stop_reason
    job.complete = why is not None
    if why in ("end_turn", "stop_sequence", "tool_use", "pause_turn"):
        content = [_block(b) for b in message.content]
        # The service refuses its own empty texts when they come back.
        content = [b for b in content if b["type"] != "text" or b["text"].strip()]
        calls = [
            (b["id"], b["name"], b["input"]) for b in content if b["type"] == "tool_use"
        ]
        text = "".join(b["text"] for b in content if b["type"] == "text")
        if why == "tool_use" and not calls:
            raise Failed(BROKEN)
        return Reply(
            content, text, calls if why == "tool_use" else [], why == "pause_turn"
        )
    raise Failed(
        {
            "refusal": REFUSED,
            "max_tokens": CUT_OFF,
            "model_context_window_exceeded": TOO_LONG,
        }.get(why, BROKEN)  # also when the words never fitted what was asked for
    )


def _block(block):
    data = block.to_dict()
    data.pop("parsed_output", None)  # added by the library, unknown to the service
    return {k: v for k, v in data.items() if v is not None}


def _kind(error, job):
    """Which of our words fits an error. Its own text can quote the question: never kept."""
    import anthropic as a

    if job.stopped.is_set():
        return BROKEN  # nobody is waiting for it
    name = type(error).__name__
    if isinstance(error, a.APITimeoutError):
        kind = SLOW
    elif isinstance(error, a.APIConnectionError):
        # Without a first word the service may still have worked on it, so it is counted.
        job.billed = not _never_sent(error)
        kind = BROKEN if job.answered else OFFLINE
    elif isinstance(error, a.APIStatusError):
        started = job.usage is not None
        job.billed = started
        name = (
            f"{name} {error.status_code} {_word(error.type)} {_word(error.request_id)}"
        )
        by_type = {
            "overloaded_error": BUSY,
            "rate_limit_error": BUSY,
            "timeout_error": SLOW,
            "request_too_large": TOO_LONG,
            "api_error": BUSY,
        }
        status = error.status_code
        kind = by_type.get(error.type)
        if not kind:
            kind = BUSY if status in (408, 409, 429) or status >= 500 else SETUP
        if status == 413:
            kind = TOO_LONG
        elif status == 400 and kind is SETUP:
            kind = UNFIT  # the request: answer.py knows whether an earlier chat is in it
        # The monthly limit that was set there. It looks like "busy", but waiting is no help.
        if error.error_code == "enforced_spend_limit_reached":
            kind = SPENT
            name += " " + error.error_code
    else:
        kind = BROKEN
    logger.log(
        logging.ERROR if kind in (SETUP, SPENT, UNFIT) else logging.WARNING,
        "The assistant got no answer: %s (%s)",
        kind,
        name,
    )
    return kind


def _never_sent(error):
    import httpx2

    return isinstance(error.__cause__, (httpx2.ConnectError, httpx2.ConnectTimeout))


def _word(value):
    """A name or number from the service for the log, and nothing that could be a text."""
    text = str(value or "-")
    return text if len(text) <= 60 and text.replace("_", "").isalnum() else "?"


def write(setup, sent, used):
    """Sends one request and yields the text as it comes, and "" while there is none.

    Returns a Reply, or raises Failed. Closing it ends the connection. What was used is added
    to `used` in every case, estimated where the service had no time to say it.
    """
    job = _Job()
    used.requests += 1
    client = _client(setup.key, setup.url)
    work = threading.Thread(target=_read, args=(client, sent, job), daemon=True)
    work.name = "assistant"
    work.start()
    try:
        while True:
            try:
                piece = job.pieces.get(timeout=BEAT)
            except queue.Empty:
                piece = ""
            if isinstance(piece, Reply):
                return piece
            if isinstance(piece, Failed):
                raise piece
            yield piece
    finally:
        job.stop()
        _count(job, sent, used)


def _number(usage, name):
    value = getattr(usage, name, 0)
    return max(value, 0) if isinstance(value, int) else 0


def _count(job, sent, used):
    if not job.billed:
        return
    usage, out = job.usage, 0
    if usage is None:
        used.fresh += tokens(sent)
    else:
        used.fresh += _number(usage, "input_tokens")
        used.cached += _number(usage, "cache_read_input_tokens")
        used.kept += _number(usage, "cache_creation_input_tokens")
        out = _number(usage, "output_tokens")
    if not job.complete:
        used.estimated = True
        out = max(out, job.written)  # Tamil needs about one token for a letter
    used.out += out
