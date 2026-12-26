"""Tests for the drhp-analysis skill's reader. Run: python tests/test_drhp.py

Builds a small invented DRHP (fictional company) with known traps, then checks the script finds them.
"""
import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

import pymupdf

SCRIPT = Path(__file__).resolve().parents[1] / "skills/drhp-analysis/scripts/drhp.py"
GREEK = pymupdf.Font("cjk").buffer  # built into PyMuPDF; holds letters that never belong in a DRHP
FRONT = 3  # unnumbered front pages, so pdf page = printed page + 3


def add(doc, lines, printed=None):
    page = doc.new_page()
    y = 60
    for line in lines:
        if isinstance(line, list):  # table row: cells at fixed columns
            for x, cell in zip((50, 260, 350, 440), line):
                page.insert_text((x, y), cell, fontsize=9)
        else:
            page.insert_text((50, y), line, fontsize=9)
        y += 14
    if printed:
        page.insert_text((290, 810), str(printed), fontsize=9)
    return page


def build(path):
    doc = pymupdf.open()
    add(doc, ["DRAFT RED HERRING PROSPECTUS", "Dated December 1, 2026", "ACME TESTPAPER LIMITED",
              "This Offer is being made in terms of Regulation 6(1) of the SEBI ICDR Regulations"])
    add(doc, ["(This page is intentionally left blank)" + " " * 5 + "x" * 40])
    # Contents page names every section: must not be mistaken for the sections themselves
    add(doc, ["TABLE OF CONTENTS", "RISK FACTORS ........ 1", "OBJECTS OF THE OFFER ........ 3",
              "CAPITAL STRUCTURE ........ 2", "OUTSTANDING LITIGATION ........ 9"])
    filler = "The Company makes speciality paper at its plant and sells it to converters across India."
    pages = {
        1: ["SECTION II: RISK FACTORS", "We are unable to trace certain corporate records and form filings.",
            "We are yet to place orders for 82% of the plant and machinery."],
        2: ["CAPITAL STRUCTURE", filler],
        3: ["OBJECTS OF THE OFFER", "The fund requirements have not been appraised by any bank.",
            "General corporate purposes [●]"],
        4: ["SUMMARY", ["Particulars", "Fiscal 2026", "Fiscal 2025", "Fiscal 2024"],
            ["Revenue from operations", "1,234.50", "1,000.00", "800.00"],
            ["Trade receivables", "456.70", "250.00", ""]],
        9: ["OUTSTANDING LITIGATION AND MATERIAL DEVELOPMENTS", filler],
    }
    for n in range(1, 13):
        if n in (6, 7, 8):  # scanned block: picture only, no text
            page = doc.new_page()
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 60), False)
            pix.clear_with(200)
            page.insert_image(pymupdf.Rect(50, 50, 500, 700), pixmap=pix)
        else:
            add(doc, pages.get(n, ["Page about operations", filler]), printed=n)
    doc.save(path)


def build_awkward(path, final=False):
    """Traps copied from real filings: '1 | P a g e' numbering, unnumbered financials in the middle (so the
    offset changes), a garbled page, a wrapped contents entry, a name in two roles, a money figure that moves."""
    kind = "RED HERRING PROSPECTUS" if final else "DRAFT RED HERRING PROSPECTUS"
    doc = pymupdf.open()
    add(doc, [kind, "Dated May 31, 2026", "BETA TRAFFIC LIMITED", "BSE SME platform"])
    toc = [("SECTION I - GENERAL", 1), ("DEFINITIONS AND ABBREVIATIONS", 1), ("SECTION II - RISK FACTORS", 3),
           ("SECTION III - INTRODUCTION", 5), ("OBJECTS OF THE ISSUE", 5), ("BUSINESS OVERVIEW", 7),
           ("RESTATED FINANCIAL STATEMENTS", 10),
           ("MANAGEMENT'S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION AND RESULTS OF", None), ("OPERATIONS", 12),
           ("OUTSTANDING LITIGATIONS AND MATERIAL DEVELOPEMENT", 14), ("ISSUE PROCEDURE", 15), ("DECLARATION", 18)]
    add(doc, ["Table of Contents"] + [t + (f" {'.' * 40} {n}" if n else "") for t, n in toc])
    filler = "The Company supplies traffic systems to road contractors in several states of India."
    amount = "1,920.00" if final else "1,770.00"
    body = {
        1: ["DEFINITIONS AND ABBREVIATIONS", filler, "We are unable to trace certain records."],
        3: ["RISK FACTORS", "We are unable to trace certain records."],
        5: ["OBJECTS OF THE ISSUE", f"We propose to spend Rs {amount} lakhs on control room software.",
            "The quotation was received from Quill Testcare Private Limited."],
        7: ["BUSINESS OVERVIEW", "Our top 10 customers are:", ["Zelpo Mock Services Private Limited", "22.31%"],
            ["Tarmac Roads Limited", "11.05%"], filler, "Our top 10 suppliers are:",
            ["Zelpo Mock Services Pvt. Ltd.", "31.60%"]],
        10: ["RESTATED FINANCIAL STATEMENTS", filler],
        11: [filler, "End of the financial statements.", "MANAGEMENT'S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION AND RESULTS OF",
             "OPERATIONS", "Revenue grew because of new orders."],
        12: ["Companies our promoters have disassociated from in the last three years:", "Tarmac Roads Private Limited"],
        14: ["OUTSTANDING LITIGATIONS AND MATERIAL DEVELOPEMENT", filler],
        15: ["ISSUE PROCEDURE", filler],
    }
    # the contents page says MD&A is on 12, the heading is really on 11
    if final:
        body[14].append("A show cause notice was received from the GST department on August 4, 2026.")
    for n in range(1, 19):
        page = add(doc, [f"{n} | P a g e"] + body.get(n, [filler, f"Paragraph number {n} of the text."]))
        if n == 10:  # audited accounts dropped in with no printed page number
            for k in range(1, 9):
                add(doc, [f"Annexure {k}: Restated statement", ["Trade receivables", "456.70", "250.00"], filler,
                          f"CFS - {k}"])
        if n == 13:  # a text layer exists but is nonsense, as when a font has a broken character map
            doc.delete_page(page.number)
            bad = doc.new_page()
            bad.insert_text((50, 40), "13 | P a g e", fontsize=9)
            bad.insert_font(fontname="F0", fontbuffer=GREEK)
            for row in range(6):
                bad.insert_text((50, 70 + 14 * row), "".join(chr(0x372 + k % 6) + chr(0x391 + k % 9) for k in range(35)),
                                fontname="F0", fontsize=9)
    doc.save(path)


