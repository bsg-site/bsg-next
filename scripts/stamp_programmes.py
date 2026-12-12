#!/usr/bin/env python3
"""Stamp the programme PDFs of past meetings as archive copies.

Each page of a past meeting's programme PDF is shrunk slightly to make room for
a dark band at the top ("Past meeting: archive copy", the meeting and its date,
and where to find current meetings), with a faint diagonal "PAST MEETING"
watermark. People who open the PDF directly (from a search engine or an old
link) then see at once that it is not a current programme.

Run after each meeting, from the repository root:

    python3 scripts/stamp_programmes.py            # stamp every past meeting not yet stamped
    python3 scripts/stamp_programmes.py --dry-run  # list what would be stamped

Needs pypdf and reportlab (pip install pypdf reportlab). Files already stamped
carry /BSGArchiveStamp in their metadata and are skipped. The unstamped
originals stay in the git history.
"""
import argparse
import datetime as dt
import glob
import io
import re
import sys

from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib.colors import Color
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

SITE = "biostructures.org.uk/meetings"
MARK = "/BSGArchiveStamp"
SCALE = 0.90          # page content is shrunk to this size
BAND = 0.075          # band height as a fraction of page height
BOTTOM = 0.015        # gap below the shrunk content, fraction of page height


def front_matter(path):
    text = open(path, encoding="utf-8").read()
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    fm = {}
    for line in (m.group(1) if m else "").splitlines():
        k = re.match(r'^([A-Za-z]+):\s*"?([^"]*?)"?\s*$', line)
        if k:
            fm[k.group(1)] = k.group(2)
    return fm


def is_past(fm, today):
    last = fm.get("end") or fm.get("start")
    if last:
        return dt.date.fromisoformat(last) < today
    return bool(fm.get("year")) and int(fm["year"]) < today.year


def held_text(fm):
    start, end = fm.get("start"), fm.get("end")
    if start:
        s = dt.date.fromisoformat(start)
        if end and end != start:
            e = dt.date.fromisoformat(end)
            if (s.year, s.month) == (e.year, e.month):
                return f"held on {s.day}–{e.day} {e:%B %Y}"
            return f"held on {s.day} {s:%B} – {e.day} {e:%B %Y}"
        return f"held on {s.day} {s:%B %Y}"
    return f"held in {fm.get('year', '')}".strip()


def fit(text, font, size, width):
    while size > 5 and stringWidth(text, font, size) > width:
        size -= 0.25
    return size


def overlay(w, h, title, held):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))
    # faint diagonal watermark across the page
    c.saveState()
    c.setFillColor(Color(0.2, 0.25, 0.33, alpha=0.10))
    c.translate(w / 2, h * 0.45)
    c.rotate(35)
    size = fit("PAST MEETING", "Helvetica-Bold", 90, (w * w + h * h) ** 0.5 * 0.7)
    c.setFont("Helvetica-Bold", size)
    c.drawCentredString(0, -size / 3, "PAST MEETING")
    c.restoreState()
    # dark band at the top
    band = h * BAND
    c.setFillColor(Color(0.118, 0.161, 0.231))  # slate-800
    c.rect(0, h - band, w, band, stroke=0, fill=1)
    pad = w * 0.04
    line1 = f"PAST MEETING · Archive copy of the programme for the {title}, {held}."
    line2 = f"Times, speakers and registration details are not current. For current BSG meetings see {SITE}"
    s1 = fit(line1, "Helvetica-Bold", band * 0.26, w - 2 * pad)
    s2 = fit(line2, "Helvetica", band * 0.22, w - 2 * pad)
    c.setFillColor(Color(1, 1, 1))
    c.setFont("Helvetica-Bold", s1)
    c.drawString(pad, h - band * 0.42, line1)
    c.setFillColor(Color(0.85, 0.88, 0.92))
    c.setFont("Helvetica", s2)
    c.drawString(pad, h - band * 0.78, line2)
    c.linkURL("https://" + SITE, (pad, h - band * 0.9, w - pad, h - band * 0.6), relative=0)
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def stamp(path, title, held):
    reader = PdfReader(path)
    writer = PdfWriter(clone_from=reader)
    for page in writer.pages:
        rot = int(page.get("/Rotate") or 0) % 360
        if rot:
            page.transfer_rotation_to_content()
        box = page.mediabox
        x0, y0, w, h = float(box.left), float(box.bottom), float(box.width), float(box.height)
        tx = x0 + w * (1 - SCALE) / 2 - SCALE * x0
        ty = y0 + h * BOTTOM - SCALE * y0
        page.add_transformation(Transformation().scale(SCALE, SCALE).translate(tx, ty))
        if "/Annots" in page:  # links would point at the old positions
            del page["/Annots"]
        page.merge_transformed_page(overlay(w, h, title, held), Transformation().translate(x0, y0))
    meta = dict(reader.metadata or {})
    meta[MARK] = "1"
    meta["/Subject"] = f"Archive copy: programme for the {title} ({held})"
    writer.add_metadata(meta)
    with open(path, "wb") as fh:
        writer.write(fh)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--today", help="pretend today is YYYY-MM-DD (for testing)")
    args = ap.parse_args()
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    done = 0
    for md in sorted(glob.glob("content/meetings/*.md")):
        fm = front_matter(md)
        prog = fm.get("programme", "")
        if not prog.lower().endswith(".pdf") or not is_past(fm, today):
            continue
        pdf = "static" + prog
        reader = PdfReader(pdf)
        if MARK in (reader.metadata or {}):
            continue
        held = held_text(fm)
        print(f"{'would stamp' if args.dry_run else 'stamping'} {pdf}: {fm.get('title')}, {held}")
        if not args.dry_run:
            stamp(pdf, fm.get("title", "BSG meeting"), held)
        done += 1
    print(f"{done} file(s) {'to stamp' if args.dry_run else 'stamped'}.")


if __name__ == "__main__":
    sys.exit(main())
