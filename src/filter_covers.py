"""本人の歌唱による1曲のカバーではない動画に除外理由を付ける。

入力: data/covers_raw.jsonl
出力: data/exclusion.csv（id, song, title, reason。reason が空なら分析対象）
"""
from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata

RULES = [
    ("MMD", r"mmd"),
    ("空耳", r"空耳"),
    ("合成音声", r"utau|neutrino|synth\s*v|voicevox|cevio|ずんだもん|重音テト|【kaito】|ai\s*cover|aiカバー|ai歌唱"),
    ("複数曲（マッシュアップ・メドレー）", r"mashup|マッシュアップ|メドレー|medley"),
    ("演奏のみ", r"弾いてみた|叩いてみた|(?:piano|bass|guitar|ukulele|drum)\s*cover|オルゴール|instrumental|off\s*vocal|オフボ"),
    ("踊りのみ", r"踊ってみた|dance\s*cover"),
    ("配信の切り抜き", r"切り抜き|歌枠"),
]


def reason_of(v: dict) -> str:
    t = unicodedata.normalize("NFKC", v.get("title") or "").lower()
    for name, rx in RULES:
        if re.search(rx, t):
            if name in ("MMD", "演奏のみ", "踊りのみ") and re.search(r"歌ってみた|歌って|vocal|歌", t):
                continue  # 弾き語り・歌って踊ってみた等は歌唱ありとして残す
            return name
    if v.get("was_live"):
        return "ライブ配信のアーカイブ"
    return ""


def main(inp: str = "data/covers_raw.jsonl", out: str = "data/exclusion.csv") -> None:
    rows = []
    for line in open(inp, encoding="utf-8"):
        v = json.loads(line)
        rows.append({"id": v["id"], "song": v.get("song"), "title": v.get("title"), "reason": reason_of(v)})
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "song", "title", "reason"])
        w.writeheader(); w.writerows(rows)
    from collections import Counter
    c = Counter(r["reason"] or "対象" for r in rows)
    print(f"全{len(rows)}本:", dict(c))


if __name__ == "__main__":
    main(*sys.argv[1:])
