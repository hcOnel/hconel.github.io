import csv, datetime, html, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SJR_DIR = os.path.join(HERE, "sjr")
OUT = os.path.join(HERE, "index.html")
KEY = os.environ.get("OPENALEX_KEY", "").strip()
UA = {"User-Agent": "Mozilla/5.0 (department publication list)"}
SKIP = {"peer-review", "paratext", "erratum", "retraction", "supplementary-materials",
        "dataset", "preprint", "other", "grant", "standard", "libguides"}


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            err = e
            if 400 <= e.code < 500 and e.code != 429:
                break
            time.sleep(3 * (i + 1))
        except Exception as e:
            err = e
            time.sleep(3 * (i + 1))
    raise err


def why(e):
    try:
        body = e.read().decode("utf-8", "replace")[:300]
    except Exception:
        body = ""
    return "HTTP %d %s | %s" % (e.code, e.url.split("api_key")[0], body)


def openalex(path, **params):
    url = "https://api.openalex.org/" + path + "?" + urllib.parse.urlencode(params)
    if KEY:
        try:
            return json.loads(get(url + "&api_key=" + urllib.parse.quote(KEY)))
        except urllib.error.HTTPError as e:
            if e.code not in (401, 403):
                raise
            print("WARNING: OpenAlex refused the API key (HTTP %d), trying without it" % e.code)
    return json.loads(get(url))


def find_author(orcid):
    tries = [("authors/orcid:" + orcid, {}),
             ("authors/https://orcid.org/" + orcid, {}),
             ("authors", {"filter": "orcid:https://orcid.org/" + orcid}),
             ("authors", {"filter": "orcid:" + orcid})]
    for path, params in tries:
        try:
            r = openalex(path, **params)
        except urllib.error.HTTPError as e:
            print("  " + why(e))
            continue
        if "results" in r:
            if r["results"]:
                return max(r["results"], key=lambda x: x.get("works_count") or 0)
            continue
        if r.get("id"):
            return r
    return None


def find_by_name(name, inst):
    tries = []
    if inst:
        tries.append({"search": name, "filter": "affiliations.institution.id:" + inst})
        tries.append({"search": fold(name), "filter": "affiliations.institution.id:" + inst})
    for params in tries:
        try:
            r = openalex("authors", **params)
        except urllib.error.HTTPError as e:
            print("  " + why(e))
            continue
        if r.get("results"):
            return max(r["results"], key=lambda x: x.get("works_count") or 0)
    return None


def author(orcid, name="", inst=""):
    a = find_author(orcid) if orcid else find_by_name(name, inst)
    if a is None:
        return None, []
    works, page = [], 1
    while True:
        try:
            r = openalex("works", filter="author.id:" + a["id"].rsplit("/", 1)[1], per_page=200, page=page,
                     select="id,doi,title,publication_year,type,cited_by_count,counts_by_year,primary_location,authorships")
        except urllib.error.HTTPError as e:
            print("  works list failed: " + why(e))
            if works:
                break
            return None, []
        works += r["results"]
        if len(works) >= r["meta"]["count"] or not r["results"] or not KEY:
            break
        page += 1
    return a, works


def fold(s):
    s = s.lower()
    for a, b in (("ı", "i"), ("i̇", "i"), ("ş", "s"), ("ç", "c"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("â", "a"), ("&", "and")):
        s = s.replace(a, b)
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())


