#!/usr/bin/env python3
"""Collect recently released UK structures for the "New UK structures" feed.

Sources
  PDB     entries funded by a UK organisation (pdbx_audit_support.country) or
          with data collected at Diamond (diffrn_source.pdbx_synchrotron_site).
          Cryo-EM entries carry their EMDB map IDs.
  SASBDB  entries measured on an instrument in the United Kingdom.

Writes data/uk_structures.json (read by Hugo). Standard library only, so it
runs on a plain GitHub Actions runner.

The home page strip shows a balanced selection, written to the feed as "home":
entries of one series released together (a PDB group deposition, one paper,
or one SASBDB project) make a single card, and the cards alternate between
techniques, the technique with the fewest cards first. The full list on
/latest/ stays in date order.

Usage
  python3 scripts/uk_structures.py                  # update the feed
  python3 scripts/uk_structures.py --rebalance      # recompute the home selection only (no new releases)
  python3 scripts/uk_structures.py --images DIR     # download PDB images for the feed
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEED = ROOT / "data" / "uk_structures.json"
SASBDB_SEEN = ROOT / "data" / "sasbdb_seen.json"
PDB_SHOWN = ROOT / "data" / "pdb_shown.json"  # every PDB entry the feed has listed, so none is shown twice

RCSB_SEARCH = "https://search.rcsb.org/rcsbsearch/v2/query"
RCSB_GRAPHQL = "https://data.rcsb.org/graphql"
RCSB_IMAGE = "https://cdn.rcsb.org/images/structures/pdb/{id}_assembly-1.jpeg"  # RCSB added /pdb/ in Nov 2026
EUROPEPMC_SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
SASBDB_CODES = "https://www.sasbdb.org/rest-api/entry/codes/all/"
SASBDB_SUMMARY = "https://www.sasbdb.org/rest-api/entry/summary/{code}/"

UK_COUNTRIES = {"United Kingdom", "UK", "Great Britain", "England", "Scotland", "Wales", "Northern Ireland"}
UK_SYNCHROTRONS = {"Diamond"}

# Short names for UK funders on the feed cards (the card's tooltip keeps the full names).
FUNDER_SHORT = {
    "Wellcome Trust": "Wellcome",
    "Medical Research Council (MRC, United Kingdom)": "MRC",
    "Biotechnology and Biological Sciences Research Council (BBSRC)": "BBSRC",
    "Engineering and Physical Sciences Research Council": "EPSRC",
    "Engineering and Physical Sciences Research Council (EPSRC)": "EPSRC",
    "Science and Technology Facilities Council (STFC)": "STFC",
    "Natural Environment Research Council (NERC)": "NERC",
    "UK Research and Innovation (UKRI)": "UKRI",
    "Alzheimers Research UK (ARUK)": "Alzheimer's Research UK",
}
HOME_CARDS = 12        # cards in the home page strip
MIN_CARDS_PER_TECH = 3  # keep the latest few cards of each technique ...
MIN_KEEP_DAYS = 90      # ... for up to this many days, even when older than --keep-days
PLACEHOLDER_TITLES = {"to be published"}
FUNDING_LINE_MAX = 34  # characters: about one line of small text on a home page card

METHODS = {
    "X-RAY DIFFRACTION": ("X-ray crystallography", "crystallography"),
    "ELECTRON MICROSCOPY": ("Cryo-EM", "cryo-em"),
    "ELECTRON CRYSTALLOGRAPHY": ("Electron crystallography", "cryo-em"),
    "SOLUTION NMR": ("NMR", "nmr"),
    "SOLID-STATE NMR": ("NMR", "nmr"),
    "NEUTRON DIFFRACTION": ("Neutron crystallography", "crystallography"),
}

GRAPHQL_QUERY = """
query($ids: [String!]!) {
  entries(entry_ids: $ids) {
    rcsb_id
    struct { title }
    exptl { method }
    rcsb_entry_info { resolution_combined }
    rcsb_accession_info { initial_release_date }
    rcsb_primary_citation { title journal_abbrev year pdbx_database_id_DOI rcsb_authors }
    pdbx_audit_support { funding_organization country }
    rcsb_entry_container_identifiers { emdb_ids }
    diffrn_source { pdbx_synchrotron_site pdbx_synchrotron_beamline }
    pdbx_deposit_group { group_id group_title }
  }
}
"""


def http_json(url: str, payload: dict | None = None, retries: int = 3):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "bsg-website-feed (https://biostructures.org.uk)"}
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                return json.loads(body) if body else None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == retries - 1:
                raise
            print(f"  retrying {url}: {e}", file=sys.stderr)
            time.sleep(5 * (attempt + 1))


def short_authors(names: list[str]) -> str:
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    return f"{names[0]} … {names[-1]}"


def funder_short(name: str) -> str | None:
    """A short name for a funder, or None for generic ones such as "Other private"."""
    name = (name or "").strip()
    if not name or name.startswith("Other ") or name == "Not funded":
        return None
    if name in FUNDER_SHORT:
        return FUNDER_SHORT[name]
    name = name.removeprefix("The ")
    m = re.fullmatch(r"(.*?)\s*\(([A-Z][A-Za-z&-]{1,9})(?:,[^)]*)?\)", name)
    if m:  # "Long Name (ACRONYM)": the acronym if the name is long, else the name
        return m.group(2) if len(m.group(1)) > 30 else m.group(1)
    return name


def funding_reason(support: list[dict]) -> str | None:
    """'Funded by Wellcome, MRC', or 'Part-funded by …' when funders from other countries
    are named too; names that do not fit on one line are counted as '+N'. None if no UK funder."""
    uk = [s.get("funding_organization") for s in support if s.get("country") in UK_COUNTRIES]
    if not uk:
        return None
    part = any(s.get("country") and s.get("country") not in UK_COUNTRIES for s in support)
    shorts = list(dict.fromkeys(n for n in map(funder_short, uk) if n))
    if not shorts:
        return "Part-funded from the UK" if part else "UK-funded"
    verb = "Part-funded by" if part else "Funded by"
    shown = shorts[:1]
    for name in shorts[1:]:  # add each further name that still fits, in the order given
        left = len(shorts) - len(shown) - 1
        if len(f"{verb} {', '.join(shown + [name])}{f' +{left}' if left else ''}") <= FUNDING_LINE_MAX:
            shown.append(name)
    more = len(shorts) - len(shown)
    return f"{verb} {', '.join(shown)}{f' +{more}' if more else ''}"


# ------------------------------------------------------------------ PDB

def pdb_search(since: dt.date) -> list[str]:
    date_node = {"type": "terminal", "service": "text", "parameters": {
        "attribute": "rcsb_accession_info.initial_release_date", "operator": "greater_or_equal",
        "value": since.isoformat()}}
    uk_nodes = [
        {"type": "terminal", "service": "text", "parameters": {
            "attribute": "pdbx_audit_support.country", "operator": "exact_match", "value": "United Kingdom"}},
    ] + [
        {"type": "terminal", "service": "text", "parameters": {
            "attribute": "diffrn_source.pdbx_synchrotron_site", "operator": "exact_match", "value": site}}
        for site in sorted(UK_SYNCHROTRONS)
    ]
    query = {
        "query": {"type": "group", "logical_operator": "and", "nodes": [
            date_node, {"type": "group", "logical_operator": "or", "nodes": uk_nodes}]},
        "return_type": "entry",
        "request_options": {"return_all_hits": True},
    }
    result = http_json(RCSB_SEARCH, query)
    return [r["identifier"] for r in (result or {}).get("result_set", [])]


def pdb_details(ids: list[str]) -> list[dict]:
    out = []
    for i in range(0, len(ids), 50):
        batch = ids[i:i + 50]
        res = http_json(RCSB_GRAPHQL, {"query": GRAPHQL_QUERY, "variables": {"ids": batch}})
        for e in (res or {}).get("data", {}).get("entries", []) or []:
            out.append(pdb_entry(e))
    return out


def pdb_entry(e: dict) -> dict:
    methods = [m.get("method", "") for m in (e.get("exptl") or [])]
    label, tech = METHODS.get(methods[0] if methods else "", (methods[0].title() if methods else "", "other"))
    res = ((e.get("rcsb_entry_info") or {}).get("resolution_combined") or [None])[0]
    cit = e.get("rcsb_primary_citation") or {}
    support = e.get("pdbx_audit_support") or []
    sources = e.get("diffrn_source") or []
    sites = {s.get("pdbx_synchrotron_site") for s in sources}
    reasons, beamlines = [], []
    funded = funding_reason(support)
    if funded:
        reasons.append(funded)
    for site in sorted(sites & UK_SYNCHROTRONS):
        # The beamline as deposited (e.g. "I04-1"), so cards can say "Data collected at Diamond I04".
        lines = sorted({(s.get("pdbx_synchrotron_beamline") or "").strip().upper()
                        for s in sources if s.get("pdbx_synchrotron_site") == site} - {""})
        reasons.append(f"Data collected at {site}" + (f" {', '.join(lines)}" if lines else ""))
        beamlines += [f"{site} {b}" for b in lines]
    pid = e["rcsb_id"]
    entry = {
        "id": pid,
        "db": "PDB",
        "title": (e.get("struct") or {}).get("title", "").strip(),
        "method": label,
        "techniques": [tech],
        "released": (e.get("rcsb_accession_info") or {}).get("initial_release_date", "")[:10],
        "reasons": reasons,
        # Every funder the depositors named, for the card's tooltip.
        "funders": [{"name": n, "country": c} for n, c in dict.fromkeys(
            ((s.get("funding_organization") or "").strip(), s.get("country") or "") for s in support) if n],
        "url": f"https://www.ebi.ac.uk/pdbe/entry/pdb/{pid.lower()}",
        "image": f"images/latest/{pid.lower()}.jpeg",
    }
    if sites & UK_SYNCHROTRONS:
        entry["beamlines"] = beamlines
    if res:
        entry["resolution"] = round(float(res), 2)
    emdb = (e.get("rcsb_entry_container_identifiers") or {}).get("emdb_ids") or []
    if emdb:
        entry["emdb"] = emdb
    group = (e.get("pdbx_deposit_group") or [None])[0] if isinstance(e.get("pdbx_deposit_group"), list) else e.get("pdbx_deposit_group")
    if group and group.get("group_id"):
        paper = (cit.get("title") or "").strip().rstrip(".")
        entry["series"] = {"key": f"pdb-group:{group['group_id']}",
                           "title": paper if paper and paper.lower() not in PLACEHOLDER_TITLES else (group.get("group_title") or "").strip()}
    if cit.get("title"):
        entry["paper"] = {
            "title": cit.get("title", "").rstrip("."),
            "journal": cit.get("journal_abbrev") or "",
            "year": cit.get("year"),
            "doi": cit.get("pdbx_database_id_DOI") or "",
            "authors": short_authors(cit.get("rcsb_authors") or []),
        }
    return entry


# --------------------------------------------------------------- eBIC (via papers)
# The PDB and EMDB do not record where cryo-EM data were collected, so cryo-EM at eBIC (Diamond)
# is only caught above when a UK funder is named. Papers usually thank eBIC in their
# acknowledgements, and Europe PMC can search that section of open-access papers: entries whose
# own primary citation is such a paper are added, labelled "Data collected at Diamond eBIC".
EBIC_ACK = ('ACK_FUND:"Electron Bio-Imaging Centre" OR ACK_FUND:"Electron Bio-imaging Centre" '
            'OR ACK_FUND:"Electron Bioimaging Centre" OR ACK_FUND:"eBIC"')
EBIC_REASON = "Data collected at Diamond eBIC"


def ebic_papers(since: dt.date, today: dt.date) -> list[dict]:
    """Open-access papers first published since `since` that thank eBIC and link to PDB or EMDB."""
    query = (f"({EBIC_ACK}) AND (ACCESSION_TYPE:pdb OR ACCESSION_TYPE:emdb) "
             f"AND FIRST_PDATE:[{since.isoformat()} TO {today.isoformat()}]")
    papers, cursor = [], "*"
    while True:
        url = EUROPEPMC_SEARCH + "?" + urllib.parse.urlencode(
            {"query": query, "format": "json", "pageSize": 100, "cursorMark": cursor, "resultType": "lite"})
        res = http_json(url) or {}
        batch = (res.get("resultList") or {}).get("result") or []
        papers += batch
        if not batch or res.get("nextCursorMark") in (None, cursor):
            return papers
        cursor = res["nextCursorMark"]


def entries_citing(paper: dict) -> set[str]:
    """PDB entries whose primary citation is this paper (not entries the paper merely mentions).
    Matched by DOI: the RCSB search does not offer the PubMed ID of the primary citation."""
    doi = (paper.get("doi") or "").lower()
    if not doi:
        return set()
    try:
        res = http_json(RCSB_SEARCH, {"query": {"type": "terminal", "service": "text", "parameters": {
            "attribute": "rcsb_primary_citation.pdbx_database_id_DOI", "operator": "exact_match", "value": doi}},
            "return_type": "entry", "request_options": {"return_all_hits": True}}, retries=1)
    except Exception as err:
        print(f"  eBIC: lookup failed for {doi}: {err}", file=sys.stderr)
        return set()
    return {r["identifier"] for r in (res or {}).get("result_set", [])}


def add_ebic(items: dict, shown: set[str], today: dt.date, days: int = 120) -> None:
    """Label entries in the feed whose paper thanks eBIC, and add those never shown before.
    The window is wide because Europe PMC indexes full text some weeks after publication."""
    papers = ebic_papers(today - dt.timedelta(days=days), today)
    found = set()
    for paper in papers:
        found |= entries_citing(paper)
    new = sorted(i for i in found if i not in items and i not in shown)
    for e in pdb_details(new):
        if "cryo-em" not in e.get("techniques", []):
            continue  # eBIC is cryo-EM; skip any X-ray entries from the same paper
        e["listed"] = today.isoformat()  # kept from the day it was found, not from its release
        items[e["id"]] = e
    for i in found:
        if i in items and EBIC_REASON not in items[i].get("reasons", []):
            items[i].setdefault("reasons", []).append(EBIC_REASON)
    print(f"eBIC: {len(papers)} papers thanking eBIC since {today - dt.timedelta(days=days)}, "
          f"{len(found)} entries cite them, {len(new)} not shown before")


def listed_on(e: dict) -> str:
    """The date an entry counts from: its release, or the day it was found if later (eBIC papers)."""
    return max(e.get("released", ""), e.get("listed", ""))


# --------------------------------------------------------------- SASBDB

def sasbdb_new(since: dt.date, max_fetch: int) -> list[dict]:
    """Entries not seen before, measured in the UK and released since `since`.

    On the first run the list of existing codes is only recorded, so later
    runs report genuinely new entries without fetching thousands of records.
    """
    codes = [c["code"] for c in http_json(SASBDB_CODES) or [] if c.get("status") == "Published"]
    first_run = not SASBDB_SEEN.exists()
    seen = set(json.loads(SASBDB_SEEN.read_text())) if not first_run else set()
    new = [c for c in codes if c not in seen]
    out = []
    if not first_run:
        for code in new[:max_fetch]:
            try:
                d = http_json(SASBDB_SUMMARY.format(code=code))
            except Exception as e:  # one bad record should not stop the feed
                print(f"  SASBDB {code}: {e}", file=sys.stderr)
                continue
            inst = (d.get("experiment") or {}).get("instrument") or {}
            if (inst.get("country") or "") not in UK_COUNTRIES:
                continue
            project = d.get("project") or {}
            released = (project.get("released_date") or "")[:10]
            if released and released < since.isoformat():
                continue
            pub = project.get("publication") or {}
            if project.get("title"):
                series_title = project["title"].strip().rstrip(".")
            molecules = [m.get("long_name") for m in (d.get("experiment") or {}).get("sample", {}).get("molecule", []) if m.get("long_name")]
            where = " ".join(x for x in [inst.get("name"), inst.get("beamline_name")] if x)
            entry = {
                "id": code,
                "db": "SASBDB",
                "title": "; ".join(molecules) or project.get("title", ""),
                "method": "Bio-SAXS",
                "techniques": ["saxs"],
                "released": released,
                "reasons": [f"Measured at {where}"] if where else ["Measured in the UK"],
                "url": f"https://www.sasbdb.org/data/{code}/",
            }
            if project.get("title"):
                entry["series"] = {"key": f"sasbdb-project:{series_title.lower()}", "title": series_title}
            add_sasbdb_plot(entry, d)
            if pub.get("title"):
                entry["paper"] = {"title": pub.get("title", "").rstrip("."), "journal": pub.get("journal") or "",
                                  "year": (pub.get("published_date") or "")[:4], "doi": pub.get("doi") or "",
                                  "authors": short_authors([a.strip() for a in (pub.get("author_list") or "").split(",") if a.strip()])}
            out.append(entry)
            time.sleep(0.2)  # be gentle with a small academic server
    SASBDB_SEEN.write_text(json.dumps(sorted(set(codes)), indent=0) + "\n")
    if first_run:
        print(f"SASBDB: first run, recorded {len(codes)} existing codes")
    return out


# ------------------------------------------------------ home selection

def series_key(e: dict) -> tuple[str, str]:
    """(key, title) of the series an entry belongs to; a lone entry is its own series."""
    if e.get("series", {}).get("key"):
        return e["series"]["key"], e["series"].get("title") or ""
    title = ((e.get("paper") or {}).get("title") or "").strip().rstrip(".")
    if title and title.lower() not in PLACEHOLDER_TITLES:
        return f"paper:{title.lower()}", title
    # No paper yet: entries whose titles start with the same six words (e.g. one protein
    # with a series of ligands) still count as a series; the card shows the shared start.
    words = (e.get("title") or "").split()
    if len(words) >= 6:
        return "title:" + " ".join(w.lower() for w in words[:6]), ""
    return f"entry:{e['id']}", ""


def cards(entries: list[dict]) -> list[dict]:
    """Group entries (newest first) into cards: one per series and release date, in feed order."""
    out, index = [], {}
    for e in entries:
        key, title = series_key(e)
        k = (key, e.get("released", ""), e["db"])
        if k in index:
            c = out[index[k]]
            c["ids"].append(e["id"])
            if key.startswith("title:"):
                c["title"] = shared_start(c["title"], e.get("title", ""))
        else:
            index[k] = len(out)
            out.append({"ids": [e["id"]], "title": title or (e.get("title", "") if key.startswith("title:") else ""),
                        "tech": (e.get("techniques") or ["other"])[0], "released": e.get("released", "")})
    return out


def shared_start(a: str, b: str) -> str:
    """The words two titles start with, marked as cut short."""
    wa, wb = a.rstrip("…").split(), b.split()
    n = 0
    while n < min(len(wa), len(wb)) and wa[n].lower() == wb[n].lower():
        n += 1
    common = " ".join(wa[:n]).rstrip(",;:-")
    return common if n == len(wa) == len(wb) else common + "…"


def home_selection(entries: list[dict], n: int | None = HOME_CARDS) -> list[dict]:
    """Up to n cards (all of them if n is None), taking one card per technique in turn,
    the technique with fewest cards first."""
    n = n if n is not None else len(entries)
    buckets: dict[str, list[dict]] = {}
    for c in cards(entries):
        buckets.setdefault(c["tech"], []).append(c)
    order = sorted(buckets, key=lambda t: (len(buckets[t]), [-int(x) for x in buckets[t][0]["released"].split("-") if x.isdigit()]))
    picked = []
    while len(picked) < n and any(buckets[t] for t in order):
        for t in order:
            if buckets[t] and len(picked) < n:
                picked.append(buckets[t].pop(0))
    return [{"id": c["ids"][0], "count": len(c["ids"]), **({"ids": c["ids"]} if len(c["ids"]) > 1 else {}),
             **({"series_title": c["title"]} if len(c["ids"]) > 1 and c["title"] else {})}
            for c in picked]


def keep(items: dict, keep_days: int, max_items: int, today: dt.date) -> list[dict]:
    """Entries released within keep_days, plus the latest MIN_CARDS_PER_TECH cards of each
    technique within MIN_KEEP_DAYS, so a quiet month still shows every technique."""
    newest_first = sorted(items.values(), key=lambda e: (listed_on(e), e["id"]), reverse=True)
    cutoff = (today - dt.timedelta(days=keep_days)).isoformat()
    floor = (today - dt.timedelta(days=MIN_KEEP_DAYS)).isoformat()
    protected, per_tech = set(), {}
    for c in cards([e for e in newest_first if listed_on(e) >= floor]):
        if per_tech.get(c["tech"], 0) < MIN_CARDS_PER_TECH:
            per_tech[c["tech"]] = per_tech.get(c["tech"], 0) + 1
            protected.update(c["ids"])
    recent = [e for e in newest_first if listed_on(e) >= cutoff and e["id"] not in protected]
    room = max(max_items - len(protected), 0)
    chosen = protected | {e["id"] for e in recent[:room]}
    return [e for e in newest_first if e["id"] in chosen]


def add_sasbdb_plot(entry: dict, summary: dict) -> None:
    """Use SASBDB's scattering-curve plot (log intensity against q) as the card image."""
    url = summary.get("intensities_log_plot") or ""
    if url.startswith("https://"):
        entry["image"] = f"images/latest/{entry['id'].lower()}.png"
        entry["image_url"] = url