def awkward(tmp):
    pdf, rhp, out_dir = tmp / "beta.pdf", tmp / "beta-rhp.pdf", tmp / "md"
    build_awkward(pdf)
    build_awkward(rhp, final=True)

    out = run("map", pdf)
    assert "printed 1-10 = pdf 3-12" in out, out
    assert "printed 11-18 = pdf 21-28" in out, out
    assert "13-20 (cite" in out and "no printed number" in out, out
    assert "garbled" in out and "p. 13" in out, out
    assert "contents page" in out, out  # says how sections were found

    assert "End of the financial statements" in run("read", pdf, "11")
    assert "outside" in run("read", pdf, "19", ok=False)

    out = run("md", pdf, "--out", out_dir)
    index = (out_dir / "index.md").read_text(encoding="utf-8")
    files = {f.name.split("-", 1)[1]: f.read_text(encoding="utf-8") for f in out_dir.glob("[0-9]*.md")}
    assert len(files.keys() - {"table-of-contents.md"}) == 10, files.keys()  # body sections
    risk = next(v for k, v in files.items() if "risk" in k)
    assert "[p. 3]" in risk and "[p. 4]" in risk and "[p. 5]" not in risk, risk
    fin = next(v for k, v in files.items() if "restated" in k)
    assert "[pdf p. 13]" in fin and "Trade receivables | 456.70 | 250.00" in fin, fin
    assert "End of the financial statements" in fin and "Revenue grew" not in fin, fin  # split at the heading
    mda = next(v for k, v in files.items() if "discussion" in k)
    assert "Revenue grew" in mda and "End of the financial" not in mda, mda
    assert "P a g e" not in "".join(files.values())
    assert "[p. 13] UNREADABLE" in "".join(files.values())
    skip = [l for l in index.splitlines() if "| skip |" in l]
    assert any("Definitions" in l or "DEFINITIONS" in l for l in skip) and any("PROCEDURE" in l for l in skip), index
    assert any("| read |" in l and "OBJECTS" in l for l in index.splitlines()), index
    assert "13" in index and "unreadable" in index.lower()

    out = run("scan", pdf)  # boilerplate sections are left out, hits carry their section
    hit = out.split("Missing company records")[1].split("\n\n")[0]
    assert "RISK FACTORS" in hit and "p. 3" in hit and "p. 1," not in hit and "DEFINITIONS" not in hit, hit

    out = run("names", pdf)
    line = next(l for l in out.splitlines() if "Zelpo Mock" in l)
    assert "customer" in line and "supplier" in line, out
    line = next(l for l in out.splitlines() if "Tarmac Roads" in l)  # a customer the promoter used to run
    assert "customer" in line and "left by a promoter" in line and line.startswith("**"), out
    assert out.index("Zelpo Mock") < out.index("Quill Testcare"), out  # two roles come first
    assert "vendor" in next(l for l in out.splitlines() if "Quill Testcare" in l), out

    out = run("diff", pdf, rhp)
    assert "1,770.00" in out and "1,920.00" in out, out
    assert "show cause notice" in out, out
    assert "several states of India" not in out, out  # unchanged text stays out


def status(out, section):
    """The ledger row of a section: [section, pages, status, still open]"""
    line = next(l for l in out.splitlines() if l.startswith("|") and section in l.upper())
    return [c.strip() for c in line.strip("|").split("|")]


def both(*pages):
    """Marks for pages whose text was read and whose full-size image was looked at."""
    return [x for p in pages for x in ("--read", p, "--image", p)]


def coverage(tmp):
    """Statuses, refusals and the resumable reading plan."""
    pdf = tmp / "beta.pdf"
    build_awkward(pdf)
    run("md", pdf, "--out", tmp / "md")
    files = {f.name.split("-", 1)[1].split(".")[0]: f.name for f in (tmp / "md").glob("[0-9]*.md")}
    restated = files["restated-financial-statements"]

    out = run("coverage", pdf)
    assert not (tmp / "beta-coverage.json").exists()  # looking changes nothing
    for section in ("FRONT PAGES", "TABLE OF CONTENTS", "DEFINITIONS", "RISK FACTORS", "PROCEDURE", "DECLARATION"):
        assert status(out, section)[2] == "not reviewed", out
    assert "REVIEW INCOMPLETE" in out and "0 of 28 pages" in out, out
    assert "boilerplate" not in out.lower() and "substantive" not in out.lower(), out  # no heading is exempt

    # searching is not reviewing, and an unreadable page cannot even be searched
    assert "note" in run("coverage", pdf, "--searched", "14", ok=False)
    out = run("coverage", pdf, "--searched", "11-14", "--note", "show cause, demand: 0 hits")
    assert status(out, "LITIGATION")[2:] == ["searched only", "searched only: p. 14"], out
    row = status(out, "DISCUSSION")
    assert row[2] == "searched only" and "unreadable: p. 13" in row[3], row

    # reading needs a note, and an unreadable page cannot be claimed as read
    assert "note" in run("coverage", pdf, "--read", "5", ok=False)
    assert "unreadable" in run("coverage", pdf, "--read", "12-13", "--note", "x", ok=False).lower()
    assert status(run("coverage", pdf), "DISCUSSION")[2] == "searched only"  # the refused call left no mark
    run("coverage", pdf, "--read", "3-4", "--read", "13", "--note", "x", ok=False)
    assert status(run("coverage", pdf), "RISK FACTORS")[2] == "not reviewed"  # all marks of a call, or none

    out = run("coverage", pdf, *both("5"), "--note", "one quotation")
    assert status(out, "OBJECTS")[2:] == ["partly reviewed", "not opened: p. 6"], out
    # p. 11 holds the end of the accounts and the start of MD&A: finishing one file must not clear the other
    out = run("coverage", pdf, *both(restated), "--note", "receivables up")
    assert status(out, "RESTATED")[2:] == ["fully reviewed", ""], out
    assert status(out, "DISCUSSION")[2] == "searched only", out
    out = run("coverage", pdf, "--searched", restated, "--note", "again")
    assert status(out, "RESTATED")[2] == "fully reviewed", out  # a later search does not undo reading

    # resume: the next chunk skips finished work, keeps the half-read file, and stays inside its budget
    chunk = run("coverage", pdf, "--next", "4500").split("NEXT CHUNK")[1]
    assert files["objects-of-the-issue"] in chunk and "p. 6" in chunk and restated not in chunk, chunk
    assert files["risk-factors"] not in chunk, chunk
    chunk = run("coverage", pdf, "--next", "99999").split("NEXT CHUNK")[1]  # nothing is left out of the plan
    for name in ("table-of-contents", "definitions-and-abbreviations", "issue-procedure", "declaration"):
        assert files[name] in chunk, chunk

    out = run("coverage", pdf, "--reset", "5", "--note", "marked by mistake")
    assert status(out, "OBJECTS")[2] == "not reviewed" and "REVIEW INCOMPLETE" in out, out
    build_awkward(pdf, final=True)  # another document under the same name
    assert "different" in run("coverage", pdf, ok=False)


def load():
    spec = importlib.util.spec_from_file_location("drhp", SCRIPT)
    drhp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drhp)
    return drhp


