"""Reads an uploaded document and finds the work list details in it.

Everything happens on this server: no outside service sees the document, and it is
not kept. The rules only report what is written; they never guess a value.
"""

import logging
import re
import time
import zipfile
from io import BytesIO
from threading import Lock

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 30
MAX_PIXELS = 60_000_000  # a larger picture can use up the memory
MAX_XML = 20 * 1024 * 1024
MAX_TEXT = 200_000  # characters
MAX_SECONDS = 90  # one file must not keep the server busy for longer
MAX_SIDE = 2400  # pixels: enough to read small print, small enough to stay quick
IMAGES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")
TYPES = (".pdf", ".docx", ".txt", *IMAGES)

# PDFium and the text recogniser are not safe to use from two requests at once.
logger = logging.getLogger(__name__)
_lock = Lock()
_engines = {}
_retry_at = 0  # when a missing Tamil reader may be looked for again
RETRY_AFTER = 600  # seconds, so a server without internet stays quick
TAMIL = re.compile(r"[\u0b80-\u0bff]")


class ReadError(Exception):
    """The message is shown to the person who uploaded the file."""


# ---- File to text ----


def load_engines():
    """An English and a Tamil recogniser. The Tamil one is downloaded only once."""
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    global _retry_at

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
        except Exception:  # no internet: English still works, and it tries again
            _retry_at = time.monotonic() + RETRY_AFTER
            logger.warning("The Tamil text reader is not available.", exc_info=True)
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
            if time.monotonic() > end:
                break
            page = pdf[number]
            text = page.get_textpage().get_text_bounded()
            # PDFs often store Tamil letters out of order, so those pages are read
            # as a picture, like a scan.
            if len(re.sub(r"\s", "", text)) < 40 or len(TAMIL.findall(text)) > 10:
                scale = min(MAX_SIDE / max(page.get_size()), 4)
                text, scanned = _recognise(page.render(scale=scale).to_pil()), True
            pages.append(text)
        return "\n".join(pages), scanned, len(pages) < len(pdf) and len(pages)
    finally:
        pdf.close()


def _docx(data):
    from docx import Document
    from docx.table import Table, _Cell

    with zipfile.ZipFile(BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > 100 * 1024 * 1024:
            raise ReadError("This Word file is too large to read.")
        if archive.getinfo("word/document.xml").file_size > MAX_XML:
            raise ReadError("This Word file is too large to read.")
    lines = []
    for block in Document(BytesIO(data)).iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                # Not row.cells: it repeats a wide cell as often as the file says.
                cells = [_Cell(cell, block).text.strip() for cell in row._tr.tc_lst]
                lines.append("\t".join(cells))
        else:
            lines.append(block.text)
    return "\n".join(lines)


def read_text(name, data):
    """Returns the text and a list of notes for the person."""
    kind = "." + name.lower().rsplit(".", 1)[-1]
    if kind not in TYPES:
        raise ReadError("Upload a PDF, photo (JPG or PNG), Word (.docx) or text file.")
    if len(data) > MAX_BYTES:
        raise ReadError("This file is larger than 15 MB.")
    scanned = cut = False
    # Waiting for long would use up the server's few workers, and nobody could sign in.
    if not _lock.acquire(timeout=3):
        raise ReadError("Another file is being read. Try again in a minute.")
    try:
        try:
            if kind == ".pdf":
                text, scanned, cut = _pdf(data)
            elif kind == ".docx":
                text = _docx(data)
            elif kind == ".txt":
                text = data.decode("utf-8-sig", errors="replace")
            else:
                from PIL import Image, ImageOps

                image = Image.open(BytesIO(data))
                if image.width * image.height > MAX_PIXELS:
                    raise ReadError("This picture is too large. Use a smaller one.")
                text = _recognise(ImageOps.exif_transpose(image))
                scanned = True
        finally:
            _lock.release()
    except ReadError:
        raise
    except Exception as error:  # a damaged file can fail in many ways
        raise ReadError(
            "This file could not be read. It may be damaged or have a password."
        ) from error
    text = re.sub(r"\r\n?", "\n", text).replace("\x00", "").strip()[:MAX_TEXT]
    if not text:
        raise ReadError("No text was found in this file.")
    notes = []
    if scanned:
        notes.append("Read from a picture of the page, so check every value.")
        if "tamil" not in _engines:
            notes.append("Tamil could not be read: its reader is not installed yet.")
    if cut:
        notes.append(f"Only the first {cut} pages were read.")
    return text, notes


# ---- Text to details ----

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
AREA = rf"(\d[\d,]*(?:\.\d+)?)\s*({UNIT})"
ONE = rf"\d+(?:\s?/\s?\w+)?\b(?!,\d{{3}}\s*{UNIT})(?!\.\d)(?!\s*{UNIT})"
SURVEYS = rf"({ONE}(?:\s*(?:,|&|\band\b)\s*{ONE})*)"
ROAD = r"(?:Street|Road|Salai|Avenue|Lane|STREET|ROAD|SALAI|AVENUE|LANE)"
AREA_NAME = r"(?:Nagar|Colony|Layout|Enclave|NAGAR|COLONY|LAYOUT|ENCLAVE)"
NAME = r"((?:(?:[A-Z][\w']*\.?|\d+(?:st|nd|rd|th))[ ]){1,4}"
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
TA_AREA = rf"(\d[\d,]*(?:\.\d+)?)\s*({TA_UNIT})"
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
        if not re.search(r"கட்ட[ிட]+[^\n\d]{0,40}$", folded[: match.start()]):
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
