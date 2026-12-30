"""Reads an uploaded document and finds the work list details in it.

Everything happens on this server: no outside service sees the document, and it is
not kept. The rules only report what is written; they never guess a value.

read() is what the page uses. It starts this same file as a program for each document,
so that a slow, very large or broken one can be stopped and never takes the server along.
"""

import faulthandler
import json
import logging
import os
import re
import subprocess
import sys
import time
import zipfile
from contextlib import suppress
from io import BytesIO
from threading import Lock
from xml.etree.ElementTree import XMLParser

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 30
MAX_PIXELS = 60_000_000  # a larger picture can use up the memory
MAX_XML = 10 * 1024 * 1024  # the text of a Word file; 100 full pages need about 2 MB
MAX_TEXT = 200_000  # characters
MAX_SECONDS = 90  # after this no further page is read
KILL_SECONDS = 120  # and after this the reading is stopped
MAX_MEMORY = 2560 * 1024 * 1024  # the largest picture needs about 1500 MB
CLEAR = 0.85  # a page that lies the right way is read with 0.9 or more, a turned one 0.7
MAX_SIDE = 2400  # pixels: enough to read small print, small enough to stay quick
IMAGES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")
TYPES = (".pdf", ".docx", ".txt", *IMAGES)
# What a picture may really be, whatever its name says.
FORMATS = ("JPEG", "PNG", "TIFF", "BMP", "WEBP")

logger = logging.getLogger(__name__)
_lock = Lock()  # one document at a time, because a scan uses the whole processor
_queue = Lock()  # for the next two
_waiting = {}  # (office, person) -> when they first and last asked
_last = {}  # office, and (office, person) -> when a file of theirs was read last
STILL_WAITING = 20  # seconds. The page asks again every 3 seconds.
_engines = {}
_turned = {}  # how the pages of this file lie, see _recognise
_problem = ""  # why the Tamil reader is missing
_retry_at = 0  # when a missing Tamil reader may be looked for again
RETRY_AFTER = 600  # seconds, so a server without internet stays quick
TAMIL = re.compile(r"[\u0b80-\u0bff]")


class ReadError(Exception):
    """The message is shown to the person who uploaded the file."""


class Busy(ReadError):
    """Another file is being read. The page sends this one again by itself."""


TOO_MUCH = "This file is too large or too complicated to read."

# ---- A process for each document ----


def _my_turn(who):
    """Takes the lock, unless somebody else should have it first.

    The office whose last file is the longest ago comes first, and in it the person, so
    nobody has to wait for all the files of another office. Nothing waits here: that would
    use up the server's few workers, and nobody could sign in.
    """
    with _queue:
        now = time.monotonic()
        first = _waiting.get(who, (now,))[0]
        _waiting[who] = first, now
        for other, (_, asked) in list(_waiting.items()):
            if now - asked > STILL_WAITING:
                del _waiting[other]

        def order(who):
            return _last.get(who[0], 0), _last.get(who, 0), _waiting[who][0]

        if min(_waiting, key=order) != who or not _lock.acquire(blocking=False):
            raise Busy("Another file is being read. Try again in a minute.")
        del _waiting[who]
        _last[who[0]] = _last[who] = now


def read(name, data, who=(None, None)):
    """Returns the text, the notes for the person and the work list fields."""
    global _retry_at
    kind = _kind(name, data)
    _my_turn(who)
    try:
        look = time.monotonic() >= _retry_at  # for the Tamil reader, if it is missing
        limits = [str(n) for n in (KILL_SECONDS + 5, MAX_MEMORY, int(look))]
        done = subprocess.run(
            [sys.executable, "-P", __file__, kind, *limits],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,  # it could quote the document
            timeout=KILL_SECONDS,
            # It needs no password or key.
            env={k: v for k, v in os.environ.items() if not k.startswith("APP_")},
        )
    except subprocess.TimeoutExpired:
        raise ReadError(
            "Reading this file took too long. Upload fewer pages at a time."
        ) from None
    finally:
        _lock.release()
    if done.returncode:
        logger.warning("The document reader stopped with code %s.", done.returncode)
        raise ReadError(TOO_MUCH)
    answer = json.loads(done.stdout)
    if answer["problem"]:
        _retry_at = time.monotonic() + RETRY_AFTER
        logger.warning("The Tamil text reader is not available: %s", answer["problem"])
    if answer["error"]:
        raise ReadError(answer["error"])
    return answer["text"], answer["notes"], answer["fields"]


def _main(kind, seconds, memory, look):
    """The program that read() starts. The document comes in, and the answer goes out."""
    global _retry_at
    # Stops by itself too, in case the server was stopped and no longer waits.
    faulthandler.dump_traceback_later(int(seconds), exit=True)
    if sys.platform == "linux":
        import resource

        # Not the address space: the libraries reserve much more of it than they use.
        most = resource.getrlimit(resource.RLIMIT_DATA)[1]  # -1 is no limit
        limit = int(memory) if most < 0 else min(int(memory), most)
        resource.setrlimit(resource.RLIMIT_DATA, (limit, limit))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))  # it would hold the document
        # If the computer has no memory left, this program ends and not the server.
        with suppress(OSError), open("/proc/self/oom_score_adj", "w") as file:
            file.write("1000")
    # A library that prints something must not get into the answer.
    with os.fdopen(os.dup(1), "wb") as out:
        os.dup2(2, 1)
        if look == "0":
            _retry_at = float("inf")
        answer = {"error": "", "text": "", "notes": [], "fields": {}}
        try:
            text, notes = read_text("x" + kind, sys.stdin.buffer.read())
            fields, more = find_details(text)
            answer |= {"text": text, "notes": notes + more, "fields": fields}
        except ReadError as error:
            full = isinstance(error.__cause__, MemoryError)
            answer["error"] = TOO_MUCH if full else str(error)
        answer["problem"] = _problem
        out.write(json.dumps(answer).encode())


