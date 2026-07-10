#!/usr/bin/env python3
"""Download P18 image files of Wikidata entities from Wikimedia Commons via the
MediaWiki API, honoring rate limits. Usage: fetch_images.py --qids qids.txt --out images/"""
import argparse, json, os, queue, threading, time
import urllib.request, urllib.parse, urllib.error

CONTACT = "xuemin.duan@kuleuven.be"          # <-- set to your contact address
WDQS = "https://query.wikidata.org/sparql"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"


def ua():
    return f"wikidata-image-fetcher/1.0 (https://github.com/xuemduan/wikidata-image-fetcher; {CONTACT})"


def qid_to_filename(qids):
    """Resolve each QID's P18 Commons filename via WDQS (batched with VALUES)."""
    out = {}
    for i in range(0, len(qids), 200):
        chunk = " ".join(f"wd:{q}" for q in qids[i:i + 200])
        q = ("PREFIX wd: <http://www.wikidata.org/entity/> "
             "PREFIX wdt: <http://www.wikidata.org/prop/direct/> "
             f"SELECT ?q ?img WHERE {{ VALUES ?q {{ {chunk} }} ?q wdt:P18 ?img }}")
        url = WDQS + "?" + urllib.parse.urlencode({"query": q, "format": "json"})
        for a in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": ua()})
                data = json.load(urllib.request.urlopen(req, timeout=60))
                break
            except Exception:
                if a == 3:
                    data = {"results": {"bindings": []}}
                time.sleep(2 * (a + 1))
        for b in data["results"]["bindings"]:
            qid = b["q"]["value"].rsplit("/", 1)[-1]
            fn = urllib.parse.unquote(b["img"]["value"].split("Special:FilePath/", 1)[-1])
            out.setdefault(qid, fn)
        time.sleep(0.2)
    return out


def api_thumburls(filenames, width):
    """Resolve Commons File titles to thumbnail URLs via imageinfo (<=50 per call)."""
    out = {}
    q = {"action": "query", "format": "json", "prop": "imageinfo",
         "iiprop": "url", "iiurlwidth": str(width),
         "titles": "|".join("File:" + f for f in filenames)}
    url = COMMONS_API + "?" + urllib.parse.urlencode(q)
    for a in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua()})
            data = json.load(urllib.request.urlopen(req, timeout=60))
            break
        except Exception:
            if a == 3:
                return {}
            time.sleep(2 * (a + 1))
    norm = {n["to"]: n["from"] for n in data.get("query", {}).get("normalized", [])}
    for pg in data.get("query", {}).get("pages", {}).values():
        ii = pg.get("imageinfo")
        if not ii:
            continue
        title = norm.get(pg["title"], pg["title"])
        fn = title[5:] if title.startswith("File:") else title
        out[fn] = ii[0].get("thumburl") or ii[0].get("url")
    return out


def download(url, dest):
    tries429 = 0
    while tries429 < 10:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua()})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if len(data) < 200:
                return "toosmall"
            tmp = dest + ".part"
            open(tmp, "wb").write(data)
            os.rename(tmp, dest)
            return "ok"
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = e.headers.get("Retry-After")
                try:
                    wait = float(wait)
                except (TypeError, ValueError):
                    wait = min(2 ** tries429, 20)
                tries429 += 1
                time.sleep(max(1.0, wait))
                continue
            return f"http{e.code}"
        except Exception:
            time.sleep(2)
            tries429 += 1
    return "rate_limited"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", required=True, help="text file of Wikidata QIDs, one per line")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--width", type=int, default=512)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    qids = [ln.strip() for ln in open(a.qids) if ln.strip()]
    print(f"resolving P18 filenames for {len(qids)} QIDs ...", flush=True)
    q2fn = qid_to_filename(qids)
    todo = [(q, fn) for q, fn in q2fn.items()
            if not (os.path.exists(f"{a.out}/{q}.jpg") and os.path.getsize(f"{a.out}/{q}.jpg") > 200)]
    print(f"{len(q2fn)} have P18; {len(todo)} to download", flush=True)

    dlq = queue.Queue(maxsize=2000)
    done = threading.Event()
    stats = {"ok": 0, "fail": 0, "toosmall": 0}
    lock = threading.Lock()

    def worker():
        while True:
            try:
                qid, turl = dlq.get(timeout=1)
            except queue.Empty:
                if done.is_set():
                    return
                continue
            r = download(turl, f"{a.out}/{qid}.jpg")
            with lock:
                stats[r if r in stats else "fail"] = stats.get(r if r in stats else "fail", 0) + 1
            dlq.task_done()

    ws = [threading.Thread(target=worker) for _ in range(a.workers)]
    for w in ws:
        w.start()
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        turls = api_thumburls([fn for _, fn in batch], a.width)
        for qid, fn in batch:
            if fn in turls:
                dlq.put((qid, turls[fn]))
        time.sleep(0.2)
    done.set()
    for w in ws:
        w.join()
    print(f"done: {stats}")


if __name__ == "__main__":
    main()