def read_config():
    cfg = {"university": [], "department": "", "only": False, "people": [], "inst": "I50379099", "dept": [], "only_dept": False, "others": True, "title": "", "criteria": []}
    with open(os.path.join(HERE, "config.txt"), encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ";" in line and "=" not in line.split(";", 1)[0]:
                parts = [x.strip() for x in line.split(";")]
                name, orcid, y0, y1 = parts[0], "", 0, 9999
                for x in parts[1:]:
                    m = re.search(r"(\d{4})\D?(\d{4})\D?(\d{4})\D?(\d{3}[\dXx])", x)
                    r = re.fullmatch(r"(\d{4}|inf|-inf)?\s*[-–]\s*(\d{4}|inf)?", x.lower())
                    if m:
                        orcid = "-".join(m.groups()).upper()
                    elif r:
                        y0 = int(r.group(1)) if r.group(1) and r.group(1)[0].isdigit() else 0
                        y1 = int(r.group(2)) if r.group(2) and r.group(2)[0].isdigit() else 9999
                    elif re.fullmatch(r"\d{4}", x):
                        y0 = y1 = int(x)
                    elif x:
                        print("WARNING: %s: %r not understood (expected years like 2023-inf, or an ORCID)" % (name, x))
                if name:
                    cfg["people"].append((name, orcid, y0, y1))
            elif "=" in line:
                k, v = [x.strip() for x in line.split("=", 1)]
                k = k.lower()
                if k == "university":
                    cfg["university"].append(v)
                elif k == "openalex_institution":
                    cfg["inst"] = v.rsplit("/", 1)[-1].upper()
                elif k == "department":
                    cfg["department"] = v
                elif k == "department_match":
                    cfg["dept"].append(fold(v))
                elif k == "only_department_papers":
                    cfg["only_dept"] = v.lower() in ("yes", "y", "true", "1", "evet")
                elif k == "title":
                    cfg["title"] = v
                elif k == "criteria":
                    cfg["criteria"].append(v)
                elif k == "include_others":
                    cfg["others"] = v.lower() in ("yes", "y", "true", "1", "evet")
                elif k == "only_university_papers":
                    cfg["only"] = v.lower() in ("yes", "y", "true", "1", "evet")
    return cfg


def dept_authorship(au, words, names, inst):
    here = any((i.get("id") or "").endswith("/" + inst) for i in au.get("institutions") or []) if inst else False
    for t in au.get("raw_affiliation_strings") or []:
        t = fold(t)
        if any(d in t for d in words) and (here or any(n in t for n in names)):
            return True
    return False


def in_department(w, author_id, words, names, inst):
    for au in w.get("authorships") or []:
        if (au.get("author") or {}).get("id") == author_id:
            return dept_authorship(au, words, names, inst)
    return False


def discover(cfg, names, known):
    found = {}
    if not (cfg["others"] and cfg["dept"] and cfg["inst"]):
        return found
    for word in cfg["dept"]:
        page = 1
        while True:
            try:
                r = openalex("works", filter="institutions.id:%s,raw_affiliation_strings.search:%s" % (cfg["inst"], word),
                             per_page=200, page=page,
                             select="id,doi,title,publication_year,type,cited_by_count,counts_by_year,primary_location,authorships")
            except urllib.error.HTTPError as e:
                print("  department search failed: " + why(e))
                break
            for w in r["results"]:
                for au in w.get("authorships") or []:
                    a = au.get("author") or {}
                    if not a.get("id") or a["id"] in known or not dept_authorship(au, cfg["dept"], names, cfg["inst"]):
                        continue
                    p = found.setdefault(a["id"], {"a": {"id": a["id"], "display_name": a.get("display_name"),
                                                        "orcid": a.get("orcid"), "found": True}, "works": {}})
                    p["works"][w["id"]] = w
            if not KEY or page * 200 >= r["meta"]["count"] or not r["results"]:
                break
            page += 1
        time.sleep(0.5)
    return found


def at_university(w, author_id, names):
    for au in w.get("authorships") or []:
        if (au.get("author") or {}).get("id") != author_id:
            continue
        texts = [i.get("display_name") or "" for i in au.get("institutions") or []]
        texts += au.get("raw_affiliation_strings") or []
        return any(n in fold(t) for t in texts for n in names)
    return False


def issn_clean(s):
    return s.replace("-", "").strip().upper()


def load_sjr(year):
    path = os.path.join(SJR_DIR, "%d.csv" % year)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return {r[0]: r[1] for r in csv.reader(f)}


def parse_sjr(raw):
    rows = list(csv.reader(io.StringIO(raw), delimiter=";"))
    if not rows or "Issn" not in rows[0]:
        return None
    h = rows[0]
    qi = next((i for i, c in enumerate(h) if "Quartile" in c), None)
    ii = h.index("Issn")
    if qi is None:
        return None
    out = {}
    for r in rows[1:]:
        if len(r) <= max(qi, ii) or r[qi] not in ("Q1", "Q2", "Q3", "Q4"):
            continue
        for x in r[ii].split(","):
            x = issn_clean(x)
            if len(x) == 8 and (x not in out or r[qi] < out[x]):
                out[x] = r[qi]
    return out if len(out) >= 1000 else None


def save_sjr(year, out):
    os.makedirs(SJR_DIR, exist_ok=True)
    with open(os.path.join(SJR_DIR, "%d.csv" % year), "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(sorted(out.items()))
    print("SJR %d: %d journals saved" % (year, len(out)))


def import_sjr_files():
    if not os.path.isdir(SJR_DIR):
        return
    for fn in sorted(os.listdir(SJR_DIR)):
        if not fn.lower().endswith(".csv") or re.fullmatch(r"\d{4}\.csv", fn):
            continue
        m = re.search(r"(19|20)\d{2}", fn)
        path = os.path.join(SJR_DIR, fn)
        if not m:
            print("SJR: %s has no year in its name, skipped" % fn)
            continue
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            out = parse_sjr(f.read())
        if out is None:
            print("SJR: %s is not a SCImago ranking file, skipped" % fn)
            continue
        save_sjr(int(m.group(0)), out)
        os.remove(path)


def fetch_sjr(years):
    for year in years:
        if os.path.exists(os.path.join(SJR_DIR, "%d.csv" % year)):
            continue
        try:
            raw = get("https://www.scimagojr.com/journalrank.php?out=xls&year=%d" % year, tries=1)
        except Exception as e:
            print("SJR %d: automatic download not possible (%s). Upload SCImago's file to pubs/sjr/." % (year, e))
            return
        out = parse_sjr(raw.decode("utf-8-sig", "replace"))
        if out:
            save_sjr(year, out)


def kind(w):
    t = w.get("type") or ""
    src = ((w.get("primary_location") or {}).get("source") or {})
    if t in ("dissertation",):
        return "Thesis"
    if t in ("book", "book-chapter"):
        return "Book"
    if t == "conference-paper" or src.get("type") == "conference":
        return "Conference"
    if t in ("article", "review", "letter", "editorial"):
        return "Article" if src.get("type") == "journal" else "Other"
    return "Other"


RANK = {"Article": 4, "Conference": 3, "Book": 3, "Thesis": 2, "Other": 1}


def merge_duplicates(allw, info):
    def score(w):
        return (RANK.get(w["kind"], 0), bool(w.get("doi")), w.get("cited_by_count") or 0)

    keys = {}
    canon = {}
    for k in sorted(allw, key=lambda k: score(allw[k]), reverse=True):
        w = allw[k]
        doi = (w.get("doi") or "").lower().replace("https://doi.org/", "").strip()
        title = fold(w.get("title") or "")
        target = None
        for key in (("doi", doi) if doi else None, ("title", title) if len(title) > 20 else None):
            if key and key in keys:
                target = keys[key]
                break
        if target is None:
            target = k
        canon[k] = target
        for key in (("doi", doi) if doi else None, ("title", title) if len(title) > 20 else None):
            if key:
                keys.setdefault(key, target)
    out = {}
    for k, w in allw.items():
        t = canon[k]
        base = out.setdefault(t, allw[t])
        if k != t:
            base["cited_by_count"] = max(base.get("cited_by_count") or 0, w.get("cited_by_count") or 0)
            for n in w["who"]:
                if n not in base["who"]:
                    base["who"].append(n)
    new_info = []
    for name, orcid, a, mine in info:
        seen = []
        for k in mine:
            if canon[k] not in seen:
                seen.append(canon[k])
        new_info.append((name, orcid, a, seen))
    return out, new_info


def main():
    today = datetime.date.today()
    cfg = read_config()
    names = [fold(n) for n in cfg["university"] if n.strip()]
    last_sjr = today.year - 1 if today.month >= 6 else today.year - 2
    allw, info = {}, []
    for pname, orcid, y0, y1 in cfg["people"]:
        a, works = author(orcid, pname, cfg["inst"])
        if a is None:
            print("WARNING: %s (%s) not found in OpenAlex" % (pname, orcid or "no ORCID"))
            info.append((pname, orcid, {"missing": True, "years": (y0, y1)}, []))
            continue
        a["years"] = (y0, y1)
        if not orcid:
            a["by_name"] = True
            orcid = ((a.get("orcid") or "").rsplit("/", 1)[-1])
        print("%s (%s): %s, %d works%s" % (pname, orcid or "no ORCID", a.get("display_name"), len(works),
                                          ", matched by name" if a.get("by_name") else ""))
        mine = []
        for w in works:
            if (w.get("type") or "") in SKIP or not w.get("title"):
                continue
            sure = bool(cfg["dept"]) and in_department(w, a["id"], cfg["dept"], names, cfg["inst"])
            if not sure:
                if cfg["only_dept"] and cfg["dept"]:
                    continue
                if not (y0 <= (w.get("publication_year") or 0) <= y1):
                    continue
                if cfg["only"] and names and not at_university(w, a["id"], names):
                    continue
            k = w["id"]
            w["kind"] = kind(w)
            if k not in allw:
                w["who"] = []
                allw[k] = w
            if pname not in allw[k]["who"]:
                allw[k]["who"].append(pname)
            if k not in mine:
                mine.append(k)
        print("  kept %d" % len(mine))
        info.append((pname, orcid, a, mine))
        time.sleep(0.5)
    known = {a.get("id") for _, _, a, _ in info if a.get("id")}
    others = discover(cfg, names, known)
    for aid, p in sorted(others.items(), key=lambda x: fold(x[1]["a"]["display_name"] or "")):
        a = p["a"]
        pname = a["display_name"] or aid
        mine = []
        for k, w in p["works"].items():
            if (w.get("type") or "") in SKIP or not w.get("title"):
                continue
            w["kind"] = kind(w)
            if k not in allw:
                w["who"] = []
                allw[k] = w
            if pname not in allw[k]["who"]:
                allw[k]["who"].append(pname)
            mine.append(k)
        if mine:
            print("%s: found by department affiliation, %d works" % (pname, len(mine)))
            info.append((pname, (a.get("orcid") or "").rsplit("/", 1)[-1], a, mine))
    if not any(not a.get("missing") for _, _, a, _ in info):
        sys.exit("No faculty member could be read from OpenAlex. Page not changed.")
    allw, info = merge_duplicates(allw, info)
    years = sorted({w["publication_year"] for w in allw.values() if w.get("publication_year")})
    import_sjr_files()
    fetch_sjr(range(years[0] if years else last_sjr, last_sjr + 1))
    sjr = {y: load_sjr(y) for y in range(1999, today.year + 1)}
    have = [y for y in sjr if sjr[y]]
    print("SJR years available: " + (", ".join(map(str, have)) or "none"))
    for w in allw.values():
        src = ((w.get("primary_location") or {}).get("source") or {})
        w["venue"] = src.get("display_name") or ""
        w["q"] = ""
        if src.get("type") in ("journal", "conference", "book series") and src.get("issn"):
            py = w.get("publication_year") or 0
            y = min(have, key=lambda h: (abs(h - py), -h)) if have else 0
            table = sjr.get(y)
            if table is None:
                w["q"] = "?"
            else:
                qs = [table[issn_clean(s)] for s in src["issn"] if issn_clean(s) in table]
                w["q"] = min(qs) if qs else "-"
        elif w["kind"] == "Article":
            w["q"] = "-"
    write(today, info, allw, cfg)


def authors(w, ours):
    e = html.escape
    names = []
    for au in w.get("authorships") or []:
        a = au.get("author") or {}
        n = e(a.get("display_name") or au.get("raw_author_name") or "")
        if n:
            names.append((a.get("id") in ours, "<b>%s</b>" % n if a.get("id") in ours else n))
    if not names:
        return ", ".join("<b>%s</b>" % e(n) for n in w["who"])
    if len(names) > 20:
        keep = [x for i, x in enumerate(names) if i < 10 or x[0]]
        return ", ".join(x[1] for x in keep[:10]) + ", ... " + ", ".join(x[1] for x in keep[10:]) + " (%d authors)" % len(names)
    return ", ".join(x[1] for x in names)


def hindex(ws):
    c = sorted((w["cited_by_count"] or 0 for w in ws), reverse=True)
    return str(sum(1 for i, x in enumerate(c) if x >= i + 1))


def write(today, info, allw, cfg):
    e = html.escape
    uni = cfg["university"][0] if cfg["university"] else ""
    crit = cfg["criteria"] or ["Academic Staff, within years in dept%s." % (", affiliated with " + uni if cfg["only"] and uni else "")]
    if not cfg["criteria"] and cfg["others"] and cfg["dept"]:
        crit.append("Non-staff authors are also included for papers where the %s department is specified as affiliation." % (cfg["department"] or ""))
    TITLE = cfg["title"] or " - ".join(x for x in (cfg["department"], "Publications") if x)
    W = sorted(allw.values(), key=lambda w: (-(w.get("publication_year") or 0), (w["title"] or "").lower()))
    num = lambda v: '<td class="n">%s</td>' % (v if v else "")
    Q = ("Q1", "Q2", "Q3", "Q4")

    def row(vs):
        return "".join('<td class="n"><b>%s</b></td>' % (v if v else "") if i == 1 else num(v) for i, v in enumerate(vs))
    top = ('<th rowspan="2">Tot</th><th colspan="6">Journal articles</th><th rowspan="2">Conf.</th><th rowspan="2">Oth.</th>')
    sub = '<tr><th>Tot</th><th>Q1</th><th>Q2</th><th>Q3</th><th>Q4</th><th>No<br>Q</th></tr>\n'

    def cnt(m):
        art = [w for w in m if w["kind"] == "Article"]
        conf = sum(w["kind"] == "Conference" for w in m)
        return ([len(m), len(art)] + [sum(w["q"] == q for w in art) for q in Q]
                + [sum(w["q"] not in Q for w in art), conf, len(m) - len(art) - conf])
    o = ['<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<base target="_blank">\n'
         '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>%s</title>\n<style>\n'
         'body{max-width:1280px;margin:auto;padding:8px}\ntable{border-collapse:collapse}\n'
         'td,th{border:1px solid #888;padding:2px 6px;vertical-align:top}\ntd.n{text-align:right}\n.s{font-size:smaller}\n'
         '</style>\n</head>\n<body>\n<h1>%s</h1>\n%s<p>Source: <a href="https://openalex.org/">OpenAlex</a>, <a href="https://www.scimagojr.com/">SCImago</a> (SJR). Updated %s.</p>\n<p>Criteria:</p>\n<ul>\n%s</ul>\n'
         % (e(TITLE), e(TITLE), "" if cfg["title"] or not uni else "<p>%s</p>\n" % e(uni), today.strftime("%d %b %Y"),
            "".join("<li>%s</li>\n" % e(c) for c in crit))]
    o.append('<h2>Summary</h2>\n<table>\n<tr><th rowspan="2">Name</th><th rowspan="2">Years</th><th rowspan="2">Profiles</th>'
             + top + '<th rowspan="2">Cit.</th><th rowspan="2">h</th><th rowspan="2">i10</th></tr>\n' + sub)
    sep = False
    if any(not a.get("found") for _, _, a, _ in info):
        o.append('<tr><th colspan="15">Academic Staff</th></tr>\n')
    for name, orcid, a, mine in info:
        if a.get("found") and not sep:
            o.append('<tr><th colspan="15">Other Dept affiliates</th></tr>\n')
            sep = True
        m = [allw[k] for k in mine]
        s = a.get("summary_stats") or {}
        oc = '<a href="https://orcid.org/%s">[ORCID]</a>' % e(orcid) if orcid else "[ORCID]"
        aid = (a.get("id") or "").rsplit("/", 1)[-1]
        oa = '<a href="https://openalex.org/%s">[OpenAlex]</a>' % e(aid) if aid else "[OpenAlex]"
        pr = oc + " " + oa
        if a.get("missing"):
            pr += "<br>(no data found)"
        if a.get("by_name"):
            pr += "<br>(matched by name)"
        y0, y1 = a.get("years", (0, 9999))
        yr = "" if (y0, y1) == (0, 9999) else str(y0) if y0 == y1 else "%s–%s" % (y0 or "", "" if y1 == 9999 else y1)
        o.append('<tr><td>%s</td><td>%s</td><td class="s">%s</td>%s</tr>\n' % (
            e(name), yr, pr, row(cnt(m)
            + [sum(w["cited_by_count"] for w in m), hindex(m) if m else "", sum((w["cited_by_count"] or 0) >= 10 for w in m)])))
    o.append('<tr><th>Department Total</th><td></td><td></td>%s<td></td><td></td></tr>\n</table>\n' % row(
        cnt(W) + [sum(w["cited_by_count"] for w in W)]))
    cites = {}
    for w in W:
        for c in w.get("counts_by_year") or []:
            cites[c["year"]] = cites.get(c["year"], 0) + c["cited_by_count"]
    ys = sorted({w.get("publication_year") for w in W if w.get("publication_year")} | set(cites), reverse=True)
    o.append('<h2>By year</h2>\n<table>\n<tr><th rowspan="2">Year</th>' + top + '<th rowspan="2">Cit.</th></tr>\n' + sub)
    for y in ys:
        m = [w for w in W if w.get("publication_year") == y]
        o.append("<tr><td>%d</td>%s</tr>\n" % (y, row(cnt(m) + [cites.get(y, 0)])))
    o.append("</table>\n")
    arts = [w for w in W if w["kind"] == "Article"]
    o.append('<h2>Articles by quartile</h2>\n<table>\n<tr><th>Quartile</th><th>Articles</th><th>Citations</th></tr>\n')
    for q, lab in [("Q1", "Q1"), ("Q2", "Q2"), ("Q3", "Q3"), ("Q4", "Q4"), ("-", "Not in SJR"), ("?", "Unknown")]:
        m = [w for w in arts if w["q"] == q]
        if m or q in Q:
            o.append("<tr><td>%s</td>%s%s</tr>\n" % (lab, num(len(m) or "0"), num(sum(w["cited_by_count"] for w in m) or "0")))
    o.append("</table>\n")
    ours = {a["id"] for _, _, a, _ in info if a.get("id")}
    o.append('<h2>Publications</h2>\n<table>\n<tr><th>Year</th><th>Authors</th><th>Type</th><th>Title</th>'
             '<th>Journal / venue</th><th>Q</th><th>Cit.</th></tr>\n')
    for w in W:
        t = e(w["title"])
        if w.get("doi"):
            t = '<a href="%s">%s</a>' % (e(w["doi"]), t)
        o.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>%s</tr>\n" % (
            w.get("publication_year") or "", authors(w, ours), w["kind"], t, e(w["venue"]),
            e(w["q"]), num(w["cited_by_count"] or "0")))
    o.append("</table>\n</body>\n</html>\n")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("".join(o))
    print("Wrote %d publications for %d people" % (len(W), len(info)))


if __name__ == "__main__":
    main()
