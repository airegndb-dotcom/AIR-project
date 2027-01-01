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

if __name__ == "__main__":  # started as a program, see read(): then no folder is known
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from offices.details import find_details  # noqa: E402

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


TOO_MUCH = (
    "This file is too large or too complicated to read. Upload fewer pages at a time."
)
LONG_TEXT = (
    "This file has a very long text. Only the first part was read. "
    "Upload the rest as another file."
)
TOO_BIG = "This file is larger than 15 MB. Scan it at a lower quality or split it."
NO_WORD = "This Word file could not be read. Save it as a PDF and upload that."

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


def _no_download(*args, **kwargs):
    raise OSError("It is not on this computer. manage.py get_reader downloads it.")


def load_engines(download=False):
    """An English and a Tamil recogniser. Only manage.py get_reader downloads the Tamil one."""
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    from rapidocr.utils.download_file import DownloadFile

    if not download:
        DownloadFile._make_http_request = _no_download

    global _problem, _retry_at

    def ready(params):
        # The library loads (or downloads) its files on first use. Doing it here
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
        except Exception as error:  # it is missing: English still works
            _retry_at = time.monotonic() + RETRY_AFTER
            _problem = f"{type(error).__name__}: {error}"
    return _engines


def _recognise(image):
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    # The next page mostly lies in the same direction as the one before.
    text, sure, sideways = _look(image, _turned["by"])
    # A page on its side can be read well, line by line, and still be in a wrong order.
    if text and (sure < CLEAR or sideways):
        turns = (90, 270) if sideways else (180,)
        others = [(*_look(image, _turned["by"] + turn), turn) for turn in turns]
        best = max(others, key=lambda other: other[1] - 0.2 * other[2])
        if best[1] - 0.2 * best[2] > sure - 0.2 * sideways + 0.1:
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
        raise ReadError(NO_WORD)  # it can hide a huge text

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
            raise ReadError(
                "This Word file is too large to read. Split it and upload the parts."
            )
        # Word uses no other kind, and the others unpack without any limit.
        if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ReadError(NO_WORD)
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
        raise ReadError(TOO_BIG)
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
            "This file could not be read. It may be damaged or have a password. Open it "
            "on your computer, save it again without a password and upload that."
        ) from error
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()
    if not text:
        raise ReadError(
            "No text was found in this file. If it is a scan, scan it again, straight and "
            "dark enough."
        )
    notes = []
    if scanned:
        notes.append("Read from a picture of the page, so check every value.")
        if _turned["unclear"]:
            notes.append(
                "Some of the text could hardly be read. If a page is turned, crooked or"
                " pale, scan it again."
            )
        if "tamil" not in _engines:
            notes.append(
                "Tamil could not be read: its reader is not installed yet. Tell your "
                "administrator."
            )
    if cut:
        pages = "page was" if cut == 1 else f"{cut} pages were"
        notes.append(f"Only the first {pages} read. Upload the rest as another file.")
    if len(text) > MAX_TEXT:
        notes.append(LONG_TEXT)
    return text[:MAX_TEXT], notes


if __name__ == "__main__":
    _main(*sys.argv[1:])