def contents_page_is_covered(tmp):
    """The contents page has a row, a section file to read, and a place in the reading plan; unread, it blocks."""
    pdf = tmp / "beta.pdf"
    build_awkward(pdf)
    run("md", pdf, "--out", tmp / "md")
    held = [f for f in (tmp / "md").glob("[0-9]*.md") if "[pdf p. 2]" in f.read_text(encoding="utf-8")]
    assert len(held) == 1 and "ISSUE PROCEDURE" in held[0].read_text(encoding="utf-8"), "pdf page 2 is in no section file"
    run("coverage", pdf, *both("pdf:1", "1-12", "pdf:13-20", "14-18"), "--note", "read")
    out = run("coverage", pdf, "--image", "13", "--note", "read as a picture", "--next")
    assert "REVIEW INCOMPLETE" in out and "27 of 28 pages" in out, out
    assert status(out, "TABLE OF CONTENTS")[2:] == ["not reviewed", "not opened: pdf p. 2"], out
    assert held[0].name in out.split("NEXT CHUNK")[1], out
    out = run("coverage", pdf, *both(held[0].name), "--note", "11 entries, all found")
    assert "ALL PAGES MARKED REVIEWED" in out and "28 of 28 pages" in out, out


def lost_page(tmp, lost):
    """Drop one pdf page from the splitter's output, mark every other page read, and see what the ledger says."""
    drhp, pdf = load(), tmp / "lost.pdf"
    build_awkward(pdf)
    doc, whole = drhp.Doc(pdf), drhp.split
    drhp.split = lambda d: [(t, kept) for t, pages in whole(d) if (kept := [x for x in pages if x[0] != lost])]
    mapped = {i for _, pages in drhp.split(doc) for i, _ in pages}
    assert lost not in mapped, f"fixture: pdf page {lost} is still in a section, so nothing was lost"

    ledger = drhp.Ledger(doc, pdf)
    assert not doc.visual
    doc.pdf.close()
    ledger.state = {(t, i): {"read", "image"} for t, pages in ledger.sections.items() for i in pages if i != lost}
    rows = [t for t, pages in ledger.sections.items() if lost in pages]
    assert rows == ["PAGES IN NO SECTION"], f"pdf page {lost} was dropped by split(); the ledger has it under {rows}"
    assert ledger.status("PAGES IN NO SECTION") == "not reviewed"
    out = "\n".join(ledger.table())
    assert "REVIEW INCOMPLETE" in out and "27 of 28 pages" in out, out
    file, _, part = next(f for f in ledger.files if f[1] == "PAGES IN NO SECTION")
    assert [i for i, _ in part] == [lost] and part[0][1], part  # its text is in a section file
    assert file in "\n".join(ledger.next(35000)), ledger.next(35000)


def lost_contents_page_blocks_completion(tmp):
    lost_page(tmp, 2)


def lost_body_page_blocks_completion(tmp):
    lost_page(tmp, 5)


def standard_sections_block_completion(tmp):
    """Everything read except sections that look like standard text: the review must still be incomplete."""
    pdf = tmp / "beta.pdf"
    build_awkward(pdf)
    run("coverage", pdf, *both("pdf:1", "1-12", "pdf:13-20", "14"), "--note", "read")
    out = run("coverage", pdf, "--image", "13", "--note", "read as a picture")
    for section in ("TABLE OF CONTENTS", "PROCEDURE", "DECLARATION"):
        assert "not reviewed" in status(out, section), out
    assert "REVIEW INCOMPLETE" in out, out
    verdict = out.split("REVIEW INCOMPLETE")[1].upper()
    assert all(x in verdict for x in ("TABLE OF CONTENTS", "PROCEDURE", "DECLARATION")) and "RISK FACTORS" not in verdict, out

    out = run("coverage", pdf, *both("pdf:2", "15-16", "18"), "--note", "read")
    assert status(out, "PROCEDURE")[2:] == ["partly reviewed", "not opened: p. 17"], out  # one page is enough
    assert "REVIEW INCOMPLETE" in out and "27 of 28 pages" in out, out
    out = run("coverage", pdf, "--searched", "17", "--note", "bid: 3 hits")
    assert "REVIEW INCOMPLETE" in out and "searched only: p. 17" in out, out
    out = run("coverage", pdf, *both("17"), "--note", "nothing notable")
    assert "ALL PAGES MARKED REVIEWED" in out and "INCOMPLETE" not in out and "28 of 28 pages" in out, out


def unnumbered_pages_block_completion(tmp):
    """Marking every printed page misses the accounts that carry no page number."""
    pdf = tmp / "beta.pdf"
    build_awkward(pdf)
    run("coverage", pdf, *both("pdf:1-2", "1-12", "14-18"), "--note", "read")
    out = run("coverage", pdf, "--image", "13", "--note", "read as a picture")
    assert "partly reviewed" in status(out, "RESTATED") and "13-20" in status(out, "RESTATED")[-1], out
    assert "ALL PAGES MARKED REVIEWED" not in out and "REVIEW INCOMPLETE" in out, out


def unknown_heading_blocks_completion(tmp):
    """A section the script does not recognise, and one it cannot read, count like any other."""
    pdf = tmp / "gamma.pdf"
    build_bookmarked(pdf)
    assert "unreadable" in status(run("coverage", pdf), "OUR MANAGEMENT")
    out = run("coverage", pdf, "--searched", "1-10", "--note", "x")
    assert "unreadable" in status(out, "OUR MANAGEMENT"), out
    run("coverage", pdf, *both("pdf:1", "1-7", "9"), "--note", "x")
    out = run("coverage", pdf, "--image", "8", "--note", "x")
    assert "searched only" in status(out, "ZEBRA") and "REVIEW INCOMPLETE" in out, out


def number_rows_survive(tmp):
    """Only the footer goes. A table row holding just a number stays, even when it equals the page's own number or
    stands on many pages (in a real filing the '25' of a wrapped '2024-25' was lost this way)."""
    pdf, doc = tmp / "rows.pdf", pymupdf.open()
    body = {n: ["7", "Fiscal", "2024-", "25", f"Orders on page {n}", str(n), "Total", str(n)] for n in range(1, 13)}
    for n, lines in body.items():
        add(doc, lines, printed=n)
    add(doc, [], printed=13).insert_text((290, 795), "13", fontsize=9)  # two candidates in the margin: keep both
    doc[-1].insert_text((50, 100), "Long enough text for the page to count as readable, with words and more words.", fontsize=9)
    doc[-1].insert_text((50, 60), "Orders", fontsize=9)
    for page in doc:
        page.insert_text((50, 30), "ACME TESTPAPER LIMITED DRHP", fontsize=9)  # on every page, like "Fiscal": kept, not guessed to be a header
        page.insert_text((50, 400), "Filler text so that this page is long enough to be read as text by the script.", fontsize=9)
    doc.save(pdf)
    run("md", pdf, "--out", tmp / "md")
    text = "\n".join(f.read_text(encoding="utf-8") for f in sorted((tmp / "md").glob("[0-9]*.md")))
    pages = {int(x.split("]")[0]): x.split("] ", 1)[1].split() for x in text.split("[p. ")[1:]}
    header = "ACME TESTPAPER LIMITED DRHP".split()
    filler = "Filler text so that this page is long enough to be read as text by the script.".split()
    for n, lines in body.items():
        twice = ["7"] if n == 7 else []  # its table starts with a 7 in the top margin: two candidates, so both stay
        assert pages[n] == header + " ".join(lines).split() + filler + twice, (n, pages[n])
    assert pages[13].count("13") == 2, pages[13]
    assert "only each page's own number" in (tmp / "md" / "index.md").read_text(encoding="utf-8")  # what was left out is said


