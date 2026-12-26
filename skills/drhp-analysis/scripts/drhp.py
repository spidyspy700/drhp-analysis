"""Read an Indian IPO offer document (DRHP / UDRHP / RHP) by its printed page numbers.

    drhp.py md    FILE.pdf --out DIR           split into one Markdown file per section + index.md (do this first)
    drhp.py map   FILE.pdf                     document type, page numbering, unreadable pages, sections
    drhp.py read  FILE.pdf 120-128             text of printed pages, table columns separated by |
    drhp.py find  FILE.pdf "term" ["term" ...] every page where a phrase or number appears
    drhp.py scan  FILE.pdf                     sweep for phrases that often mark a problem
    drhp.py names FILE.pdf                     companies and firms named, those in two or more roles first
    drhp.py diff  OLD.pdf NEW.pdf              what changed, section by section (DRHP against RHP)
    drhp.py coverage FILE.pdf                  ledger of what the reviewer says was read, every page; --next = next chunk
    drhp.py check FILE.pdf REPORT.md           triage: what in the report must be re-read on its page, and what is still open
    drhp.py image FILE.pdf 340 --out DIR       render pages to PNG (scans, garbled pages, doubtful digits)

Pages are printed pages (what the document's own cross-references use). Prefix with pdf: for raw
pdf pages, e.g. "pdf:1-3" for the cover. Needs only PyMuPDF. Works offline; writes only the files of
`md` and `image`, and the ledger of `coverage` (FILE-coverage.json and .md beside the PDF).

The approach (vote on the page offset, flag unreadable pages, rebuild rows from word positions) follows
parinshahAIbuilder/ipo-offer-document-review (MIT); the code here is written from scratch.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date
from functools import cached_property
from pathlib import Path

import pymupdf

MIN_CHARS = 60         # fewer than this on a page = scan, outlines or blank
MAX_ODD = 0.10         # more than this share of impossible characters = garbled text layer
CHARS_PER_TOKEN = 2.5  # measured on two real DRHPs, 2026-12-23: 1.8 (number tables) to 2.8 (prose), 2.5 overall
IMAGE_TOKENS = 1700    # one A4 page looked at with `image` at 110 dpi: measured 1,650 (170 dpi: 3,640)
PART_TOKENS = 18000    # longer sections are split so that one file fits in one read

# name, the document's own heading, what to do with it in a QUICK LOOK. A full review reads every page
SECTIONS = [
    ("Table of contents", r"(TABLE OF )?CONTENTS", "skip"),
    ("Definitions", r"DEFINITIONS AND ABBREVIATIONS", "skip"),
    ("Conventions", r"(CERTAIN CONVENTIONS|PRESENTATION OF FINANCIAL|CURRENCY OF PRESENTATION).*", "skip"),
    ("Forward-looking statements", r"FORWARD.?LOOKING STATEMENTS?", "skip"),
    ("Summary of the offer document",
     r"(SUMMARY OF (THE |THIS )?(OFFER|ISSUE|DRAFT RED HERRING|RED HERRING)? ?(DOCUMENT|PROSPECTUS)|(OFFER|ISSUE) DOCUMENT SUMMARY)", "read"),
    ("Risk factors", r"RISK FACTORS", "read"),
    ("The issue", r"THE (OFFER|ISSUE)", "read"),
    ("Summary financials", r"SUMMARY (OF )?(RESTATED )?(CONSOLIDATED |STANDALONE )?FINANCIAL (INFORMATION|STATEMENTS)", "skim"),
    ("Contingent liabilities", r"SUMMARY OF CONTINGENT LIABILITIES", "read"),
    ("Related party transactions", r"(SUMMARY OF )?RELATED PARTY TRANSACTIONS?", "read"),
    ("General information", r"GENERAL INFORMATION", "skim"),
    ("Capital structure", r"CAPITAL STRUCTURE", "read"),
    ("Objects of the issue", r"OBJECTS? OF THE (OFFER|ISSUE)", "read"),
    ("Basis for issue price", r"BASIS (FOR|OF) (THE )?(OFFER|ISSUE) PRICE", "read"),
    ("Tax benefits", r"STATEMENT OF (POSSIBLE )?(SPECIAL )?(DIRECT )?TAX BENEFITS", "skip"),
    ("Industry overview", r"(OUR )?INDUSTRY( OVERVIEW)?", "skim"),
    ("Our business", r"(OUR BUSINESS|BUSINESS OVERVIEW|OVERVIEW OF (OUR )?BUSINESS)", "read"),
    ("Key regulations", r"KEY (INDUSTRY |INDUSTRIAL )?REGULATIONS?.*", "skip"),
    ("History and corporate matters", r"(OUR )?HISTORY AND .*", "skim"),
    ("Our management", r"OUR MANAGEMENT", "skim"),
    ("Promoters and promoter group", r"OUR PROMOTERS?.*", "read"),
    ("Group companies", r"(OUR )?GROUP COMPAN(Y|IES)", "read"),
    ("Dividend policy", r"DIVIDEND POLICY", "skim"),
    ("Restated financials", r"(RESTATED|AUDITED) (CONSOLIDATED |STANDALONE )?FINANCIAL (INFORMATION|STATEMENTS)", "read"),
    ("Proforma financials", r"(UNAUDITED )?PRO ?FORMA .*FINANCIAL (INFORMATION|STATEMENTS)", "read"),
    ("Other financial information", r"OTHER FINANCIAL INFORMATION", "read"),
    ("Capitalisation statement", r"CAPITALI[SZ]ATION STATEMENT", "skim"),
    ("Financial indebtedness", r"(STATEMENT OF )?FINANCIAL INDEBTEDNESS", "read"),
    ("MD&A", r"MANAGEMENT.?S DISCUSSIONS? (AND|&) ANALYSIS.*", "read"),
    ("Outstanding litigation", r"OUTSTANDING LITIGATIONS? AND (OTHER )?MATERIAL DEVELOP\w+", "read"),
    ("Government approvals", r"GOVERNMENT AND OTHER .*APPROVALS", "skim"),
    ("Regulatory disclosures", r"OTHER REGULATORY AND STATUTORY DISCLOSURES?", "skim"),
    ("Terms of the issue", r"TERMS OF THE (OFFER|ISSUE)", "skip"),
    ("Issue structure", r"(OFFER|ISSUE) STRUCTURE", "skip"),
    ("Issue procedure", r"(OFFER|ISSUE) PROCEDURE", "skip"),
    ("Foreign ownership", r"RESTRICTIONS? ON FOREIGN .*", "skip"),
    ("Articles of Association", r".*(ARTICLES OF ASSOCIATION|PROVISIONS OF (THE )?ARTICLES).*", "skip"),
    ("Material contracts", r"MATERIAL CONTRACTS AND .*", "skim"),
    ("Declaration", r"DECLARATIONS?", "skip"),
]
NO_SECTION = "PAGES IN NO SECTION"  # anything split() lost: shown as a gap, never dropped
ASSERTION = ("Marks are the reviewer's own assertions that pages were read. They are not proof that the text was read, "
             "understood or judged correctly: this script cannot check that.")
LIMITS = ("Every page has to be looked at as an image, because the script's own search for pictures and drawings can miss some: "
          "a page without a flag is not known to be free of them.")
MARGIN = 0.10  # page numbers sit in the top or bottom tenth of the page
# Reading order of a full review: facts first, the company's pitch after them. The rest come last, in document order;
# nothing is left out.
ORDER = ["Front pages", "Objects of the issue", "The issue", "Capital structure", "Summary financials", "Contingent liabilities",
         "Related party transactions", "Restated financials", "Proforma financials", "Other financial information",
         "Promoters and promoter group", "Group companies", "Our management", "Outstanding litigation", "Risk factors",
         "Summary of the offer document", "Basis for issue price", "Capitalisation statement", "Financial indebtedness", "MD&A",
         "Our business", "Industry overview", "History and corporate matters", "Government approvals", "Key regulations",
         "Regulatory disclosures", "General information", "Material contracts", "Articles of Association", "Terms of the issue",
         "Dividend policy", "Tax benefits", "Definitions"]
PREFIX = r"SECTION [IVXL\d]+ ?[:\-–—. ]*"
PRINTED = re.compile(r"(?:p ?a ?g ?e)? ?[|\-–]? ?(\d{1,4}) ?(?:(?:of|/) ?\d{1,4}|[|\-–]? ?p ?a ?g ?e|[|\-–])?", re.I)

# Letters some fonts lose when text is extracted; each checked against the page image in a real filing.
GLYPHS = {"ࢢ": "ti", "ࢰ": "tti", "\u0ade": " "}
GLYPHS |= {chr(c): unicodedata.normalize("NFKC", chr(c)) for c in range(0xFB00, 0xFB07)}
GLYPHS = str.maketrans(GLYPHS)

# A hit is a page to read, not a finding: many of these phrases are also used in harmless boilerplate.
PACKS = [
    ("Missing company records", r"(unable|not able|been able) to (trace|locate)|untraceable|not traceable|records .{0,40}(missing|not available)"),
    ("Late or wrong statutory filings", r"delay(s|ed)? in (filing|payment|deposit)|compounding application|adjudication application|inadvertent"),
    ("Machinery orders not placed", r"(yet to|not yet|not) (been )?placed? .{0,30}orders?|orders? .{0,60}yet to be placed"),
    ("Not appraised", r"not (been )?(independently )?appraised"),
    ("Management estimates", r"(based on|per) (our )?(management|internal).{0,12} estimates"),
    ("Negative cash flow", r"negative (net )?cash flows?"),
    ("Past losses", r"(incurred|reported|had) .{0,20}(net )?loss(es)? in|history of (net )?losses"),
    ("Customer concentration", r"top (ten|10|five|5|three|3) customers?|significant (portion|part) of our revenues?"),
    ("No long-term contracts", r"(do not|not) (have|enter into|entered into) .{0,40}long[- ]term (contracts?|agreements?|arrangements?)"),
    ("Paid industry report", r"commissioned (and|by)|exclusively (commissioned|for the purpose)|paid for by (us|our company)"),
    ("Auditor's remarks", r"emphasis of matter|qualified opinion|adverse opinion|disclaimer of opinion|material uncertainty|going concern"),
    ("Auditor changed or resigned", r"resign\w* .{0,40}auditors?|auditors? .{0,60}resign|changes? in (the )?(statutory )?auditors?"),
    ("Estimate or policy changed", r"change in (accounting )?(estimates?|polic(y|ies))|revised .{0,20}useful li(fe|ves)"),
    ("One-off income", r"exceptional items?|liabilities (no longer required )?written back|provisions? written back|gain on (sale|disposal)"),
    ("Pledge or encumbrance", r"pledged?\b|encumbr(ance|ances|ered)"),
    ("Loans recallable at any time", r"(recalled|repayable|callable) (at any time|on demand)"),
    ("Default or covenant breach", r"default(ed)? in (re)?payment|breach(es)? of .{0,20}covenants?|not (complied|in compliance) with .{0,30}covenants?|waivers? from .{0,20}lenders?"),
    ("Weak credit rating signals", r"issuer not co-?operating|downgrad(e|ed)|rating .{0,20}withdrawn"),
    ("Promoter conflict of interest", r"similar line of business|same line of (business|activity)|conflicts? of interest|compet(e|es|ing) with (us|our company)"),
    ("Payment to insiders from the issue", r"proceeds .{0,80}(paid|payable) to .{0,30}(promoters?|directors?)"),
    ("Regulator or police action", r"show[- ]cause notice|enforcement directorate|first information report|settlement (application|order)|debarred|search and seizure"),
    ("Property or lease weakness", r"(not|do not) own .{0,40}(registered office|premises|land)|not (duly )?(registered|stamped)|leases? .{0,30}expired?"),
    ("Approvals pending", r"(yet to|not yet) (apply|applied|receive|received|obtain|obtained)"),
    ("Shares issued cheaply before the IPO", r"(lower than|below) the (offer|issue) price"),
]


def die(message):
    print(message, file=sys.stderr)
    sys.exit(1)


def write_file(path, text):
    """Whole or not at all: an interruption leaves the old file in place."""
    new = path.with_name(f"{path.name}.{os.getpid()}.new")
    for wait in (0.1, 0.5, 2, None):
        try:
            new.write_text(text, encoding="utf-8")
            return os.replace(new, path)
        except OSError:  # Windows: another program (a virus scan, a viewer) has it open just now
            if wait is None:
                new.unlink(missing_ok=True)
                raise
            time.sleep(wait)


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def odd_share(text):
    """Share of characters that have no business in an English or Indian-language filing."""
    chars = [c for c in text if not c.isspace()]
    fine = sum(" " < c <= "~" or "\u00a0" <= c <= "\u024f" or "\u0900" <= c <= "\u0dff"
               or "\u2000" <= c <= "\u27ff" or "\ue000" <= c <= "\uf8ff" for c in chars)
    return 1 - fine / len(chars) if chars else 0


class Doc:
    """One offer document: cleaned page text, printed page numbers, unreadable pages, sections."""

    def __init__(self, path):
        if not Path(path).is_file():
            die(f"File not found: {path}")
        try:
            self.pdf = pymupdf.open(path)
        except Exception as error:
            die(f"{path} is not a readable PDF ({error}). A blocked or cut-off download looks like this: get the file again.")
        if not self.pdf.is_pdf or not self.pdf.page_count:
            die(f"{path} is not a readable PDF. A blocked download can leave a web page under a .pdf name: get the file again.")
        if self.pdf.needs_pass:
            die("The PDF is password protected. Save an unlocked copy first.")
        self.texts = [page.get_text().translate(GLYPHS) for page in self.pdf]
        self.printed = printed_numbers(self.texts)
        self.bad = {}
        for i, text in enumerate(self.texts, 1):
            if len(text.strip()) < MIN_CHARS:
                self.bad[i] = "no text: a scan, a picture or a blank page"
            elif odd_share(text) > MAX_ODD:
                self.bad[i] = "garbled text"
        self.contents = contents_pages(self.texts)
        self.method, self.sections = find_sections(self)

    @cached_property
    def visual(self):
        """Readable pages that also hold a picture or a drawing, whose content the text may not have."""
        out, seen = [], set()
        for i, page in enumerate(self.pdf, 1):
            pictures = {x["digest"] for x in page.get_image_info(hashes=True)}
            new, seen = pictures - seen, seen | pictures  # a logo on every page is asked for once
            if i not in self.bad and (new or drawn(page)):
                out.append(i)
        return out

    @cached_property
    def splits(self):
        return {i: note for i, page in enumerate(self.pdf, 1) if i not in self.bad and (note := split_note(page))}

    def label(self, i):
        return f"p. {self.printed[i]}" if self.printed.get(i) else f"pdf p. {i}"

    def section(self, i):
        name = "front pages"
        for title, start in self.sections:
            if start > i:
                break
            name = title
        return name

    def searchable(self):
        """One line per page, digit-group commas removed, so 1,234.50 and 1234.50 match each other."""
        return [re.sub(r"(?<=\d),(?=\d)", "", squash(t)) for t in self.texts]

    def unread_note(self):
        if self.bad:
            pages = ", ".join(self.label(i) for i in self.bad)
            print(f"\nNote: {len(self.bad)} page(s) could not be read and were not searched ({pages}), "
                  "so 0 hits does not prove something is absent.")


def drawn(page):
    """True for a drawing that is not just table rules and shading: curves, slanting lines, several colours, or bars."""
    colours, bars = set(), defaultdict(set)
    for group in page.get_drawings():
        fill = group.get("fill")
        if fill and max(fill) - min(fill) > 0.15:
            colours.add(tuple(round(c, 1) for c in fill))
        for kind, *item in group["items"]:
            if kind == "c" or kind == "l" and abs(item[0].x - item[1].x) > 2 and abs(item[0].y - item[1].y) > 2:
                return True
            if kind == "re" and fill and min(fill) < 0.95 and min(item[0].width, item[0].height) > 4:
                r = item[0]  # bars: same thickness, standing on one line, different lengths
                bars["up", round(r.width), round(r.y1)].add(round(r.height))
                bars["across", round(r.height), round(r.x0)].add(round(r.width))
    return len(colours) >= 3 or any(len(sizes) >= 3 for sizes in bars.values())


def printed_numbers(texts):
    """{pdf page: printed page}. The gap between the two can change inside one document, for example when
    audited accounts without page numbers are inserted, so each page is matched against its neighbours."""
    gaps = {}
    for i, text in enumerate(texts, 1):
        lines = [squash(x) for x in text.splitlines() if x.strip()]
        found = (PRINTED.fullmatch(x) for x in lines[:3] + lines[-5:])
        gaps[i] = {i - int(m[1]) for m in found if m and 0 < int(m[1]) <= i}
    gap_of = {}
    for i, options in gaps.items():
        support = {g: sum(g in gaps.get(j, ()) for j in range(i - 6, i + 7) if j != i) for g in options}
        best = max(support, key=support.get, default=None)
        if best is not None and support[best] >= 2:
            gap_of[i] = best
    known = sorted(gap_of)
    if known:  # pages without a number of their own, between two pages that agree
        for a, b in zip(known, known[1:]):
            if gap_of[a] == gap_of[b]:
                gap_of.update({j: gap_of[a] for j in range(a + 1, b)})
        first = known[0]
        gap_of.update({j: gap_of[first] for j in range(gap_of[first] + 1, first)})
    # A printed number has to mean one page. Where numbering starts again, the longest run keeps its numbers and the
    # pages of the other run are treated as unnumbered: cited, listed and marked as pdf p. N.
    size, owner = Counter(gap_of.values()), {}
    for i, g in sorted(gap_of.items(), key=lambda x: (-size[x[1]], x[0])):
        owner.setdefault(i - g, i)
    return {i: i - g for i, g in sorted(gap_of.items()) if owner[i - g] == i}


def ranges(numbers):
    out = []
    for n in numbers:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def classify(title):
    for name, pattern, advice in SECTIONS:
        if re.fullmatch(pattern, title, re.I):
            return name, advice
    return title, "skim"


def contents_pages(texts):
    out = []
    for i, text in enumerate(texts[:15], 1):
        top = [squash(x) for x in text.splitlines() if x.strip()][:8]
        dotted = len(re.findall(r"\.{5,}\s*\d{1,3}\b", text))
        if any(re.fullmatch(r"(TABLE OF )?CONTENTS?|INDEX", x, re.I) for x in top) or (out and out[-1] == i - 1 and dotted >= 5):
            out.append(i)
    return out


def tidy(titles):
    """Drop the 'SECTION II:' prefix, and group headings that start on the same page as their first child."""
    out = []
    for title, page in titles:
        parent = re.match(PREFIX, title, re.I)
        name = squash(re.sub("^" + PREFIX, "", title, flags=re.I)).strip(" .:-–")
        if out and out[-1][2] and out[-1][1] == page:
            out.pop()
        if name and not (out and out[-1][0].upper() == name.upper()):
            out.append((name, page, bool(parent)))
    return sorted(((name, page) for name, page, _ in out), key=lambda x: x[1])


def key(text):
    return re.sub(r"[^A-Z]", "", text.upper())


def heading_line(lines, title):
    """Index of the line where this heading starts, or None. A heading may wrap over several lines."""
    want = key(re.sub("^" + PREFIX, "", title, flags=re.I))
    for n, line in enumerate(lines):
        got = key(re.sub("^" + PREFIX, "", line.strip(), flags=re.I))
        if got and (got == want or len(got) >= 12 and want.startswith(got)) and line.upper() == line:
            return n
    return None


def find_sections(doc):
    """(how they were found, [(title, first pdf page)]): bookmarks, else contents page, else headings."""
    marks = tidy([(squash(t), p) for level, t, p in doc.pdf.get_toc() if level <= 2 and p > 0])
    if sum(classify(t)[0] != t for t, _ in marks) >= 8:
        return "PDF bookmarks", marks

    flat = squash(" ".join(doc.texts[i - 1] for i in doc.contents))
    flat = re.sub(r"^.*?(TABLE OF CONTENTS|CONTENTS|INDEX)\b", "", flat, flags=re.I)
    entries = re.findall(r"(\S.*?)[ .]*\.{3,}[ .]*(\d{1,3})\b", flat)
    if len(entries) < 8:  # contents set as a table, without dots
        entries = re.findall(r"([A-Z][A-Z ’'&,:()\-–]{6,}?) (\d{1,3})(?= [A-Z]|$)", flat)
    page_of = {n: i for i, n in reversed(doc.printed.items())}
    listed = []
    for title, n in entries:
        i = page_of.get(int(n))
        if i:
            for j in (i, i + 1, i - 1, i + 2, i - 2):  # contents pages are often a page or two out
                if 0 < j <= len(doc.texts) and j not in doc.contents and heading_line(doc.texts[j - 1].splitlines(), title) is not None:
                    i = j
                    break
            listed.append((title, i))
    listed = tidy(listed)
    if sum(classify(t)[0] != t for t, _ in listed) >= 6:
        return "the contents page", listed

    found = {}
    for i, text in enumerate(doc.texts, 1):
        if i in doc.contents:
            continue
        for line in [squash(x) for x in text.splitlines() if x.strip()][:6]:
            title = re.sub("^" + PREFIX, "", line, flags=re.I)
            name = classify(title)[0]
            if title.upper() == title and name != title and name not in found:
                found[name] = (title, i)
    return "headings in the text (check against the contents page)", sorted(found.values(), key=lambda x: x[1])


FIGURE = re.compile(r"[(₹\-−]*(?:\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+\.\d+)[)%]*")  # a complete figure: 5,325 or 71.94
MONTH = re.compile(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?", re.I)
SPLIT_NOTE = ("CHECK ON THE IMAGE: one number may be split over two lines in a narrow cell. Guessed from the position only, not verified, "
              "and this can miss some: ")


def cell(word):
    return FIGURE.fullmatch(word) or word in ("N.A.", "N.A", "NIL", "Nil")


def placed_words(page):
    """Words with their place on the page as it is seen, also when the page is turned."""
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        if page.rotation:
            x0, y0, x1, y1 = pymupdf.Rect(x0, y0, x1, y1) * page.rotation_matrix
        yield x0, y0, x1, y1, word


def split_numbers(page):
    """[(upper part, lower part, what they would make)]: candidates only. Nothing is ever joined in the text."""
    words, out = [*placed_words(page)], []
    for x0, y0, x1, y1, upper in words:
        if not re.fullmatch(r"[(₹\-−]*\d[\d,]*(\.\d?|,)?", upper) or not re.search(r"[.,]", upper):
            continue
        before = [w[4] for w in words if abs(w[3] - y1) < 2 and 0 <= x0 - w[2] < 8]
        if any(MONTH.fullmatch(w) for w in before):
            continue  # "June 30," above an amount
        for a0, b0, a1, b1, lower in words:
            under = 0.6 * (y1 - y0) < b0 - y0 < 1.35 * (y1 - y0) and a0 < x1 and a1 > x0
            if under and re.fullmatch(r"\d{1,3}(\.\d+)?[)%]*", lower):
                whole = upper + lower
                if re.fullmatch(r"[(₹\-−]*(\d{1,3}(,\d{2,3})*,\d{3}|\d{1,3})\.\d\d[)%]*", whole):
                    out.append((upper, lower, whole))
                elif re.search(r",\d\d?$", upper) and re.fullmatch(r"[(₹\-−]*\d{1,3}(,\d{2,3})*,\d{3}[)%]*", whole):
                    out.append((upper, lower, whole))  # "21,30" above "0": no whole number ends in a group of two
    return out


def split_note(page):
    found = split_numbers(page)
    return SPLIT_NOTE + "; ".join(f"'{a}' above '{b}' = {c}?" for a, b, c in found) if found else ""


def placed_rows(page, tolerance=2.5, gap=10.0):
    """Rebuild lines from word positions; a wide gap between words becomes ' | '.

    Plain text extraction can slide a figure under the wrong year when a cell is empty. Here a row
    with fewer separators than its neighbours shows that a cell is missing. Returns [(place, text)], place being
    0 at the top edge and 1 at the bottom edge.
    """
    lines = []
    for x0, y0, x1, y1, word in sorted(placed_words(page), key=lambda w: (w[3], w[0])):
        word = word.translate(GLYPHS)
        if lines and abs(lines[-1][0] - y1) <= tolerance:
            lines[-1][1].append((x0, x1, word))
        else:
            lines.append((y1, [(x0, x1, word)]))
    out = []
    for y, words in lines:
        words.sort()
        text, last = words[0][2], words[0][1]
        for x0, x1, word in words[1:]:
            apart = x0 - last > gap or cell(text.rsplit(" ", 1)[-1]) and cell(word)  # two whole figures are two cells
            text += (" | " if apart else " ") + word
            last = x1
        out.append((y / page.rect.height, text))
    return out


def rows(page):
    return [text for _, text in placed_rows(page)]


def parse_pages(spec, doc):
    raw = spec.lower().startswith("pdf:")
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", spec[4:] if raw else spec)
    if not m:
        die(f"Bad page range '{spec}'. Use 120 or 120-128, or pdf:1-3 for raw pdf pages.")
    first, last = int(m[1]), int(m[2] or m[1])
    if raw or not doc.printed:
        pages = [i for i in range(first, last + 1) if 0 < i <= len(doc.texts)]
    else:
        pages = [i for i, n in doc.printed.items() if first <= n <= last]
    if not pages:
        die(f"'{spec}' is outside the document (printed pages up to {max(doc.printed.values(), default=0)}, "
            f"pdf pages up to {len(doc.texts)}).")
    return pages


def unreadable(doc, i):
    return f"UNREADABLE ({doc.bad[i]}): use `image` on pdf:{i} and read the picture"


def describe(doc):
    front = squash(" ".join(doc.texts[:4]))
    if re.search(r"UPDATED DRAFT RED HERRING PROSPECTUS", front, re.I):
        kind = "UDRHP (updated draft after a confidential filing)"
    elif re.search(r"DRAFT RED HERRING PROSPECTUS", front, re.I):
        kind = "DRHP (draft)"
    elif re.search(r"RED HERRING PROSPECTUS", front, re.I):
        kind = "RHP (final before bidding)"
    else:
        kind = "not recognised: check the cover"
    sme = re.search(r"NSE EMERGE|EMERGE PLATFORM|BSE SME|SME PLATFORM|CHAPTER IX|Regulation 229", front, re.I)
    route = re.search(r"Regulations? (6 ?\([12]\)|229 ?\([123]\))", front, re.I)
    lines = [f"Document: {kind}",
             f"Board: {'SME platform' if sme else 'main board (no SME wording on the cover)'}",
             f"Route: {'Regulation ' + route[1] if route else 'not on the cover'}",
             f"Pages: {len(doc.texts)} pdf pages"]
    if doc.pdf.is_repaired:
        lines.append("WARNING: the PDF was damaged and has been repaired on opening. Pages may be missing: compare with the contents page")
    runs = []
    for i, n in doc.printed.items():
        if runs and i - n == runs[-1][1] - runs[-1][3] and i == runs[-1][1] + 1:
            runs[-1][1], runs[-1][3] = i, n
        else:
            runs.append([i, i, n, n])
    lines += [f"Numbering: printed {c}-{d} = pdf {a}-{b}" for a, b, c, d in runs]
    loose = [f"{a}-{b}" if a != b else str(a) for a, b in ranges([i for i in range(1, len(doc.texts) + 1) if i not in doc.printed])]
    if loose:
        lines.append(f"Numbering: no printed number, or one already used by another page, on pdf {', '.join(loose)} (cite these as pdf p. N)")
    lines += [f"Unreadable: {doc.label(i)} (pdf {i}), {why}" for i, why in doc.bad.items()]
    if not doc.bad:
        lines.append("Unreadable: none found")
    lines.append(f"Pictures or drawings found by the script: {spans(doc, doc.visual) or 'none found'} (it can miss some)")
    lines.append(f"Sections found from: {doc.method}")
    return lines


def cmd_map(doc, args):
    print("\n".join(describe(doc)) + "\n\nSECTIONS")
    for title, i in doc.sections:
        name, advice = classify(title)
        print(f"  {doc.printed.get(i) or 'pdf ' + str(i):>7}  {name}  (pdf {i}, {advice})" + (f"  [{title}]" if name != title else ""))
    here = {classify(t)[0] for t, _ in doc.sections}
    missing = [n for n, _, advice in SECTIONS if advice == "read" and n not in here]
    if missing:
        print("  not seen as separate sections: " + ", ".join(missing))


def split(doc):
    """[(title, [(pdf page, [lines])])]: every page's rows, cut where a new heading starts mid-page."""
    everything = [(i, [(0.5, unreadable(doc, i))] if i in doc.bad else placed_rows(page)) for i, page in enumerate(doc.pdf, 1)]
    margin = lambda y: not MARGIN < y < 1 - MARGIN
    spots = {i: [y for y, x in lines if margin(y) and (m := PRINTED.fullmatch(x)) and int(m[1]) == doc.printed.get(i)] for i, lines in everything}
    starts = defaultdict(list)
    for title, i in doc.sections:
        starts[i].append(title)
    out, contents = [("Front pages", [])], []
    for i, lines in everything:
        if i in doc.contents:
            contents.append((i, [x for _, x in lines]))
            out += [(title, []) for title in starts[i] if classify(title)[0] != "Table of contents"]
            continue
        own = [n for n, (y, x) in enumerate(lines) if margin(y) and (m := PRINTED.fullmatch(x)) and int(m[1]) == doc.printed.get(i)]
        own = own if len(own) == 1 else []  # two candidates: keep both rather than guess
        if own and not any(abs(lines[own[0]][0] - y) < 0.02 for j in range(i - 6, i + 7) if j != i for y in spots.get(j, ())):
            own = []  # nobody nearby prints a number at this height: it may be a table cell
        lines = [x for n, (y, x) in enumerate(lines) if n not in own]
        for title in starts[i]:
            cut = heading_line(lines, title) or 0
            if lines[:cut]:
                out[-1][1].append((i, lines[:cut]))
            out.append((title, []))
            lines = lines[cut:]
        out[-1][1].append((i, lines))
    out.insert(1, ("Table of contents", contents))
    first = {title: i for title, i in reversed(doc.sections)}
    return [(title, pages or [(first[title], ["(No text was found under this heading: read the whole page with `read`.)"])])
            for title, pages in out if pages or title in first]


