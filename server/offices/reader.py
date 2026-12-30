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
MAX_SIDE = 2400  # pixels: enough to read small print, small enough to stay quick
IMAGES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")
TYPES = (".pdf", ".docx", ".txt", *IMAGES)
# What a picture may really be, whatever its name says.
FORMATS = ("JPEG", "PNG", "TIFF", "BMP", "WEBP")

logger = logging.getLogger(__name__)
_lock = Lock()  # one document at a time, because a scan uses the whole processor
_engines = {}
_problem = ""  # why the Tamil reader is missing
_retry_at = 0  # when a missing Tamil reader may be looked for again
RETRY_AFTER = 600  # seconds, so a server without internet stays quick
TAMIL = re.compile(r"[\u0b80-\u0bff]")


class ReadError(Exception):
    """The message is shown to the person who uploaded the file."""


TOO_MUCH = "This file is too large or too complicated to read."

# ---- A process for each document ----


def read(name, data):
    """Returns the text, the notes for the person and the work list fields."""
    global _retry_at
    kind = _kind(name, data)
    # Waiting for long would use up the server's few workers, and nobody could sign in.
    if not _lock.acquire(timeout=3):
        raise ReadError("Another file is being read. Try again in a minute.")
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
    import numpy as np

    engines = load_engines()
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    pixels = np.asarray(image)[:, :, ::-1]
    found = {}
    # Both find the same lines. The Tamil reading is used only for lines in Tamil.
    for language, engine in engines.items():
        result = engine(pixels)
        if result.boxes is None:
            continue
        for box, text in zip(result.boxes, result.txts, strict=True):
            place = tuple(round(float(n)) for point in box for n in point)
            if language == "english" or len(TAMIL.findall(text)) > 1:
                found[place] = box, text
    words = []
    for box, text in found.values():
        ys = [p[1] for p in box]
        words.append((sum(ys) / 4, max(ys) - min(ys), min(p[0] for p in box), text))
    lines = []
    for word in sorted(words):
        if lines and word[0] - lines[-1][-1][0] < word[1] * 0.5:
            lines[-1].append(word)
        else:
            lines.append([word])
    return "\n".join(
        "  ".join(w[3] for w in sorted(line, key=lambda w: w[2])) for line in lines
    )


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
        if "tamil" not in _engines:
            notes.append("Tamil could not be read: its reader is not installed yet.")
    if cut:
        pages = "page was" if cut == 1 else f"{cut} pages were"
        notes.append(f"Only the first {pages} read.")
    if len(text) > MAX_TEXT:
        notes.append("This file has a very long text. Only the first part was read.")
    return text[:MAX_TEXT], notes


# ---- Text to details ----

# A slow pattern would keep everybody else waiting for their document. Two rules keep the time in step with the length of the
# text: long gaps are shortened first, and a number or a name starts at one place and
# has a longest length. HostileFileTests tries this.
GAP = re.compile(r"\s{9,}")


def _shorter(gap):
    return "\n\n" if "\n" in gap[0] else "\t" if "\t" in gap[0] else "  "


