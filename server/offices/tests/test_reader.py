import time
import zlib
from io import BytesIO
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase
from django.urls import reverse
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont

from offices import reader
from offices.reader import ReadError, find_details, read_text

from .page_client import PageClient
from .test_access import Base

# Everything here is invented.
LINES = [
    "DEED OF ABSOLUTE SALE",
    "TP/100000002/2026",
    "The Vendor bought it by Document No. 1234 of 2010.",
    "SCHEDULE OF PROPERTY",
    "House at Test Main Street, Example Nagar,",
    "Samplevakkam Village, Survey No. 45/2A, T.S. No. 12/3,",
    "an extent of 1,200 sq.ft and built-up area of 850 sq.ft.",
    "IN WITNESS WHEREOF the parties have signed.",
]
EXPECTED = {
    "tp": "TP/100000002/2026",
    "nature": "Sale",
    "pr": "1234/2010",
    "village": "Samplevakkam",
    "street": "Test Main Street",
    "sno": "45/2A",
    "ts": "12/3",
}


def picture():
    image = Image.new("RGB", (1500, 900), "white")
    draw = ImageDraw.Draw(image)
    for row, line in enumerate(LINES):
        draw.text((60, 60 + row * 90), line, "black", ImageFont.load_default(40))
    return image


def saved(image, kind):
    out = BytesIO()
    image.save(out, kind)
    return out.getvalue()