# ---- File to text ----


def load_engines():
    """An English and a Tamil recogniser. The Tamil one is downloaded only once."""
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    global _problem, _retry_at

    def ready(params):
        # The library loads (and downloads) its files on first use. Doing it here
        # shows a problem now, and not in the middle of reading a scan.
        engine = RapidOCR(params=params)
        engine._load_det_model()
        engine._load_rec_model()
        return engine

    # Without "cls", which sometimes turned a Tamil line upside down.
    common = {"Global.log_level": "error", "Global.use_cls": False}
    if "english" not in _engines:
        _engines["english"] = ready(common)
    if "tamil" not in _engines and time.monotonic() >= _retry_at:
        tamil = {
            "Rec.lang_type": LangRec.TA,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE,
        }
        try:
            _engines["tamil"] = ready(common | tamil)
        except Exception as error:  # no internet: English still works, for now
            _retry_at = time.monotonic() + RETRY_AFTER
            _problem = f"{type(error).__name__}: {error}"
    return _engines


def _recognise(image):
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    # The next page mostly lies in the same direction as the one before.
    text, sure, sideways = _look(image, _turned["by"])
    if text and sure < CLEAR:
        turns = (90, 270) if sideways else (180,)
        others = [(*_look(image, _turned["by"] + turn), turn) for turn in turns]
        best = max(others, key=lambda other: other[1])
        if best[1] > sure + 0.1:
            text, sure, _, turn = best
            _turned["by"] += turn
    if text and sure < CLEAR:
        _turned["unclear"] = True
    return text


def _look(image, turn):
    """The text, how sure the reader is of it (0 to 1), and whether it lies sideways."""
    import numpy as np

    engines = load_engines()
    pixels = np.asarray(image.rotate(turn, expand=True))[:, :, ::-1]
    found, sure = {}, {}
    # Both find the same lines. The Tamil reading is used only for lines in Tamil.
    for language, engine in engines.items():
        result = engine(pixels)
        if result.boxes is None:
            continue
        for box, text, score in zip(
            result.boxes, result.txts, result.scores, strict=True
        ):
            place = tuple(round(float(n)) for point in box for n in point)
            if language == "english" or len(TAMIL.findall(text)) > 1:
                found[place], sure[place] = (box, text), (float(score), len(text))
    words, tall = [], 0
    for box, text in found.values():
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        words.append((sum(ys) / 4, max(ys) - min(ys), min(xs), text))
        tall += max(ys) - min(ys) > 1.5 * (max(xs) - min(xs))
    lines = []
    for word in sorted(words):
        if lines and word[0] - lines[-1][-1][0] < word[1] * 0.5:
            lines[-1].append(word)
        else:
            lines.append([word])
    text = "\n".join(
        "  ".join(w[3] for w in sorted(line, key=lambda w: w[2])) for line in lines
    )
    letters = sum(n for _, n in sure.values()) or 1
    return text, sum(s * n for s, n in sure.values()) / letters, tall > len(words) / 2


def _pdf(data):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        pages, scanned = [], False
        end = time.monotonic() + MAX_SECONDS
        for number in range(min(len(pdf), MAX_PAGES)):
            if pages and time.monotonic() > end:
                break
            page = pdf[number]
            text = page.get_textpage().get_text_bounded()[:MAX_TEXT]
            # PDFs often store Tamil letters out of order, so those pages are read
            # as a picture, like a scan.
            if len("".join(text.split())) < 40 or len(TAMIL.findall(text)) > 10:
                scale = min(MAX_SIDE / max(page.get_size()), 4)
                text, scanned = _recognise(page.render(scale=scale).to_pil()), True
            pages.append(text)
        return "\n".join(pages), scanned, len(pages) < len(pdf) and len(pages)
    finally:
        pdf.close()


def _picture(data):
    from PIL import Image, ImageOps

    pages, end = [], time.monotonic() + MAX_SECONDS
    with Image.open(BytesIO(data), formats=FORMATS) as image:
        while True:
            if image.width * image.height > MAX_PIXELS:
                raise ReadError("This picture is too large. Use a smaller one.")
            pages.append(_recognise(ImageOps.exif_transpose(image)))
            # Only a TIFF holds pages. Some phones add a second picture to a photo.
            if image.format != "TIFF":
                return pages[0], False
            try:
                image.seek(len(pages))
            except EOFError:
                return "\n".join(pages), False
            if len(pages) >= MAX_PAGES or time.monotonic() > end:
                return "\n".join(pages), len(pages)