# Scans can lose the spaces between words, so spaces are optional here.
NATURES = [
    (r"(?:memorandum\s*of\s*)?deposit\s*of\s*title\s*deeds?", "Deposit Of Title Deeds"),
    (r"(?:deed\s*of\s*(?:absolute\s*)?sale|(?:absolute\s*)?sale\s*deed)", "Sale"),
    (r"(?:gift\s*deed|deed\s*of\s*gift)", "Gift"),
    (r"(?:settlement\s*deed|deed\s*of\s*settlement)", "Settlement"),
    (r"(?:mortgage\s*deed|deed\s*of\s*(?:simple\s*)?mortgage)", "Mortgage"),
    (r"(?:release\s*deed|deed\s*of\s*release)", "Release"),
    (r"(?:partition\s*deed|deed\s*of\s*partition)", "Partition"),
    (r"(?:exchange\s*deed|deed\s*of\s*exchange)", "Exchange"),
    (r"power\s*of\s*attorney", "Power of Attorney"),
    (r"(?:lease\s*deed|deed\s*of\s*lease|lease\s*agreement)", "Lease"),
    (r"(?:mortgage\s*)?receipt", "Receipt"),
]
NO = r"(?:\s*(?:nos?|numbers?)\b\.?)"
UNIT = (
    r"(?:sq\.?\s*(?:ft|feet|mts?|m|met(?:re|er)s?)\b\.?|square\s+(?:feet|met(?:re|er)s?)"
    r"|cents?\b|grounds?\b|acres?\b|hectares?\b)"
)
# Not from the middle of a longer number, which would be another figure.
FIGURE = r"(?<!\d)(?<!\d[,.])(\d[\d,]{0,15}(?:\.\d+)?)"
AREA = rf"{FIGURE}\s*({UNIT})"
ONE = rf"\d+(?:\s?/\s?\w+)?\b(?!,\d{{3}}\s*{UNIT})(?!\.\d)(?!\s*{UNIT})"
SURVEYS = rf"({ONE}(?:\s*(?:,|&|\band\b)\s*{ONE})*)"
ROAD = r"(?:Street|Road|Salai|Avenue|Lane|STREET|ROAD|SALAI|AVENUE|LANE)"
AREA_NAME = r"(?:Nagar|Colony|Layout|Enclave|NAGAR|COLONY|LAYOUT|ENCLAVE)"
NAME = r"((?:(?:[A-Z][\w']{0,40}\.?|\d+(?:st|nd|rd|th))[ ]){1,4}"
LABELS = (
    r"(?:(?:registration|revenue|guideline)\s+)?village(?:\s+name)?|street(?:\s+name)?"
    r"|nature(?:\s+of\s+(?:the\s+)?document)?|extent|built[- ]?up(?:\s+area)?|floor"
    r"|status|date|(?:apartment|building|project)(?:\s+name)?|taluk|district"
    r"|tp\s*no\.?|remarks?|door\s*no\.?|flat\s*no\.?"
)


def _clean(value):
    return re.sub(r"\s+", " ", value).strip(" \t.,;:-–")


def _label(text, names):
    """The value beside or under a label, as office pages and forms show it."""
    for match in re.finditer(
        rf"(?im)^(?:[^\w\n]|\d)*(?:{names})[ ]*\*?(?:[ ]*[:\-–]+[ \t]*|\t+|[ ]{{2,}}|[ ]*\n)"
        r"[ \t]*([^\n\t]+)",
        text,
    ):
        value = _clean(re.split(r"\s{2,}", match[1])[0])
        if value and not re.fullmatch(rf"(?i)(?:{LABELS})\W*", value):
            return value[:120]
    return ""


def _first(pattern, text, flags=re.I):
    match = re.search(pattern, text, flags)
    return _clean(match[1]) if match else ""


def _unique(values):
    return list(dict.fromkeys(values))


def _nature(text):
    value = _label(text, r"nature(?:\s+of\s+(?:the\s+)?document)?")
    if value:
        for pattern, name in NATURES:
            if re.search(pattern, value, re.I):
                return name
        for _, name in NATURES:
            if name.lower() == value.lower():
                return name
        return value
    # Otherwise only a title: a line that is little more than the name of the deed.
    for line in text[:3000].split("\n"):
        line = _clean(line)
        for pattern, name in NATURES:
            if re.fullmatch(
                rf"(?:this\s+)?(?:draft\s+)?(?:general\s+|special\s+)?{pattern}",
                line,
                re.I,
            ):
                return name
    for pattern, name in NATURES:
        if re.search(rf"\bthis\s+(?:\w+\s+)?{pattern}", text[:3000], re.I):
            return name
    return ""


def _area(match):
    return re.sub(r"\s+", " ", f"{match[1]} {match[2]}").strip()


def _schedule(text):
    match = re.search(
        r"(?im)^[^\n\w]*(?:[A-Z\"' ]{0,6})schedule(?:\s+of\s+(?:the\s+)?property|\s+[A-Z])?"
        r"[^\n\w]*\n(.+?)(?=^[^\w\n]*(?:in\s+witness|witness(?:es)?\b|executants?\b|signature)|\Z)",
        text,
        re.S | re.M | re.I,
    )
    return re.sub(r"[ \t]+", " ", match[1]).strip()[:1000] if match else ""