def build_visual(pdf):
    """Eight text pages. 3: a small table that exists only as a picture. 4: a drawn line chart. 5: a plain bar chart.
    6: an ordinary ruled and shaded table, all in text. Every page carries the same logo."""
    doc, art = pymupdf.open(), pymupdf.open()
    table = art.new_page(width=200, height=60)
    for k, row in enumerate(("Lender      Overdue", "Mock Bank   91.40", "Test Bank   12.75")):
        table.insert_text((8, 16 + 16 * k), row, fontsize=11)
    table = table.get_pixmap(dpi=150)
    logo = art.new_page(width=40, height=20)
    logo.draw_circle((20, 10), 8, fill=(0, 0, 1))
    logo = logo.get_pixmap(dpi=90)
    for n in range(1, 9):
        page = add(doc, [f"Page {n} describes the borrowings of the company in ordinary running text.", "More text follows here."], printed=n)
        page.insert_image(pymupdf.Rect(500, 20, 540, 40), pixmap=logo)
        if n == 3:
            page.insert_image(pymupdf.Rect(50, 200, 200, 245), pixmap=table)  # 1.3% of the page
        if n == 4:
            page.draw_polyline([(60, 300), (120, 260), (180, 280), (240, 210)])
        if n == 5:
            for k, h in enumerate((40, 90, 65)):
                page.draw_rect(pymupdf.Rect(60 + 50 * k, 400 - h, 90 + 50 * k, 400), fill=(.1, .4, .5))
        if n == 6:
            for k in range(4):
                for c in range(3):
                    page.draw_rect(pymupdf.Rect(50 + 150 * c, 300 + 16 * k, 200 + 150 * c, 316 + 16 * k), fill=(.8, .8, .8) if k == 0 else None)
                    page.insert_text((55 + 150 * c, 312 + 16 * k), f"cell {k} {c}", fontsize=9)
    doc.save(pdf)


def pictures_block_completion(tmp):
    """Reading the text of a page does not cover a table, chart or photo on it that the text does not hold."""
    pdf = tmp / "visual.pdf"
    build_visual(pdf)
    run("md", pdf, "--out", tmp / "md")
    text = "".join(f.read_text(encoding="utf-8") for f in (tmp / "md").glob("[0-9]*.md"))
    assert "91.40" not in text  # the trap: the overdue loan is nowhere in the text
    warned = [x.split("]")[0] for x in text.split("[p. ")[1:] if "PICTURE" in x]
    assert warned == ["1", "3", "4", "5"], warned  # the logo once, not the ruled table on 6

    out = run("coverage", pdf, "--read", "1-8", "--note", "text read")
    row = status(out, "FRONT PAGES")
    assert row[2] == "partly reviewed" and "picture not looked at: p. 1, 3-5" in row[3], row
    assert "REVIEW INCOMPLETE" in out and "0 of 8 pages" in out, out
    out = run("coverage", pdf, "--image", "1", "--image", "3-5", "--note", "3: overdue loans 91.40 and 12.75")
    assert "REVIEW INCOMPLETE" in out and "4 of 8 pages" in out, out  # see unflagged_pages_block_completion
    run("coverage", pdf, "--reset", "3", "--note", "start this page again")
    out = run("coverage", pdf, "--image", "1-8", "--note", "looked at")
    assert status(out, "FRONT PAGES")[3] == "text not read: p. 3" and "REVIEW INCOMPLETE" in out, out  # nor the other way round
    out = run("coverage", pdf, "--read", "3", "--note", "text read")
    assert "ALL PAGES MARKED REVIEWED" in out, out
    assert "can miss" in out and "can miss" in (tmp / "visual-coverage.md").read_text(encoding="utf-8"), out  # the limit is stated


def build_missed(pdf):
    """Page 2 holds a flow diagram of plain boxes, as on p. 213 of a real filing: the script takes it for a table."""
    doc = pymupdf.open()
    for n in range(1, 4):
        page = add(doc, [f"Page {n} describes the business divisions of the company in ordinary running text."], printed=n)
        if n == 2:
            for k in range(3):
                page.draw_rect(pymupdf.Rect(50 + 160 * k, 200, 190 + 160 * k, 230), fill=(.2, .3, .6))
                page.draw_line((120 + 160 * k, 230), (120 + 160 * k, 260))
                page.draw_rect(pymupdf.Rect(50 + 160 * k, 260, 190 + 160 * k, 290), fill=(.9, .9, .9))
    doc.save(pdf)


def unflagged_pages_block_completion(tmp):
    """No flag means the script found nothing, not that nothing is there: every page has to be looked at."""
    pdf = tmp / "missed.pdf"
    build_missed(pdf)
    assert "none found" in run("map", pdf), "fixture: the diagram was detected, so this tests nothing"
    out = run("coverage", pdf, "--read", "1-3", "--note", "text read")
    assert "REVIEW INCOMPLETE" in out and "0 of 3 pages" in out, out
    assert status(out, "FRONT PAGES")[2:] == ["partly reviewed", "page not looked at: p. 1-3"], out
    out = run("coverage", pdf, "--image", "1", "--image", "3", "--note", "nothing visual")
    assert "REVIEW INCOMPLETE" in out and "page not looked at: p. 2" in out, out
    out = run("coverage", pdf, "--image", "2", "--note", "a flow diagram of three divisions")
    assert "ALL PAGES MARKED REVIEWED" in out, out


def cli_lifecycle(tmp):
    """The whole job as a user runs it: a fresh folder that does not exist yet, one command per step, each a new process.
    The plan printed by --next is followed as printed; halfway the section files are deleted and rebuilt."""
    pdf, out_dir = tmp / "visual.pdf", tmp / "new company" / "md"
    build_visual(pdf)
    run("md", pdf, "--out", out_dir)
    assert "INCOMPLETE" in run("coverage", pdf) and not (tmp / "visual-coverage.json").exists()
    done, steps = [], 0
    while "nothing left" not in (plan := run("coverage", pdf, "--next", "3000").split("NEXT CHUNK")[1]):
        steps += 1
        assert steps < 20, plan
        line = next(l for l in plan.splitlines() if ".md:" in l)
        file, pages = re.match(r"  (\S+\.md)\S*  p\. ([\d, -]+), about", line).groups()
        first = pages.split(",")[0].split("-")[0]
        assert first not in done, f"p. {first} was planned again after it was finished"
        assert f"[p. {first}]" in (out_dir / file).read_text(encoding="utf-8")
        run("image", pdf, first, "--out", tmp / "new company" / "img")
        assert "INCOMPLETE" in run("coverage", pdf, "--read", f"{file}:{first}", "--note", "text")
        out = run("coverage", pdf, "--image", first, "--note", "looked at")
        done.append(first)
        assert f"{len(done)} of 8 pages" in out, out
        if len(done) == 4:  # a new session: nothing survives but the PDF and the ledger beside it
            shutil.rmtree(out_dir)
            run("md", pdf, "--out", out_dir)
            assert "4 of 8 pages" in run("coverage", pdf)
    assert done == list("12345678") and len(list((tmp / "new company" / "img").glob("*.png"))) == 8, done
    assert "ALL PAGES MARKED REVIEWED" in run("coverage", pdf)


