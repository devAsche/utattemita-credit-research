# -*- coding: utf-8 -*-
"""UtaiteDB 公開APIから5曲の Cover を全件（Artists, PVs 付き）取得し、生JSONを保存。"""
import json, time, urllib.parse, urllib.request, collections

SONGS = ["KING", "ヴァンパイア", "命に嫌われている", "シャルル", "アイドル"]
OUT = r"D:\研究\data\utaitedb_covers.json"
BASE = "https://utaitedb.net/api/songs"

def get(params):
    url = BASE + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "research-script/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))

ALIASES = {"命に嫌われている": ["命に嫌われている", "命に嫌われている。"]}  # UtaiteDB上の表記揺れ

result = {}
for song in SONGS:
    items, seen, total = [], set(), 0
    for q in ALIASES.get(song, [song]):
        start = 0
        while True:
            d = get({"query": q, "songTypes": "Cover", "nameMatchMode": "Exact",
                     "fields": "Artists,PVs", "maxResults": 50, "start": start, "getTotalCount": "true"})
            for it in d["items"]:
                if it["id"] not in seen:
                    seen.add(it["id"]); items.append(it)
            start += 50
            time.sleep(1)
            if not d["items"] or start >= d.get("totalCount", 0):
                break
    total = len(items)
    result[song] = items
    orig = collections.Counter(i.get("originalVersionId") for i in items).most_common(3)
    yt = sum(1 for i in items if any(p["service"] == "Youtube" for p in i.get("pvs", [])))
    print(song, "total", total, "fetched", len(items), "with_youtube", yt, "top originalVersionId", orig, flush=True)

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=1)
print("saved", OUT)