# Tamil wording. Readers mix up the short and long "e" and "o" signs, so both are
# treated as the short one when looking for words. That keeps every position the same.
SHORT = str.maketrans("ேோ", "ெொ")
TA_NO = r"\s*(?:எண்கள்|எண்|நெ|நம்பர்)\s*\.?\s*[:\-]?\s*"
TA_UNIT = r"(?:சதுர\s*(?:அடி|மீட்டர்)|செ?ன்ட்|செண்ட்|கிரவுண்டு?|ஏக்கர்|ஹெக்டெர்)"
TA_AREA = rf"{FIGURE}\s*({TA_UNIT})"
TA_ONE = (
    rf"\d+(?:\s?/\s?[A-Za-z0-9]+)?(?![\d/.])(?!,\d{{3}}\s*{TA_UNIT})(?!\s*{TA_UNIT})"
)
TA_SURVEYS = rf"({TA_ONE}(?:\s*(?:,|&|மற்றும்)\s*{TA_ONE})*)"
TA_NATURES = [
    (r"கிரய|விற்பனை", "Sale"),
    (r"தான(?:ப்|ம்|\s)", "Gift"),
    (r"செட்டில்மெ[ன்ண்]+ட்|ஏற்பாட்டு", "Settlement"),
    (r"அடமான", "Mortgage"),
    (r"விடுதலை", "Release"),
    (r"பாகப்\s*பிரிவினை|பாக\s*பிரிவினை", "Partition"),
    (r"பரிவர்த்தனை", "Exchange"),
    (r"அதிகார", "Power of Attorney"),
    (r"குத்தகை", "Lease"),
    (r"ரசீது", "Receipt"),
]
TA_NAME = r"[^\s,.:;\d][^,.:;\n\d]{0,40}?"


def _find_tamil(text):
    folded = text.translate(SHORT)

    def first(pattern, group=1):
        match = re.search(pattern.translate(SHORT), folded, re.M)
        return _clean(text[match.start(group) : match.end(group)]) if match else ""

    def place(kind):
        # After a comma, a name may run on to the next line.
        end = rf"\s(?:{kind}))(?=[\s,.]|$)"
        return first(rf",\s*({TA_NAME}\n{TA_NAME}{end}") or first(
            rf"(?:^|,)\s*({TA_NAME}{end}"
        )

    def label(names):
        return first(rf"(?:^|[\s,.;])(?:{names})\s*[:\-–]\s*([^\n,;]{{1,120}})")

    out = {}
    # The kind of deed is read only from a short title line that says "deed".
    for line in folded[:3000].split("\n"):
        if len(line.strip()) < 45 and re.search(r"பத்திரம்|ஆவணம்|ரசீது", line):
            names = [n for p, n in TA_NATURES if re.search(p.translate(SHORT), line)]
            if len(names) == 1 and not re.search(r"\d", line):
                out["nature"] = names[0]
                break
    out["pr"] = ", ".join(
        _unique(
            f"{a}/{b}"
            for a, b in re.findall(
                rf"(?:ஆவண|பத்திர)(?:ம்)?{TA_NO}(\d{{1,6}})\s*/\s*((?:19|20)\d\d)", folded
            )
        )
    )
    out["village"] = label(r"கிராமம்(?:\s*பெயர்)?") or first(
        r"(?:^|[\s,])([^\s,.:;\d]{3,30})\s+கிராம(?:ம்|த்தில்)"
    )
    out["street"] = label(r"தெரு(?:வின்)?(?:\s*பெயர்)?") or place("தெரு|சாலை")
    out["street2"] = place("நகர்")
    town = rf"(?:நகர|டவுன்)\s*(?:சர்வே|(?:நில\s*)?அளவை){TA_NO}{TA_SURVEYS}"
    out["ts"] = first(town)
    out["sno"] = first(
        rf"(?<!நகர )(?<!டவுன் )(?:சர்வே|நில\s*அளவை|புல){TA_NO}{TA_SURVEYS}"
    )
    out["built"] = first(rf"கட்ட[ிட]+[^\n\d]{{0,40}}({TA_AREA})")
    for match in re.finditer(TA_AREA, folded):
        before = folded[max(0, match.start() - 60) : match.start()]
        if not re.search(r"கட்ட[ிட]+[^\n\d]{0,40}$", before):
            out["extent"] = _clean(text[match.start() : match.end()])
            break
    out["floor"] = first(r"((?:தரை|முதல்|இரண்டாம்|மூன்றாம்|நான்காம்|ஐந்தாம்)\s*தளம்)")
    out["remark"] = first(
        r"^[^\n]{0,15}(?:சொத்து|சொத்தின்)\s*விவர(?:ம்|ங்கள்)[^\n]{0,10}\n"
        r"((?:(?!\s*சாட்சி)[^\n]*(?:\n|\Z))+)"
    )[:1000]
    return {key: value for key, value in out.items() if value}