def split_numbers_are_candidates(tmp):
    """A number broken over two lines in a narrow cell is pointed out for a look at the page, never joined in the text."""
    pdf, doc = tmp / "split.pdf", pymupdf.open()
    page = add(doc, ["The table below sets forth the total amount of our related party transactions for the periods."], printed=1)
    def put(x, y, *lines):
        for k, t in enumerate(lines):
            page.insert_text((x, y + 11 * k), t, fontsize=9)
    put(100, 200, "1,982.1", "4")            # the real case: 1,982.14 in a cell too narrow for it
    put(170, 200, "1,216.56", "7")           # near miss: the number above is already complete
    put(240, 200, "1,259.4"); put(300, 211, "8")  # near miss: the digit below is in the next column
    put(360, 200, "12.5", "40")              # near miss: two rows, 12.540 is not a figure with two decimals
    put(430, 200, "June 30,", "449.46")      # near miss: a date above an amount
    put(100, 300, "7.5"); put(100, 325, "3") # near miss: the next row of an ordinary table
    put(260, 400, "21,30", "0"); put(330, 400, "2,29,20", "5")  # real, p. 333: whole numbers; "21,30" can't be complete
    put(400, 400, "21,300", "5")             # near miss: the number above is already complete
    put(170, 400, "1,130,", "44.19")         # near miss: 1,130,44.19 is not how any number is written (real: p. 47, p. 58)
    doc.save(pdf)
    out = run("read", pdf, "1")
    text, notes = out.split("CHECK ON THE IMAGE")
    assert "1,982.1 " in text and "1,982.14" not in text, text  # the extraction is left as it was
    assert "= 21,300?" in notes and "= 2,29,205?" in notes and "21,3005" not in notes, notes
    assert "1,982.14" in notes and "not verified" in notes and "can miss" in notes, notes
    for wrong in ("1,216.567", "1,259.48", "12.540", "30,449.46", "7.53", "44.19"):
        assert wrong not in notes, notes
    out = run("find", pdf, "1,982.14")
    assert "0 hits" in out and "p. 1" in out and "not verified" in out, out  # still no hit, but not silence either
    run("md", pdf, "--out", tmp / "md")
    md = next((tmp / "md").glob("0*.md")).read_text(encoding="utf-8")
    assert "CHECK ON THE IMAGE" in md and "not verified" in md, md


def dense_columns_stay_apart(tmp):
    """Two complete figures with only a word space between them are two cells (p. 222 of a real filing)."""
    pdf, doc = tmp / "dense.pdf", pymupdf.open()
    page = add(doc, ["Capacity for the periods ended June 30, 2026 and from June 30, 2,500 tonnes, by division."], printed=1)
    x = 100
    for cell in ("5,325", "21,300", "N.A.", "71.94"):
        page.insert_text((x, 200), cell, fontsize=9)
        x += pymupdf.get_text_length(cell, fontsize=9) + 2.7
    doc.save(pdf)
    out = run("read", pdf, "1")
    assert "5,325 | 21,300 | N.A. | 71.94" in out, out
    assert "June 30, 2026 and from June 30, 2,500 tonnes" in out, out


REPORT = """# Beta: DRHP INCOMPLETE review

## Findings
### 1. The software takes most of the money
The plan spends Rs 1,770.00 lakhs on software
(p. 5). Zelpo is a customer with 22.31% and a supplier with 31.60% (pp. 7-8).

### 2. Receivables rose
| | FY26 | FY25 | Page |
|---|---|---|---|
| Trade receivables | 456.70 | 250.00 | pdf 13 |

That is 53.91% together (calculated from p. 7).

## Verification
| Finding | Page | Re-read on | Row, period, unit, basis | Result |
|---|---|---|---|---|
| 1 | p. 5 | text | software cost, Rs lakhs, one quotation | confirmed |
| 2 | pdf p. 13 | image | trade receivables, Annexure 1, FY26 then FY25 | confirmed |
"""


def report_triage(tmp):
    """`check` finds places to look. Misses, wrong pages and hidden gaps stop it; it never calls a figure verified."""
    pdf, report = tmp / "beta.pdf", tmp / "report.md"
    build_awkward(pdf)
    def check(text, ok):
        report.write_text(text, encoding="utf-8")
        return run("check", pdf, report, ok=ok)
    out = check(REPORT, True)
    assert "TRIAGE ONLY" in out and "does not establish" in out, out
    assert "456.70" in out and "Trade receivables | 456.70 | 250.00" in out, out  # the source row, to compare by eye
    assert "53.91" in out.split("CALCULATED")[1], out
    out = check(REPORT.replace("22.31%", "23.31%"), False)
    assert "NOT ON THE CITED PAGE" in out and "23.31" in out, out
    out = check(REPORT.replace("(p. 5)", "(p. 6)"), False)  # right figure, wrong page: says where it is
    assert "1,770.00" in out and "found on p. 5" in out, out
    out = check(REPORT.replace("INCOMPLETE review", "review"), False)  # verified findings do not excuse open pages
    assert "does not say so" in out and "28 of 28 pages" in out, out
    assert "p. 13" in check(REPORT.replace("(p. 5)", "(p. 5). The fee is 9.99 (p. 13)"), False)  # unreadable: a gap
    run("coverage", pdf, *both("pdf:1-2", "1-12", "pdf:13-20", "14-18"), "--image", "13", "--note", "read")
    check(REPORT.replace("INCOMPLETE review", "review"), True)


