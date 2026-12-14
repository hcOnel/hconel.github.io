import json, os, re, sys, time, urllib.request, urllib.error, html

BASE = "https://www.atv.com.tr/muge-anli-ile-tatli-sert"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "episodes.json")
LIMIT = int(os.environ.get("LIMIT", "4500"))
DELAY = float(os.environ.get("DELAY", "0.7"))
MONTHS = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6,
          "temmuz": 7, "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}
def norm(w):
    return w.replace("İ", "i").replace("I", "ı").lower().replace("i̇", "i")


MONTHS = {norm(k): v for k, v in MONTHS.items()}
DATE_RE = re.compile(r"(\d{1,2})\s+(Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)\s+(\d{4})", re.I)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (episode list updater)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def to_date(m):
    return "%04d-%02d-%02d" % (int(m.group(3)), MONTHS[norm(m.group(2))], int(m.group(1)))


def find_date(page):
    for pat in (r'<meta[^>]+name="description"[^>]+content="([^"]*)"',
                r'<meta[^>]+content="([^"]*)"[^>]+name="description"',
                r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"',
                r"<title>([^<]*)</title>"):
        m = re.search(pat, page, re.I)
        if m:
            d = DATE_RE.search(html.unescape(m.group(1)))
            if d:
                return to_date(d)
    text = html.unescape(page)
    m = re.search(DATE_RE.pattern + r"[^<\d]{0,20}\d{1,2}:\d{2}", text, re.I)
    if m:
        return to_date(DATE_RE.search(m.group(0)))
    m = DATE_RE.search(text)
    return to_date(m) if m else None


def find_image(page, date):
    urls = [html.unescape(u) for u in re.findall(r'https?://ia?atv\.tmgrup\.com\.tr/[^"\'\s<>)]+', page)]
    urls = [u for u in urls if re.search(r"\.(jpe?g|png|webp)", u, re.I)]
    if date:
        path = date.replace("-", "/")
        hit = [u for u in urls if path in u]
        if hit:
            hit.sort(key=lambda u: (0 if "iaatv" in u else 1, len(u)))
            return hit[0]
    hit = [u for u in urls if "muge-anli" in u]
    return hit[0] if hit else None


def main():
    data = {"episodes": [], "skip": []}
    if os.path.exists(DATA):
        with open(DATA, encoding="utf-8") as f:
            data = json.load(f)
    known = {e["id"] for e in data["episodes"]}
    skip = set(data.get("skip", []))

    listing = get(BASE + "/bolumler")
    ids = {int(i) for i in re.findall(r"/muge-anli-ile-tatli-sert/(\d+)-bolum/izle", listing)}
    if not ids:
        sys.exit("no episode links found on the listing page")
    top = max(ids | known)
    todo = sorted((set(range(1, top + 1)) | ids) - known - skip, reverse=True)[:LIMIT]
    print("latest id", top, "to fetch", len(todo))

    done = 0
    for n, i in enumerate(todo):
        url = "%s/%d-bolum/izle" % (BASE, i)
        try:
            page = get(url)
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                skip.add(i)
            print(i, "http", e.code)
            time.sleep(DELAY)
            continue
        except Exception as e:
            print(i, "error", e)
            time.sleep(DELAY)
            continue
        d = find_date(page)
        if not d:
            skip.add(i)
            print(i, "no date")
        else:
            data["episodes"].append({"id": i, "d": d, "img": find_image(page, d)})
            done += 1
        if n % 100 == 99:
            save(data, skip)
        time.sleep(DELAY)
    save(data, skip)
    print("added", done)


def save(data, skip):
    data["episodes"].sort(key=lambda e: (e["d"], e["id"]), reverse=True)
    data["skip"] = sorted(skip)
    data["updated"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    tmp = DATA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, DATA)


if __name__ == "__main__":
    main()