def backfill_sasbdb(entries: list[dict]) -> None:
    """Add the project title and scattering plot to SASBDB entries saved before these were recorded (one request each)."""
    for e in entries:
        if e.get("db") != "SASBDB" or (e.get("series") and e.get("image")):
            continue
        try:
            d = http_json(SASBDB_SUMMARY.format(code=e["id"])) or {}
        except Exception as err:
            print(f"  SASBDB {e['id']}: {err}", file=sys.stderr)
            continue
        project = d.get("project") or {}
        if project.get("title") and not e.get("series"):
            t = project["title"].strip().rstrip(".")
            e["series"] = {"key": f"sasbdb-project:{t.lower()}", "title": t}
        if not e.get("image"):
            add_sasbdb_plot(e, d)
        time.sleep(0.2)


def summary(entries: list[dict], updated: str) -> dict:
    """Headline numbers for the display mode's summary slide."""
    from collections import Counter
    dates = sorted(listed_on(e) for e in entries if listed_on(e))
    days = (dt.date.fromisoformat(updated) - dt.date.fromisoformat(dates[0])).days if dates and updated else None
    methods = Counter(e.get("method", "") for e in entries)
    funders = Counter()
    for e in entries:
        names = {funder_short(f["name"]) for f in e.get("funders", []) if f.get("country") in UK_COUNTRIES}
        funders.update(n for n in names if n)
    # Only what the records say: the PDB gives the synchrotron and beamline for X-ray data, and
    # SASBDB the instrument. Cryo-EM records name the microscope, not the facility, so eBIC
    # cannot be counted.
    places, details = Counter(), {}
    for e in entries:
        for r in e.get("reasons", []):
            if r == EBIC_REASON:
                places["Cryo-EM datasets from Diamond's eBIC (named in the paper)"] += 1
            elif r.startswith("Data collected at "):
                site = next((x for x in UK_SYNCHROTRONS if r.startswith(f"Data collected at {x}")), "")
                key = f"X-ray datasets from {site}'s MX beamlines"
                places[key] += 1
                details.setdefault(key, Counter()).update(b.removeprefix(f"{site} ") for b in e.get("beamlines", []))
            elif r.startswith("Measured at "):
                where = r.removeprefix("Measured at ").replace("Diamond Light Source ", "Diamond's ")
                places[f"SAXS datasets from {where}"] += 1
    real_paper = sum(1 for e in entries if ((e.get("paper") or {}).get("title") or "").strip().lower() not in ("", *PLACEHOLDER_TITLES))
    return {
        "days": days, "entries": len(entries), "series": len(cards(entries)),
        "methods": [{"name": m, "count": n} for m, n in methods.most_common()],
        "funders": [{"name": m, "count": n} for m, n in funders.most_common(6)],
        "places": [{"name": m, "count": n,
                    "detail": " · ".join(f"{b} ({k})" for b, k in details.get(m, Counter()).most_common())}
                   for m, n in places.most_common(3)],
        "with_paper": real_paper,
    }


