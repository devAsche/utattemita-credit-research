# -*- coding: utf-8 -*-
"""歌ってみた動画のメタデータ収集（yt-dlp, APIキー不要）。
再実行すると取得済みIDはスキップして続きから再開する。
"""
import json, os, random, sys, time
import yt_dlp

DATA = r"D:\研究\data"
os.makedirs(DATA, exist_ok=True)
ORIG = os.path.join(DATA, "originals.jsonl")
RAW = os.path.join(DATA, "covers_raw.jsonl")
ERR = os.path.join(DATA, "errors.txt")
HITS = os.path.join(DATA, "search_hits.jsonl")   # 検索結果（再現用）
SUMMARY = os.path.join(DATA, "collect_summary.json")

SONGS = {  # 曲名: 原曲公式動画ID（各公式チャンネルで確認済み）
    "KING": "cm-l2h6GB8Q",            # Kanaria 【GUMI】KING【Kanaria】
    "ヴァンパイア": "e1xCOsgWG0M",     # DECO*27 - ヴァンパイア feat. 初音ミク
    "命に嫌われている": "0HYm60Mjm0k", # Iori Kanzaki 命に嫌われている。/初音ミク
    "シャルル": "TA5OFS_xX0c",         # SudaKeina Balloon シャルル／flower
    "アイドル": "ZRtdQ81jPUQ",         # YOASOBI「アイドル」 Official Music Video
}
COVER_WORDS = ["歌ってみた", "cover", "Cover", "歌わせていただきました"]
KEEP = ["id", "title", "description", "view_count", "like_count", "comment_count",
        "channel_id", "channel", "uploader_id", "channel_follower_count", "duration",
        "upload_date", "tags", "categories", "was_live", "availability"]

OPTS = {"quiet": True, "no_warnings": True, "skip_download": True}
# 初回は1〜2秒で約470本目にレート制限を受けたため、詳細取得の待機を延長
SLEEP_MIN, SLEEP_MAX = 4.0, 7.0
WAIT_FIRST = int(sys.argv[1]) if len(sys.argv) > 1 else 0  # 開始前の待機秒（制限解除待ち）

def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)

def append(path, obj):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")

def read_ids(path, key="id"):
    s = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    s.add(json.loads(line)[key])
                except Exception:
                    pass
    return s

def pick(info, song):
    d = {"song": song}
    d.update({k: info.get(k) for k in KEEP})
    return d

def main():
    if WAIT_FIRST:
        log(f"waiting {WAIT_FIRST}s before start")
        time.sleep(WAIT_FIRST)
    t0 = time.time()
    ydl =yt_dlp.YoutubeDL(OPTS)
    flat = yt_dlp.YoutubeDL({**OPTS, "extract_flat": True})
    original_ids = set(SONGS.values())

    # 3) 原曲
    have = read_ids(ORIG)
    for song, vid in SONGS.items():
        if vid in have:
            continue
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
        append(ORIG, pick(info, song))
        log("original", song, info.get("title"), info.get("view_count"))
        time.sleep(random.uniform(1, 2))

    # 4) 検索と絞り込み（検索結果はキャッシュして再開時に再検索しない）
    hits = {}
    if os.path.exists(HITS):
        with open(HITS, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                hits.setdefault(r["song"], []).append(r)
    stats = {}
    targets = []
    for song in SONGS:
        if song not in hits:
            res = flat.extract_info(f"ytsearch400:{song} 歌ってみた", download=False)
            rows = []
            for e in res.get("entries") or []:
                if not e or not e.get("id"):
                    continue
                r = {"song": song, "id": e["id"], "title": e.get("title") or "",
                     "channel": e.get("channel")}
                rows.append(r)
                append(HITS, r)
            hits[song] = rows
            log("search", song, len(rows), "hits")
            time.sleep(random.uniform(1, 2))
        rows = hits[song]
        sel, seen = [], set()
        for r in rows:
            t = r["title"]
            if r["id"] in original_ids or r["id"] in seen:
                continue
            if song in t and any(w in t for w in COVER_WORDS):
                sel.append(r["id"]); seen.add(r["id"])
        stats[song] = {"search_hits": len(rows), "filtered": len(sel)}
        targets += [(song, v) for v in sel]
        log("filter", song, len(sel))

    # 5) 詳細メタデータ
    done = read_ids(RAW)
    errored = set()
    if os.path.exists(ERR):
        with open(ERR, encoding="utf-8") as f:
            errored = {l.split("\t")[0] for l in f if l.strip()}
    n = len(targets)
    for i, (song, vid) in enumerate(targets, 1):
        if vid in done or vid in errored:
            continue
        info, ex = None, None
        for attempt in range(4):
            try:
                info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
                ex = None
                break
            except Exception as e:
                ex = e
                if "rate-limit" in str(e) or "rate limit" in str(e):
                    log("RATE-LIMITED, cooling down 40 min (attempt", attempt + 1, ")")
                    time.sleep(2400)
                    continue
                break
        if info is not None:
            append(RAW, pick(info, song))
            done.add(vid)
        elif ex is not None and ("rate-limit" in str(ex) or "rate limit" in str(ex)):
            log("STILL RATE-LIMITED after retries; stopping. Re-run later to resume.")
            break
        else:
            msg = str(ex).replace("\n", " ").replace("\t", " ")[:300]
            with open(ERR, "a", encoding="utf-8") as f:
                f.write(f"{vid}\t{song}\t{msg}\n")
            errored.add(vid)
            log("ERROR", vid, msg)
        if i % 25 == 0:
            log(f"{i}/{n}")
        time.sleep(random.uniform(SLEEP_MIN, SLEEP_MAX))

    # 集計
    per_song_ok = {}
    with open(RAW, encoding="utf-8") as f:
        for line in f:
            s = json.loads(line)["song"]
            per_song_ok[s] = per_song_ok.get(s, 0) + 1
    for s in stats:
        stats[s]["fetched"] = per_song_ok.get(s, 0)
    out = {"per_song": stats, "total_fetched": sum(per_song_ok.values()),
           "errors": len(errored), "elapsed_sec_this_run": round(time.time() - t0)}
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    log("DONE", json.dumps(out, ensure_ascii=False))

if __name__ == "__main__":
    main()
