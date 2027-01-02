import contextlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import tracemalloc
import zipfile
import zlib
from io import BytesIO, StringIO
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import SimpleTestCase
from django.urls import reverse
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont

from offices import reader
from offices.reader import ReadError, find_details, read_text

from .deeds import DEEDS, judge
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


def text_pdf(pages=1):
    drawn = "".join(f"({line}) Tj 0 -20 Td " for line in LINES)
    return pdf(f"BT /F1 12 Tf 50 750 Td {drawn}ET", pages)


def pdf(stream, pages=1):
    objects = [
        "<</Type/Catalog/Pages 2 0 R>>",
        f"<</Type/Pages/Kids[{'3 0 R ' * pages}]/Count {pages}>>",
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


def word_with(xml, part="word/document.xml", kind=zipfile.ZIP_DEFLATED):
    """The Word file above with something added at the end of one of its parts."""
    out = BytesIO()
    with (
        zipfile.ZipFile(BytesIO(word())) as old,
        zipfile.ZipFile(out, "w", kind) as new,
    ):
        for name in old.namelist():
            data = old.read(name)
            if name == part:
                start, end, rest = data.rpartition(
                    b"</w:body>" if b"</w:body>" in data else b"</"
                )
                data = start + xml.encode() + end + rest
            new.writestr(name, data)
    return out.getvalue()


def tiff(widths):
    first, *others = [Image.new("L", (w, 20), 255) for w in widths]
    out = BytesIO()
    first.save(out, "TIFF", save_all=True, append_images=others)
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
                text, notes, fields = reader.read(name, data)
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


    def test_figures(self):
        for written in [
            "1,23,456.75 sq.ft",
            "99,99,99,999 sq.ft",
            "850.5 Sq. Mts",
            "5 cents",
            "2400 square feet",
        ]:
            for before in ["Extent: ", "extent,", "measuring (", "Rs.5 and "]:
                with self.subTest(written=written, before=before):
                    fields, _ = find_details(f"{before}{written} of land")
                    self.assertEqual(fields["extent"], written)
        fields, _ = find_details("கட்டிடம் 1,700.5 சதுர அடி, மனை 1,23,456.75 சதுர அடி")
        self.assertEqual(fields["built"], "1,700.5 சதுர அடி")
        self.assertEqual(fields["extent"], "1,23,456.75 சதுர அடி")
        # The end of a number that is too long is another figure, so it is not used.
        for number in ["1" * 20, "1" * 20 + ",200", "1" * 20 + ".75", "1," * 20 + "200"]:
            self.assertNotIn("extent", find_details(f"Extent {number} sq.ft")[0])

    def test_wide_gaps_between_words(self):
        gap = " " * 40
        fields, _ = find_details(
            f"Village{gap}Samplevakkam\nStreet Name{gap}\t{gap}Sample Road\n"
            f"Survey No.{gap}45/2A{gap}an extent of{gap}600{gap}sq.ft\nTaluk\n{gap}\n\n"
        )
        self.assertEqual(fields["village"], "Samplevakkam")
        self.assertEqual(fields["street"], "Sample Road")
        self.assertEqual(fields["sno"], "45/2A")
        self.assertEqual(fields["extent"], "600 sq.ft")


class DeedTests(SimpleTestCase):
    """Whole deeds. A wrong value is worse than an empty one."""

    def test_every_deed(self):
        for name, (text, right) in DEEDS.items():
            with self.subTest(deed=name):
                fields, _ = find_details(text)
                result = judge(fields, right)
                self.assertEqual(result["wrong"] + result["empty"], [], fields)

    def test_no_home_of_a_person_and_no_neighbour(self):
        home = "Mr. A. SAMPLE, residing at 5, Home Street, Home Nagar, Home Village"
        for text in [
            f"SALE DEED\n{home}\nSCHEDULE OF PROPERTY\nLand of 5 cents\n",
            f"SALE DEED\n{home}\nThe price is paid.\n",
            "SALE DEED\nSCHEDULE\nLand of 5 cents\nNorth by: S.No. 1/2, Home Village\n",
            "SALE DEED\nSCHEDULE\nLand of 5 cents\nWest : Home Street\nEast : Survey No. 7",
            "SALE DEED\nSCHEDULE\nLand of 5 cents abutting Home Road, near Home Village\n",
            "SALE DEED\nSCHEDULE\nLand of 5 cents.\nThe Vendor resides at Home Street.\n",
            "SALE DEED\nMrs. B, 5, Home Street, Home Nagar, Home Village sells 5 cents\n",
            "SALE DEED\nVillage: Home\nVillage: Other\nSurvey No. 1/2, Third Village",
        ]:
            with self.subTest(text=text):
                fields, _ = find_details(text)
                for name in ("village", "street", "street2"):
                    self.assertNotIn(name, fields)

    def test_the_schedule_is_read_to_its_end(self):
        text = "SCHEDULE OF PROPERTY\n" + "The land has a well and trees.\n" * 100
        fields, _ = find_details(text + "Survey No. 45/2, Samplevakkam Village")
        self.assertEqual(fields["village"], "Samplevakkam")
        self.assertEqual(fields["sno"], "45/2")

    def test_extents_with_several_parts(self):
        for written in [
            "2 grounds and 1200 sq.ft",
            "3 grounds 450 sq.ft",
            "1 acre 25 cents",
            "1 acre and 50 cents",
            "2 கிரவுண்டு 1,200 சதுர அடி",
            "0-12-50 hectares",
            "0.12.50 ஹெக்டேர்",
            "0 hectare 12 ares 50 sq.mts",
            "Hectares 0-12-50",
            "2½ grounds",
            "1/2 acre",
            "Acre 1.52 cents",
            "Acres 2.40 cents",
            "Ac. 0.47 cents",
            "Ac. 3-25 cents",
            "Acre 3 cents 25",
            "Acre 0.52",
            "2 Ac 14 cents",
            "ஏக்கர் 1.52 சென்ட்",
            "ஏக்கர் 1 சென்ட் 52",
            "1 ஏக்கர் 52 செண்டு",
            "ஏக்கர் 0.47",
            "ஹெக்டேர் 0.40.5 ஏர்ஸ்",
            "Hec. 0.20.50 Ares",
            "0 Hectare 20.5 Ares",
            "0.20.50 Ares",
            "H.0.20.50",
            "2 Grounds and400 Sq.ft",
            "3 grounds 5 kuzhi",
            "1200 S.Ft",
            "200 sq.yards",
            "2400 சதுரடி",
            "2400 ச.அடி",
            "1 கிரவுண்ட் 300 சதுரடி",
            "1 கிரவுண்டு 300 சதுர அடி",
            "1 கிரௌண்ட் 300 சது. அடி",
            "1 கிரவுண்டும் 300 சதுர அடியும்",
            "2 ஏக்கரும் 5 சென்டும்",
            "2 ஏக்கர் 5 சென்ட்டு",
            "5 ஸெண்ட்",
            "150 சதுர மீ",
            "150 சதுர மீட்டர்",
            "2 maa 30 kuzhi",
            "3 maa and 25 kuzhi",
            "5 ma 20 kuli",
            "1 veli 3 maa 30 kuzhi",
            "2 மா 40 குழி",
            "1 வேலி 3 மா 20 குழி",
        ]:
            with self.subTest(written=written):
                fields, _ = find_details(f"Extent: {written}, land")
                self.assertEqual(fields["extent"], written)
        # The same extent in another unit is not a second one.
        fields, notes = find_details("SCHEDULE\nExtent 200 sq. yards (1800 sq.ft)")
        self.assertEqual(fields["extent"], "200 sq. yards")
        self.assertEqual(notes, [])

    def test_a_part_of_an_extent_is_never_the_extent(self):
        for written in [
            "1 , 350 sq.ft",
            "1, 350 sq.ft",
            "1 350 sq.ft",
            "l,200 sq.ft",
            "one acre 52 cents",
            "two grounds and 400 sq.ft",
            "1200 sq.ft 5 cents",
            "1.10.5 acre 20 cents",
            "1 , 200 சதுர அடி",
        ]:
            with self.subTest(written=written):
                text = f"SCHEDULE\nBar Village, extent {written}\n"
                fields, notes = find_details(text)
                self.assertNotIn("extent", fields)
                self.assertIn(f"extent {written}", notes[-1])
        # These are whole.
        for written in ["Plot No. 7, 600 sq.ft", "Door No. 12, 1200 sq.ft", "S.No. 5/2, 5 cents"]:
            fields, _ = find_details(f"SCHEDULE\n{written}\n")
            self.assertEqual(fields["extent"], written.split(", ")[1])

    def test_figures_that_are_not_the_extent(self):
        for text, extent in [
            ("built up area of 3,400 sq.ft along with car parking of 500 sq.ft", None),
            ("Rs. 4,500 per 1 sq.ft", None),
            ("the total extent of 2,400 sq.ft in all; out of the total extent of 9 cents", "2,400 sq.ft"),
            ("land, out of a total extent of 9,600 sq.ft, 480 sq.ft", "480 sq.ft"),
            ("2,400 sq.ft, of which 1,200 sq.ft is sold", "1,200 sq.ft"),
            ("1.10 acres and 0.75 acre, total 1.85 acres", "1.85 acres"),
        ]:
            with self.subTest(text=text):
                fields, _ = find_details(f"SCHEDULE\n{text}\n")
                self.assertEqual(fields.get("extent"), extent)

    def test_a_schedule_that_was_wrong_is_not_read(self):
        wrong = "Survey No. 9/1, Home Village, extent 900 sq.ft"
        right = "Survey No. 9/7, Other Village, extent 990 sq.ft"
        for word in ("wrong", "incorrect", "original", "earlier"):
            with self.subTest(word=word):
                fields, notes = find_details(
                    f"SCHEDULE OF PROPERTY (as in the {word} deed)\n{wrong}\n"
                    f"CORRECT SCHEDULE OF PROPERTY\n{right}\n"
                )
                self.assertEqual(fields["sno"], "9/7")
                self.assertEqual(fields["village"], "Other")
                self.assertEqual(notes, [])

    def test_every_property_of_a_schedule(self):
        beside = "Bounded on the North by S.No. 7/1, South by S.No. 7/2, West by S.No. 7/3"
        for first, second in [
            ("Item No. 1\nIn", "Item No. 2\nIn"),
            ("Item 1:", "Item 2:"),
            ("1. In", "2. In"),
            ("In", "In"),
        ]:
            with self.subTest(first=first):
                fields, notes = find_details(
                    f"SCHEDULE OF PROPERTY\n{first} Bar Village, Survey No. 45/2, 5 cents\n"
                    f"{beside}\n{second} Foo Village, Survey No. 51/4, 6 cents\n{beside}\n"
                )
                self.assertEqual(fields["sno"], "45/2")
                for words in ["Bar, Foo.", "45/2, 51/4.", "5 cents, 6 cents."]:
                    self.assertIn(words, " ".join(notes))
                self.assertIn("more than one property", notes[0])
        _, notes = find_details(
            "சொத்து விவரம்\nஇனம் 1\nசர்வே எண் 1/2\nவடக்கு: சர்வே எண் 7/1\n"
            "இனம் 2\nசர்வே எண் 3/4\nவடக்கு: சர்வே எண் 7/2\n"
        )
        self.assertIn("1/2, 3/4.", " ".join(notes))
        # The total is the land of all the numbers.
        fields, _ = find_details(
            "SCHEDULE\nS.No. 5/1 - 2 cents\nS.No. 5/2 - 3 cents\nTotal extent 5 cents\n"
        )
        self.assertEqual((fields["sno"], fields["extent"]), ("5/1, 5/2", "5 cents"))

    def look(self, text):
        fields, notes = find_details(f"SCHEDULE\nBar Village, {text}\n")
        return fields, " ".join(notes)

    def test_a_list_of_survey_numbers_is_whole(self):
        for written in [
            "45/2(Part), 45/3(Part)",
            "45/2 part and 45/3 part",
            "45/2 (pt) & 46/1 pt",
            "45/2A & 2B",
            "45/2A, 2B",
            "45/2A, 45/2B, 2C",
            "45/1A, 1B and 1C",
            "45/1A1, 1A2, 1B",
            "45 part and 46 part",
            "45/2, 45/3, and 45/4",
            "45/2A பகுதி, 2B மற்றும் 2C",
            "45/2அ, 45/2ஆ",
        ]:
            for label, end in [
                ("Survey Nos.", ", extent 5 cents"),
                ("சர்வே எண்கள்", ", 5 சென்ட்"),
                ("T.S. No.", "; 5 cents"),
            ]:
                with self.subTest(written=written, label=label):
                    fields, notes = self.look(f"{label} {written}{end}")
                    name = "ts" if label == "T.S. No." else "sno"
                    self.assertEqual((fields[name], notes), (written, ""))
                    self.assertTrue(fields["extent"].startswith("5 "))
        # The last number of a list is not the beginning of the extent.
        fields, _ = self.look("Survey Nos. 12/3A, 3B and 13, 2 acres 5 cents")
        self.assertEqual((fields["sno"], fields["extent"]), ("12/3A, 3B and 13", "2 acres 5 cents"))
        self.assertEqual(self.look("சர்வே எண் 45/2ல் 5 சென்ட்")[0]["sno"], "45/2")

    def test_a_list_that_goes_on_is_always_named(self):
        for text, value, title in [
            ("Survey No. 45/2 or 45/3", ("sno", "45/2"), "Survey No."),
            ("Survey No. 45/2; 45/3", ("sno", "45/2"), "Survey No."),
            ("Survey No. 45/2 + 45/3", ("sno", "45/2"), "Survey No."),
            ("Survey No. 45/2, 12, Main Road", ("sno", "45/2"), "Survey No."),
            ("Survey No. 45/2, 12B, Main Road", ("sno", "45/2"), "Survey No."),
            ("Survey No. 45/2 and others", ("sno", "45/2"), "Survey No."),
            ("Survey No. 45/2A and B", ("sno", "45/2A"), "Survey No."),
            ("Survey No. 45/2A,B", ("sno", "45/2A"), "Survey No."),
            ("S.No. 45/2 (5 cents), 45/3 (6 cents)", ("sno", "45/2"), "Survey No."),
            ("S.No. 45/2 and S.No. 46", ("sno", "45/2"), "Survey No."),
            ("S.No. 45/2, 10 cents and in 45/3, 9 cents", ("sno", "45/2"), "Survey No."),
            ("சர்வே எண் 45/2 அல்லது 45/3", ("sno", "45/2"), "Survey No."),
            ("T.S. No. 12 or 13", ("ts", "12"), "T.S. No."),
            ("Flat Nos. 4 & 5", ("floor", "Flat No. 4"), "flats"),
            ("Flat Nos. G1 and G2", ("floor", "Flat No. G1"), "flats"),
            ("Document No. 5/2011, 6/2011 and 7", ("pr", "5/2011, 6/2011"), "earlier documents"),
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(text)
                self.assertEqual(fields[value[0]], value[1])
                self.assertIn(f"The list of the {title} may go on, so check it.", notes)
        for text in [
            "5 cents",
            "1,200 sq.ft",
            "1 1/2 grounds",
            "0.12.50 hectare",
            "2nd Street",
            "30 feet road",
            "1/2 share in 5 cents",
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(f"Survey No. 45/2, {text}")
                self.assertEqual(fields["sno"], "45/2")
                self.assertNotIn("may go on", notes)
        fields, notes = self.look("Document No. 5/2011 and No. 6/2011")
        self.assertEqual((fields["pr"], notes), ("5/2011, 6/2011", ""))
        self.assertNotIn("sno", self.look("S.No. 45/2(1), 5 cents")[0])

    def test_a_share_of_the_land_is_named(self):
        note = "Only a share of this land is dealt with, so check the extent."
        for text, extent in [
            ("undivided half share in 2400 sq.ft", "2400 sq.ft"),
            ("1/4 share in 88 cents", "88 cents"),
            ("50% share of 88 cents", "88 cents"),
            ("10 cents of land, my undivided 1/3rd share therein", "10 cents"),
            ("10 சென்ட் நிலத்தில் பிரிபடாத 1/2 பாகம்", "10 சென்ட்"),
            ("10 சென்ட் நிலத்தில் மூன்றில் ஒரு பங்கு", "10 சென்ட்"),
            ("10 சென்ட் நிலத்தில் சரிபாதி", "10 சென்ட்"),
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(f"S.No. 5/1, {text}")
                self.assertEqual((fields["sno"], fields["extent"]), ("5/1", extent))
                self.assertIn(note, notes)
        _, notes = find_details(
            "RELEASE DEED\nThe Releasor gives up the undivided 1/4th share.\n"
            "SCHEDULE\nS.No. 5/1, 5 cents\n"
        )
        self.assertEqual(notes, [note])
        for text, extent in [  # the extent is itself the share, or there is none
            ("undivided share of 480 sq.ft out of 9600 sq.ft", "480 sq.ft"),
            ("480 sq.ft undivided share in 9600 sq.ft", "480 sq.ft"),
            ("one-fifth undivided share of 2400 sq.ft, being 480 sq.ft", "480 sq.ft"),
            ("1/20th undivided share measuring 480 sq.ft out of 9600 sq.ft", "480 sq.ft"),
            ("5 cents with a 1/3 share in the common well", "5 cents"),
            ("5 சென்ட், கிணற்றில் 1/4 பங்கு", "5 சென்ட்"),
            ("S.No. 45/2 part of the village, 5 cents", "5 cents"),
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(text)
                self.assertEqual(fields["extent"], extent)
                self.assertNotIn(note, notes)

    def test_unknown_words_beside_a_value_give_a_note(self):
        number, extent = "The words beside the Survey No.", "The words beside the extent"
        for text, note in [
            ("Survey No. 45/2 along with 45/3, 5 cents", number),
            ("Survey No. 45/2 presently 45/7, 5 cents", number),
            ("Survey No. 45 (2A and 2B), 5 cents", number),
            ("Survey No. 45/2 / 45/3, 5 cents", number),
            ("Survey No. 45/2 C, 5 cents", number),
            ("Survey No. 45/2 half portion, 5 cents", number),
            ("Survey No. 45/2 B and 45/2 C, 5 cents", number),
            ("Survey No. 45/2, now sub-divided as 45/2B, 5 cents", number),
            ("Survey No. 45/2 (now 45/2B), 5 cents", number),
            ("Survey No. 45/2A, New Sub-division No. 45/2A4, 5 cents", number),
            ("no part of Survey No. 45/2, 5 cents", number),
            ("சர்வே எண் 45/2 தற்போது 45/2பி, 5 சென்ட்", number),
            ("T.S. No. 45, carved out as 45/3, 5 cents", "The words beside the T.S. No."),
            ("Survey No. 45/2, twice 5 cents", extent),
            ("Survey No. 45/2, 1200 sq.ft each for two plots", extent),
            ("Survey No. 45/2, 5 cents, of which only the northern third is conveyed", extent),
        ]:
            with self.subTest(text=text):
                self.assertIn(note, self.look(text)[1])
        # The note shows the words as they were written.
        self.assertIn("“தற்போது", self.look("சர்வே எண் 45/2 தற்போது 45/2பி")[1])
        self.assertIn("“மேலே”", self.look("சர்வே எண் 45/2, மேலே 5 சென்ட்")[1])
        for text in [
            "land comprised in Survey No. 45/2, to an extent of 5 cents or thereabouts",
            "Survey No. 45/2 of Foo Taluk, Bar District, measuring 5 cents of vacant land",
            "in S.No. 45/2, 45/3 and 46 measuring 5 cents",
            "Survey No. 45/2, Plot No. 3, East to West 40 feet, in all 5 cents, bounded",
            "சர்வே எண் 45/2ல் 5 சென்ட் புஞ்சை நிலம்",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.look(text)[1], "")

    def test_most_right_values_have_no_note_about_their_words(self):
        right = noted = 0
        for text, answer in DEEDS.values():
            fields, notes = find_details(text)
            for name, title in [("sno", "Survey No."), ("ts", "T.S. No."), ("extent", "extent")]:
                if fields.get(name) and name in judge(fields, answer)["right"]:
                    right += 1
                    noted += any(n.startswith((f"The words beside the {title}", f"Check the {title}")) for n in notes)
        self.assertGreater(right, 60)
        self.assertLessEqual(noted, right / 10)

    def test_another_number_of_the_same_land_gives_a_note(self):
        _, notes = self.look("Survey No. 45/2, 5 cents. In the register it stands as 45/2B")
        self.assertIn("Check the Survey No.: “45/2B” is in this file too.", notes)
        self.assertEqual(self.look("Survey No. 45/2, 5 cents. Patta of 45/2 is in hand")[1], "")

    def test_english_letters_written_in_tamil(self):
        for number in ["25/1பி", "25/1ஏ", "25/1பி மற்றும் 25/1சி1", "25/1ஏ, 1பி", "25/1எஃப், 25/1எச்"]:
            with self.subTest(number=number):
                fields, notes = self.look(f"சர்வே எண் {number}, 5 சென்ட்")
                self.assertEqual((fields["sno"], notes), (number, ""))
        self.assertEqual(self.look("சர்வே எண் 25/1ல், 5 சென்ட்")[0]["sno"], "25/1")
        fields, notes = self.look("சர்வே எண் 25/1(பி), 5 சென்ட்")
        self.assertNotIn("sno", fields)
        self.assertIn("The Survey No. is not clear", notes)

    def test_a_sub_division_named_apart(self):
        for text in [
            "Survey No. 45, Sub-division No. 2B, 5 cents",
            "Survey No. 45 Sub Division 2B, 5 cents",
            "\nSurvey No.: 45\nSub-division No.: 2B\nExtent: 5 cents",
            "சர்வே எண் 45, உட்பிரிவு 2B, 5 சென்ட்",
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(text)
                self.assertEqual((fields["sno"], notes), ("45/2B", ""))
        fields, notes = self.look("\nSub-division No.: 2B\nSurvey No.: 45\nExtent: 5 cents")
        self.assertIn("Check the Survey No.: this file also names a sub-division.", notes)
        fields, notes = self.look("New Sub-division No. 45/2A4, 5 cents")
        self.assertNotIn("sno", fields)
        self.assertIn("names a sub-division, but no Survey No. was found", notes)

    def test_a_survey_number_that_was_left_out_is_named(self):
        serial, unclear = "it may be a serial number", "No. is not clear"
        for text, left, why in [
            ("S.No. 503, 5 cents", "S.No. 503", serial),
            ("S.Nos. 503 and 504, 5 cents", "S.Nos. 503 and 504", serial),
            ("S.No. 503 and 504/2, 5 cents", "S.No. 503 and 504/2", serial),
            ("S.No. 45-2A, 5 cents", "S.No. 45-2A", unclear),
            ("S.No. 45/(2A,2B), 5 cents", "S.No. 45/(2A,2B)", unclear),
            ("Survey No. 45/(2A,2B), 5 cents", "Survey No. 45/(2A,2B)", unclear),
            ("T.S. No. 45/(2A,2B), 5 cents", "T.S. No. 45/(2A,2B)", unclear),
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(text)
                self.assertEqual(set(fields) & {"sno", "ts"}, set())
                self.assertEqual(notes.count("was left out"), 1)
                self.assertIn(f"“{left}” was left out, because ", notes)
                self.assertIn(why, notes)
        self.assertEqual(self.look("T.S. No. 45/2, 5 cents")[1], "")

    def test_a_list_can_end_with_a_sub_division(self):
        fields, notes = self.look("Survey No. 120/1, 2, 3 & 5A, 5 cents")
        self.assertEqual((fields["sno"], notes), ("120/1, 2, 3 & 5A", ""))

    def test_more_harmless_words(self):
        for text in [
            "natham Survey No. 45/2, 5 cents",
            "grama natham Survey No. 45/2, 5 cents",
            "gramanatham Survey No. 45/2, 5 cents",
            "Survey No. 45/2, to the extent of 5 cents",
            "க. சர்வே எண் 45/2, 5 சென்ட்",
            "ரீ. சர்வே எண் 45/2, 5 சென்ட்",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.look(text)[1], "")

    def test_an_extent_in_two_units(self):
        for text in [
            "2400 sq.ft or 223 sq. mtrs.",
            "2400 sq.ft (1 ground)",
            "1 ground 600 sq.ft (3000 sq.ft)",
            "2400 sq.ft or 2400 square feet",
            "2400 sq.ft or 218 sq.m",
            "5½ cents (2396 sq.ft)",
            "2 acres 40 cents = 0.97.1 hectares",
            "0.36.5 hectares (acre 0.90)",
            "Acre 1 and 25 cents or 0.50.6 hectares",
            "Hectare 1.21 or Acre 2.99",
            "2400 சதுர அடி அதாவது 223 சதுர மீட்டர்",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.look(f"Survey No. 45/2, {text}")[1], "")
        for text in ["2400 sq.ft or 323 sq. mtrs.", "2 acres 40 cents = 0.79.1 hectares", "2400 sq.ft or 233 sq.m", "2400 sq.ft or 2380 sq.ft", "5 cents or 9 kuzhi"]:
            with self.subTest(text=text):
                notes = self.look(f"Survey No. 45/2, {text}")[1]
                self.assertIn("The extent is there twice and the figures may not agree", notes)

    def test_a_house_with_several_floors(self):
        both = "More than one floor in this file, so check it: "
        total = "More than one built-up area in this file, so check the total: "
        for text, floor, built, notes in [
            (
                "built up area 950 sq.ft. in Ground Floor and 950 sq.ft. in First Floor",
                "Ground Floor, First Floor", "950 sq.ft", [total + "950 sq.ft, 950 sq.ft.", both],
            ),
            (
                "ground floor 600 sq.ft. and first floor 600 sq.ft.",
                "ground floor, first floor", "600 sq.ft", [total + "600 sq.ft, 600 sq.ft.", both],
            ),
            (
                "built up area 950 sq.ft. in Ground Floor and 800 sq.ft. in First Floor",
                "Ground Floor, First Floor", "950 sq.ft", [total + "950 sq.ft, 800 sq.ft.", both],
            ),
            # The total that the deed names itself.
            (
                "ground floor 950 sq.ft., first floor 800 sq.ft., total 1750 sq.ft.",
                "ground floor, first floor", "1750 sq.ft", [both],
            ),
            ("Ground + First Floor, built up area 1750 sq.ft", "Ground + First Floor", "1750 sq.ft", [both]),
            ("a G+1 building, built up area 1750 sq.ft", "G+1", "1750 sq.ft", [both]),
            ("stilt + 2 floors, built up area 1750 sq.ft", "stilt + 2 floors", "1750 sq.ft", [both]),
            (
                "தரைத்தளம் 600 சதுர அடி, முதல் தளம் 600 சதுர அடி",
                "தரைத்தளம், முதல் தளம்", "600 சதுர அடி", [total + "600 சதுர அடி, 600 சதுர அடி.", both],
            ),
        ]:
            with self.subTest(text=text):
                fields, found = self.look(f"Survey No. 45/2, 5 cents, {text}")
                self.assertEqual((fields["floor"], fields["built"], fields["extent"]), (floor, built, "5 cents"))
                for note in notes:
                    self.assertIn(note, found)
                self.assertEqual("built-up area in this file" in found, total in "".join(notes))

    def test_the_floor_of_a_flat_and_not_of_its_building(self):
        for text in [
            "Flat No. 5 in the second floor of a ground + 3 floors building",
            "Flat No. 5 in the second floor of the building with stilt + 3 floors",
            "Flat No. 5, second floor, with a car park in the stilt floor",
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(text)
                self.assertEqual((fields["floor"], notes), ("Flat No. 5, second floor", ""))
        self.assertEqual(self.look("தரைத்தள கட்டிடம் 600 சதுர அடி")[0]["floor"], "தரைத்தளம்")
        self.assertEqual(self.look("shop in the lower ground floor")[0]["floor"], "lower ground floor")

    def test_the_whole_name_of_a_village(self):
        for name in ["Thaiyur 'A'", "Thaiyur ‘A’", 'Thaiyur "A"', "Thaiyur “A”", "Thaiyur-A", "Thaiyur A", "Keezh-Mathur"]:
            with self.subTest(name=name):
                fields, notes = find_details(f"SCHEDULE\n{name} Village, Survey No. 45/2, 5 cents\n")
                self.assertEqual((fields["village"], notes), (name, []))
        for name in ["தையூர் 'அ'", "மேல் மாத்தூர்"]:
            fields, notes = find_details(f"SCHEDULE\n{name} கிராமம், சர்வே எண் 45/2, 5 சென்ட்\n")
            self.assertEqual((fields["village"], notes), (name, []))
        fields, _ = find_details("SCHEDULE\nMallur Revenue Village, Survey No. 45/2\n")
        self.assertEqual(fields["village"], "Mallur")

    def test_more_wording_for_deeds_streets_and_town_surveys(self):
        for text in [
            "2007-ம் ஆண்டு 1290-ம் எண்ணாக பதிவு",
            "1290/2007 எண்ணாக பதிவு",
            "1290/2007 எண் கிரைய ஆவணப்படி",
            "Document No. 1290 for the year 2007",
        ]:
            with self.subTest(text=text):
                self.assertEqual(find_details(text)[0]["pr"], "1290/2007")
        for label in ["டி.எஸ்.எண்", "T.S.எண்", "நகரளவை எண்", "Town S.No."]:
            with self.subTest(label=label):
                fields, notes = self.look(f"{label} 45/2, 5 cents")
                self.assertEqual((fields["ts"], fields.get("sno"), notes), ("45/2", None, ""))
        for text, street in [
            ("2வது குறுக்குத் தெரு", "2வது குறுக்குத் தெரு"),
            ("2-வது தெரு", "2-வது தெரு"),
            ("மேட்டுத் தெருவில்", "மேட்டுத் தெரு"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.look(f"{text}, 5 cents")[0]["street"], street)
        self.assertEqual(self.look("காந்தி நகரில், 5 cents")[0]["street2"], "காந்தி நகர்")

    def test_what_was_not_read_is_named(self):
        """Every field: its own word stands in the text beside something else than the value."""
        left = "was left empty, but this file has"
        for text, notes in [
            ("land in A Village", [f"The village {left} “A Village”"]),
            ("land in Oy Village", [f"The village {left} “Oy Village”"]),
            ("mallur village, 5 cents", [f"The village {left} “mallur village”"]),
            ("village of Mallur", [f"The village {left} “village of Mallur”"]),
            ("land at Mallur. The said village", [f"The village {left} “land at Mallur. The said village”"]),
            ("Mallur Gramam", [f"The village {left} “Mallur Gramam”"]),
            ("Pudur alias Mallur Village", ["Check the village: “Pudur alias Mallur Village”"]),
            ("இராஜ மங்கலம் கிராமம்", ["Check the village: “இராஜ மங்கலம் கிராமம்”"]),
            ("Foo Village, 2nd Cross, 5 cents", [f"The street {left} “2nd Cross”"]),
            ("Foo Village, Kamaraj Veethi", [f"The street {left} “Kamaraj Veethi”"]),
            ("Foo Village, 3rd Main, 2nd Cross Street", ["Check the street: “3rd Main”"]),
            ("Foo Village, அண்ணா காலனி", [f"The area name {left} “அண்ணா காலனி”"]),
            ("Foo Village, TS 45/2", [f"The T.S. No. {left} “TS 45/2”"]),
            ("Foo Village, survey number being 45/2", [f"The Survey No. {left} “survey number being 45/2”"]),
            ("Foo Village, a two storeyed house", [f"The floor {left} “two storeyed”"]),
            ("Foo Village, Flat No. 12 on III floor", ["Check the floor: “No. 12 on III floor”"]),
            ("Foo Village, Flat B-304, third floor", ["Check the flat: “Flat B-304”"]),
            ("Foo Village, 1800 sq.ft, two floors of 820 sq.ft each", ["built-up area was left", "The floor was left"]),
            ("Foo Village, built up area 850 sq.ft excluding balcony", ["beside the built-up area"]),
            ("Foo Village\nHad by Doc. No. 1290/07", [f"The earlier document {left} “Doc. No. 1290/07”"]),
            ("Foo Village\nRegistered in Book 1 as No. 1290 of 2007", ["earlier document was left"]),
            ("Foo Village\n1290-ம் எண், 2007-ம் ஆண்டு கிரயப் பத்திரம்", ["earlier document was left"]),
            ("Foo Village\nDoc No. 1290/2007 and settlement deed 55/2010", ["Check the earlier document: “55/2010”"]),
        ]:
            with self.subTest(text=text):
                found = " ".join(find_details(f"SCHEDULE\n{text}\n")[1])
                for note in notes:
                    self.assertIn(note, found)
        _, notes = find_details("DEED OF FAMILY ARRANGEMENT No. 5\nmade at Foo")
        self.assertIn("The nature of the document was left empty", " ".join(notes))
        fields, notes = find_details("SALE DEED\nThis lease deed is made on 1-1-2026")
        self.assertEqual(fields["nature"], "Sale")
        self.assertIn("Check the nature of the document: “this lease deed", " ".join(notes).replace("This", "this"))

    def test_right_values_mostly_have_no_note(self):
        """All fields together. A note on everything would mean nothing."""
        titles = {"nature": "nature of", "pr": "earlier document", "village": "village", "street": " street"}
        titles |= {"street2": "area name", "ts": "T.S. No.", "built": "built-up", "floor": "floor"}
        right = noted = 0
        for text, answer in DEEDS.values():
            fields, notes = find_details(text)
            for name in judge(fields, answer)["right"]:
                if name in titles and fields.get(name):
                    right += 1
                    noted += any(titles[name] in re.sub("“.*?”", "", n) for n in notes)
        self.assertGreater(right, 140)
        self.assertLessEqual(noted, right / 10)

    def test_more_ways_to_name_a_share(self):
        for text in [
            "1/3 of 5 cents",
            "one half of 5 cents",
            "undivided half of 5 cents",
            "eastern half of 5 cents",
            "5 cents, half portion",
            "5 cents, common 1/2 portion",
            "5 சென்டில் பொதுவில் 1/2",
            "1/4th undivided share, 5 cents",
            "\nShare conveyed: one third\nExtent: 5 cents",
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(f"Survey No. 45/2, {text}")
                self.assertEqual(fields["sno"], "45/2")
                self.assertIn("Only a share of this land is dealt with", notes)

    def test_a_power_of_attorney_is_no_earlier_title(self):
        power = "Left out, because it seems to be a power of attorney and no title: 77/2024."
        for text, earlier in [
            ("by the agent under General Power of Attorney Document No. 77/2024", ""),
            ("by the agent under Doc. No. 77/2024 (General Power of Attorney)", ""),
            ("under sale deed Document No. 12/2001, by power Document No. 77/2024", "12/2001"),
            ("பொது அதிகார ஆவண எண் 77/2024 மூலம்", ""),
            ("2024 ஆம் ஆண்டு 77 ஆம் எண் அதிகார பத்திரம் மூலம்", ""),
        ]:
            with self.subTest(text=text):
                fields, notes = find_details(f"SALE DEED\nSold {text}.")
                self.assertEqual(fields.get("pr", ""), earlier)
                self.assertIn(power, notes)
        # The deed that ends the power is about that document.
        fields, notes = find_details("DEED OF CANCELLATION OF POWER OF ATTORNEY\nThe power, Document No. 77/2024, ends.")
        self.assertEqual((fields["pr"], notes), ("77/2024", []))

    def test_what_is_left_after_a_part_was_sold(self):
        for text, extent in [
            ("50 cents of which 10 cents were already sold", "50 cents"),
            ("50 cents, already sold 10 cents and the balance 40 cents", "40 cents"),
            ("40 cents, after 15 cents gifted to the Panchayat, the balance 25 cents", "25 cents"),
            ("3600 sq.ft, already gifted 1200 sq.ft, the remaining 2400 sq.ft", "2400 sq.ft"),
            ("20 cents, the remaining 30 cents are retained by the Vendor", "20 cents"),
            ("5 cents with a right in the 200 sq.ft passage", "5 cents"),
            ("50 சென்டில் ஏற்கனவே விற்ற 20 சென்ட் போக மீதி 30 சென்ட்", "30 சென்ட்"),
        ]:
            with self.subTest(text=text):
                fields, notes = self.look(text)
                self.assertEqual(fields["extent"], extent)
                self.assertIn("More than one extent", notes)

    def test_an_old_survey_number_beside_a_town_survey_number(self):
        fields, notes = self.look("T.S. No. 77, Old Survey No. 5/1")
        self.assertEqual((fields["ts"], fields["sno"], notes), ("77", "5/1", ""))
        self.assertIn("Only an old", self.look("Old Survey No. 5/1")[1])

    def test_other_ways_to_name_an_earlier_deed(self):
        for text in [
            "Sale Deed No. 3902/2016",
            "Partition Deed No. 3902/2016",
            "document 3902 of 2016",
            "3902/2016 ஆவண எண்",
            "2016 ஆம் ஆண்டு 3902 ஆம் எண்",
        ]:
            self.assertEqual(find_details(text)[0].get("pr"), "3902/2016", text)

    def test_the_title_decides_what_kind_of_deed_it_is(self):
        for title, nature in [
            ("RECTIFICATION DEED", "Rectification"),
            ("DEED OF CANCELLATION OF SALE DEED", "Cancellation"),
            ("AGREEMENT FOR SALE", "Agreement for Sale"),
            ("SALE AGREEMENT", "Agreement for Sale"),
            ("GENERAL POWER OF ATTORNEY", "Power of Attorney"),
            ("DEED OF TRUST", "Deed Of Trust"),
            ("கிரய ரத்துப் பத்திரம்", "Cancellation"),
            ("கிரையப் பத்திரம்", "Sale"),
            ("பிழைத்திருத்தப் பத்திரம்", "Rectification"),
        ]:
            with self.subTest(title=title):
                fields, _ = find_details(f"{title}\nBy this sale deed No. 4 it was sold.")
                self.assertEqual(fields["nature"], nature)
        self.assertEqual(find_details("By this sale deed it was sold.")[0], {})

    def test_several_values_are_all_named(self):
        fields, notes = find_details(
            "SCHEDULE\nOld Survey No. 10, New Survey No. 10/2B, Survey Nos. 12/1 to 12/5,\n"
            "First Village, extent 5 cents, and Second Village, extent 6 cents"
        )
        self.assertEqual(fields["sno"], "10/2B")
        for words in ["10/2B, 12/1 to 12/5, 10.", "First, Second.", "5 cents, 6 cents."]:
            self.assertIn(words, " ".join(notes))
        _, notes = find_details("SCHEDULE\nOld Survey No. 10")
        self.assertIn("Only an old Survey No.", notes[0])
        _, notes = find_details("SCHEDULE\nSurvey No. 45, 46, 47")
        self.assertIn("may go on", notes[0])
        fields, _ = find_details("Doc. Nos. 12, 13 and 14 of 2010, Document No. 5/2011")
        self.assertEqual(fields["pr"], "12/2010, 13/2010, 14/2010, 5/2011")

    def test_what_was_found_without_a_schedule_is_marked(self):
        fields, notes = find_details("SALE DEED\nSurvey No. 45/2, Samplevakkam Village")
        self.assertEqual(fields["village"], "Samplevakkam")
        self.assertIn("No schedule of property was found.", notes[0])


class TurnedPageTests(SimpleTestCase):
    def test_a_page_in_any_direction(self):
        for turn in (90, 180, 270):
            with self.subTest(turn=turn):
                page = saved(picture().rotate(turn, expand=True), "PNG")
                text, notes = read_text("a.png", page)
                fields, _ = find_details(text)
                self.assertEqual({k: fields.get(k) for k in EXPECTED}, EXPECTED)
                self.assertNotIn("hardly", " ".join(notes))

    def test_a_page_that_cannot_be_read_says_so(self):
        dots = Image.effect_noise((600, 200), 200).convert("RGB")
        dots.paste(picture().resize((300, 180)).resize((600, 200)).rotate(20))
        with patch.object(reader, "CLEAR", 1.1):
            _, notes = read_text("a.png", saved(dots, "PNG"))
        self.assertIn("could hardly be read", " ".join(notes))


class QueueTests(SimpleTestCase):
    """One file at a time, and nobody waits for all the files of another office."""

    def setUp(self):
        for name in ("_waiting", "_last"):
            change = patch.object(reader, name, {})
            change.start()
            self.addCleanup(change.stop)

    def ask(self, *who):
        """Whether it was this person's turn. The file is then being read."""
        try:
            reader._my_turn(who)
        except reader.Busy:
            return False
        return True

    def test_the_offices_take_turns(self):
        self.assertTrue(self.ask("A", 1))
        self.assertFalse(self.ask("A", 2))
        self.assertFalse(self.ask("B", 3))
        reader._lock.release()
        self.assertFalse(self.ask("A", 1))  # has just had a turn
        self.assertFalse(self.ask("A", 2))  # so has the office
        self.assertTrue(self.ask("B", 3))
        reader._lock.release()
        self.assertFalse(self.ask("A", 1))
        self.assertTrue(self.ask("A", 2))
        reader._lock.release()
        self.assertTrue(self.ask("A", 1))
        reader._lock.release()

    def test_nobody_waits_for_someone_who_has_gone(self):
        self.assertTrue(self.ask("A", 1))
        self.assertFalse(self.ask("B", 3))
        reader._lock.release()
        self.assertFalse(self.ask("A", 1))
        first, asked = reader._waiting["B", 3]
        reader._waiting["B", 3] = first, asked - reader.STILL_WAITING - 1
        self.assertTrue(self.ask("A", 1))
        reader._lock.release()


class PagesTests(SimpleTestCase):
    """Many pages in one file. The words themselves are not looked at here."""

    def setUp(self):
        change = patch.object(reader, "_recognise", lambda image: f"w{image.width}")
        change.start()
        self.addCleanup(change.stop)

    def test_every_page_of_a_tiff(self):
        text, notes = read_text("a.tif", tiff([30, 31, 32]))
        self.assertEqual(text, "w30\nw31\nw32")
        self.assertNotIn("Only the first", " ".join(notes))

    def test_only_so_many_pages(self):
        with patch.object(reader, "MAX_PAGES", 2):
            for name, data in [("a.tif", tiff([30, 31, 32])), ("a.pdf", text_pdf(3))]:
                text, notes = read_text(name, data)
                rest = " Upload the rest as another file."
                self.assertIn("Only the first 2 pages were read." + rest, notes)
                self.assertNotIn("w32", text)
                self.assertLessEqual(text.count("DEED"), 2)
            for name, data in [("a.tif", tiff([30, 31])), ("a.pdf", text_pdf(2))]:
                self.assertNotIn("Only the first", " ".join(read_text(name, data)[1]))

    def test_only_so_much_time(self):
        with patch.object(reader, "MAX_SECONDS", -1):
            for name, data in [("a.tif", tiff([30, 31])), ("a.pdf", text_pdf(2))]:
                _, notes = read_text(name, data)
                rest = " Upload the rest as another file."
                self.assertIn("Only the first page was read." + rest, notes)

    def test_a_later_page_with_too_many_pixels(self):
        with (
            patch.object(reader, "MAX_PIXELS", 700),
            self.assertRaisesMessage(ReadError, "too large"),
        ):
            read_text("a.tif", tiff([30, 40]))

    def test_the_second_picture_of_a_phone_photo_is_left_out(self):
        first, second = Image.new("RGB", (30, 20)), Image.new("RGB", (15, 10))
        out = BytesIO()
        first.save(out, "MPO", save_all=True, append_images=[second])
        self.assertEqual(read_text("a.jpg", out.getvalue())[0], "w30")

    def test_other_kinds_of_picture_are_refused(self):
        # The library would start another program for some kinds, whatever the name says.
        with self.assertRaisesMessage(ReadError, "could not be read"):
            read_text("a.png", saved(Image.new("L", (30, 20)), "GIF"))


class WordTests(SimpleTestCase):
    def test_the_text_of_tables_tabs_and_breaks(self):
        document, out = Document(), BytesIO()
        document.add_heading("DEED OF GIFT", 1)
        tabs = document.add_paragraph("TP No.\tTP/100000003/2026\nnext line")
        tabs.paragraph_format.tab_stops.add_tab_stop(1000000)  # is not itself a tab
        document.add_paragraph()
        table = document.add_table(rows=3, cols=3)
        table.cell(0, 0).text = "Village"
        table.cell(0, 1).text = " Samplevakkam "
        table.cell(1, 1).text = "two\nlines"
        table.cell(1, 1).add_paragraph("and more")
        table.cell(1, 2).add_paragraph("after an empty line")
        table.cell(2, 0).merge(table.cell(2, 1)).text = "wide"
        document.add_page_break()
        document.add_paragraph("மாதிரி தெரு")
        document.save(out)
        self.assertEqual(
            read_text("a.docx", out.getvalue())[0],
            "DEED OF GIFT\nTP No.\tTP/100000003/2026\nnext line\n\n"
            "Village\tSamplevakkam\t\n\ttwo\nlines\nand more\tafter an empty line\n"
            "wide\t\n\nமாதிரி தெரு",
        )

    def added(self, xml):
        xml = xml.replace("[", "<w:r><w:t>").replace("]", "</w:t></w:r>")
        text, _ = read_text("a.docx", word_with(xml))
        return text.removeprefix("\n".join(LINES)).strip()

    def test_the_text_as_it_reads_after_corrections(self):
        moved = "<w:moveFrom>[old place]</w:moveFrom>"
        deleted = "<w:del><w:r><w:delText>999</w:delText></w:r></w:del>"
        text = self.added(f"<w:p>[Extent ]<w:ins>[1,200]</w:ins>{deleted}{moved}</w:p>")
        self.assertEqual(text, "Extent 1,200")

    def test_form_fields_and_tables_in_tables(self):
        inner = "<w:tbl><w:tr><w:tc><w:p>[a]</w:p></w:tc><w:tc><w:p/></w:tc></w:tr></w:tbl>"
        text = self.added(
            "<w:sdt><w:sdtContent><w:p>[field]</w:p></w:sdtContent></w:sdt>"
            f"<w:tbl><w:tr><w:tc>{inner}<w:p/></w:tc><w:tc><w:p>[b]</w:p></w:tc></w:tr>"
            "</w:tbl>"
        )
        self.assertEqual(text, "field\na\tb")

    def test_text_boxes_are_left_out(self):
        box = "<w:r><w:pict><w:txbxContent><w:p>[box]</w:p></w:txbxContent></w:pict></w:r>"
        self.assertEqual(self.added(f"<w:p>[before ]{box}[after]</w:p>"), "before after")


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
        text, _, fields = reader.read("scan.png", image)
        self.check(text)
        self.assertEqual(fields["village"], TAMIL_EXPECTED["village"])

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
        for _ in range(2):
            text, notes = read_text("a.png", saved(picture(), "PNG"))
            self.assertIn("SALE", text)
            self.assertIn("not installed", notes[-1])
        self.assertEqual(self.tries, 1)  # not a slow download for every scan

    def test_only_the_command_downloads(self):
        from rapidocr.utils.download_file import DownloadFile, DownloadFileInput

        reader.load_engines()
        with tempfile.TemporaryDirectory() as folder, patch("requests.get") as asked:
            wanted = DownloadFileInput(
                "https://reader.example.in/x", Path(folder) / "x", logging.getLogger()
            )
            with self.assertRaisesMessage(Exception, "manage.py get_reader"):
                DownloadFile.run(wanted)
        asked.assert_not_called()
        with patch.object(reader, "load_engines", return_value={"tamil": 1}) as load:
            call_command("get_reader", stdout=StringIO())
        load.assert_called_once_with(download=True)

    def test_the_command_does_not_claim_success(self):
        with self.assertRaisesMessage(CommandError, "OSError: no internet"):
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

    def test_a_busy_reader_says_so_at_once(self):
        """The page then sends the file again by itself."""
        self.sign_in("staff")
        start = time.monotonic()
        with reader._lock, self.assertNoLogs("django.request", "ERROR"):
            answer = self.upload()
        self.assertContains(answer, "Another file", status_code=429)
        self.assertLess(time.monotonic() - start, 1)
        self.assertEqual(self.upload().status_code, 200)

    def test_a_page_opened_by_another_login_is_refused(self):
        self.sign_in("staff")
        with patch.object(reader, "read") as read:
            answer = self.client.post(
                reverse("sheet_read"),
                {"file": SimpleUploadedFile("a.txt", b"x")},
                headers={"X-Sheet-User": "0"},
            )
        self.assertContains(answer, "Someone else has signed in", status_code=403)
        read.assert_not_called()

    def test_no_transaction_is_open_while_a_file_is_read(self):
        self.sign_in("staff")
        self.assertTrue(connection.settings_dict["ATOMIC_REQUESTS"])
        outside, inside = len(connection.savepoint_ids), []

        def read(*_):
            inside.append(len(connection.savepoint_ids))
            return "", [], {}

        with patch.object(reader, "read", read):
            self.upload()
        self.assertEqual(inside, [outside])

    def test_a_file_that_is_too_large_is_not_even_opened(self):
        self.sign_in("staff")
        with patch.object(reader, "MAX_BYTES", 5), patch.object(reader, "read") as r:
            answer = self.upload("a.txt", b"123456")
        self.assertContains(answer, "larger than 15 MB", status_code=400)
        r.assert_not_called()


# Texts that made a pattern slow, or could. Each is repeated up to the longest length.
SLOW = [
    *["1", "1,", "1.1", "1/", "A", "a", "A'", "அ", "ட", "\n", " \t", "-", ","],
    *["Survey No 1,", "T.S. No. 1 & ", "RFL/ a", "TP/ 1", "A Village ", "1st ", "A. "],
    *["Acre 1 ", "Ac. 1-", "Item 1 ", "1. ", "1 , ", "ஏக்கர் 1 சென்ட் ", "Hec. 0.1.", "l,"],
    *["\nA Village ", "2016 ஆம் ஆண்டு 1", "one and "],
    *["North by ", "bounded ", "SCHEDULE\n", "1 ground ", "A Street ", "க்கு ", "Old "],
    *["SCHEDULE: a.\nWest : b\n\n", "Doc No 1/2010, 1/2010 and ", "A. SALE DEED ", "- 1 "],
    *["கட்டி 1 ஏக்கர் ", "built up 1,", "அ, ", "அ\n", "S.No. 1/a", "Doc No 1 of ", '" '],
    *["1/2A part, ", "Survey No 1/2A, 2B", ", 2B", " part", "1/2 undivided ", "undivided common "],
    *["sell 1/2 ", "1/2 share in ", "already ", "balance ", "1 cent sold ", "Flat No 1, ", "மா 1 "],
    *["பிரிபடாத ", "1 cent and 1/2", "less 1 cent gifted "],
    *["Survey No. 1 the ", "A a ", "the A ", "Survey No. 1 sub division ", "1/2 / ", "power "],
    *["1 cent the ", "share a ", "Power Doc No 1/2010 ", "the ", "அ மற்றும் "],
    *["S.No 1, ", "S.No 1 and ", "1 sq.ft or ", "1 acre = "],
    *["A b Village ", "a village ", "G + 1 ", "first ", "first floor and ", "floor ", "Flat 1 ", "deed 1/2010 "],
    *["தரை தளம் ", "2010 ஆம் ஆண்டு ", "மெல் ", "A-", "A alias "],
]
STARTS = ["S.No.", "Registered No", "சர்வே எண்", "சொத்து விவரம்\n", "கட்ட"]
SLOW_AFTER = [" ", "\n", "1,"]


class HostileFileTests(SimpleTestCase):
    """One bad file must not stop the server for everyone."""

    def test_no_text_is_slow_to_search(self):
        n = reader.MAX_TEXT
        texts = [(t * n)[:n] for t in SLOW]
        texts += [(s + t * n)[: n - 9] + " 1 sq.ft" for s in STARTS for t in SLOW_AFTER]
        texts += [((s + " " * 300) * n)[:n] for s in STARTS]
        code = (
            "import json, sys, time\n"
            "from offices.reader import find_details\n"
            "for text in json.load(sys.stdin):\n"
            "    print(ascii(text[:20]), end=' ', flush=True)\n"
            "    for part in (text[: len(text) // 2], text):\n"
            "        start = time.process_time()\n"
            "        find_details(part)\n"
            "        took = time.process_time() - start\n"
            "        if took * 8 < 5:\n"
            "            break\n"
            "    print(round(took, 1), flush=True)\n"
        )
        # The time of the processor, because other programs can keep this computer busy. Half
        # a text comes first: when even 8 times as long is quick, the whole is not needed.
        # In a process of its own, because a slow pattern cannot be interrupted here.
        try:
            done = subprocess.run(
                [sys.executable, "-c", code],
                cwd=settings.BASE_DIR,
                input=json.dumps(texts).encode(),
                capture_output=True,
                timeout=240,  # for all of them, also on a busy computer
            )
        except subprocess.TimeoutExpired as error:
            self.fail(f"Too slow: {error.stdout.decode().splitlines()[-1]}")
        times = done.stdout.decode().splitlines()
        self.assertEqual(len(times), len(texts), done.stderr)
        for line in times:
            self.assertLess(float(line.split()[-1]), 5, line)

    def test_a_long_text_is_cut_and_says_so(self):
        with patch.object(reader, "MAX_TEXT", 5):
            text, notes = read_text("a.txt", b"123456")
            self.assertEqual(text, "12345")
            self.assertIn("Only the first part was read.", notes[0])
            self.assertEqual(read_text("a.txt", b"12345")[1], [])

    def test_a_file_that_is_too_large(self):
        with patch.object(reader, "MAX_BYTES", 5):
            self.assertEqual(read_text("a.txt", b"12345")[0], "12345")
            with self.assertRaisesMessage(ReadError, "larger than 15 MB"):
                read_text("a.txt", b"123456")

    def test_a_word_file_that_unpacks_to_very_much(self):
        # About as much as is allowed, and it was the slowest kind.
        data = word_with("<w:p/>" * 1_700_000)
        start = time.monotonic()
        self.assertEqual(read_text("a.docx", data)[0], "\n".join(LINES))
        self.assertLess(time.monotonic() - start, 15)
        with self.assertRaisesMessage(ReadError, "too large"):
            read_text("a.docx", word_with("<w:p/>" * 1_800_000))

    def test_the_other_parts_of_a_word_file_are_not_unpacked(self):
        data = word_with(" " * 80_000_000, "word/styles.xml")
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        self.assertEqual(read_text("a.docx", data)[0], "\n".join(LINES))
        self.assertLess(tracemalloc.get_traced_memory()[1], 10_000_000)

    def test_a_word_file_that_hides_its_size(self):
        entity = word_with("<w:p><w:r><w:t>&a;</w:t></w:r></w:p>")
        out = BytesIO()
        with (
            zipfile.ZipFile(BytesIO(entity)) as old,
            zipfile.ZipFile(out, "w") as new,
        ):
            xml = old.read("word/document.xml").replace(
                b"<w:document", b'<!DOCTYPE w [<!ENTITY a "aaaa">]><w:document', 1
            )
            new.writestr("word/document.xml", xml)
        for data in [out.getvalue(), word_with("", kind=zipfile.ZIP_BZIP2)]:
            with self.assertRaisesMessage(ReadError, "This Word file could not"):
                read_text("a.docx", data)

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
        with reader._lock, self.assertRaisesMessage(reader.Busy, "Another file"):
            reader.read("a.txt", b"x")
        self.assertEqual(reader.read("a.txt", b"x")[0], "x")  # and it is free again


# Shows the picture of a page for ever, as far as anybody can tell.
ENDLESS = "0 0 1 rg " + "0 0 m 600 0 l 600 700 l 0 0 l f " * 300_000


class ProcessTests(SimpleTestCase):
    """Each document is read by a program of its own, which can be stopped."""

    def setUp(self):
        self.started = []
        start = subprocess.Popen

        def remember(*args, **kwargs):
            self.started.append(start(*args, **kwargs))
            self.sent = args[0], kwargs
            return self.started[-1]

        change = patch.object(subprocess, "Popen", remember)
        change.start()
        self.addCleanup(change.stop)

    def refused(self, words, name, data):
        with self.assertRaisesMessage(ReadError, words):
            reader.read(name, data)
        self.assertIsNotNone(self.started[-1].returncode)  # it has ended
        self.assertEqual(reader.read("a.txt", b"x")[0], "x")  # the next one is read

    def test_it_is_stopped_when_it_takes_too_long(self):
        start = time.monotonic()
        with patch.object(reader, "KILL_SECONDS", 1):
            with self.assertRaisesMessage(ReadError, "took too long"):
                reader.read("a.pdf", pdf(ENDLESS))
        self.assertLess(time.monotonic() - start, 10)
        self.assertIsNotNone(self.started[-1].returncode)
        self.assertEqual(reader.read("a.txt", b"x")[0], "x")

    @skipUnless(sys.platform == "linux", "Windows has no such limit")
    def test_it_cannot_use_up_the_memory(self):
        with patch.object(reader, "MAX_MEMORY", 100_000_000):
            with self.assertLogs("offices.reader", "WARNING") as log:
                self.refused("too large", "a.pdf", pdf(ENDLESS))
        self.assertNotIn("a.pdf", str(log.output))

    def test_it_ends_when_nobody_waits_for_it(self):
        waiting = subprocess.Popen(
            [sys.executable, "-P", reader.__file__, ".txt", "1", "1000000000", "0"],
            stdin=subprocess.PIPE,  # and it never gets its document
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(waiting.stdin.close)
        self.assertNotEqual(waiting.wait(timeout=20), 0)

    def test_it_starts_from_any_folder(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder):
            Path(folder, "offices.py").write_text("raise SystemExit(1)")
            self.assertEqual(reader.read("a.txt", b"x")[0], "x")

    def test_it_gets_no_name_no_text_and_no_password(self):
        with patch.dict(os.environ, APP_DB_PASSWORD="hidden"):
            reader.read("Private name.txt", b"Private text")
        command, more = self.sent
        self.assertNotIn("Private", str(command))
        self.assertNotIn("APP_DB_PASSWORD", more["env"])
        self.assertIn("PATH", more["env"])

    def test_a_missing_tamil_reader_is_not_looked_for_each_time(self):
        said = {"error": "", "text": "x", "notes": [], "fields": {}, "problem": "no way"}
        done = subprocess.CompletedProcess([], 0, json.dumps(said).encode())
        with (
            patch.object(reader, "_retry_at", 0),
            patch.object(subprocess, "run", return_value=done) as run,
        ):
            with self.assertLogs("offices.reader", "WARNING") as log:
                reader.read("a.png", b"x")
            reader.read("a.png", b"x")
        self.assertIn("no way", log.output[0])
        self.assertEqual([call.args[0][-1] for call in run.call_args_list], ["1", "0"])