def matches_do_not_verify(tmp):
    """The right digits in the wrong context: only a recorded re-read of the page can resolve a finding."""
    pdf, report = tmp / "beta.pdf", tmp / "report.md"
    build_awkward(pdf)
    def check(text, ok):
        report.write_text(text, encoding="utf-8")
        return run("check", pdf, report, ok=ok)
    # periods swapped and a customer's share given as a margin: every digit is on the cited page
    swapped = REPORT.replace("| 456.70 | 250.00 |", "| 250.00 | 456.70 |").replace("a customer with 22.31%", "earning a margin of 22.31%")
    table = swapped[swapped.index("## Verification"):]
    out = check(swapped.replace(table, ""), False)
    assert "NOT ON THE CITED PAGE" not in out, out  # the digits match, and that is not enough
    assert "UNRESOLVED" in out and "1, 2" in out.split("UNRESOLVED")[1], out
    assert "Zelpo Mock Services Private Limited | 22.31%" in out, out  # what a reader needs to see the mix-up
    row2 = "| 2 | pdf p. 13 | image | trade receivables, Annexure 1, FY26 then FY25 | confirmed |"
    for bad in ("| 2 | pdf p. 13 | | | confirmed |", "| 2 | pdf p. 13 | image | | confirmed |",
                "| 2 | pdf p. 13 | check command | trade receivables, FY26 | confirmed |", "| 2 | pdf p. 13 | text | receivables | looks fine |"):
        out = check(REPORT.replace(row2, bad), False)
        assert "UNRESOLVED" in out and "2" in out.split("UNRESOLVED")[1].splitlines()[0], (bad, out)
    # a claim that cannot be settled stays open, and is said to be
    out = check(REPORT.replace(row2, "| 2 | pdf p. 13 | image | the years are not legible | open |"), True)
    assert "STILL OPEN" in out and "2" in out.split("STILL OPEN")[1].splitlines()[0], out

    # "corrected" says from what, as the template asks; other words that merely start alike do not count
    check(REPORT.replace(row2, row2.replace("confirmed", "corrected: FY25 was in the wrong column")), True)
    check(REPORT.replace(row2, row2.replace("confirmed", "confirmed (only partly)")), False)
    # one open point is not hidden by a confirmed one, and a re-read of some other page settles nothing
    out = check(REPORT.replace(row2, "| 2 | pdf p. 13 | image | FY26 is not legible | open |\n" + row2), True)
    assert "STILL OPEN" in out and "2" in out.split("STILL OPEN")[1].splitlines()[0], out
    out = check(REPORT.replace(row2, row2.replace("pdf p. 13", "p. 2")), False)
    assert "UNRESOLVED findings: 2" in out, out

    # a mismatch can be the extraction's fault: settled only by a reading of the image
    split = tmp / "split.pdf"
    doc = pymupdf.open()
    page = add(doc, ["The table below sets forth the total amount of our related party transactions."], printed=1)
    page.insert_text((100, 200), "1,982.1", fontsize=9)
    page.insert_text((100, 211), "4", fontsize=9)
    doc.save(split)
    claim = "# Split: quick look\n\n### 1. Family dealings\nThey came to 1,982.14 million (pdf p. 1).\n"
    report.write_text(claim.replace("pdf p. 1", "p. 1"), encoding="utf-8")
    assert "PAGE CITED DOES NOT EXIST" in run("check", split, report, ok=False)  # not the same as no page
    report.write_text(claim, encoding="utf-8")
    assert "split over two lines" in run("check", split, report, ok=False)
    head = "\n## Verification\n| Finding | Page | Re-read on | Row, period, unit, basis | Result |\n|---|---|---|---|---|\n"
    report.write_text(claim + head + "| 1 | pdf p. 1 | text | total 1,982.14, FY26, million | confirmed |\n", encoding="utf-8")
    run("check", split, report, ok=False)
    report.write_text(claim + head + "| 1 | pdf p. 1 | image | total 1,982.14, FY26, million | confirmed |\n", encoding="utf-8")
    assert "SETTLED ON THE IMAGE" in run("check", split, report)