def tokens(pages):
    return int(sum(len(x) + 1 for _, lines in pages for x in lines) / CHARS_PER_TOKEN)


def md_files(doc):
    """[(file name, section title, [(pdf page, lines)])]: what `md` writes, and the units the ledger counts in.
    Every page of the PDF is in here: one that split() did not place gets a file of its own."""
    out, parted = [], split(doc)
    held = {i for _, pages in parted for i, _ in pages}
    lost = [i for i in range(1, len(doc.texts) + 1) if i not in held]
    if lost:
        parted.append((NO_SECTION, [(i, [unreadable(doc, i)] if i in doc.bad else rows(doc.pdf[i - 1])) for i in lost]))
    for title, pages in parted:
        parts, size = [[]], 0
        for page in pages:
            cost = tokens([page])
            if parts[-1] and size + cost > PART_TOKENS:
                parts.append([])
                size = 0
            parts[-1].append(page)
            size += cost
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:45].strip("-")
        for k, part in enumerate(parts, 1):
            out.append((f"{len(out):02d}-{slug}{f'-{k}' if len(parts) > 1 else ''}.md", title, part))
    return out


def cmd_md(doc, args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("[0-9]*-*.md"):
        if re.match(r"\d{2,}-", old.name):
            old.unlink()
    table, total = [], Counter()
    for file, title, part in md_files(doc):
        advice = "skim" if title == "Front pages" else classify(title)[1]
        text = "\n\n".join(f"[{doc.label(i)}] " + (f"[PICTURE OR DRAWING ON THIS PAGE, maybe not in the text: `image` pdf:{i}] "
                                                   if i in doc.visual else "") + "\n".join(lines)
                           + (f"\n[{doc.splits[i]}]" if i in doc.splits else "") for i, lines in part)
        write_file(out / file, f"# {title}\n\n{text}\n")
        size = tokens(part)
        total[advice] += size
        first, last = doc.label(part[0][0]), doc.label(part[-1][0])
        table.append(f"| [{file}]({file}) | {title} | {first if first == last else f'{first} to {last}'} | {size:,} | {advice} |")
    full = sum(total.values()) + IMAGE_TOKENS * len(doc.texts)
    head = ["# Index", "", *[f"- {x}" for x in describe(doc)],
            "- Left out of the section files: only each page's own number in the margin", "",
            f"Rough tokens: **full review {full:,}**: the text of every page ({sum(total.values()):,}) and a look at every page as an image "
            f"({IMAGE_TOKENS * len(doc.texts):,}). Notes, checks and the report come on top: the one full review done to the end, with helpers, used about 2.3 times the estimate.",
            f"The last column is for a quick look only, and `skip` there never means cleared: read {total['read']:,}, skim {total['skim']:,}, skip {total['skip']:,}.", "",
            "| File | Section | Pages | Rough tokens | Quick look |", "|---|---|---|---|---|"]
    write_file(out / "index.md", "\n".join(head + table) + "\n")
    print(f"{len(table)} files + index.md in {out}. Rough tokens for a full review: {full:,}")


def spans(doc, pages):
    """'p. 5-9, 13 (unreadable), pdf p. 13-20'"""
    out, printed = [], False
    for a, b in ranges(pages):
        cut = [a, *(i for i in range(a + 1, b + 1) if doc.printed.get(i) != (doc.printed.get(i - 1) or -9) + 1
                    and (doc.printed.get(i) or doc.printed.get(i - 1)) or (i in doc.bad) != (i - 1 in doc.bad)), b + 1]
        for x, y in zip(cut, cut[1:]):
            first, last = doc.printed.get(x), doc.printed.get(y - 1)
            text = f"{first or x}" + (f"-{last or y - 1}" if y - 1 > x else "")
            kind = "p. " if first else "pdf p. "
            out.append(("" if kind == printed else kind) + text + (" (unreadable)" if x in doc.bad else ""))
            printed = kind
    return ", ".join(out)


class Ledger:
    """What the reviewer says was read. A log of marks, replayed page by page inside each section, so a page shared by
    two sections counts only for the one that was read. Searching never counts as reviewing."""

    def __init__(self, doc, pdf):
        self.doc, base = doc, Path(pdf).with_suffix("")
        self.json, self.md = Path(f"{base}-coverage.json"), Path(f"{base}-coverage.md")
        self.sha = hashlib.sha256(Path(pdf).read_bytes()).hexdigest()
        self.log = self.saved()
        self.loaded = len(self.log)
        self.files = md_files(doc)
        self.sections = {}
        for _, title, part in self.files:
            held = self.sections.setdefault(title, [])
            held += [i for i, _ in part if i not in held]
        self.replay()

    def saved(self):
        if not self.json.is_file():
            return []
        try:
            kept = json.loads(self.json.read_text(encoding="utf-8"))
            sha, log = kept["sha256"], kept["log"]
            for m in log:
                if m["how"] not in ("read", "image", "searched", "reset", "stop") or not all(isinstance(m[k], str) for k in ("what", "note", "date")):
                    raise ValueError
                for title, i in m["pages"]:
                    if not isinstance(title, str) or not isinstance(i, int):
                        raise ValueError
        except (ValueError, KeyError, TypeError):
            die(f"{self.json} is damaged and was left as it is. Its marks are also listed in {self.md.name}. "
                "Move the .json away to start a new ledger, and mark again only what that list shows.")
        if sha != self.sha:
            die(f"{self.json.name} belongs to a different PDF. Keep each document under its own file name (drhp.pdf, rhp.pdf).")
        return log

    def replay(self):
        self.state = {}
        for mark in self.log:
            for title, i in mark["pages"]:
                self.apply(mark["how"], title, i)

    def apply(self, how, title, i):
        if how == "reset":
            self.state.pop((title, i), None)
        elif how != "searched" or i not in self.doc.bad:
            self.state.setdefault((title, i), set()).add(how)

    def missing(self, title, i):
        """Why this page is still open, or None. Every page needs its text read and its image looked at: a page that
        is not flagged in doc.visual may still hold a drawing."""
        got = self.state.get((title, i), set())
        if i in self.doc.bad:
            return None if "image" in got else "unreadable"
        if "read" in got:
            return None if "image" in got else "picture not looked at" if i in self.doc.visual else "page not looked at"
        return "text not read" if "image" in got else "searched only" if "searched" in got else "not opened"

    def target(self, spec):
        """Pages of one md file (that section only), or whole pages (every section on them)."""
        m = re.fullmatch(r"(.+\.md)(?::(.+))?", spec)
        if not m:
            pages = set(parse_pages(spec, self.doc))
            return [(t, i) for t, held in self.sections.items() for i in held if i in pages]
        part = next(((t, p) for f, t, p in self.files if f == Path(m[1]).name), None)
        if not part:
            die(f"No section file called {m[1]}. Names are in md/index.md.")
        only = set(parse_pages(m[2], self.doc)) if m[2] else None
        return [(part[0], i) for i, _ in part[1] if only is None or i in only]

    def mark(self, how, spec, note):
        if not (note or "").strip():
            die("Add --note: what the pages said, or 'nothing notable'. For a search: the terms and the hits.")
        pages = self.target(spec)
        if how == "image":  # a page is looked at whole, whichever sections share it
            whole = {i for _, i in pages}
            pages = [(t, i) for t, held in self.sections.items() for i in held if i in whole]
        if not pages:
            die(f"'{spec}' matches no page of that section.")
        blocked = sorted({i for _, i in pages if i in self.doc.bad}) if how == "read" else []
        if blocked:
            die(f"Unreadable as text, so not marked: {spans(self.doc, blocked)}. Look at them with `image`, then use --image. "
                "Nothing from this call was recorded; mark the other pages separately.")
        self.log.append({"date": date.today().isoformat(), "how": how, "what": spec, "note": note.strip(), "pages": pages})
        for title, i in pages:
            self.apply(how, title, i)

    def open(self, title):
        return [i for i in self.sections[title] if self.missing(title, i)]

    def status(self, title):
        pages, left = self.sections[title], self.open(title)
        if not left:
            return "fully reviewed"
        if len(left) < len(pages) or any("read" in self.state.get((title, i), ()) for i in pages):
            return "partly reviewed"
        if any("searched" in self.state.get((title, i), ()) for i in pages):
            return "searched only"
        return "unreadable" if all(i in self.doc.bad for i in pages) else "not reviewed"

    def cost(self, parts, fresh=False):
        """Tokens still to spend on [(title, [(page, lines)])]; fresh = as if nothing had been read. A page is looked at once."""
        looks, text = set(), 0
        for title, part in parts:
            for i, lines in part:
                got = set() if fresh else self.state.get((title, i), set())
                if "image" not in got:
                    looks.add(i)
                if i not in self.doc.bad and "read" not in got:
                    text += tokens([(i, lines)])
        return text + IMAGE_TOKENS * len(looks)

    def gaps(self, title):
        """Pages still open, by reason."""
        kinds = defaultdict(list)
        for i in self.open(title):
            kinds[self.missing(title, i)].append(i)
        return kinds

    def table(self):
        out = ["| Section | Pages | Status (as marked) | Still open |", "|---|---|---|---|"]
        why_open = defaultdict(set)
        for title, pages in self.sections.items():
            gaps = self.gaps(title)
            for why, held in gaps.items():
                why_open[why].update(held)
            still = "; ".join(f"{why}: {spans(self.doc, held).replace(' (unreadable)', '')}" for why, held in gaps.items())
            out.append(f"| {title} | {spans(self.doc, pages)} | {self.status(title)} | {still} |")
        count = len(self.doc.texts)
        listed = {i for pages in self.sections.values() for i in pages}
        left = set().union(*why_open.values()) | (set(range(1, count + 1)) - listed)
        done = f"{count - len(left)} of {count} pages"
        parts = [(t, part) for _, t, part in self.files]
        cost, full = self.cost(parts), self.cost(parts, fresh=True)
        out += ["", f"Read so far: about {full - cost:,} of {full:,} tokens. Reading left: about {cost:,} tokens. Notes, checks and the report come on top: the one full review done to the end, with helpers, used about 2.3 times the estimate."]
        lost = {i for m in self.log for t, i in m["pages"] if i not in self.sections.get(t, ())}
        if lost:
            out.append(f"Marks that no longer fit a section, so they count for nothing: {spans(self.doc, sorted(i for i in lost if i <= count))}")
        if left:
            out.append(f"**REVIEW INCOMPLETE:** {done} marked reviewed. Open pages: "
                       + ", ".join(f"{len(held)} {why}" for why, held in why_open.items()) + ". Open sections: "
                       + "; ".join(f"{t} ({self.status(t)})" for t in self.sections if self.open(t)) + ".")
        else:
            out.append(f"**ALL PAGES MARKED REVIEWED:** {done}, {len(self.sections)} sections.")
        if left:
            if self.log and self.log[-1]["how"] == "stop":
                out.append(f"**STOPPED** {self.log[-1]['date']}: {self.log[-1]['note']}")
            out.append(f"RESUME AT: {next(self.units())[0]}")
        return [*out, ASSERTION, LIMITS]

    @contextmanager
    def alone(self):
        """One process at a time between reading the ledger again and replacing it."""
        lock, start = self.json.with_suffix(".lock"), time.time()
        while True:
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
                break
            except (FileExistsError, PermissionError):
                try:
                    if time.time() - lock.stat().st_mtime > 60:  # left by a process that was killed
                        lock.unlink(missing_ok=True)
                except OSError:
                    pass
                if time.time() - start > 90:
                    die(f"Another process keeps {lock.name} beside the PDF. Nothing was recorded: try again.")
                time.sleep(0.05)
        try:
            yield
        finally:
            lock.unlink(missing_ok=True)

    def save(self):
        with self.alone():
            disk = self.saved()
            if len(disk) > self.loaded:  # someone else marked pages since this run started: keep both
                self.log = disk + self.log[self.loaded:]
                self.replay()
            write_file(self.json, json.dumps({"sha256": self.sha, "log": self.log}, ensure_ascii=False, indent=1))
            self.loaded = len(self.log)
            notes = [f"- {m['date']} · {m['how']} · {m['what']}: {m['note']}" for m in self.log]
            text = "\n".join(["# Coverage ledger", "",
                "Made by `drhp.py coverage`; do not edit. *Fully reviewed* means every page was marked as read and as looked at. Every other status is a gap and clears nothing.",
                "", *self.table(), "", "## Reading log", *notes]) + "\n"
            try:
                write_file(self.md, text)
            except OSError as error:
                print(f"The marks are saved in {self.json.name}, but {self.md.name} could not be updated ({error}).", file=sys.stderr)

    def units(self):
        """(what to mark, title, [(page, lines)]) for everything still open, in reading order: runs of pages inside one
        file, readable and unreadable pages apart, cut so that a unit can be read and looked at in one go."""
        rank = {n: k for k, n in enumerate(ORDER)}
        for file, title, part in sorted(self.files, key=lambda f: rank.get(classify(f[1])[0], len(ORDER))):
            runs = []
            for i, lines in part:
                if not self.missing(title, i):
                    continue
                n, last = self.doc.printed.get(i), runs[-1][-1][0] if runs else None
                joined = last == i - 1 and (last in self.doc.bad) == (i in self.doc.bad) and (
                    n == (self.doc.printed.get(last) or -9) + 1 if n else not self.doc.printed.get(last))
                if joined:
                    runs[-1].append((i, lines))
                else:
                    runs.append([(i, lines)])
            for run in runs:
                yield self.spec(file, part, run), title, run

    def spec(self, file, part, run):
        if len(run) == len(part) and not any(i in self.doc.bad for i, _ in run):
            return file
        a, b = run[0][0], run[-1][0]
        raw = "" if self.doc.printed.get(a) else "pdf:"
        a, b = (a, b) if raw else (self.doc.printed[a], self.doc.printed[b])
        return f"{file}:{raw}{a}" + (f"-{b}" if b != a else "")

    def next(self, budget):
        out, taken, used = [], [], 0
        left = self.cost([(t, p) for _, t, p in self.files])
        parts = {title_part[0]: title_part for title_part in self.files}
        for what, title, run in self.units():
            fit = len(run)
            while fit and self.cost(taken + [(title, run[:fit])]) > budget and (fit > 1 or out):
                fit -= 1
            if not fit:
                break
            file = re.match(r".+?\.md", what)[0]
            spec = what if fit == len(run) else self.spec(file, parts[file][2], run[:fit])
            taken.append((title, run[:fit]))
            cost, used = self.cost(taken) - used, self.cost(taken)
            pages = [i for i, _ in run[:fit]]
            flagged = [i for i in pages if i in self.doc.visual]
            out.append(f"  {spec}  {spans(self.doc, pages)}, about {cost:,} tokens"
                       + ("; image only" if pages[0] in self.doc.bad else "")
                       + (f"; picture or drawing found on: {spans(self.doc, flagged)}" if flagged else ""))
            if fit < len(run):
                break
        if not out:
            return ["", "NEXT CHUNK: nothing left, every page is marked."]
        return ["", f"NEXT CHUNK: about {used:,} tokens. After it, about {left - used:,} remain (roughly {-(-(left - used) // budget)} more chunks).",
                "Read the text of each page listed and look at its image, flagged or not. Mark with the first word of each line.", *out]


def cmd_coverage(doc, args):
    ledger = Ledger(doc, args.pdf)
    marks = [(how, spec) for how in ("read", "image", "searched", "reset") for spec in getattr(args, how) or []]
    for how, spec in marks:
        ledger.mark(how, spec, args.note)
    if args.stop is not None:
        if not args.stop.strip():
            die("--stop needs the reason.")
        ledger.log.append({"date": date.today().isoformat(), "how": "stop", "what": "stopped", "note": args.stop.strip(), "pages": []})
    if marks or args.stop:
        ledger.save()
    print("\n".join(ledger.table()))
    if args.next:
        print("\n".join(ledger.next(args.next)))


def cmd_read(doc, args):
    for i in parse_pages(args.pages, doc):
        print(f"\n===== {doc.label(i)} (pdf {i}) =====")
        print(unreadable(doc, i) if i in doc.bad else "\n".join(rows(doc.pdf[i - 1])))
        if i not in doc.bad and split_note(doc.pdf[i - 1]):
            print(split_note(doc.pdf[i - 1]))


def search(pattern, texts, samples):
    pages, sample = [], []
    for i, text in texts:
        hits = list(re.finditer(pattern, text, re.I))
        if hits:
            pages.append((i, len(hits)))
            if len(sample) < samples:
                a, b = hits[0].span()
                sample.append((i, text[max(0, a - 90):b + 110].strip()))
    return pages, sample


def report(doc, name, pages, sample):
    print(f"\n{name}: {sum(n for _, n in pages)} hits on {len(pages)} pages")
    by_section = defaultdict(list)
    for i, n in pages:
        by_section[doc.section(i)].append(doc.label(i) + (f" x{n}" if n > 1 else ""))
    for section, where in by_section.items():
        print(f"  {section}: {', '.join(where[:12])}" + (f" and {len(where) - 12} more pages" if len(where) > 12 else ""))
    for i, text in sample:
        print(f"    {doc.label(i)}: ...{text}...")


def cmd_find(doc, args):
    texts = [(i, t) for i, t in enumerate(doc.searchable(), 1) if i not in doc.bad]
    for term in args.terms:
        words = re.sub(r"(?<=\d),(?=\d)", "", term).split()
        pattern = r"\s".join(map(re.escape, words))
        if len(term) <= 4 and term.isalnum():  # "ARS" must not match "years"
            pattern = rf"\b{pattern}\b"
        report(doc, f'"{term}"', *search(pattern, texts, args.samples))
        bare = lambda x: re.sub(r"[^\d.]", "", x)
        if FIGURE.fullmatch(term):
            maybe = [doc.label(i) for i, page in enumerate(doc.pdf, 1) if i not in doc.bad
                     and any(bare(whole) == bare(term) for *_, whole in split_numbers(page))]
            if maybe:
                print(f"  Possibly split over two lines on {', '.join(maybe)}: not verified, look at the image.")
    doc.unread_note()


def cmd_scan(doc, args):
    print("Each hit is a page to read, not a finding. Much of this wording is routine in every DRHP.")
    left_out = [t for t, _ in doc.sections if classify(t)[1] == "skip"]
    print("A hit outside Risk factors is often the more telling one.")
    print(f"Not scanned: {'; '.join(left_out) or 'nothing'}.")
    texts = [(i, t) for i, t in enumerate(doc.searchable(), 1)
             if i not in doc.bad and classify(doc.section(i))[1] != "skip"]
    silent = []
    for name, pattern in PACKS:
        pages, sample = search(pattern, texts, args.samples)
        if pages:
            report(doc, name, pages, sample)
        else:
            silent.append(name)
    if silent:
        print("\nNothing found for: " + ", ".join(silent))
    doc.unread_note()


SUFFIX = r"(?:Private Limited|Pvt\.? ?Ltd\.?|\(P\) Ltd\.?|Limited|Ltd\.?|LLP)"
WORD = r"(?:(?!Limited|Ltd|LLP|Private|Pvt)[A-Z][\w&.’'\-]*|\([A-Z][\w ]*\)|&|and|of)"
NAME = re.compile(rf"(?:(?i:M/s\.?) )?((?:{WORD} ){{1,6}}){SUFFIX}(?![a-z])", re.S)
CAPS_SUFFIX = re.compile(r"\b(PRIVATE LIMITED|LIMITED|LTD|PVT)\b")
ROLES = [  # wording that, shortly before a name, says what the name is doing there
    ("customer", r"\bcustomers?\b|\bclients?\b"),
    ("supplier", r"\bsuppliers?\b|\bpurchases? from\b"),
    ("vendor", r"\bquotations?\b|\bvendors?\b"),
    ("related party", r"\brelated part(?:y|ies)\b|\bsignificant influence\b|\bgroup compan(?:y|ies)\b|\bpromoter group\b"),
    ("shareholder", r"\ballott?ees?\b|\ballotments?\b|\bshareholders?\b|\bshareholding\b"),
    ("lender", r"\blenders?\b|\bsanction(?:ed)?\b|\bunsecured loans?\b|\bborrowings?\b"),
    ("left by a promoter", r"\bdis-?associat(?:ed|ion)\b"),
    ("litigation", r"\bpetitioner\b|\brespondent\b|\bcomplainant\b|\bplaintiff\b|\bdefendant\b"),
]
ROLE = re.compile("|".join(f"(?P<r{n}>{p})" for n, (_, p) in enumerate(ROLES)), re.I)
PLUMBING = re.compile(r"\b(BSE|NSE|NSDL|CDSL|STOCK EXCHANGE|DEPOSITOR(Y|IES)|SECURITIES DEPOSITORY|REGISTRARS?|INTIME|KFIN|BIGSHARE|"
                      r"CRISIL|CARE RATINGS|ICRA|PAYMENTS CORPORATION|OUR COMPANY)\b")
LEADING = {"AND", "OF", "THE", "NAME", "SR", "NO", "OUR", "COMPANY", "WITH", "BY", "FROM", "TO", "IN", "FOR", "MR", "MRS", "MS"}


def names(doc):
    """{normalised name: (as printed, {role: [pages]}, {section: count})}"""
    seen = defaultdict(lambda: [Counter(), defaultdict(list), Counter()])
    front = squash(" ".join(doc.texts[i - 1] for i in range(1, min(4, len(doc.texts)) + 1))).upper()
    for i, text in enumerate(doc.texts, 1):
        if i in doc.bad or classify(doc.section(i))[1] == "skip" or i in doc.contents:
            continue
        flat = squash(text)
        cues = [(m.end(), ROLES[int(m.lastgroup[1:])][0]) for m in ROLE.finditer(flat)]
        titled = CAPS_SUFFIX.sub(lambda m: m[0].title(), flat)  # same length, so positions still match
        for m in NAME.finditer(titled):
            start, text_ = m.start(), m[1]
            inside = [at for at, _ in cues if m.start(1) < at < m.end(1)]
            if inside:  # a table heading ran into the name: "Date of Disassociation Alpha Beta Limited"
                start, text_ = inside[-1], titled[inside[-1]:m.end(1)]
            words = text_.split()
            while words and re.sub(r"\W", "", words[0]).upper() in LEADING:
                words.pop(0)
            if not words or PLUMBING.search(" ".join(words).upper()):
                continue
            name = squash(re.sub(r"[^A-Z0-9 ]", "", " ".join(words).upper().replace("&", "AND")))
            if len(name) < 4:
                continue
            entry = seen[name]
            entry[0][" ".join(words) + " " + titled[m.end(1):m.end()].strip()] += 1
            entry[2][doc.section(i)] += 1
            role = next((r for at, r in reversed(cues) if start - 1200 <= at <= start), None)
            if role and i not in entry[1][role]:
                entry[1][role].append(i)
    # words from the cell before can stick to a name: fold "Services Alpha Beta" into "Alpha Beta"
    for long in sorted(seen, key=len, reverse=True):
        short = next((s for s in seen if s != long and long.endswith(" " + s) and " " in s), None)
        if short:
            for a, b in zip(seen[short], seen.pop(long)):
                if isinstance(a, Counter):
                    a.update(b)
                else:
                    for role, pages in b.items():
                        a[role] = sorted({*a[role], *pages})
    issuer = {n for n in seen if n in re.sub(r"[^A-Z0-9& ]", "", front)[:3000]}
    return {n: e for n, e in seen.items() if n not in issuer}


def cmd_names(doc, args):
    found = names(doc)
    strong = ("customer", "supplier", "vendor", "related party", "shareholder", "lender", "left by a promoter")
    def weight(entry):
        return -sum(r in entry[1] for r in strong), -sum(entry[2].values())
    print("Companies and firms named outside the sections marked `skip` in md/index.md. The role is a guess from the wording just")
    print("before the name: read the page before using it. Individuals, and firms written without Limited / LLP,")
    print("are not listed.\n")
    ordered = sorted(found.values(), key=weight)
    for shown, roles, sections in ordered[:args.limit]:
        parts = [f"{r} ({', '.join(doc.label(i) for i in p[:4])}{' ...' if len(p) > 4 else ''})" for r, p in roles.items() if p]
        mark = "** " if sum(r in roles for r in strong) >= 2 else "   "
        where = "; ".join(f"{s} x{n}" for s, n in sections.most_common(4))
        print(f"{mark}{shown.most_common(1)[0][0]}: {', '.join(parts) or 'no role guessed'}  [{where}]")
    if len(ordered) > args.limit:
        print(f"... and {len(ordered) - args.limit} more (--limit)")
    doc.unread_note()


def statements(pages):
    """Sentences of running text and single table rows, with the page each is on."""
    out, para = [], []

    def flush():
        if para:
            text = " ".join(x for _, x in para)
            out.extend((para[0][0], s) for s in re.split(r"(?<=[.;:])\s+(?=[A-Z(₹•])", text))
            para.clear()
    for i, lines in pages:
        flush()
        for line in lines:
            if " | " in line:
                flush()
                out.append((i, line))
            else:
                para.append((i, line))
    flush()
    return out


def same(text):
    text = re.sub(r"(updated )?(draft )?red herring prospectus|\bU?DRHP\b|\bRHP\b", "offer document", text, flags=re.I)
    return re.sub(r"\bpages? (no\. ?)?\d+", "page", squash(text).lower())


def cmd_diff(doc, args):
    new_doc = Doc(args.new)
    print(f"OLD: {args.pdf}\n" + "\n".join(describe(doc)[:2]) + f"\nNEW: {args.new}\n" + "\n".join(describe(new_doc)[:2]))
    old_all, new_all = ({}, {})
    for d, into in ((doc, old_all), (new_doc, new_all)):
        for title, pages in split(d):
            name, advice = classify(title)
            if advice != "skip":
                into.setdefault(name, []).extend(statements(pages))
    elsewhere_old = {same(t) for v in old_all.values() for _, t in v}
    elsewhere_new = {same(t) for v in new_all.values() for _, t in v}
    left_out = {classify(t)[0] for d in (doc, new_doc) for t, _ in d.sections if classify(t)[1] == "skip"}
    print(f"Not compared: {'; '.join(sorted(left_out)) or 'nothing'}.")
    figures = re.compile(r"\d[\d,.]*")
    for name in dict.fromkeys([*new_all, *old_all]):
        gone = [(i, t) for i, t in old_all.get(name, []) if same(t) not in elsewhere_new and len(t) > 15]
        come = [(i, t) for i, t in new_all.get(name, []) if same(t) not in elsewhere_old and len(t) > 15]
        by_shape = defaultdict(list)
        for i, t in gone:
            by_shape[figures.sub("#", same(t))].append((i, t))
        moved, added = [], []
        for i, t in come:
            match = by_shape.get(figures.sub("#", same(t)))
            if match:
                moved.append((*match.pop(0), i, t))
            else:
                added.append((i, t))
        dropped = sorted(x for left in by_shape.values() for x in left)
        if not (moved or added or dropped):
            continue
        print(f"\n## {name}: {len(moved)} with changed figures, {len(added)} added, {len(dropped)} removed")
        for i, a, j, b in moved[:args.limit]:
            print(f"  FIGURE  {doc.label(i)}: {a[:260]}\n       -> {new_doc.label(j)}: {b[:260]}")
        for i, t in added[:args.limit]:
            print(f"  ADDED   {new_doc.label(i)}: {t[:300]}")
        for i, t in dropped[:args.limit]:
            print(f"  REMOVED {doc.label(i)}: {t[:300]}")
        if max(len(moved), len(added), len(dropped)) > args.limit:
            print(f"  (first {args.limit} of each kind shown; raise --limit for the rest)")
    doc.unread_note()
    new_doc.unread_note()


CITE = re.compile(r"\b(pdf )?pp?\. ?(\d+(?:[-–]\d+)?(?:(?:, | and |, and )\d+(?:[-–]\d+)?(?![\d,.%]*\d))*)")


def cited_pages(doc, text, column=""):
    """(pdf pages, citations that fit no page), from p. 5 or pp. 5, 7-9 in running text and the same or bare numbers in a Page column."""
    by_print, out, lost = {n: i for i, n in doc.printed.items()}, set(), []
    spots = [(m[1], m[2]) for part in (text, column) for m in CITE.finditer(part)]
    column = re.sub(r"[,;]", " ", CITE.sub(" ", column))
    spots += re.findall(r"(pdf )?\b(\d+(?:[-–]\d+)?)\b", column)
    for raw, numbers in spots:
        for a, b in re.findall(r"(\d+)(?:[-–](\d+))?", numbers):
            for n in range(int(a), min(int(b or a), int(a) + 2000) + 1):
                i = n if raw else by_print.get(n)
                if i and i <= len(doc.texts):
                    out.add(i)
                else:
                    lost.append(f"{'pdf ' if raw else ''}p. {n}")
    return sorted(out), lost


def blocks(text):
    """(text of a paragraph, list item or table row, its Page column)"""
    header, para = [], []
    for line in [*text.splitlines(), ""]:
        table, new = line.startswith("|"), not line.strip() or re.match(r"[|#*\-]|\d+\. ", line)
        if para and (new or para[0].startswith("#")):
            yield " ".join(para), ""
            para = []
        if not table:
            header = []
            if line.strip():
                para.append(line.strip())
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not header:
            header = cells
        elif not set(line) <= set("|-: "):
            where = [n for n, h in enumerate(header) if re.fullmatch(r"pages?", h, re.I)]
            column = " ".join(cells[n] for n in where if n < len(cells))
            yield " | ".join(c for n, c in enumerate(cells) if n not in where), column


def verified(doc, text):
    """The report's own record of re-reading: {finding number: [(pages, how, context, result)]}, and the rows that can't be used."""
    found, unused = defaultdict(list), []
    for row in re.findall(r"^\|(.+)\|\s*$", text, re.M):
        cells = [c.strip() for c in row.split("|")]
        if set(row) <= set("|-: ") or cells[0].lower().startswith("finding"):
            continue
        if len(cells) != 5 or not re.fullmatch(r"\d+(\s*(,|and|&)\s*\d+)*", cells[0]):
            unused.append(row.strip()[:110])
            continue
        how, context, result = cells[2].lower(), cells[3], re.sub(r"^(corrected|open)\b.*", r"\1", cells[4].lower())
        if result == "open" or (result in ("confirmed", "corrected") and context and re.fullmatch(r"(text|image)( and (text|image))?", how)):
            for n in re.findall(r"\d+", cells[0]):
                found[n].append((set(cited_pages(doc, "", cells[1])[0]) | set(cited_pages(doc, cells[1])[0]), how, context, result))
        else:
            unused.append(row.strip()[:110])
    return found, unused


def own_sum(block, at):
    """Is the figure at this place in a sentence that says "(calculated ...)" or "calculated from ..."?"""
    ends = [m.end() for m in re.finditer(r"[.;?!]\s+(?=[A-Z(₹“\"*])", block)]
    start, stop = max([0, *(e for e in ends if e <= at)]), min([len(block), *(e for e in ends if e > at)])
    return bool(re.search(r"\(calculated|(?<!not )\bcalculated (from|by adding|with)\b", block[start:stop], re.I))


def cmd_check(doc, args):
    """Triage for a report: where its figures and pages need a look. A match is never taken as a verified claim."""
    if not Path(args.report).is_file():
        die(f"File not found: {args.report}")
    try:
        text = Path(args.report).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        die(f"{args.report} is not saved as UTF-8: save it again in that encoding.")
    body, _, record = text.partition("\n## Verification")
    record, after = (re.split(r"\n(?=## )", record, maxsplit=1) + [""])[:2]
    beside = "\n".join(x for x in record.splitlines() if not x.startswith("|"))  # words around the table are checked too
    (record, unused), plain = verified(doc, record), doc.searchable()
    match, wrong, unplaced, worked, settled, nowhere = [], [], [], [], [], []
    findings, cited, now, chapter, loose = defaultdict(set), set(), "", "", []
    on = lambda figure, line: re.search(rf"(?<![\d.]){re.escape(figure)}(?!\d|\.\d)", re.sub(r"(?<=\d),(?=\d)", "", line))
    for block, column in blocks("\n".join((body, beside, after))):
        if re.match(r"#{1,3} ", block):
            now = m[1] if (m := re.match(r"### (?:Finding )?(\d+)(?:[.):]| [-–—])", block, re.I)) else ""
            chapter = block if block.startswith("## ") else chapter
            if block.startswith("### ") and not now and chapter.lower().startswith("## findings"):
                loose.append(block[:90])
        pages, lost = cited_pages(doc, block, column)
        nowhere += [f"{x} in: {block[:90]}..." for x in lost]
        cited.update(pages)
        if now:
            findings[now].update(pages)
        spots = {}
        for m in FIGURE.finditer(block):
            if not re.search(r"\d$", block[:m.start()]) and not re.match(r"[^.;]{0,25}\btokens\b", block[m.end():]):
                spots.setdefault(m[0].strip("(₹-−)%"), m.start())
        for shown, at in spots.items():
            figure = shown.replace(",", "")
            line = f"{shown} in: {block[:90]}..."
            source = [(i, x) for i in pages if i not in doc.bad for x in rows(doc.pdf[i - 1]) if on(figure, x)]
            if source:
                match.append(line + "".join(f"\n      {doc.label(i)}: {x[:150]}" for i, x in source[:2]))
            elif any("image" in how and result != "open" and on(figure, context) for _, how, context, result in record.get(now, ())):
                settled.append(line)
            elif own_sum(block, at):
                worked.append(line)
            elif not pages:
                unplaced += [] if lost else [line]
            else:
                other = [doc.label(i) for i in range(1, len(plain) + 1) if i not in doc.bad and on(figure, plain[i - 1])][:4]
                split_on = [doc.label(i) for i in pages if i in doc.splits and figure in re.sub(r"[^\d. ]", "", doc.splits[i]).split()]
                wrong.append(line + f"\n      cited: {spans(doc, pages)}; " + (
                    f"may be split over two lines on {', '.join(split_on)}, look at the image" if split_on else
                    f"found on {', '.join(other)}" if other else "found nowhere in the text: misread, rounded, split, or your own sum?")
                    + ("; the unreadable page has to be checked on its image" if any(i in doc.bad for i in pages) else ""))
    ledger = Ledger(doc, args.pdf)
    left = {i for t in ledger.sections for i in ledger.open(t)}
    title = next((x for x in text.splitlines() if x.startswith("# ")), "")
    hides = bool(left) and not re.search(r"(^#|:)\s*(U?DRHP |RHP )?(quick look|incomplete review)\b", title, re.I)
    none = not findings and re.search(r"^## Findings\s+No findings\b", text, re.M | re.I)
    still = [n for n in findings if any(result == "open" for *_, result in record.get(n, ()))]
    todo = [n for n, pages in findings.items() if n not in still and not any(seen & pages for seen, *_ in record.get(n, ()))]
    print("TRIAGE ONLY. This finds places to look. It does not establish that anything in the report is true: the same digits can stand in\n"
          "another row, year, unit or context, and a missing figure can be the extraction's fault.")
    for title, found in (("PAGE CITED DOES NOT EXIST in the printed numbering (pdf p. N for a page without a number)", nowhere),
                         ("NOT ON THE CITED PAGE", wrong), ("NO PAGE CITED", unplaced), ("CALCULATED, redo the working", worked),
                         ("SETTLED ON THE IMAGE by the reviewer", settled), ("SAME DIGITS ON THE PAGE, compare the source row", match)):
        if found:
            print(f"\n{title}: {len(found)}\n  " + "\n  ".join(found))
    if ledger.log and cited & left:
        print(f"\nCited, but still open in the ledger: {spans(doc, sorted(cited & left))}")
    print()
    if todo:
        print(f"UNRESOLVED findings: {', '.join(todo)}. Re-read a page the finding cites, then add a row under '## Verification' with how (text or image), the row, "
              "period, unit and basis, and confirmed, corrected or open.")
    if still:
        print(f"STILL OPEN, by the reviewer's own record: finding {', '.join(still)}. Say so in the report; do not guess.")
    if loose:
        print("Headings under Findings with no number, so not matched to a verification row (write '### 1. ...'): " + "; ".join(loose))
    if unused:
        print("ROW NOT USED (needs 5 cells: finding number, page, text or image, context, confirmed / corrected / open): " + "; ".join(unused))
    if not findings and not none:
        print("No numbered findings ('### 1. ...'), so nothing was matched to a verification row. If there are none, write 'No findings.' under '## Findings'.")
    print(f"Coverage: {len(left)} of {len(doc.texts)} pages are still open."
          + (" The report's title does not say so: '# Name: DRHP INCOMPLETE review', or 'quick look'." if hides else ""))
    print("Cannot be assessed here: whether a figure has the right row, period, unit or meaning; whole numbers without a comma or decimal, names\n"
          "and dates; reasoning; what the report leaves out; whether one row covers every claim in its finding; and whether the rows are honest.\n"
          "They are the reviewer's word.")
    if nowhere or wrong or unplaced or hides or todo or loose or unused or not (findings or none):
        sys.exit(1)


def cmd_image(doc, args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for i in parse_pages(args.pages, doc):
        page, clip = doc.pdf[i - 1], None
        if args.crop:
            x0, y0, x1, y1 = map(float, args.crop.split(","))
            r = page.rect
            clip = pymupdf.Rect(r.x0 + x0 * r.width, r.y0 + y0 * r.height,
                                r.x0 + x1 * r.width, r.y0 + y1 * r.height)
        target = out / f"pdf{i:04d}{'_crop' if args.crop else ''}.png"
        page.get_pixmap(dpi=args.dpi, clip=clip).save(target)
        print(f"{doc.label(i)} (pdf {i}) -> {target}")


def positive(text):
    if not text.isdigit() or not int(text):
        raise argparse.ArgumentTypeError("give a number of tokens above 0, such as 35000")
    return int(text)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("md", "map", "read", "find", "scan", "names", "diff", "image", "coverage", "check"):
        p = sub.add_parser(name)
        p.add_argument("pdf")
        if name in ("read", "image"):
            p.add_argument("pages")
        if name == "diff":
            p.add_argument("new")
        if name == "find":
            p.add_argument("terms", nargs="+")
        if name in ("find", "scan"):
            p.add_argument("--samples", type=int, default=3 if name == "find" else 2)
        if name in ("names", "diff"):
            p.add_argument("--limit", type=int, default=60 if name == "names" else 15)
        if name in ("md", "image"):
            p.add_argument("--out", required=True)
        if name == "check":
            p.add_argument("report")
        if name == "coverage":
            for how, text in (("read", "pages, or an md file name, whose text was read from start to end"),
                              ("image", "pages looked at as a full-size image; every page needs this and --read (an unreadable page only this)"), ("searched", "pages only searched"),
                              ("reset", "pages marked by mistake")):
                p.add_argument(f"--{how}", action="append", metavar="WHAT", help=text)
            p.add_argument("--note", help="what the pages said, or the terms searched; needed with every mark")
            p.add_argument("--stop", metavar="REASON", help="note why the run stops here; the ledger keeps it with the place to resume")
            p.add_argument("--next", type=positive, nargs="?", const=35000, metavar="TOKENS", help="print the next chunk to read")
        if name == "image":
            p.add_argument("--dpi", type=int, default=110, help="110 shows a normal A4 page; 170 for small print, 300 with --crop to settle a digit")
            p.add_argument("--crop", help="x0,y0,x1,y1 as fractions of the page, e.g. 0,0.5,1,1")
    args = ap.parse_args()
    globals()["cmd_" + args.command](Doc(args.pdf), args)


if __name__ == "__main__":
    main()
