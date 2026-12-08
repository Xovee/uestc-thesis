#!/usr/bin/env python3
"""Check rendered citations and bibliography fields; TeX checks list geometry."""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

from pypdf import PdfReader


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    # Strict decoding also detects BibTeX truncating a raw Unicode name initial.
    bbl = args.pdf.with_suffix(".bbl").read_text(encoding="utf-8")
    parts = re.split(r"\\bibitem\[[\s\S]*?\]\{([^{}]+)\}\s*", bbl)
    entries = dict(zip(parts[1::2], parts[2::2]))
    failures = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    check(len(entries) == 37, f"Expected 37 records, found {len(entries)}")
    markers = {
        "cn-book": "M", "cn-standard": "S", "cn-journal": "J",
        "en-journal": "J", "en-conference": "C", "en-book": "M",
        "online-book": "M/OL", "cn-thesis": "D", "cn-newspaper": "N",
        "cn-report": "R", "cn-patent": "P", "generic-thesis": "D",
        "arxiv-as-article": "J", "legacy-online": "EB/OL",
        "conference-both-places": "C", "conference-location-only": "C",
        "conference-no-place": "C", "conference-empty-location": "C",
        "journal-with-arxiv": "J", "other-repository": "A", "unqualified-eprint": "A",
    }
    for key, marker in markers.items():
        check(f"[{marker}]" in entries.get(key, ""), f"{key}: wrong type marker")
    expected = {
        "en-journal": ("Hu J, Zhao R, Tian M, et~al.", "5344-5348"),
        "en-book": ("Harrington R~F.", "3rd ed.", "New York:", "76-112"),
        "en-conference": ("Recognition, Boston, USA, 2015: 3003-3012.",),
        "translated-book": ("等译. 2 版.", "15-16"),
        "cn-newspaper": ("2012-03-31", "(3)"),
        "cn-patent": ("ZL201120085830.0", "2012-04-25"),
        "online-book": ("(2013-11-15)", "[2014-06-24]", r"\url{https://"),
        "online-with-separate-doi": (r"DOI: \doi{10.1000/xyz123}",),
        "online-with-doi-url": (r"DOI: \doi{10.1000/xyz123}",),
        "doi-exact-path": (r"\url{https://example.org/paper/10.1000/abc?view=full}",),
        "doi-longer-path": (r"\url{https://example.org/paper/10.1000/abc123}", r"DOI: \doi{10.1000/abc}"),
        "doi-query-fragment": (r"DOI: \doi{10.1000/q}.",),
        "first-edition": ("{LaTeX} reference: A short companion",),
        "accented-initial": (r"Ar{\i}n {\.I}.",),
        "editor-translator-initials": (r"Roux {\relax {É}}.",),
    }
    for key, fragments in expected.items():
        entry = " ".join(entries.get(key, "").split())
        for fragment in fragments:
            check(fragment in entry, f"{key}: missing {fragment}")
    for key in ("en-journal", "en-conference", "arxiv-as-article", "journal-with-arxiv"):
        for forbidden in ("/OL", r"\url", r"\doi", "[A]"):
            check(forbidden not in entries.get(key, ""), f"{key}: printed {forbidden}")
    for key in ("online-book", "online-no-doi-repeat", "doi-exact-path"):
        check(r"\doi" not in entries.get(key, ""), f"{key}: DOI duplicated")
    check("1st" not in entries.get("first-edition", ""), "First edition was printed")

    reader = PdfReader(args.pdf)
    # Use glyph positions for word spacing; PDF strings can omit spaces.
    pdf_text = subprocess.check_output(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(args.pdf), "-"]
    ).decode("utf-8")
    rendered = " ".join(pdf_text.split())
    compact_text = "".join(rendered.split())
    for title in ("Raw initials", "Escaped initials"):
        check(f"Arın İ, Dupont É, Martin J P. {title}[J]" in rendered,
              f"{title}: incorrect author initials in PDF")
    check("de Silva É È, Jr. Edited volume[M]. García J É, Le Ắ, Roux É." in rendered,
          "Incorrect editor or translator initials in PDF")
    arxiv_preprints = {
        "arxiv-explicit-url": ("Explicit preprint address", "https://arxiv.org/pdf/2410.12345v2"),
        "arxiv-identifier": ("Legacy category identifier", "https://arxiv.org/abs/hep-th/9901001v2"),
        "arxiv-prefixed-id": ("Qualified identifier", "https://arxiv.org/abs/2601.01234v1"),
        "arxiv-url-as-source": ("Address identifies repository", "https://arxiv.org/abs/2411.01234"),
    }
    for key, (title, url) in arxiv_preprints.items():
        entry = entries.get(key, "")
        check(re.findall(r"\\url\{([^}]+)\}", entry) == [url], f"{key}: wrong URL in BBL")
        check(title.replace(" ", "") + "[EB/OL]" in compact_text, f"{key}: wrong marker in PDF")
        check(compact_text.count(url) == 1, f"{key}: expected the exact version URL once in PDF")
    check("Publishedversion[J]" in compact_text and "2602.12345" not in compact_text,
          "Published article with arXiv metadata must print as a journal article")
    check("Otherrepositoryrecord[A]" in compact_text and "arxiv.org/abs/123456" not in compact_text,
          "A preprint from another repository must keep its existing format")
    check("Unqualifiedidentifier[A]" in compact_text and "arxiv.org/abs/2412.01234" not in compact_text,
          "An unqualified numeric identifier must not create an arXiv URL")
    check(compact_text.count("DOI:10.1000/xyz123") == 2,
          "Both DOI input forms must print the bare identifier in the PDF")
    check(compact_text.count("10.0000/online-contained") == 1,
          "DOI already in the entry URL must appear only once in the PDF")
    check("10.0000/example-journal" not in compact_text, "Journal DOI appeared in the PDF")
    check(compact_text.count("DOI:10.1000/abc.") == 1 and "10.1000/abc123" in compact_text,
          "The PDF must keep the distinct DOI beside the longer URL identifier")
    conference_places = {
        "conference-both-places": "Test Conference, Meeting City, 2026: 1-2.",
        "conference-location-only": "Test Conference, Meeting City, 2026: 3-4.",
        "conference-no-place": "Test Conference, 2026: 5-6.",
        "conference-empty-location": "Test Conference, Fallback City, 2026: 7-8.",
    }
    for key, fragment in conference_places.items():
        check(fragment in " ".join(entries.get(key, "").split()),
              f"{key}: wrong location or punctuation in BBL")
        check(fragment in rendered, f"{key}: wrong location or punctuation in PDF")
    for forbidden in ("Publisher City", "Ignored Book Location"):
        check(forbidden not in bbl and forbidden not in rendered,
              f"Printed incorrect location: {forbidden}")
    first_page = pdf_text.split("\f", 1)[0]
    compact = "".join(first_page.split())
    for citation in (
        "SINGLE[1]", "RANGE[2-4]", "MIXED[1,3,5]", "INLINE[5-6]",
        "REVERSE[2-4]", "AFTER[1]", "STAR[1]", "NOTES[see1]12",
    ):
        check(citation in compact, f"Missing rendered citation: {citation}")
    check(bool(re.search(r"MIXED\s*\[1, 3, 5\]", first_page)),
          "Citation commas lost their following spaces")
    # Use citation anchors in page reading order. A wrapped DOI can have
    # several clickable rectangles, all belonging to the same reference.
    entry_starts = sorted(
        ((reader.get_destination_page_number(dest), -float(dest.top)), name.removeprefix("cite."))
        for name, dest in reader.named_destinations.items() if name.startswith("cite.")
    )
    links_by_entry: dict[str, set[str]] = {}
    for page_number, page in enumerate(reader.pages[1:], start=1):
        for annotation in page.get("/Annots", []):
            link = annotation.get_object()
            action = link.get("/A", {})
            if action.get("/S") == "/URI":
                _, bottom, _, top = link["/Rect"]
                position = (page_number, -(float(bottom) + float(top)) / 2)
                key = next((key for start, key in reversed(entry_starts) if start <= position),
                           "<before first reference>")
                links_by_entry.setdefault(key, set()).add(str(action["/URI"]))
    expected_links = {
        "online-with-separate-doi": {"https://doi.org/10.1000/xyz123"},
        "online-with-doi-url": {"https://doi.org/10.1000/xyz123"},
        "doi-longer-path": {"https://doi.org/10.1000/abc"},
        "doi-query-fragment": {"https://doi.org/10.1000/q"},
    }
    check(links_by_entry == expected_links, f"Unexpected bibliography link targets: {links_by_entry}")
    for failure in failures:
        print(f"FAIL: {failure}")
    if not failures:
        print(f"PASS: {len(entries)} bibliography records, Unicode initials, arXiv versions, "
              "conference locations, rendered citations and DOI links verified.")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