def text_pdf():
    drawn = "".join(f"({line}) Tj 0 -20 Td " for line in LINES)
    stream = f"BT /F1 12 Tf 50 750 Td {drawn}ET"
    objects = [
        "<</Type/Catalog/Pages 2 0 R>>",
        "<</Type/Pages/Kids[3 0 R]/Count 1>>",
        "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R"
        "/Resources<</Font<</F1 5 0 R>>>>>>",
        f"<</Length {len(stream)}>>stream\n{stream}\nendstream",
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    body = "".join(f"{n} 0 obj{o}endobj\n" for n, o in enumerate(objects, 1))
    return f"%PDF-1.4\n{body}trailer<</Root 1 0 R/Size 6>>\n%%EOF".encode()


def word():
    document, out = Document(), BytesIO()
    for line in LINES:
        document.add_paragraph(line)
    document.save(out)
    return out.getvalue()


class ReaderTests(SimpleTestCase):
    def test_every_file_type(self):
        for name, data, scan in [
            ("a.txt", "\n".join(LINES).encode(), False),
            ("a.docx", word(), False),
            ("a.pdf", text_pdf(), False),
            ("scan.PDF", saved(picture(), "PDF"), True),
            ("photo.jpg", saved(picture(), "JPEG"), True),
            ("photo.png", saved(picture(), "PNG"), True),
        ]:
            with self.subTest(name=name):
                text, notes = read_text(name, data)
                fields, _ = find_details(text)
                self.assertEqual({k: fields.get(k) for k in EXPECTED}, EXPECTED)
                self.assertTrue(fields["extent"].startswith("1,200"))
                self.assertTrue(fields["built"].startswith("850"))
                self.assertIn("Samplevakkam", fields["remark"])
                self.assertNotIn("WITNESS", fields["remark"])
                self.assertEqual(bool(notes), scan)

    def test_unreadable_files_are_explained(self):
        for name, data in [
            ("a.exe", b"x"),
            ("a.pdf", b"not a pdf"),
            ("a.docx", b"x"),
            ("a.png", b"x"),
            ("a.txt", b" "),
        ]:
            with self.subTest(name=name), self.assertRaises(ReadError):
                read_text(name, data)

    def test_labels_and_values_from_an_office_page(self):
        fields, _ = find_details(
            "TP No.\tTP/100000003/2026\nNature of Document\tReceipt\n"
            "Registration Village\nSamplevakkam\nStreet Name : Sample Road\n"
            "Registered No: 77/2026\nExtent : 600 Sq.Ft"
        )
        self.assertEqual(fields["nature"], "Receipt")
        self.assertEqual(fields["village"], "Samplevakkam")
        self.assertEqual(fields["street"], "Sample Road")
        self.assertEqual(fields["regno"], "77/2026")
        self.assertEqual(fields["extent"], "600 Sq.Ft")

    def test_nothing_is_guessed(self):
        self.assertEqual(find_details("S.No. 1\nVillage\nExtent\nHello")[0], {})
        # A quoted earlier document does not make this one registered.
        self.assertNotIn("regno", find_details("Document No. 12 of 2010")[0])


# The same invented deed as in tamil_sample.png.
TAMIL_LINES = """தானப் பத்திரம்
TP/100000006/2026
The donor got this property under Document No. 456 of 2012.
சொத்தின் விவரம்
சென்னை மாவட்டம், மாதிரிபாக்கம் கிராமம், எடுத்துக்காட்டு நகர், மாதிரி
இரண்டாவது தெரு,
புல எண் 78/4B, நகர அளவை எண் 21/6, மனை பரப்பு 1,500 சதுர அடி, முதல் தளம்,
கட்டிடம் 700 சதுர அடி.
சாட்சிகள்"""
TAMIL_EXPECTED = {
    "tp": "TP/100000006/2026",
    "nature": "Gift",
    "pr": "456/2012",
    "village": "மாதிரிபாக்கம்",
    "street": "மாதிரி இரண்டாவது தெரு",
    "street2": "எடுத்துக்காட்டு நகர்",
    "sno": "78/4B",
    "ts": "21/6",
    "extent": "1,500 சதுர அடி",
    "built": "700 சதுர அடி",
    "floor": "முதல் தளம்",
}


class TamilTests(SimpleTestCase):
    def check(self, text):
        fields, _ = find_details(text)
        self.assertNotIn("சாட்சி", fields.pop("remark"))
        self.assertEqual(fields, TAMIL_EXPECTED)

    def test_wording(self):
        self.check(TAMIL_LINES)

    def test_labels(self):
        fields, _ = find_details(
            "கிரயப் பத்திரம்\nமுந்தைய ஆவண எண்: 1234/2010\nகிராமம்: மாதிரிபாக்கம்\n"
            "தெரு: மாதிரி தெரு\nநகர சர்வே எண்: 12/3\nசர்வே எண்: 45/2A"
        )
        self.assertEqual(
            fields,
            {
                "nature": "Sale",
                "pr": "1234/2010",
                "village": "மாதிரிபாக்கம்",
                "street": "மாதிரி தெரு",
                "ts": "12/3",
                "sno": "45/2A",
            },
        )

    def test_nothing_is_guessed(self):
        self.assertEqual(find_details("வணக்கம். இது ஒரு கடிதம்.")[0], {})

    @skipUnless("tamil" in reader.load_engines(), "needs manage.py get_reader")
    def test_scan(self):
        image = Path(__file__).with_name("tamil_sample.png").read_bytes()
        self.check(read_text("scan.png", image)[0])

    def test_english_scans_work_without_the_tamil_reader(self):
        only = {"english": reader.load_engines()["english"]}
        with (
            patch.object(reader, "_engines", only),
            patch.object(reader, "load_engines", lambda: only),
        ):
            text, notes = read_text("a.png", saved(picture(), "PNG"))
        self.assertIn("SALE", text)
        self.assertIn("not installed", notes[-1])


class MissingTamilReaderTests(SimpleTestCase):
    """The library loads each reader on first use, so a failed download shows late."""

    def setUp(self):
        from rapidocr import RapidOCR

        load, self.tries = RapidOCR._load_rec_model, 0

        def offline(engine):
            if engine.cfg.Rec.lang_type.value == "ta":
                self.tries += 1
                raise OSError("no internet")
            return load(engine)

        for change in [
            patch.object(RapidOCR, "_load_rec_model", offline),
            patch.object(reader, "_engines", {}),
            patch.object(reader, "_retry_at", 0),
        ]:
            change.start()
            self.addCleanup(change.stop)

    def test_english_scans_are_still_read(self):
        with self.assertLogs("offices.reader", "WARNING"):
            for _ in range(2):
                text, notes = read_text("a.png", saved(picture(), "PNG"))
                self.assertIn("SALE", text)
                self.assertIn("not installed", notes[-1])
        self.assertEqual(self.tries, 1)  # not a slow download for every scan

    def test_the_command_does_not_claim_success(self):
        with (
            self.assertLogs("offices.reader", "WARNING"),
            self.assertRaisesMessage(CommandError, "could not be downloaded"),
        ):
            call_command("get_reader")


class UploadTests(Base):
    client_class = PageClient

    def upload(self, name="a.txt", data="\n".join(LINES).encode()):
        return self.client.post(
            reverse("sheet_read"), {"file": SimpleUploadedFile(name, data)}
        )

    def test_officers_and_staff_can_upload(self):
        for name in ["officer", "staff"]:
            self.sign_in(name)
            answer = self.upload()
            self.assertEqual(answer.status_code, 200)
            self.assertEqual(answer.json()["fields"]["nature"], "Sale")

    def test_others_cannot(self):
        self.client.logout()
        self.assertEqual(self.upload().status_code, 302)
        for name in ["viewer", "boss"]:
            self.sign_in(name)
            self.assertEqual(self.upload().status_code, 403)

    def test_problems_come_back_as_a_message(self):
        self.sign_in("staff")
        for answer in [self.upload("a.exe"), self.client.post(reverse("sheet_read"))]:
            self.assertEqual(answer.status_code, 400)
            self.assertTrue(answer.json()["error"])


class HostileFileTests(SimpleTestCase):
    """One bad file must not stop the server for everyone."""

    def test_many_empty_lines(self):
        start = time.monotonic()
        find_details("\n" * 100_000 + "- 1\n" * 20_000)
        self.assertLess(time.monotonic() - start, 5)

    def test_a_cell_that_claims_to_be_very_wide(self):
        document, out = Document(), BytesIO()
        cell = document.add_table(rows=1, cols=1).rows[0].cells[0]
        cell.text = "Village: Samplevakkam"
        span = OxmlElement("w:gridSpan")
        span.set(qn("w:val"), "5000000")
        cell._tc.get_or_add_tcPr().append(span)
        document.save(out)
        text, _ = read_text("a.docx", out.getvalue())
        self.assertEqual(text, "Village: Samplevakkam")

    def test_a_picture_with_too_many_pixels(self):
        def chunk(kind, data):
            check = zlib.crc32(kind + data).to_bytes(4)
            return len(data).to_bytes(4) + kind + data + check

        size = (9000).to_bytes(4) * 2 + bytes([8, 0, 0, 0, 0])
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size) + chunk(b"IDAT", b"")
        with self.assertRaisesMessage(ReadError, "too large"):
            read_text("a.png", data + chunk(b"IEND", b""))

    def test_nobody_waits_for_a_long_time(self):
        with reader._lock, self.assertRaisesMessage(ReadError, "Another file"):
            read_text("a.txt", b"x")
        self.assertEqual(read_text("a.txt", b"x")[0], "x")  # and it is free again