class _WordText:
    """Takes the text out of a Word file while it is read, so no tree is kept of it.

    The cells of a table row are separated by tabs.
    """

    SKIP = ("moveFrom", "txbxContent")  # text that is moved away; text boxes
    MARKS = {"br": "\n", "cr": "\n", "tab": "\t", "ptab": "\t", "noBreakHyphen": "-"}

    def __init__(self):
        self.parts = []
        self.cells = []  # where the text of each open cell starts
        self.skipping = 0
        self.in_run = self.in_text = False

    def doctype(self, *_):
        raise ReadError("This Word file could not be read.")  # it can hide a huge text

    def add(self, text):
        if self.cells[-1:] == [len(self.parts)]:
            text = text.lstrip()  # no empty start of a cell
        if text:
            self.parts.append(text)

    def start(self, tag, values):
        space, _, name = tag.rpartition("}")
        if "wordprocessingml" not in space:
            return
        if name in self.SKIP:
            self.skipping += 1
        elif name == "tc":
            self.cells.append(len(self.parts))
        elif name == "r":
            self.in_run = True
        elif name == "t":
            self.in_text = not self.skipping
        elif self.in_run and not self.skipping and name in self.MARKS:
            if values.get(f"{space}}}type") not in ("page", "column"):
                self.add(self.MARKS[name])

    def data(self, text):
        if self.in_text:
            self.add(text)

    def end(self, tag):
        space, _, name = tag.rpartition("}")
        if "wordprocessingml" not in space:
            return
        if name in self.SKIP:
            self.skipping -= 1
        elif name == "r":
            self.in_run = False
        elif name == "t":
            self.in_text = False
        elif name == "p" and not self.skipping:
            self.add("\n")
        elif name == "tc":
            start = self.cells.pop()
            while len(self.parts) > start and self.parts[-1].isspace():
                self.parts.pop()
            if len(self.parts) > start:
                self.parts[-1] = self.parts[-1].rstrip()
            self.parts.append("\t")
        elif name == "tr":
            if self.parts[-1:] == ["\t"]:
                self.parts.pop()
            self.parts.append("\n")


def _docx(data):
    """Reads only the main text: styles, pictures and the rest are never unpacked."""
    found = _WordText()
    parser = XMLParser(target=found)
    with zipfile.ZipFile(BytesIO(data)) as archive:
        item = archive.getinfo("word/document.xml")
        if item.file_size > MAX_XML:
            raise ReadError("This Word file is too large to read.")
        # Word uses no other kind, and the others unpack without any limit.
        if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ReadError("This Word file could not be read.")
        with archive.open(item) as file:
            while chunk := file.read(65536):
                parser.feed(chunk)
    parser.close()
    return "".join(found.parts)


def _kind(name, data):
    kind = "." + name.lower().rsplit(".", 1)[-1]
    if kind not in TYPES:
        raise ReadError("Upload a PDF, photo (JPG or PNG), Word (.docx) or text file.")
    if len(data) > MAX_BYTES:
        raise ReadError("This file is larger than 15 MB.")
    return kind


def read_text(name, data):
    """Returns the text and a list of notes for the person."""
    kind = _kind(name, data)
    scanned = cut = False
    _turned.update(by=0, unclear=False)
    try:
        if kind == ".pdf":
            text, scanned, cut = _pdf(data)
        elif kind == ".docx":
            text = _docx(data)
        elif kind == ".txt":
            text = data.decode("utf-8-sig", errors="replace")
        else:
            text, cut = _picture(data)
            scanned = True
    except ReadError:
        raise
    except Exception as error:  # a damaged file can fail in many ways
        raise ReadError(
            "This file could not be read. It may be damaged or have a password."
        ) from error
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()
    if not text:
        raise ReadError("No text was found in this file.")
    notes = []
    if scanned:
        notes.append("Read from a picture of the page, so check every value.")
        if _turned["unclear"]:
            notes.append(
                "Some of the text could hardly be read. If a page is turned, crooked or"
                " pale, scan it again."
            )
        if "tamil" not in _engines:
            notes.append("Tamil could not be read: its reader is not installed yet.")
    if cut:
        pages = "page was" if cut == 1 else f"{cut} pages were"
        notes.append(f"Only the first {pages} read.")
    if len(text) > MAX_TEXT:
        notes.append("This file has a very long text. Only the first part was read.")
    return text[:MAX_TEXT], notes


# ---- Text to details ----

# A slow pattern would keep everybody else waiting for their document. Two rules keep the
# time in step with the length of the text: long gaps are shortened first, and a number or
# a name starts at one place and has a longest length. HostileFileTests tries this.
GAP = re.compile(r"\s{9,}")


def _shorter(gap):
    return "\n\n" if "\n" in gap[0] else "\t" if "\t" in gap[0] else "  "


# Tamil: readers mix up the short and long "e" and "o" signs, so both are treated as the
# short one when looking for words. That keeps every position the same. Every pattern below
# with Tamil words in it is for such a text, so it has only the short signs.
SHORT = str.maketrans("ேோ", "ெொ")

# Scans can lose the spaces between words, so spaces are optional here.
NATURES = [
    (r"(?:memorandum\s*of\s*)?deposit\s*of\s*title\s*deeds?", "Deposit Of Title Deeds"),
    (r"(?:deed\s*of\s*(?:absolute\s*)?sale|(?:absolute\s*)?sale\s*deed)", "Sale"),
    (r"(?:gift\s*deed|deed\s*of\s*gift)", "Gift"),
    (r"(?:settlement\s*deed|deed\s*of\s*settlement)", "Settlement"),
    (r"(?:(?:simple\s*)?mortgage\s*deed|deed\s*of\s*(?:simple\s*)?mortgage)", "Mortgage"),
    (r"(?:release\s*deed|deed\s*of\s*release)", "Release"),
    (r"(?:partition\s*deed|deed\s*of\s*partition)", "Partition"),
    (r"(?:exchange\s*deed|deed\s*of\s*exchange)", "Exchange"),
    (r"power\s*of\s*attorney", "Power of Attorney"),
    (r"(?:lease\s*deed|deed\s*of\s*lease|lease\s*agreement)", "Lease"),
    (r"(?:mortgage\s*)?receipt", "Receipt"),
]
# A deed about another deed names that one too, so these are looked for first.
ABOUT_A_DEED = [
    (r"cancell?ation|revocation", "Cancellation"),
    (r"rectification|correction", "Rectification"),
    (r"agreement\s*(?:for|of|to)\s*(?:sale|sell)|sale\s*agreement", "Agreement for Sale"),
]
TA_ABOUT_A_DEED = [
    (r"ரத்து", "Cancellation"),
    (r"திருத்த", "Rectification"),
    (r"(?:கிரய|விற்பனை).{0,12}(?:ஒப்பந்த|உடன்படிக்கை)", "Agreement for Sale"),
    (r"செட்டில்மெ[ன்ண]+ட்", "Settlement"),  # its full name begins like a gift
]
TA_NATURES = [
    (r"கிரய|விற்பனை", "Sale"),
    (r"தான(?:ப்|ம்|\s)", "Gift"),
    (r"ஏற்பாட்டு", "Settlement"),
    (r"அடமான", "Mortgage"),
    (r"விடுதலை", "Release"),
    (r"பாகப்?\s*பிரிவினை", "Partition"),
    (r"பரிவர்த்தனை", "Exchange"),
    (r"அதிகார", "Power of Attorney"),
    (r"குத்தகை", "Lease"),
    (r"ரசீது", "Receipt"),
]

