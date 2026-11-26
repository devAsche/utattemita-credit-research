"""歌ってみた動画の概要欄からクレジット（役割と担当者）と使用ツールの表記を抽出する。

入力: data/covers_raw.jsonl（yt-dlp で取得したメタデータ。1行1動画）
出力: data/credits.csv（動画ごとの変数）, data/credit_edges.csv（動画×役割×担当者）

方針:
- 「役割ラベル + 区切り記号 + 名前」の行をクレジットとみなす（例: "Mix : 〇〇", "イラスト／〇〇", "🎨Illust - @xxx"）。
- 同じ行や直後の行の @ハンドル・X/YouTube のURLを担当者の識別子として拾う。
- 使用ツールは辞書（DAW・プラグイン・マイク・映像ソフト）との照合で数える。
"""
from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

ROLE_PATTERNS: dict[str, list[str]] = {
    "vocal": [r"vocal", r"vo\.?", r"歌", r"うた", r"singer", r"sing"],
    "mix": [r"mix(?:ing)?", r"mastering", r"ミックス", r"ミキシング", r"マスタリング", r"mix\s*&\s*mastering", r"ma"],
    "illust": [r"illust(?:ration)?", r"イラスト", r"絵", r"art(?:work)?", r"picture", r"pic"],
    "movie": [r"movie", r"video", r"mv", r"動画", r"映像", r"edit(?:ing)?", r"編集", r"animation", r"motion"],
    "design": [r"design", r"logo", r"ロゴ", r"デザイン", r"typography", r"lyric\s*motion", r"文字"],
    "inst": [r"inst(?:rumental)?", r"off\s*vocal", r"音源", r"arrange(?:ment)?", r"編曲", r"アレンジ", r"track", r"karaoke"],
    "chorus": [r"chorus", r"コーラス", r"harmony", r"ハモリ"],
    "recording": [r"rec(?:ording)?", r"録音", r"レコーディング", r"engineer"],
    "original": [r"original", r"原曲", r"本家", r"music", r"lyrics", r"作詞", r"作曲", r"作詞作曲", r"song", r"compose[rd]?", r"楽曲"],
}
# 制作体制として数える役割（原曲側のクレジットは除く）
PRODUCTION_ROLES = ["mix", "illust", "movie", "design", "inst", "chorus", "recording"]

SEP = r"[\s　]*[:：/／\-－–—=＝|｜>＞»→⇒]+[\s　]*"
DECO = r"[^A-Za-z\u3040-\u30ff\u4e00-\u9fff\uff66-\uff9f]"
PREFIX = r"^" + DECO + r"{0,8}"  # 行頭の絵文字・記号・◆など

ROLE_RES = {
    role: re.compile(PREFIX + r"(?<![a-z])(?:" + "|".join(pats) + r")(?![a-z])" + r"(?:\s*(?:&|＆|and|・|/)\s*[a-z]+)?" + r"(?:" + SEP + r"(?P<rest>.*)|" + DECO + r"*)$", re.I)
    for role, pats in ROLE_PATTERNS.items()
}
HANDLE_RE = re.compile(r"@([A-Za-z0-9_.\-]{2,40})")
URL_RE = re.compile(r"https?://(?:www\.|m\.)?(?:x\.com/|twitter\.com/|youtube\.com/(?:@|channel/|c/|user/)?|instagram\.com/|tiktok\.com/@?|nicovideo\.jp/user/|piapro\.jp/(?:my_page/\?view=profile&pid=)?|pixiv\.net/(?:users/)?|skeb\.jp/@?|soundcloud\.com/|bsky\.app/profile/)([^\s/?#)）」]+)", re.I)