def write_feed(entries: list[dict], updated: str) -> None:
    # "home": the home page strip; "kiosk": every card, in the same alternating order, for /latest/kiosk/.
    FEED.write_text(json.dumps({"updated": updated, "home": home_selection(entries),
                                "kiosk": home_selection(entries, None), "summary": summary(entries, updated),
                                "entries": entries},
                               indent=1, ensure_ascii=False) + "\n")


# ----------------------------------------------------------------- main

def update(days: int, keep_days: int, max_items: int) -> None:
    today = dt.date.today()
    since = today - dt.timedelta(days=days)
    feed = json.loads(FEED.read_text()) if FEED.exists() else {"entries": []}
    items = {e["id"]: e for e in feed.get("entries", [])}

    ids = pdb_search(since)
    print(f"PDB: {len(ids)} UK-linked entries released since {since}")
    for e in pdb_details(ids):
        items[e["id"]] = e

    shown = set(json.loads(PDB_SHOWN.read_text())) if PDB_SHOWN.exists() else set()
    try:
        add_ebic(items, shown, today)
    except Exception as e:  # keep the rest of the feed even if Europe PMC is down
        print(f"eBIC skipped: {e}", file=sys.stderr)

    try:
        for e in sasbdb_new(since, max_fetch=300):
            items[e["id"]] = e
    except Exception as e:  # keep the PDB part even if SASBDB is down
        print(f"SASBDB skipped: {e}", file=sys.stderr)

    entries = keep(items, keep_days, max_items, today)
    backfill_sasbdb(entries)
    backfill_beamlines(entries)
    write_feed(entries, today.isoformat())
    PDB_SHOWN.write_text(json.dumps(sorted(shown | {e["id"] for e in entries if e.get("db") == "PDB"}), indent=0) + "\n")
    print(f"Feed: {len(entries)} entries written to {FEED.relative_to(ROOT)}")