NO = r"(?:\s*(?:nos?|numbers?)\b\.?)"
TA_NO = r"\s*(?:எண்கள்|எண்|நெ|நம்பர்)\s*\.?"
SMALL_UNIT = (
    r"(?:sq\.?\s*(?:ft|feet|yards?|yds?|mts?|m|met(?:re|er)s?)\b\.?|sft\b"
    r"|square\s+(?:feet|yards?|met(?:re|er)s?)|cents?\b|grounds?\b|ares\b"
    r"|சதுர\s*(?:அடி|மீட்டர்)|செ?ன்ட்|செண்ட்|கிரவுண்டு?)"
)
HECTARE = r"(?:hectares?\b|hect?\b\.?|ha\b|ஹெக்டெர்)"
UNIT = rf"(?:{SMALL_UNIT}|acres?\b|{HECTARE}|ஏக்கர்)"
# Not from the middle of a longer number, which would be another figure.
FIGURE = (
    r"(?<![\d/])(?<!\d[,.\-])"
    r"(?:\d{1,3}\s\d/\d|\d/\d|\d[\d,]{0,15}(?:\.\d+)?(?:\s?[½¼¾])?)"
)
# "0-12-50" is hectares, ares and square metres.
HECTARES = r"\d{1,4}[-.:]\d{1,2}[-.:]\d{1,2}(?:\.\d{1,3})?"
AREA = (  # "2 grounds and 1200 sq.ft" is one extent
    rf"(?:(?<![\d/])(?<!\d[,.\-]){HECTARES}\s*{HECTARE}|\b{HECTARE}\s*{HECTARES}\b"
    rf"|{FIGURE}\s*{UNIT}(?:(?<!ft)(?<!ft\.)(?<!feet)(?<!அடி)"
    rf"\s*(?:,|&|\band\b|மற்றும்)?\s*{FIGURE}\s*{SMALL_UNIT}){{0,2}})"
)
NOT_AN_AREA = rf"(?!\.\d)(?!,\d{{3}}\s*{UNIT})(?!\s*{UNIT})"
PART = (  # one survey number with a subdivision, as in "45/2A" or "45/2 A1"
    r"\d+\s?/\s?[^\W_]+(?:-[A-Z]\w?\b)?(?:\s[A-Z]\d{1,2}\b)?(?![\d/])" + NOT_AN_AREA
)
ONE = rf"(?:{PART}|\d+\b(?!/)" + NOT_AN_AREA + ")"
# After a comma, a number alone can be a door number: "Survey No. 45, 12, Main Road".
SURVEYS = (
    rf"{ONE}(?:\s*(?:&|\band\b|\bto\b|மற்றும்|முதல்|[-–])\s*{ONE}|\s*,\s*{PART}"
    rf"|\s*,\s*{ONE}(?=(?:\s*,\s*\d{{1,5}}){{0,20}}\s*(?:&|and\b|மற்றும்)\s*\d))*"
)
ROAD = r"(?:Street|Road|Salai|Avenue|Lane|STREET|ROAD|SALAI|AVENUE|LANE)"
AREA_NAME = r"(?:Nagar|Colony|Layout|Enclave|NAGAR|COLONY|LAYOUT|ENCLAVE)"
# Words before a name that are not part of it, which matters in a text in capitals.
BEFORE_A_NAME = set(
    "a all and approved at bearing being building by called cmda common corner district door"
    " dtcp feet flat floor foot from ft house in known land layout named near of on plot"
    " portion private property public shop site situated taluk that the to village wide with"
    .split()
)
NOT_A_VILLAGE = {"this", "said", "same", "revenue", "registration", "guideline", "old"}
LABELS = (
    r"(?:(?:registration|revenue|guideline)\s+)?village(?:\s+name)?|street(?:\s+name)?"
    r"|nature(?:\s+of\s+(?:the\s+)?document)?|extent|built[- ]?up(?:\s+area)?|floor"
    r"|status|date|(?:apartment|building|project)(?:\s+name)?|taluk|district"
    r"|tp\s*no\.?|remarks?|door\s*no\.?|flat\s*no\.?"
)
TA_NAME = r"[^\s,.:;\d][^,.:;\n\d]{0,40}?"


def _clean(value):
    return re.sub(r"\s+", " ", value).strip(" \t.,;:-–(")


def _labels(text, names):
    """The values beside or under a label, as office pages and forms show them."""
    values = []
    for match in re.finditer(
        rf"(?im)^(?:[^\w\n]|\d)*(?:{names})[ ]*\*?(?:[ ]*[:\-–]+[ \t]*|\t+|[ ]{{2,}}|[ ]*\n)"
        r"[ \t]*([^\n\t]+)",
        text,
    ):
        value = _clean(re.split(rf"(?i)\s{{2,}}|,\s*(?:{LABELS})\W", match[1])[0])
        if value and not re.fullmatch(rf"(?i)(?:{LABELS})\W*", value):
            values.append(value[:120])
    return values