TOOLS: dict[str, list[str]] = {
    # DAW
    "daw": ["studio one", "cubase", "logic pro", "pro tools", "protools", "fl studio", "ableton", "reaper", "cakewalk", "garageband", "bandlab"],
    # ボーカル処理・プラグイン
    "plugin": ["melodyne", "auto-tune", "autotune", "waves", "izotope", "ozone", "nectar", "neutron", "rx ", "fabfilter", "pro-q", "pro-c", "pro-l", "soundtoys", "valhalla", "uad", "plugin alliance", "antares", "vocalsynth", "neve", "ssl "],
    # マイク・機材
    "gear": ["neumann", "u87", "tlm", "sm7b", "shure", "audio-technica", "at4040", "at2020", "rode", "nt1", "focusrite", "scarlett", "apollo", "steinberg", "ur22", "ur-rt", "rme", "babyface", "yamaha ag", "ag03", "ag06", "manley", "sony c-800", "c800"],
    # 映像
    "video": ["aviutl", "after effects", "aftereffects", "premiere", "davinci", "resolve", "final cut", "blender", "live2d", "clip studio", "クリスタ", "photoshop", "capcut", "vrew", "ymm4", "ゆっくりムービーメーカー"],
}


def norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


def parse_description(desc: str) -> dict:
    lines = [l.strip() for l in norm(desc).splitlines()]
    roles: dict[str, list[str]] = {}
    for i, line in enumerate(lines):
        if not line or len(line) > 120:
            continue
        for role, rx in ROLE_RES.items():
            m = rx.match(line)
            if not m:
                continue
            rest = (m.group("rest") or "").strip()
            ids = [h.lower() for h in HANDLE_RE.findall(rest)] + [u.lower() for u in URL_RE.findall(rest)]
            # 名前が空でURLが次の行にあるケース
            if not ids and len(re.sub(r"\W", "", rest)) < 2 and i + 1 < len(lines):
                nxt = lines[i + 1]
                ids = [h.lower() for h in HANDLE_RE.findall(nxt)] + [u.lower() for u in URL_RE.findall(nxt)]
            name = re.split(r"\s*(?:https?://|@)", rest)[0].strip(" 　・、,()（）[]【】「」")
            people = ids or ([name.lower()] if name else [])
            if people:
                roles.setdefault(role, [])
                for p in people:
                    if p not in roles[role]:
                        roles[role].append(p)
            break  # 1行1役割
    low = norm(desc).lower()
    def hit(t: str) -> bool:
        t = t.strip()
        if t.isascii():
            return re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", low) is not None
        return t in low
    tools = {cat: sorted({t.strip() for t in kws if hit(t)}) for cat, kws in TOOLS.items()}
    return {"roles": roles, "tools": tools}


def main(inp: str = "data/covers_raw.jsonl", out_dir: str = "data") -> None:
    out = Path(out_dir)
    rows, edges = [], []
    with open(inp, encoding="utf-8") as f:
        for line in f:
            v = json.loads(line)
            r = parse_description(v.get("description") or "")
            roles, tools = r["roles"], r["tools"]
            prod = {k: roles.get(k, []) for k in PRODUCTION_ROLES}
            staff = {p for k in PRODUCTION_ROLES for p in roles.get(k, [])}
            row = {
                "id": v["id"], "song": v.get("song"), "channel_id": v.get("channel_id"),
                "has_credit": int(any(prod.values())),
                "n_roles": sum(1 for x in prod.values() if x),
                "n_staff": len(staff),
                **{f"has_{k}": int(bool(prod[k])) for k in PRODUCTION_ROLES},
                "n_vocal": len(roles.get("vocal", [])),
                "has_original_credit": int(bool(roles.get("original"))),
                **{f"tool_{c}": int(bool(t)) for c, t in tools.items()},
                "has_tool": int(any(tools.values())),
                "tools": ";".join(x for t in tools.values() for x in t),
            }
            rows.append(row)
            for role, people in roles.items():
                for p in people:
                    edges.append({"id": v["id"], "channel_id": v.get("channel_id"), "role": role, "person": p})
    with open(out / "credits.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    with open(out / "credit_edges.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "channel_id", "role", "person"])
        w.writeheader(); w.writerows(edges)
    n = len(rows)
    def pct(k): return f"{sum(r[k] for r in rows)}/{n} ({100*sum(r[k] for r in rows)/n:.1f}%)"
    print("動画数", n)
    for k in ["has_credit"] + [f"has_{x}" for x in PRODUCTION_ROLES] + ["has_original_credit", "has_tool", "tool_daw", "tool_plugin", "tool_gear", "tool_video"]:
        print(k, pct(k))


if __name__ == "__main__":
    main(*sys.argv[1:])
