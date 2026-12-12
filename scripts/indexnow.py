#!/usr/bin/env python3
"""Tell search engines which pages changed, using IndexNow (Bing, Yandex and others).

Two steps, run by the deploy workflow:

    # in the build job: compare the live sitemap with the new build, write the request body
    python3 scripts/indexnow.py changes --old https://biostructures.org.uk/sitemap.xml \\
        --new public/sitemap.xml --payload indexnow.json

    # after deploying, the workflow posts indexnow.json; by hand, the same with:
    python3 scripts/indexnow.py submit changed.txt

A page counts as changed when it is new, gone, or its <lastmod> differs. With
enableGitInfo, <lastmod> is the date of the last commit to the page's own content
file, so only real content edits count: changes to CSS, layouts, templates or
scripts, and the nightly rebuild, send nothing. The key is
public by design: search engines check it at https://<host>/<key>.txt, which Hugo
copies from static/. Standard library only.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

KEY = "307d7a6e738cf7a24aadfb3f9a20194d"
HOST = "biostructures.org.uk"
ENDPOINT = "https://api.indexnow.org/indexnow"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def read_sitemap(source):
    if source.startswith("http"):
        req = urllib.request.Request(source, headers={"User-Agent": "bsg-site-deploy"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
    else:
        with open(source, "rb") as fh:
            data = fh.read()
    root = ET.fromstring(data)
    return {u.findtext(f"{NS}loc"): u.findtext(f"{NS}lastmod") or "" for u in root.iter(f"{NS}url")}


def body(urls):
    return {"host": HOST, "key": KEY, "keyLocation": f"https://{HOST}/{KEY}.txt", "urlList": urls[:10000]}


def changes(args):
    new = read_sitemap(args.new)
    try:
        old = read_sitemap(args.old)
    except Exception as exc:  # live sitemap unreachable: send nothing rather than everything
        print(f"could not read the live sitemap ({exc}); nothing to send", file=sys.stderr)
        return 0
    urls = sorted(u for u in set(old) | set(new) if old.get(u) != new.get(u))
    urls = [u for u in urls if u and u.startswith(f"https://{HOST}/")]
    print("\n".join(urls))
    if args.payload:
        with open(args.payload, "w") as fh:
            fh.write(json.dumps(body(urls)) if urls else "")
    print(f"{len(urls)} changed page(s)", file=sys.stderr)
    return 0


def submit(args):
    with open(args.file) as fh:
        urls = [line.strip() for line in fh if line.strip()]
    if not urls:
        print("No changed pages: nothing sent to IndexNow.")
        return 0
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body(urls)).encode(), method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            status = resp.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    print(f"IndexNow answered HTTP {status} for {len(urls)} page(s):")
    print("\n".join(f"  {u}" for u in urls))
    if status not in (200, 202):
        # 400 bad request, 403 key not valid, 422 URLs not on this host, 429 too many requests
        print(f"::warning::IndexNow submission was not accepted (HTTP {status})")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("changes")
    c.add_argument("--old", required=True)
    c.add_argument("--new", required=True)
    c.add_argument("--payload", help="also write the IndexNow request body (JSON) here; empty if nothing changed")
    s = sub.add_parser("submit")
    s.add_argument("file")
    args = ap.parse_args()
    return changes(args) if args.cmd == "changes" else submit(args)


if __name__ == "__main__":
    sys.exit(main())