def _label(text, names):
    return next(iter(_labels(text, names)), "")


def _unique(values):
    """Each value once, whatever its capitals and spaces."""
    first = {}
    for value in values:
        first.setdefault(re.sub(r"\s", "", value).lower(), value)
    return list(first.values())


def _nature(text):
    value = _label(text, r"nature(?:\s+of\s+(?:the\s+)?document)?")
    if value:
        return _known_nature(value, re.search) or value
    # Then the title: the first line that is only the name of a deed. What the text says
    # about "this sale deed" can be about an earlier one.
    start = text[:3000]
    for line in start.split("\n"):
        line = _clean(line)
        if name := _known_nature(line, re.fullmatch):
            return name
        words = re.sub(r"\([^)]*\)", "", line).split()
        if (
            1 < len(words) <= 10
            and re.search(r"(?i)deeds?\b|agreement|attorney|receipt", line)
            and not re.search(r"(?i)\d|[.,:;]|\b(?:this|the|by|is|made|dated)\b", line)
            and all(w[0].isupper() or w in ("of", "for", "and", "cum") for w in words)
        ):
            return _known_nature(line, None) or line.title()[:60]
    known = "|".join(p for p, _ in ABOUT_A_DEED + NATURES)
    made = re.search(
        rf"\bthis\s+((?:\w+\s+(?:of\s+)?)?(?:{known}))\s+(?:is\s+|was\s+)?"
        r"(?:made|executed|entered|witness)",
        start,
        re.I,
    )
    return _known_nature(made[1], re.search) if made else ""


def _known_nature(name, matches):
    for pattern, nature in ABOUT_A_DEED:
        if matches is not re.fullmatch and re.search(pattern, name, re.I):
            return nature
    for pattern, nature in NATURES if matches else []:
        title = rf"(?:this\s+)?(?:draft\s+)?(?:general\s+|special\s+)?{pattern}"
        if matches(title, name, re.I) or nature.lower() == name.lower():
            return nature
    return ""


def _tamil_nature(folded):
    for line in folded[:3000].split("\n"):
        line = line.strip(" .:-")
        if (
            len(line) < 45
            and re.search(r"(?:பத்திரம்|ஆவணம்|ரசீது|ஒப்பந்தம்|உடன்படிக்கை)$", line)
            and not re.search(r"\d", line)
        ):
            for pattern, name in TA_ABOUT_A_DEED:
                if re.search(pattern, line):
                    return name
            names = [name for pattern, name in TA_NATURES if re.search(pattern, line)]
            return names[0] if len(names) == 1 else ""
    return ""


# ---- The property, without the people and the neighbours ----

HEADING = re.compile(
    r"(?:the|first|second|third|property|correct(?:ed)?|item)*schedule(?:of|the|property"
    r"|properties|premises|land|details|description|described|mentioned|referred|to|above"
    r"|hereunder|hereby|sold|mortgaged|leased|settled|correct(?:ed)?|no|item|first|second|third)*"
    r"|(?:the|short)*(?:description|details|particulars)of(?:the)?(?:scheduled?)?"
    r"(?:property|properties|premises|land)|property(?:details|description|particulars)"
    r"|(?=.*(?:விவர|விபர|ஷெட்யூல்|அட்டவணை|தபசில்))"
    r"(?:சொத்து|சொத்தின்|சொத்துக்களின்|மனையின்|மனை|இடத்தின்|நிலத்தின்|விவரம்|விவரங்கள்"
    r"|விபரம்|விபரங்கள்|ஷெட்யூல்|அட்டவணை|தபசில்)+"
)
END = re.compile(
    r"(?i)\W*(?:in\s*witness|witness(?:es)?\b|executants?\b|signature|signed\b|annexure"
    r"|schedule\s*of\s*(?:pay|rent|fix|inst)|சாட்சி|இப்படிக்கு)"
)
SIDE = r"(?:north|south|east|west)(?:ern)?"
TA_SIDE = r"(?:வடக்|தெற்|கிழக்|மெற்)"
# Where something else begins than this property: a neighbour or somebody's home.
NOT_THIS = re.compile(
    rf"(?im)\bbounded\b|\bfour\s+boundaries\b|^[^\w\n]{{0,9}}(?:boundaries\b|{SIDE}[ ]{{2}})"
    rf"|\b(?:on|by)\s+the\s+{SIDE}\b(?!\s+(?:\d|to\b))"
    rf"|\b{SIDE}\s*(?:side|boundary)?\s*(?:by\b|of\b|:|\t|[-–](?!\s*(?:\d{{3}}|{SIDE})))"
    r"|\bresid(?:ing|ent|es)\b|எல்லை(?!யம்)|கெல்லை|நாற்புற"
    rf"|{TA_SIDE}(?:கு[ ]*[:\-–\t]|கில்|கெ\s)|(?:வட|தென்|கீழ்|மெல்)\s?புற"
    rf"|[^,.;:\n]{{0,60}}க்கு(?:ம்)?\s+{TA_SIDE}கு"
)
# And where it can go on with this property.
AGAIN = re.compile(
    r"(?im)\n[ \t]*\n|(?:(?<=[^\W\d]{4})|(?<=\d))\.[ \t]*\n|(?:[,.;]\s*|\n[ \t]*)(?:and\s+)?(?:(?:ad)?-?\s?measuring|situate|in\s+all"
    r"|total|extent|with\s|together|containing|having|lying|within|comprise|bearing"
    r"|the\s+(?:property|land|above)|all\s+that|விஸ்தீ|பரப்ப|மொத்த|ஆக\s|இதில்)"
    rf"|\n[ \t]*(?:(?:{LABELS})[ ]*[:\t]|(?:t\.?\s?s\.?|survey|s\.?)\s*no\.?[ ]*[:\t])"
)
PERSON = re.compile(
    r"(?im)\b(?:Mr|Mrs|Ms|Miss|Thiru|Tmt|Selvi)\b|\bM/s|\bresid(?:ing|ent|es)|\baged\b"
    r"|\b(?:son|wife|daughter|husband)\s+of\b|\b[SWDCH]/o\b|\boffice\s+at\b"
    r"|^[^\w\n]{0,9}(?:\d{1,2}[^\w\n]{1,9})?(?:seller|buyer|vendor|purchaser|lessor|lessee|owner|tenant"
    r"|settlor|settlee|donor|donee|mortgagor|mortgagee|borrower|principal|agent)s?\s*[:\-–]"
    r"|வசிக்கு|மகன்|மகள்|மனைவி|[தக]/பெ"
)
PROPERTY = re.compile(
    rf"(?i)\bsurvey|\bS\.?\s*F?\.?{NO}|\bpatta\b|\bextent\b|சர்வெ|அளவை|\bபுல\b|{AREA}"
)


