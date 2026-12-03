"""Batch / automation mode: many links -> clips -> titles -> posting schedule.

Usage:
  python clipper_batch.py links.txt --out batch [--per-day 3] [--times 12:00,16:00,20:00] [--days-from 1]
                          [any clipper.py option, e.g. --max 5 --len 30 --lang auto]

links.txt: one link (or file path) per line. Lines starting with # are ignored.
Already finished links are remembered in <out>/done.json, so you can run the same file again and
only the new links are processed. One broken link never stops the rest.

Result: <out>/<NN_name>/clipNN.mp4 (+ .txt/.seo.json) and <out>/queue_report.csv
(clip, title, description, hashtags, suggested publish time). Nothing is uploaded here:
you (or youtube_upload.py, after you connect your own Google project) do the posting.
"""
import argparse, csv, datetime, json, os, re, sys, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def read_links(path):
    with open(path, encoding="utf-8-sig") as fh:
        return [l.strip() for l in fh if l.strip() and not l.strip().startswith("#")]


def slug(link, n):
    s = re.sub(r"[^A-Za-z0-9]+", "_", os.path.splitext(os.path.basename(link))[0] if os.path.exists(link) else link.split("//")[-1])[:40].strip("_")
    return f"{n:02d}_{s or 'video'}"


def slots(per_day, times, first_day):
    """endless generator of publish times: per_day clips per day at the given HH:MM times."""
    day = first_day
    while True:
        for t in times[:per_day]:
            h, m = (int(x) for x in t.split(":"))
            yield datetime.datetime.combine(day, datetime.time(h, m))
        day += datetime.timedelta(days=1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("links"); ap.add_argument("--out", default="batch")
    ap.add_argument("--per-day", type=int, default=3)
    ap.add_argument("--times", default="12:00,16:00,20:00")
    ap.add_argument("--days-from", type=int, default=1, help="first posting day = today + this many days")
    ap.add_argument("--upload", action="store_true", help="upload every new clip to your connected YouTube channel as PRIVATE")
    ap.add_argument("--upload-max", type=int, default=6, help="max uploads per run (Google daily quota is small)")
    a, rest = ap.parse_known_args(argv)       # everything else goes straight to clipper.py
    import clipper

    out = os.path.abspath(a.out); os.makedirs(out, exist_ok=True)
    done_path = os.path.join(out, "done.json")
    done = json.load(open(done_path, encoding="utf-8")) if os.path.exists(done_path) else {}
    links = read_links(a.links)
    print(f"{len(links)} link(s), {sum(1 for l in links if done.get(l, {}).get('ok'))} already done (failed ones are tried again).", flush=True)

    for n, link in enumerate(links, 1):
        if done.get(link, {}).get("ok"): continue
        folder = os.path.join(out, slug(link, n))
        print(f"\n=== [{n}/{len(links)}] {link}", flush=True)
        try:
            clipper.main([link, "--out", folder] + rest)
            done[link] = {"folder": folder, "ok": True}
        except BaseException as e:       # a bad link must not stop the whole night's run
            if isinstance(e, KeyboardInterrupt): raise
            print("FAILED:", e, flush=True); traceback.print_exc()
            done[link] = {"folder": folder, "ok": False, "error": str(e)}
        json.dump(done, open(done_path, "w", encoding="utf-8"), indent=1)

    first = datetime.date.today() + datetime.timedelta(days=a.days_from)
    gen = slots(max(1, a.per_day), [t.strip() for t in a.times.split(",") if t.strip()], first)
    rows = []
    for link, d in done.items():
        if not d.get("ok"): continue
        csv_path = os.path.join(d["folder"], "titles.csv")
        if not os.path.exists(csv_path): continue
        with open(csv_path, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                rows.append([link, os.path.join(d["folder"], r["clip"]), r["title"], r["description"], r["hashtags"], next(gen).strftime("%Y-%m-%d %H:%M")])
    # optional: upload to YOUR YouTube channel as PRIVATE (you make them public in YouTube Studio).
    # Already uploaded clips are remembered in uploaded.json, so running again never uploads twice.
    up_path = os.path.join(out, "uploaded.json")
    uploaded = json.load(open(up_path, encoding="utf-8")) if os.path.exists(up_path) else {}
    if a.upload:
        import youtube_upload as yt
        if not yt.status().get("connected"):
            print("UPLOAD SKIPPED: connect YouTube first (app window > YouTube publishing).", flush=True)
        else:
            n_up = 0
            for r in rows:
                if r[1] in uploaded: continue
                if n_up >= a.upload_max:
                    print(f"Upload limit reached ({a.upload_max} per run). Run again tomorrow for the rest.", flush=True); break
                try:
                    res = yt.upload(r[1], r[2], r[3], r[4], "private")
                    uploaded[r[1]] = res["url"]; n_up += 1
                    print(f"uploaded (private): {res['url']}", flush=True)
                except Exception as e:
                    print("UPLOAD FAILED:", e, flush=True)
                    if "quota" in str(e).lower(): break
                json.dump(uploaded, open(up_path, "w", encoding="utf-8"), indent=1)
    for r in rows: r.append(uploaded.get(r[1], ""))
    with open(os.path.join(out, "queue_report.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh); w.writerow(["source_link", "clip_file", "title", "description", "hashtags", "suggested_publish", "youtube_url"]); w.writerows(rows)
    bad = [l for l, d in done.items() if not d.get("ok")]
    print(f"\nDone. {len(rows)} clip(s) in the queue -> {os.path.join(out, 'queue_report.csv')}" + (f"; {len(bad)} link(s) failed (see done.json)" if bad else ""), flush=True)


if __name__ == "__main__":
    main()
