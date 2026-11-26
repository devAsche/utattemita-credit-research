"""概要欄からの自動抽出結果を UtaiteDB の役割付きクレジットと突き合わせ、役割ごとの一致率を出す。

入力: data/utaitedb_covers.json（VocaDB系API /api/songs の応答。曲名→リスト or {items:[...]}）, data/credits.csv
出力: results/validation_utaitedb.csv と標準出力
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROLE_MAP = {
    "mix": ["Mixer", "Mastering"],
    "illust": ["Illustrator"],
    "movie": ["Animator", "Encoder"],
    "inst": ["Instrumentalist", "Arranger"],
    "chorus": ["Chorus"],
}


def iter_songs(obj):
    if isinstance(obj, dict) and "items" in obj:
        yield from obj["items"]
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_songs(v)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, dict) and ("artists" in v or "pvs" in v):
                yield v
            else:
                yield from iter_songs(v)


def roles_of(song) -> set[str]:
    got = set()
    for a in song.get("artists", []) or []:
        txt = ",".join(str(a.get(k, "")) for k in ("roles", "effectiveRoles", "categories"))
        for role, keys in ROLE_MAP.items():
            if any(k in txt for k in keys):
                got.add(role)
    return got


def main(base: str = "data", out: str = "results") -> None:
    base, out = Path(base), Path(out)
    out.mkdir(exist_ok=True)
    db = json.load(open(base / "utaitedb_covers.json", encoding="utf-8"))
    truth = {}
    for s in iter_songs(db):
        r = roles_of(s)
        for pv in s.get("pvs", []) or []:
            if str(pv.get("service", "")).lower() == "youtube" and pv.get("pvId"):
                truth[pv["pvId"]] = r
    cr = pd.read_csv(base / "credits.csv").set_index("id")
    ids = [i for i in truth if i in cr.index]
    rows = []
    for role in ROLE_MAP:
        t = pd.Series({i: role in truth[i] for i in ids})
        p = pd.Series({i: bool(cr.loc[i, f"has_{role}"]) for i in ids})
        tp, fp, fn = int((t & p).sum()), int((~t & p).sum()), int((t & ~p).sum())
        rows.append({"role": role, "n": len(ids), "utaitedb_has": int(t.sum()), "extracted_has": int(p.sum()),
                     "agree": float((t == p).mean()) if ids else None,
                     "precision": tp / (tp + fp) if tp + fp else None,
                     "recall": tp / (tp + fn) if tp + fn else None})
    df = pd.DataFrame(rows)
    df.to_csv(out / "validation_utaitedb.csv", index=False, encoding="utf-8-sig")
    print(f"UtaiteDBのYouTube ID {len(truth)}件のうち、収集データと一致 {len(ids)}本")
    print(df.round(3).to_string(index=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