def _is_heading(line):
    line = line.strip()
    if not 6 <= len(line) <= 90 or not (line[0].isupper() or not line[0].islower()):
        return False
    if line[-1] in ".," and not line.isupper():  # the end of a sentence
        return False
    words = re.sub(r"\([^)]*\)|[^\w\u0b80-\u0bff]|[\d_]", " ", line.lower()).split()
    words = [w for w in words if len(w) > 1 and not re.fullmatch(r"[ivx]+", w)]
    return bool(HEADING.fullmatch("".join(words).translate(SHORT)))


def _schedule(text):
    """The lines of every schedule of property, or none."""
    lines, on = [], False
    for line in text.split("\n"):
        head, colon, rest = line.partition(":")
        if _is_heading(line) or colon and _is_heading(head):
            on = not re.search(r"(?i)wrong|incorrect|original|earlier", head)
            if lines and on:
                lines += ["", line]
            elif rest and on:
                lines.append(rest)
        elif END.match(line):
            on = False
        elif on:
            lines.append(line)
    return lines


def _joined(lines):
    """Puts a sentence that runs over several lines on one line."""
    out, last = [], ""
    for line in lines:
        if (
            len(last) >= 40
            and line.strip()
            and "\t" not in last + line
            and not re.search(r":\s*$|(?:\w{4}|\d)\.\s*$", last)
            and not NOT_THIS.match(line.translate(SHORT))
            and not AGAIN.match("\n" + line[:200].translate(SHORT))
        ):
            out[-1].append(line.strip())
        else:
            out.append([line])
        last = line
    return [" ".join(parts) for parts in out]


def _only_this_property(text):
    """Leaves out the boundaries, which name the neighbours' numbers, streets and villages."""
    folded = text.translate(SHORT)
    marks = list(NOT_THIS.finditer(folded))
    parts, at = [], 0
    for number, mark in enumerate(marks, 1):
        following = marks[number] if number < len(marks) else None
        end = following.start() if following else len(text)
        close = following and end - mark.end() < 250
        if not close or "\n\n" in folded[mark.end() : end]:
            again = AGAIN.search(folded, mark.end(), end)
            end = again.start() if again else end
        parts += [text[at : mark.start()], "\n"]
        at = end
    return "".join([*parts, text[at:]])


# ---- The values ----


def _names(kind, text, *others):
    """Names such as "Lakshmi Nagar". Others: kinds of name that can stand before it."""
    found = []
    word = r"(?:[A-Z](?:[\w']|\.(?=\w)){0,40}\.?|\d{1,3}(?:st|nd|rd|th|ST|ND|RD|TH))"
    for match in re.finditer(rf"\b(?:{word}[ ]){{1,4}}{kind}\b", text):
        before = text[max(0, match.start() - 20) : match.start()]
        if re.search(r"(?i)\b(?:abutting|adjoining|facing|near|off|to|from)\s+(?:the\s+)?$", before):
            continue  # a road or a village beside it
        words = match[0].split(" ")
        for n in range(len(words) - 2, -1, -1):
            other = n < len(words) - 2 and any(re.fullmatch(o, words[n]) for o in others)
            if (
                other
                or words[n].lower().strip(".") in BEFORE_A_NAME
                or re.match(r"(?i)nos?\b", words[n])
            ):
                words = words[n + 1 :]
                break
        if len(words) > 1:
            found.append(" ".join(words))
    return found


def _villages(text):
    found = _names(r"(?:Village|VILLAGE)", text, ROAD, AREA_NAME)
    names = [name.rpartition(" ")[0] for name in found]
    return [n for n in names if n.split()[0].lower() not in NOT_A_VILLAGE]


def _tamil_places(folded, text, kind):
    places = []
    for match in re.finditer(
        rf"(?m)(?:^|,)[ \t]*({TA_NAME}\s(?:{kind}))(?=[\s,.]|$)", folded
    ):
        # A name without a comma before it follows the village or the taluk.
        before = re.match(r".*(?:கிராமம்|வட்டம்|மாவட்டம்)\s", match[1])
        start = match.start(1) + (before.end() if before else 0)
        places.append(_clean(text[start : match.end(1)]))
    return places