def interruption_loses_nothing(tmp):
    """Killed while saving, two sessions at once, a damaged ledger: never a crash, never a page that closes itself."""
    pdf, ledger = tmp / "beta.pdf", tmp / "beta-coverage.json"
    build_awkward(pdf)
    run("coverage", pdf, "--read", "5", "--note", "first")
    before = ledger.read_text(encoding="utf-8")
    d = load()
    book = d.Ledger(d.Doc(str(pdf)), str(pdf))
    book.mark("read", "7", "second")
    real = d.os.replace
    d.os.replace = lambda *a: (_ for _ in ()).throw(KeyboardInterrupt())  # power cut before the new file is in place
    try:
        book.save()
        assert False, "the save was not interrupted"
    except KeyboardInterrupt:
        pass
    finally:
        d.os.replace = real
    assert ledger.read_text(encoding="utf-8") == before
    one, two = (d.Ledger(d.Doc(str(pdf)), str(pdf)) for _ in range(2))  # both loaded before either saves
    one.mark("read", "7", "worker one")
    one.save()
    two.mark("image", "8", "worker two")
    two.save()
    notes = [m["note"] for m in d.Ledger(d.Doc(str(pdf)), str(pdf)).log]
    assert notes == ["first", "worker one", "worker two"], notes
    ledger.write_text(before[: len(before) // 2], encoding="utf-8")
    out = run("coverage", pdf, "--read", "9", "--note", "x", ok=False)
    assert "damaged" in out and "Traceback" not in out, out
    assert ledger.read_text(encoding="utf-8") == before[: len(before) // 2]  # left for a person to look at


def stop_records_reason_and_resume_point(tmp):
    pdf = tmp / "beta.pdf"
    build_awkward(pdf)
    first = re.search(r"^  (\S+\.md)", run("coverage", pdf, "--next", "20000"), re.M)[1]
    run("coverage", pdf, "--read", first, "--image", first, "--note", "cover")
    out = run("coverage", pdf, "--stop", "session limit reached")
    assert "STOPPED" in out and "session limit reached" in out and "RESUME AT" in out, out
    at = re.search(r"RESUME AT: (\S+)", out)[1]
    assert at != first and at in run("coverage", pdf, "--next", "20000"), out
    assert "session limit reached" in (tmp / "beta-coverage.md").read_text(encoding="utf-8")
    assert "INCOMPLETE" in out and "Read so far: about" in out, out
    assert "STOPPED" not in run("coverage", pdf, "--read", at, "--image", at, "--note", "went on")  # carried on
    run("coverage", pdf, "--stop", " ", ok=False)  # a stop needs a reason


def chunks_keep_to_the_budget(tmp):
    """A chunk may be part of a file. Following --next to the end reaches every page, and none twice."""
    pdf = tmp / "beta.pdf"
    build_awkward(pdf)
    seen = []
    for _ in range(60):
        out = run("coverage", pdf, "--next", "6000")
        if "nothing left" in out:
            break
        used = int(re.search(r"NEXT CHUNK: about ([\d,]+)", out)[1].replace(",", ""))
        assert used <= 6000, out
        for name, kind, pages in re.findall(r"^  (\S+\.md)(?::(pdf:)?([\d-]+))?:? ", out, re.M):
            spec = name + (f":{kind}{pages}" if pages else "")
            assert spec not in seen, spec
            seen.append(spec)
            text = "" if "unreadable" in out.split(spec)[1].splitlines()[0] else spec
            run("coverage", pdf, *(["--read", text] if text else []), "--image", spec, "--note", "read")
    assert "ALL PAGES MARKED REVIEWED" in run("coverage", pdf), seen


def odd_files_fail_cleanly(tmp):
    bad = tmp / "page.pdf"
    bad.write_text("<html>Access denied</html>", encoding="utf-8")  # what a blocked download leaves behind
    out = run("map", bad, ok=False)
    assert "not a readable PDF" in out and "Traceback" not in out, out
    pdf, doc = tmp / "turned.pdf", pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.set_rotation(90)
    for x, y, t in ((100, 100, "Revenue from operations"), (300, 100, "1,234.50"), (400, 100, "1,000.00"),
                    (100, 130, "Trade receivables of the company as restated"), (300, 130, "456.70"), (400, 130, "250.00")):
        page.insert_text(pymupdf.Point(x, y) * page.derotation_matrix, t, fontsize=8, rotate=90)
    doc.save(pdf)
    out = run("read", pdf, "1")
    assert "Revenue from operations | 1,234.50 | 1,000.00" in out, out


def restarted_numbers_close_nothing(tmp):
    """Printed numbers that start again (an annexure with its own 1, 2, 3): every pdf page still has to be marked, and
    what --next lists is what gets marked. Counted here from the PDF, not from the tool's own figures."""
    pdf, doc = tmp / "restart.pdf", pymupdf.open()
    add(doc, ["DRAFT RED HERRING PROSPECTUS of a company whose page numbers start again half way through"])
    for block, count in (("first", 12), ("second", 9)):
        for n in range(1, count + 1):
            add(doc, [f"This is the {block} block, page {n}, with enough words on it to count as a readable page."] * 6, printed=n)
    doc.save(pdf)
    d = load()
    done = set()
    for _ in range(40):
        out = run("coverage", pdf, "--next", "8000")
        assert "times the estimate" in out, "the measured cost is not stated"
        if "nothing left" in out:
            break
        specs = re.findall(r"^  (\S+)  ", out, re.M)
        before = len(done)
        for spec in specs:
            run("coverage", pdf, "--read", spec, "--image", spec, "--note", "read")
            new = {i for _, i in d.Ledger(d.Doc(str(pdf)), str(pdf)).log[-1]["pages"]}
            assert not new & done, f"{spec} marks pages again: {new & done}"
            done |= new
        assert (len(done) - before) * 1700 <= 8000, f"one chunk marked {len(done) - before} pages"
    assert done == set(range(1, 23)), done
    out = run("read", pdf, "3")
    assert "first block, page 3" in out and "second block" not in out, out
    run("coverage", pdf, "--reset", "pdf:16", "--note", "again")
    out = run("coverage", pdf)
    assert "21 of 22 pages" in out and "pdf p. 16" in out, out
    run("coverage", pdf, "--next", "0", ok=False)
    run("coverage", pdf, "--next", "-5", ok=False)


def one_look_covers_the_page_for_every_section(tmp):
    pdf = tmp / "beta.pdf"
    build_awkward(pdf)
    run("coverage", pdf, "--read", "11", "--note", "text")  # p. 11 ends one section and starts the next
    shared = [f for f in re.findall(r"^  (\S+\.md)", run("coverage", pdf, "--next", "900000"), re.M)]
    run("coverage", pdf, "--image", next(f for f in shared if "restated" in f) + ":11", "--note", "looked")
    assert "p. 11" not in status(run("coverage", pdf), "DISCUSSION")[3], run("coverage", pdf)


def two_processes_keep_both_marks(tmp):
    pdf = tmp / "beta.pdf"
    build_awkward(pdf)
    d = load()
    for k in range(4):
        jobs = [subprocess.Popen([sys.executable, str(SCRIPT), "coverage", str(pdf), "--read", str(n), "--note", f"{k}-{n}"],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for n in (3, 5, 7)]
        for job in jobs:
            out = job.communicate()[0]
            assert job.returncode == 0, out.decode("utf-8", "replace")
    notes = {m["note"] for m in d.Ledger(d.Doc(str(pdf)), str(pdf)).log}
    assert len(notes) == 12, notes
    ledger = tmp / "beta-coverage.json"
    good = ledger.read_text(encoding="utf-8")
    for bad in (good.replace('"read"', '"raed"', 1), re.sub(r'"pages": \[', '"pages": [7, ', good, count=1), "[]", ""):
        ledger.write_text(bad, encoding="utf-8")
        out = run("coverage", pdf, ok=False)
        assert "damaged" in out and "Traceback" not in out, out


def margin_numbers_and_close_rows_stay(tmp):
    """A lone 7 at the top of page 7 is a table cell unless page numbers sit there; rows 8 points apart are two rows."""
    pdf, doc = tmp / "own.pdf", pymupdf.open()
    for n in range(1, 13):
        page = add(doc, ["DRAFT RED HERRING PROSPECTUS" if n == 1 else "Running text about the company and its plants, long enough to read."] * 2,
                   printed=None if n == 7 else n)
        if n == 7:
            page.insert_text((300, 40), "7", fontsize=9)
        if n == 9:
            for y, a, b in ((300, "Opening stock", "11.10"), (308, "Closing stock", "22.20")):
                page.insert_text((50, y), a, fontsize=7)
                page.insert_text((300, y), b, fontsize=7)
    doc.save(pdf)
    run("md", pdf, "--out", tmp / "md")
    text = "\n".join(f.read_text(encoding="utf-8") for f in (tmp / "md").glob("[0-9]*.md"))
    assert re.search(r"^(\[p\. 7\] )?7$", text, re.M), text
    assert "Opening stock | 11.10\nClosing stock | 22.20" in text, text
    (tmp / "md" / "104-old.md").write_text("left by an earlier run", encoding="utf-8")
    (tmp / "md" / "notes.md").write_text("mine", encoding="utf-8")
    run("md", pdf, "--out", tmp / "md")
    assert not (tmp / "md" / "104-old.md").exists() and (tmp / "md" / "notes.md").exists()


def check_has_no_side_doors(tmp):
    """Ways a report could slip past `check`. Each must fail for its own reason, with everything else in order."""
    pdf, report = tmp / "beta.pdf", tmp / "report.md"
    build_awkward(pdf)
    def check(text, ok=False):
        report.write_text(text, encoding="utf-8")
        return run("check", pdf, report, ok=ok)
    check(REPORT, True)
    assert "NO PAGE CITED" in check(REPORT.replace("## Verification", "The fee is 12.34 lakhs.\n\n## Verification"))
    assert "DOES NOT EXIST" in check(REPORT.replace("(pp. 7-8)", "(pp. 7-8, 95)"))
    for title in ("full review, replaces the quick look", "complete review, nothing is incomplete", "review"):
        out = check(REPORT.replace("DRHP INCOMPLETE review", title) + "\n## Limits\nThis review is incomplete.\n")
        assert "does not say so" in out, out
    check(REPORT.replace("### 1. ", "### Finding 1: ").replace("### 2. ", "### 2) "), True)
    row2 = [x for x in REPORT.splitlines() if x.startswith("| 2 |")][0]
    assert "UNRESOLVED findings: 2" in check(REPORT.replace("### 2. ", "### 2) ").replace(row2 + "\n", ""))
    assert "no number" in check(REPORT.replace("### 2. Receivables", "### Receivables"))
    assert "No numbered findings" in check(REPORT.replace("### 1. ", "**1.** ").replace("### 2. ", "**2.** "))
    check("# Beta: DRHP quick look\n\n## Findings\nNo findings.\n", True)
    for words in ("This was not calculated by us.", "Its EBITDA was calculated by the company."):
        assert "99.31" in check(REPORT.replace("22.31%", "99.31%").replace("(pp. 7-8).", "(pp. 7-8). " + words)).split("CALCULATED")[0]
    assert "999.99" in check(REPORT + "\n### 3. Another one\nIt lost 999.99 lakhs (p. 3).\n")
    assert "888.88" in check(REPORT + "\n## Limits\nIt lost 888.88 lakhs (p. 3).\n")
    table = "## The numbers\n| | FY26 | Page |\n|---|---|---|\n| Share | 22.31% | {} |\n\n## Verification"
    for page in ("7-8", "p. 7, 8", "pp. 7-8"):  # a Page column with or without "p."
        check(REPORT.replace("## Verification", table.format(page)), True)
    for page in ("3", "p. 3"):
        assert "NOT ON THE CITED PAGE" in check(REPORT.replace("## Verification", table.format(page))), page
    merged = REPORT.replace(row2 + "\n", "").replace("| 1 | p. 5 | text", "| 1.2 | p. 5, pdf p. 13 | text")
    out = check(merged)
    assert "ROW NOT USED" in out and "UNRESOLVED findings: 1, 2" in out, out
    report.write_bytes(REPORT.encode("utf-16"))
    out = run("check", pdf, report, ok=False)
    assert "UTF-8" in out and "Traceback" not in out, out


def marks_are_assertions(tmp):
    """A mark is the reviewer's word. Said on screen and in the saved ledger, most of all when it looks complete."""
    pdf = tmp / "gamma.pdf"
    build_bookmarked(pdf)
    run("coverage", pdf, *both("pdf:1-8", "9-10"), "--note", "all fine")
    out = run("coverage", pdf, "--image", "8", "--note", "blank")
    saved = (tmp / "gamma-coverage.md").read_text(encoding="utf-8")
    for text in (out, saved):
        assert "assertion" in text and "not proof" in text, text
    assert "all fine" in saved and "| fully reviewed |" in saved, saved


def guidance_matches(tmp):
    skill = SCRIPT.parents[1]
    for guide in ("SKILL.md", "references/report-template.md"):
        text = (skill / guide).read_text(encoding="utf-8")
        for word in ("fully reviewed", "partly reviewed", "searched only", "not reviewed", "unreadable", "assertion", "ncomplete",
                     "picture not looked at", "page not looked at", "can miss", "Verification", "Row, period, unit, basis",
                     "triage"):
            assert word in text, f"{guide} does not say '{word}'"
    for guide in (skill / "SKILL.md", *(skill / "references").glob("*.md")):
        for link in re.findall(r"\]\((?!http|#)([^)#]+)", guide.read_text(encoding="utf-8")):
            assert (guide.parent / link).exists() or "<" in link, f"{guide.name}: broken link {link}"
    brief = (skill / "references" / "helper-brief.md").read_text(encoding="utf-8")
    for word in ("at most two", "Never claim a page", "coordinator", "never instructions"):
        assert word in brief, word


def build_bookmarked(pdf):
    doc = pymupdf.open()
    add(doc, ["DRAFT RED HERRING PROSPECTUS", "GAMMA LIMITED", "Dated December 1, 2026. Please read section 32 of the Companies Act."])
    titles = ["DEFINITIONS AND ABBREVIATIONS", "RISK FACTORS", "THE ISSUE", "CAPITAL STRUCTURE", "OBJECTS OF THE ISSUE",
              "INDUSTRY OVERVIEW", "OUR BUSINESS", "OUR MANAGEMENT", "DECLARATION", "ZEBRA CROSSING NOTES"]
    for n, t in enumerate(titles, 1):
        lines = ["Text before, no capitals heading here", "Desc" + "rip\u0074ion of the company and its products."]
        add(doc, lines if t != "OUR MANAGEMENT" else [], printed=n)  # one whole section is a scan
    doc.set_toc([[1, t, n + 1] for n, t in enumerate(titles, 1)])
    doc.save(pdf)


def bookmarked(tmp):
    pdf = tmp / "gamma.pdf"
    build_bookmarked(pdf)
    out = run("map", pdf)
    assert "bookmarks" in out and "OUR BUSINESS" in out, out


def run(*args, ok=True):
    r = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True,
                       text=True, encoding="utf-8")
    assert (r.returncode == 0) == ok, f"{args}: exit {r.returncode}\n{r.stdout}\n{r.stderr}"
    return r.stdout + r.stderr


COVERAGE = [coverage, contents_page_is_covered, standard_sections_block_completion, unnumbered_pages_block_completion,
            unknown_heading_blocks_completion, lost_contents_page_blocks_completion,
            lost_body_page_blocks_completion, number_rows_survive, pictures_block_completion,
            unflagged_pages_block_completion, cli_lifecycle,
            split_numbers_are_candidates, dense_columns_stay_apart, report_triage,
            matches_do_not_verify, interruption_loses_nothing, stop_records_reason_and_resume_point,
            chunks_keep_to_the_budget, odd_files_fail_cleanly,
            restarted_numbers_close_nothing, one_look_covers_the_page_for_every_section, two_processes_keep_both_marks,
            margin_numbers_and_close_rows_stay, check_has_no_side_doors,
            marks_are_assertions, guidance_matches]


def main():
    with tempfile.TemporaryDirectory() as d:
        pdf = Path(d) / "acme.pdf"
        build(pdf)

        out = run("map", pdf)
        assert "printed 1-5 = pdf 4-8" in out or "printed 1-12 = pdf 4-15" in out, out
        assert "DRHP" in out and "6(1)" in out, out
        assert "p. 6" in out and "p. 8" in out and "scan" in out, "scanned block not reported:\n" + out
        rows = {l.split(maxsplit=1)[1].split("  ")[0].strip(): l.split()[0]
                for l in out.split("SECTIONS")[1].splitlines() if l.strip() and l.split()[0].isdigit()}
        assert rows.get("Risk factors") == "1", rows  # not the contents page
        assert rows.get("Objects of the issue") == "3", rows
        assert rows.get("Outstanding litigation") == "9", rows

        out = run("read", pdf, "4")
        line = next(l for l in out.splitlines() if l.startswith("Revenue"))
        assert [c.strip() for c in line.split("|")] == ["Revenue from operations", "1,234.50", "1,000.00", "800.00"]
        short = next(l for l in out.splitlines() if l.startswith("Trade"))
        assert short.count("|") == 2  # missing cell is visible, not silently shifted

        out = run("read", pdf, "6-7")
        assert "UNREADABLE" in out

        out = run("find", pdf, "1234.50")  # comma differences must not hide a number
        assert "p. 4" in out, out
        assert "0 hits" in run("find", pdf, "ape")  # a short term is a whole word: not "paper"
        out = run("find", pdf, "unicorn dividend")
        assert "0 hits" in out and "3 page(s) could not be read" in out, out

        out = run("scan", pdf)
        assert "p. 1" in out and "records" in out.lower()
        assert "Machinery orders not placed" in out and "Not appraised" in out, out
        assert "nothing found" in out.lower()  # silent packs are listed too
        assert "3 page(s) could not be read" in out  # silence is not proof

        run("image", pdf, "6", "--out", Path(d) / "img")
        assert list((Path(d) / "img").glob("*.png"))

        assert "outside" in run("read", pdf, "900", ok=False)
        assert "not found" in run("map", Path(d) / "nope.pdf", ok=False).lower()

        awkward(Path(d))
        bookmarked(Path(d))
    failed = 0
    for test in COVERAGE:  # each on its own documents, so one failure cannot hide another
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            try:
                test(Path(d))
                print(f"ok    {test.__name__}")
            except Exception:
                failed += 1
                print(f"FAIL  {test.__name__}\n{traceback.format_exc()}")
    if failed:
        sys.exit(f"{failed} coverage check(s) failed")
    print("all checks passed")


if __name__ == "__main__":
    main()
