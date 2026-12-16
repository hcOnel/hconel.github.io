import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ORCID = "0000-0002-4055-7706"
RESEARCHER_ID = ""
PROFILE = "https://www.webofscience.com/wos/author/record/223860"
PAGE = "publications.html"

API = "https://api.clarivate.com/apis/wos-starter/v1/documents"


def fetch_all(key):
    ids = [i for i in (ORCID, RESEARCHER_ID) if i]
    query = " OR ".join('AI=("%s")' % i for i in ids)
    hits, page = [], 1
    while True:
        params = urllib.parse.urlencode({
            "db": "WOS", "q": query, "limit": 50, "page": page, "sortField": "PY+D",
        })
        req = urllib.request.Request(API + "?" + params, headers={"X-ApiKey": key})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
        batch = data.get("hits") or []
        hits += batch
        total = (data.get("metadata") or {}).get("total", 0)
        if not batch or len(hits) >= total:
            return hits
        page += 1
        time.sleep(1.2)


def short_name(name):
    if "," not in name:
        return name
    last, first = [p.strip() for p in name.split(",", 1)]
    initials = "".join(p[0] + "." for p in re.split(r"[\s\-]+", first) if p)
    return (initials + " " + last.title()) if initials else last.title()


def item(d):
    e = html.escape
    authors = [short_name(a.get("displayName", "")) for a in (d.get("names") or {}).get("authors") or []]
    src = d.get("source") or {}
    year = src.get("publishYear") or ""
    text = "%s (%s). %s. <i>%s</i>" % (
        e(", ".join(authors)), year, e((d.get("title") or "").rstrip(".")),
        e((src.get("sourceTitle") or "").title()))
    vol, iss = src.get("volume"), src.get("issue")
    if vol:
        text += ", " + e(vol) + ("(" + e(iss) + ")" if iss else "")
    pages = (src.get("pages") or {}).get("range") or src.get("articleNumber")
    if pages:
        text += ", " + e(pages)
    text += "."
    cites = wos_cites(d)
    if cites:
        text += " Cited %d." % cites
    doi = (d.get("identifiers") or {}).get("doi")
    url = "https://doi.org/" + doi if doi else (d.get("links") or {}).get("record")
    if url:
        text += ' <a href="%s" target="_blank">[link]</a>' % e(url)
    return "<li>" + text + "</li>"


def wos_cites(d):
    for c in d.get("citations") or []:
        if c.get("db") == "WOS" and c.get("count") is not None:
            return int(c["count"])
    return None


def metrics(hits):
    counts = [wos_cites(d) for d in hits]
    cells = [("Documents", len(hits))]
    if any(c is not None for c in counts):
        counts = sorted((c or 0 for c in counts), reverse=True)
        h = sum(1 for i, c in enumerate(counts) if c >= i + 1)
        cells += [("Times cited", sum(counts)), ("h-index", h)]
    head = "".join("<th>%s</th>" % k for k, v in cells)
    body = "".join("<td align=\"center\">%s</td>" % v for k, v in cells)
    return '<table border="1" cellpadding="4">\n<tr>%s</tr>\n<tr>%s</tr>\n</table>' % (head, body)


def build(hits):
    hits.sort(key=lambda d: -int((d.get("source") or {}).get("publishYear") or 0))
    rows = "\n".join(item(d) for d in hits)
    return """<div id="wos">
<h2>Web of Science</h2>
%s
<ol>
%s
</ol>
<p><a href="%s" target="_blank">Web of Science profile</a></p>
</div>""" % (metrics(hits), rows, html.escape(PROFILE))


def main():
    key = os.environ.get("WOS_KEY", "").strip()
    if not key:
        sys.exit("WOS_KEY secret is missing.")
    hits = fetch_all(key)
    if not hits:
        sys.exit("No records found. Page left unchanged.")
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    block = re.compile(r'<div id="wos">.*?</div>', re.S)
    if block.search(page):
        page = block.sub(lambda m: build(hits), page, count=1)
    else:
        page = page.replace("<body>", "<body>\n\n" + build(hits), 1)
    with open(PAGE, "w", encoding="utf-8") as f:
        f.write(page)
    print("%d records written to %s" % (len(hits), PAGE))


if __name__ == "__main__":
    main()