def _surveys(label, text):
    """Survey numbers, the new ones first, and whether the first one is an old one."""
    kinds = {"new": [], "": [], "old": []}
    new, old = r"(?:new|present|current|revised|புதிய)", r"(?:old|former|previous|பழைய)"
    folded, more = text.translate(SHORT), False
    for match in re.finditer(
        rf"({new}|{old})?\W{{0,3}}(?:{label})\s*[:\-]?\s*(?:({new}|{old})\W{{0,3}})?({SURVEYS})"
        rf"(?:\s*[,(/]?\s*{new}(?:{NO}|{TA_NO})\s*[:\-]?\s*({SURVEYS}))?",
        folded,
        re.I,
    ):
        word = match[1] or match[2] or ""
        kind = "new" if re.match(new, word, re.I) else "old" if word else ""
        kinds[kind if not match[4] else "old"].append(_clean(match[3]))
        if match[4]:
            kinds["new"].append(_clean(match[4]))
        after = folded[match.end() : match.end() + 40]
        more = more or re.match(rf"\s*,\s*\d+\b{NOT_AN_AREA}", after, re.I)
    only_old = bool(kinds["old"]) and not kinds["new"] + kinds[""]
    return _unique([*kinds["new"], *kinds[""], *kinds["old"]]), only_old, bool(more)


def _areas(text):
    """The extents of the land, with the best first, and those of the building."""
    folded = text.translate(SHORT)
    share, land, other, total, built = [], [], [], [], []
    end = 0
    for match in re.finditer(AREA, folded, re.I):
        before = folded[max(end, match.start() - 80) : match.start()].split("\n\n")[-1]
        after = folded[match.end() : match.end() + 30]
        same = end and re.fullmatch(
            r"\s*[(\[]?\s*(?:(?:or|i\.?\s?e\.?|equal\s+to|equivalent\s+to|அதாவது)\b)?[\s,=/(]*",
            folded[end : match.start()][:40],
            re.I,
        )
        end = match.end()
        if same and re.search(r"\S", folded[match.start() - 3 : match.start()]):
            continue  # the extent before it in another unit
        words = re.findall(
            r"((?:built|plinth|carpet|construct|கட்ட)\S*(?:\s*up)?(?:\s+(?:area|extent"
            r"|பரப்பு|விஸ்\S*))?|(?:floor|flat|shop|house|building|தளம்)\b(?=[^,;\n]*$))"
            r"|(undivided|\buds\b)|(extent|\bland\b|\bsite\b|\bplot\b|vacant|மனை|நில|விஸ்தீ)",
            before,
            re.I,
        )
        of_building, of_share, of_land = words[-1] if words else ("", "", "")
        if re.search(r"\bper\s*$", before, re.I):
            continue
        if re.search(r"\bout\s+of\s*(?:(?:the|a|an|total|extent|of)\s+){0,5}$", before, re.I):
            group = total
        elif re.match(r"(?i)[\s.(]{0,3}(?:of\s+)?(?:super\s*)?(?:built|plinth|carpet)", after):
            group = built
        elif re.match(r"(?i)[\s.(]{0,3}(?:of\s+)?(?:undivided|uds)\b", after):
            group = share
        elif of_building:
            group = built
        elif of_share or any(w[1] for w in words):
            group = share
        else:
            group = land if of_land else other
        group.append(re.sub(r"\s+", " ", text[match.start() : end]).strip())
    return _unique([*share, *land, *other, *total]), _unique(built)


def _floor(text):
    flats = re.findall(rf"\bflat{NO}\s*[:\-]?\s*([\w/-]{{1,8}})", text, re.I)
    level = (
        r"(?:ground|stilt|basement|first|second|third|fourth|fifth|sixth|seventh|eighth"
        r"|ninth|tenth|\d{1,2}(?:st|nd|rd|th))(?:\s+floors?)?"
    )
    floor = re.search(
        rf"\b{level}(?:\s*(?:,|&|\band\b)\s*{level}){{0,5}}(?<=floor|loors)", text, re.I
    )
    parts = [f"Flat No. {flats[0]}"] if flats else []
    if floor:
        parts.append(_clean(floor[0]))
    if not parts:
        order = r"(?:தரை|முதல்|இரண்டாம்|மூன்றாம்|நான்காம்|ஐந்தாம்)"
        floor = re.search(rf"{order}\s*தளம்", text)
        parts = [_clean(floor[0])] if floor else []
    return ", ".join(parts), _unique(flats)[1:]


def _earlier(text):
    """The documents that this one names, as number/year."""
    year = r"((?:19|20)\d\d)\b"
    number = r"(\d{1,6}(?:\s*(?:,|&|\band\b)\s*\d{1,6}){0,9})\s*(?:/|of)\s*(?:the\s+year\s+)?"
    start = rf"(?:\bdoc(?:ument)?s?\.?{NO}|\bregistered\s+as{NO}|(?:ஆவண|பத்திர)(?:ம்)?{TA_NO})"
    found = []
    for match in re.finditer(rf"{start}\s*[:\-]?\s*{number}{year}", text, re.I):
        found += [f"{n}/{match[2]}" for n in re.findall(r"\d+", match[1])]
        at, more = match.end(), re.compile(rf"\s*(?:,|&|\band\b|மற்றும்)\s*(\d{{1,6}})\s*/\s*{year}")
        while following := more.match(text, at):
            found.append(f"{following[1]}/{following[2]}")
            at = following.end()
    for match in re.finditer(
        rf"\bR\s*/[^/\n]{{2,40}}/\s*BOOK\s*\d\s*/\s*(\d{{1,6}})\s*/\s*{year}", text, re.I
    ):
        found.append(f"{match[1]}/{match[2]}")
    return list(dict.fromkeys(found))


