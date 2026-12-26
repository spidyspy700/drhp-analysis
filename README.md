# drhp-analysis

A [Claude Code](https://code.claude.com/docs) skill that helps an ordinary investor read an Indian IPO document (DRHP, UDRHP or RHP), with a page number for every fact.

These documents often run to 400 pages or more. This skill splits one into sections, reads it with you, checks the numbers against each other, and ends with questions worth asking. It never says "subscribe" or "avoid".

> **Not investment advice.** This is a reading aid, not the work of a SEBI-registered adviser or research analyst, and it has no link to SEBI, any stock exchange or any company named in it. Claude can misread a table or miss something important. Check anything that matters on the page itself.

## What you can ask

- "Give me a quick look at this DRHP"
- "Explain the Objects of the Issue section"
- "What are the loopholes here?"
- "What changed between the DRHP and the RHP?"
- "Full review of this DRHP"

## Install

You need Python 3 and Claude Code.

1. Install the one dependency:

   ```
   pip install pymupdf
   ```

2. Copy the folder `skills/drhp-analysis` into your skills folder:
   - for all your projects: `~/.claude/skills/drhp-analysis`
   - for one project: `<project>/.claude/skills/drhp-analysis`

3. Start Claude Code in the folder where you keep your documents, name the PDF, and ask.

## Use the script on its own

The PDF reader works without Claude. It runs offline and needs no API key.

| Command | What it does |
|---|---|
| `md FILE.pdf --out DIR` | One Markdown file per section, plus an index |
| `map FILE.pdf` | Document type, page numbering, unreadable pages, sections |
| `read FILE.pdf 120-128` | Text of those printed pages, with table columns marked |
| `find FILE.pdf "term"` | Every page where a phrase or number appears |
| `scan FILE.pdf` | Phrases that often mark a problem: pages to read, not findings |
| `names FILE.pdf` | Companies named, those in two or more roles first |
| `diff OLD.pdf NEW.pdf` | What changed between two versions |
| `image FILE.pdf 340 --out DIR` | A page as a picture, for scans and doubtful tables |
| `coverage FILE.pdf` | Which pages have been marked as read, and which are open |
| `check FILE.pdf REPORT.md` | Figures in a report that need another look on their page |

```
python skills/drhp-analysis/scripts/drhp.py md drhp.pdf --out md
```

## What it costs

A quick look has a budget of about 60,000 to 85,000 tokens. **A full review is expensive.** The tool put two real documents at about 1.1 and 1.5 million tokens. The one full review done so far used about 2.3 times the tool's estimate for its pages. Start with the quick look.

## What has and hasn't been tested

Tried on two real documents: one main board (470 pages, every page reviewed) and one SME (a back-test against SEBI's later orders).

Not tried yet:
- a real DRHP compared with its RHP
- real scanned or rotated documents
- banks, insurers and loss-making companies

Known limits:
- Drawings made only of boxes and lines can be missed.
- `names` misses individuals, and firms written without "Limited" or "LLP".
- Tables with blank or merged cells need a look at the page image.
- The rule limits in `references/rules.md` were read on 2026-12-23. SEBI changes its rules, so check the current text.

## Tests

```
python tests/test_drhp.py
```

The tests build small invented documents, so no real filing is needed. They take a few minutes.

## Contributing

Bug reports and fixes are welcome, above all for documents where the page numbers or tables come out wrong. Please name the document and the page. Don't attach the PDF: link to it on the SEBI or exchange site.

## Credits and licence

The reading approach (working out the page offset, flagging unreadable pages, rebuilding rows from word positions) follows [ipo-offer-document-review](https://github.com/parinshahAIbuilder/ipo-offer-document-review) by parinshahAIbuilder (MIT). The code here was written from scratch, with Claude Code.

This project is under the [MIT licence](LICENSE). It uses [PyMuPDF](https://pypi.org/project/PyMuPDF/), which you install separately and which has its own licence (AGPL 3.0 or commercial). Read that licence before you build this into a product or an online service.