def find_details(text):
    """Returns the work list fields found, and notes for the person."""
    text = re.sub(r"[ \u00a0]", " ", text)
    text = GAP.sub(_shorter, text)
    notes, out = [], {}

    tps = _unique(
        f"TP/{a}/{b}"
        for a, b in re.findall(r"\bTP\s*/\s*(\d{6,12})\s*/\s*(20\d\d)\b", text, re.I)
    )
    out["tp"] = tps[0] if tps else ""
    if len(tps) > 1:
        notes.append("More than one TP No. in this file: " + ", ".join(tps[:5]) + ".")
    out["nature"] = _nature(text)

    number = r"(\d{1,6})\s*(?:/|of)\s*(?:the\s+year\s+)?((?:19|20)\d\d)\b"
    registered = re.search(
        rf"(?im)^[^\w\n]*(?:registered|registration)\s+(?:document\s+)?(?:no|number)\b\.?\s*[:\-]?\s*{number}",
        text,
    )
    out["regno"] = f"{registered[1]}/{registered[2]}" if registered else ""
    earlier = re.findall(rf"\bdoc(?:ument)?s?\.?{NO}\s*[:\-]?\s*{number}", text, re.I)
    earlier += re.findall(
        r"\bR\s*/[^/\n]{2,40}/\s*BOOK\s*\d\s*/\s*(\d{1,6})\s*/\s*((?:19|20)\d\d)\b",
        text,
        re.I,
    )
    out["pr"] = ", ".join(
        n for n in _unique(f"{a}/{b}" for a, b in earlier) if n != out["regno"]
    )
    refusal = re.search(r"\bRFL\s*/\s*([A-Za-z ]+?)\s*/\s*(\d+)\s*/\s*(20\d\d)\b", text)
    out["refusal"] = f"RFL/{refusal[1]}/{refusal[2]}/{refusal[3]}" if refusal else ""

    village = _label(
        text, r"(?:(?:registration|revenue|guideline)\s+)?village(?:\s+name)?"
    )
    if not village:
        for match in re.finditer(
            r"\b([A-Z][A-Za-z]{3,})\s+(?:Village|VILLAGE)\b", text
        ):
            if match[1].lower() not in (
                "this",
                "said",
                "revenue",
                "registration",
                "guideline",
            ):
                village = match[1]
                break
    out["village"] = village

    street = _label(text, r"street(?:\s+name)?")
    street = street or _first(rf"\b{NAME}{ROAD})\b", text, 0)
    nagar = _first(rf"\b{NAME}{AREA_NAME})\b", text, 0)
    out["street"] = street or nagar
    out["street2"] = nagar if street and nagar.lower() not in street.lower() else ""

    town = rf"(?:\bT\.?\s*S\.?|\btown\s+survey){NO}\s*[:\-]?\s*{SURVEYS}"
    out["ts"] = _first(town, text)
    rest = re.sub(town, " ", text, flags=re.I)
    # "S.No. 5" is often just a serial number, so that short form needs a "/".
    out["sno"] = _first(
        rf"(?:\bR\.?\s*S\.?|\bS\.?\s*F\.?|(?<!town )\bsurvey){NO}\s*[:\-]?\s*{SURVEYS}",
        rest,
    ) or _first(rf"\bS\.?{NO}\s*[:\-]?\s*(?=\d+\s?/){SURVEYS}", rest)

    built = re.search(rf"built[- ]?up\b[^\n\d]{{0,40}}{AREA}", text, re.I)
    out["built"] = _area(built) if built else ""
    land = text.replace(built[0], " ") if built else text
    extent = re.search(rf"\bextent\b[^\n\d]{{0,40}}{AREA}", land, re.I) or re.search(
        AREA, land, re.I
    )
    out["extent"] = _area(extent) if extent else ""

    flat = _first(rf"\bflat{NO}\s*[:\-]?\s*([\w/-]{{1,8}})", text)
    floor = _first(
        r"\b((?:ground|first|second|third|fourth|fifth|sixth|\d+(?:st|nd|rd|th))\s+floor)\b",
        text,
    )
    out["floor"] = ", ".join(
        p for p in (f"Flat No. {flat}" if flat else "", floor) if p
    )
    out["ref"] = _label(text, r"(?:apartment|building|project)(?:\s+name)?")
    out["remark"] = _schedule(text)
    out = {key: value for key, value in out.items() if value}
    if TAMIL.search(text):
        out = _find_tamil(text) | out
    return out, notes


if __name__ == "__main__":
    _main(*sys.argv[1:])