def find_details(text):
    """Returns the work list fields found, and notes for the person."""
    text = GAP.sub(_shorter, re.sub(r"[ \u00a0]", " ", text))
    folded = text.translate(SHORT)
    notes, out = [], {}

    tps = _unique(
        f"TP/{a}/{b}"
        for a, b in re.findall(r"\bTP\s*/\s*(\d{6,12})\s*/\s*(20\d\d)\b", text, re.I)
    )
    out["tp"] = tps[0] if tps else ""
    if len(tps) > 1:
        notes.append("More than one TP No. in this file: " + ", ".join(tps[:5]) + ".")
    out["nature"] = _nature(text) or _tamil_nature(folded)

    registered = re.search(
        r"(?im)^[^\w\n]*(?:registered|registration)\s+(?:document\s+)?(?:no|number)\b\.?\s*"
        r"[:\-]?\s*(\d{1,6})\s*(?:/|of)\s*(?:the\s+year\s+)?((?:19|20)\d\d)\b",
        text,
    )
    out["regno"] = f"{registered[1]}/{registered[2]}" if registered else ""
    out["pr"] = ", ".join(n for n in _earlier(folded) if n != out["regno"])
    refusal = re.search(r"\bRFL\s*/\s*([A-Za-z ]+?)\s*/\s*(\d+)\s*/\s*(20\d\d)\b", text)
    out["refusal"] = f"RFL/{refusal[1]}/{refusal[2]}/{refusal[3]}" if refusal else ""

    # The place and the area come from the schedule alone. The rest of a deed names other
    # places too: the homes of the parties and what they owned before.
    schedule = _schedule(text)
    in_schedule = bool("".join(schedule).strip())
    others = [n for n in _joined(text.split("\n")) if not PERSON.search(n.translate(SHORT))]
    if in_schedule:
        labelled = prose = _only_this_property("\n".join(_joined(schedule)))
    else:
        labelled = _only_this_property("\n".join(others))
        prose = _only_this_property(
            "\n".join(n for n in others if PROPERTY.search(n.translate(SHORT)))
        )
    folded = prose.translate(SHORT)

    def choose(name, title, values):
        values = _unique(values)
        if len(values) > 1:
            listed = ", ".join(values[:8]) + (" …" if len(values) > 8 else "")
            notes.append(f"More than one {title} in this file, so check it: {listed}.")
        # Outside a schedule nothing tells which one belongs to the property.
        out[name] = values[0] if values and (in_schedule or len(values) == 1) else ""

    office = r"(?:registration|revenue|guideline)\s+village(?:\s+name)?"
    choose(
        "village",
        "village",
        _labels(labelled, rf"{office}|village(?:\s+name)?")
        or _labels(labelled, r"கிராமம்(?:\s*பெயர்)?")
        or _villages(prose)
        + [
            prose[m.start(1) : m.end(1)]
            for m in re.finditer(
                r"(?<![^\s,])([^\s,.:;\d]{3,30})\s+கிராம(?:ம்|த்தில்)", folded
            )
        ]
        or _labels("\n".join(others), office),
    )
    side = r"(?:\s(?i:east|west|north|south|extension))?"
    nagars = _names(rf"{AREA_NAME}{side}(?!\s+(?i:village|taluk|district))", prose, ROAD)
    nagars += _tamil_places(folded, prose, "நகர்")
    streets = (
        _labels(labelled, r"street(?:\s+name)?|தெரு(?:வின்)?(?:\s*பெயர்)?")
        or _names(ROAD, prose) + _tamil_places(folded, prose, "தெரு|சாலை|வீதி")
    )
    nagars = [n for n in nagars if not any(n.lower() in s.lower() for s in streets)]
    choose("street", "street", streets or nagars)
    choose("street2", "area name", nagars if streets else [])

    town = rf"(?:\bT\.?\s*S\.?|\btown\s+survey){NO}|(?:நகர|டவுன்)\s*(?:சர்வெ|(?:நில\s*)?அளவை){TA_NO}"
    # "S.No. 5" is often just a serial number, so that short form needs a "/".
    survey = (
        rf"(?:\bR\.?\s*S\.?|\bS\.?\s*F\.?|(?<!town )\bsurvey){NO}"
        rf"|(?<!T\.)(?<!T\. )(?<!T)\bS\.?{NO}(?=\s*[:\-]?\s*\d+\s?/)"
        rf"|(?<!நகர )(?<!டவுன் )(?:சர்வெ|நில\s*அளவை|புல){TA_NO}"
    )
    for name, title, label in [("ts", "T.S. No.", town), ("sno", "Survey No.", survey)]:
        values, only_old, more = _surveys(label, prose)
        choose(name, title, values)
        if only_old:
            notes.append(f"Only an old {title} was found, so look for the new one.")
        if more:
            notes.append(f"The list of the {title} may go on, so check it.")

    extents, built = _areas(prose)
    choose("extent", "extent", extents)
    choose("built", "built-up area", built)
    out["floor"], flats = _floor(prose)
    if flats:
        notes.append("There are more flats in this file: " + ", ".join(flats[:8]) + ".")
    out["ref"] = _label(labelled, r"(?:apartment|building|project)(?:\s+name)?")
    if not in_schedule and any(out[n] for n in ("village", "street", "ts", "sno", "extent")):
        notes.append(
            "No schedule of property was found. The place and the extent come from the"
            " rest of the text, so check them."
        )
    out["remark"] = re.sub(r"[ \t]+", " ", "\n".join(schedule)).strip()[:1000]
    return {key: value for key, value in out.items() if value}, notes


if __name__ == "__main__":
    _main(*sys.argv[1:])
