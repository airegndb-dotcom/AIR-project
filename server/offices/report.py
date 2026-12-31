"""Word report of a saved calculation. It prints stored figures and calculates none."""

import re
from io import BytesIO

from django.utils import timezone
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from .forms import to_know
from .lease import explain, inr, inr_rate, quantity

CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def add_field(paragraph, code):
    """A number that Word fills in, like the page number."""
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), code)
    field.append(paragraph.add_run("1")._r)
    paragraph._p.append(field)


def add_table(doc, head, rows, widths, bold_rows=()):
    table = doc.add_table(rows=1, cols=len(head), style="Light Grid Accent 1")
    table.autofit = False
    for column, width in zip(table.columns, widths, strict=True):
        column.width = Cm(width)
    repeat = OxmlElement("w:tblHeader")  # head row again on each new page
    table.rows[0]._tr.get_or_add_trPr().append(repeat)
    short = len(rows) < 13  # as in the sheet's reports: on one page, with its heading
    for index, values in enumerate([head, *rows]):
        row = table.rows[0] if index == 0 else table.add_row()
        row._tr.get_or_add_trPr().insert(0, OxmlElement("w:cantSplit"))
        cells = row.cells
        # A long table keeps its first rows with the heading, and its total with the rows.
        together = short or index < 3 or index > len(rows) - 3
        for column, (cell, value) in enumerate(zip(cells, values, strict=True)):
            cell.width = Cm(widths[column])
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(2)
            paragraph.paragraph_format.keep_with_next = together and index < len(rows)
            run = paragraph.add_run(str(value))
            run.font.size = Pt(9)
            run.bold = index == 0 or (index - 1) in bold_rows
            if column:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def when(moment):
    return timezone.localtime(moment).strftime("%d-%m-%Y %H:%M")


def printable(value):
    """Word files cannot hold control characters, and one would stop the report."""
    return CONTROL.sub(" ", value)


def build(case):
    r = case.result
    how = explain(case.inputs, r)
    doc = Document()
    # The library's blank document leaves out a value that Word's format requires.
    doc.settings.element.find(qn("w:zoom")).set(qn("w:percent"), "100")
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2)
    section.footer.paragraphs[0].text = (
        f"{printable(case.office.name)} · {case.number} · Rules: {r['rules']}"
    )
    pages = section.footer.add_paragraph()
    pages.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    pages.add_run("Page ")
    add_field(pages, "PAGE")
    pages.add_run(" of ")
    add_field(pages, "NUMPAGES")
    doc.add_heading("Lease Calculation Report", 0)
    if case.status != case.APPROVED:
        doc.add_paragraph().add_run("DRAFT: NOT APPROVED").bold = True

    start, end = (
        "-".join(reversed(case.inputs[k].split("-"))) for k in ("start_date", "end_date")
    )
    t = r["term"]
    facts = [
        ("Office", printable(case.office.name)),
        ("Calculation number", case.number),
        ("Document / TP number", printable(case.document_ref) or "—"),
        ("Lessor", printable(case.lessor)),
        ("Lessee", printable(case.lessee)),
        ("Property", printable(case.property_details) or "—"),
        ("Lease period", f"{start} to {end} (both dates counted)"),
        ("Term", f"{t['years']} years {t['months']} months {t['days']} days"),
        *how["facts"],
        ("Prepared by", f"{printable(case.created_by.display_name)}, {when(case.created_at)}"),
    ]
    if case.status == case.APPROVED:
        facts.append(
            ("Approved by", f"{printable(case.approved_by.display_name)}, {when(case.approved_at)}")
        )
    for label, value in facts:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        p.add_run(f"{label}: ").bold = True
        p.add_run(value)

    points = to_know(case.inputs) + how["points"]
    if points:
        doc.add_heading("Points to check before using this report", 1)
        for point in points:
            doc.add_paragraph(point, style="List Bullet")

    doc.add_heading("Result", 1)
    payable = "Total Payable (Stamp Duty + Registration Fee + BG Stamp Duty)"
    add_table(
        doc,
        ["Item", "Amount"],
        [("Grand Total", inr(r["grand_total"])), (payable, inr(r["total_payable"]))],
        [12.5, 4.5],
        [0, 1],
    )
    doc.add_heading("Stamp duty and registration fee", 1)
    doc.add_paragraph(r["slab"]).paragraph_format.keep_with_next = True
    add_table(
        doc,
        ["Item", "Amount"],
        [(x["label"], inr(x["value"])) for x in r["duty"]],
        [12.5, 4.5],
        [i for i, x in enumerate(r["duty"]) if x["total"]],
    )
    doc.add_heading("Grand total", 1)
    if how["tax"]:
        doc.add_paragraph(how["tax"]).paragraph_format.keep_with_next = True
    add_table(
        doc,
        ["Item", "Amount"],
        [(x["label"], inr(x["value"])) for x in r["summary"]],
        [12.5, 4.5],
        [i for i, x in enumerate(r["summary"]) if x["total"]],
    )
    doc.add_heading("Rent by year", 1)
    add_table(
        doc,
        ["Year", "Increase", "Monthly rent", "Months", "Days", "Amount"],
        [
            (
                f"Year {x['year']}" + (" (partial)" if x["partial"] else ""),
                x["escalation"] + "%",
                inr(x["monthly"]),
                x["months"],
                x["days"],
                inr(x["amount"]),
            )
            for x in r["rent"]
        ]
        + [("Total rent", "", "", "", "", inr(r["total_rent"]))],
        [3.5, 2, 3.8, 2, 1.7, 4],
        [len(r["rent"])],
    )
    doc.add_paragraph(how["rent"])
    doc.add_heading(f"Other charges ({r['period']})", 1)
    add_table(
        doc,
        ["Item", "Extent / count", "Rate", "Months", "Amount"],
        [
            (
                x["label"],
                "—" if x["extent"] is None else quantity(x["extent"]),
                inr_rate(x["rate"]),
                x["months"],
                inr(x["amount"]),
            )
            for x in r["charges"]
        ],
        [6.5, 2.7, 2.5, 1.8, 3.5],
    )
    doc.add_heading("Deposits and other payments", 1)
    if r["payments"]:
        add_table(
            doc,
            ["Payment", "Amount"],
            [(x["label"], inr(x["amount"])) for x in r["payments"]]
            + [(label, inr(amount)) for label, amount in how["totals"]],
            [12.5, 4.5],
            [len(r["payments"])],
        )
        # Word wants a line after the last table. At full height it could fill a page alone.
        doc.paragraphs[-1].paragraph_format.line_spacing = Pt(1)
    else:
        doc.add_paragraph("No deposits or other payments.")
    out = BytesIO()
    doc.save(out)
    return out.getvalue()