def backfill_beamlines(entries: list[dict]) -> None:
    """Add the beamline to X-ray entries saved before it was recorded (December 2026)."""
    old = [e["id"] for e in entries if e.get("db") == "PDB" and "beamlines" not in e
           and any(r.startswith("Data collected at ") and r != EBIC_REASON for r in e.get("reasons", []))]
    if not old:
        return
    fresh = {x["id"]: x for x in pdb_details(old)}
    for e in entries:
        if e["id"] in fresh:
            extra = [r for r in e.get("reasons", []) if r == EBIC_REASON]
            e["reasons"], e["beamlines"] = fresh[e["id"]]["reasons"] + extra, fresh[e["id"]].get("beamlines", [])


def rebalance() -> None:
    """Recompute the home selection from the saved feed, without looking for new releases."""
    feed = json.loads(FEED.read_text())
    backfill_sasbdb(feed["entries"])
    backfill_beamlines(feed["entries"])
    write_feed(feed["entries"], feed.get("updated", ""))
    for c in feed_home():
        print(f"  {c['id']:8} x{c['count']:<3} {c.get('series_title', '')[:70]}")


def feed_home() -> list[dict]:
    return json.loads(FEED.read_text()).get("home", [])


def download_images(dest: Path) -> None:
    """Fetch the card images for the feed (build time only, not committed): the RCSB image
    for PDB entries and the SASBDB scattering-curve plot for SASBDB entries."""
    dest.mkdir(parents=True, exist_ok=True)
    feed = json.loads(FEED.read_text()) if FEED.exists() else {"entries": []}
    wanted, failed = 0, {"RCSB": 0, "SASBDB": 0}
    # A whole run normally takes seconds. On 14 Dec 2026 one download hung for over ten
    # minutes and held up the deploy, so stop after a few minutes and build with what we have.
    deadline = time.monotonic() + 240
    for e in feed["entries"]:
        if e.get("db") == "PDB":
            source, url = "RCSB", RCSB_IMAGE.format(id=e["id"].lower())
        elif e.get("db") == "SASBDB" and e.get("image_url"):
            source, url = "SASBDB", e["image_url"]
        else:
            continue
        wanted += 1
        target = dest / Path(e.get("image") or f"{e['id'].lower()}.jpeg").name
        if target.exists():
            continue
        if time.monotonic() > deadline:
            failed[source] += 1
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "bsg-website-feed"})
            with urllib.request.urlopen(req, timeout=20) as r:
                target.write_bytes(r.read())
        except Exception as err:
            failed[source] += 1
            print(f"  no image for {e['id']}: {err}", file=sys.stderr)
    print(f"Images: {wanted - sum(failed.values())} of {wanted} available")
    for source, n in failed.items():
        if n:
            # Shows as a warning on the GitHub Actions run summary; cards without an image show the method instead.
            print(f"::warning::{n} feed images could not be downloaded from {source} (check RCSB_IMAGE or the SASBDB plot address in scripts/uk_structures.py)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=8, help="look back this many days for new releases (default 8)")
    ap.add_argument("--keep-days", type=int, default=35, help="keep entries released within this many days (default 35)")
    ap.add_argument("--max", type=int, default=60, help="maximum entries in the feed (default 60)")
    ap.add_argument("--rebalance", action="store_true", help="recompute the home page selection from the saved feed and exit")
    ap.add_argument("--images", type=Path, help="download PDB images for the current feed into this folder and exit")
    args = ap.parse_args()
    if args.images:
        download_images(args.images)
    elif args.rebalance:
        rebalance()
    else:
        update(args.days, args.keep_days, args.max)
