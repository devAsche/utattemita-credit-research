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
    "vocal": [r"vocals?", r"vo", r"歌唱?", r"うた", r"singer", r"sing(?:ing)?", r"cover(?:ed)?\s*by"],
    "mix": [r"mix(?:ing|ed|er)?", r"mastering", r"ミックス", r"ミキシング", r"マスタリング", r"mix\s*engineer"],
    "illust": [r"illust(?:ration|rator)?", r"イラスト", r"絵", r"art(?:work|ist)?", r"picture", r"pic", r"一枚絵"],
    "movie": [r"movie", r"video", r"mv", r"pv", r"動画", r"映像", r"edit(?:ing|or)?", r"編集", r"animation", r"animator", r"motion", r"encode"],
    "design": [r"design", r"logo", r"ロゴ", r"デザイン", r"typography", r"lyric\s*motion", r"文字", r"字幕"],
    "inst": [r"inst(?:rumental)?", r"off\s*vocal", r"音源", r"arrange(?:ment|r)?", r"編曲", r"アレンジ", r"track", r"karaoke", r"guitar", r"ギター", r"piano", r"ピアノ", r"bass", r"ベース", r"drums?", r"ドラム"],
    "chorus": [r"chorus", r"コーラス", r"harmony", r"ハモリ"],
    "recording": [r"rec(?:ording)?", r"録音", r"レコーディング", r"engineer"],
    "original": [r"original(?:ly)?(?:\s*(?:by|song|music))?", r"原曲", r"本家(?:様)?", r"music", r"lyrics?", r"作詞", r"作曲", r"作詞作曲", r"song", r"compose[rd]?", r"楽曲"],
}
# 制作体制として数える役割（原曲側のクレジットは除く）
PRODUCTION_ROLES = ["mix", "illust", "movie", "design", "inst", "chorus", "recording"]

DECO = r"[^A-Za-z0-9぀-ヿ一-鿿ｦ-ﾟ]"
OPEN = r"[\[【「『(（<〈《〔]"
CLOSE = r"[\]】」』)）>〉》〕]"
SEP = r"(?:[\s　]*(?:[:：/／\-－–—=＝|｜>＞»→⇒\*＊~〜]+|\s+by\s+)[\s　]*|(?:[\s　]|[^A-Za-z0-9\u3040-\u30ff\u4e00-\u9fff\uff66-\uff9f&＆+＋・、,])+)"
CONN = r"(?:\s*(?:&|＆|\+|＋|・|/|／|,|、|と|×)\s*|\s+(?:and|x)\s+)"
_ROLE_TO_RE = {role: re.compile(r"^(?:" + "|".join(p) + r")$", re.I) for role, p in ROLE_PATTERNS.items()}
ROLEWORD = r"(?:" + "|".join(p for ps in ROLE_PATTERNS.values() for p in ps) + r")"
LABEL_RE = re.compile(
    r"^" + DECO + r"{0,10}(?:" + OPEN + r"\s*)?(?P<labels>(?<![a-z])" + ROLEWORD + r"(?![a-z])(?:" + CONN + ROLEWORD + r"(?![a-z]))*)"
    + r"\s*(?:様|担当|さん)?\s*(?:" + CLOSE + r")?(?:" + SEP + r"(?P<rest>.*)|(?P<rest2>(?<=[\]】」』)）>〉》〕])\s*[^:：].*)|" + DECO + r"*)$",
    re.I,
)
HANDLE_RE = re.compile(r"@([A-Za-z0-9_.\-]{2,40})")
URL_RE = re.compile(r"https?://(?:www\.|m\.)?(?:x\.com/|twitter\.com/|youtube\.com/(?:@|channel/|c/|user/)?|instagram\.com/|tiktok\.com/@?|nicovideo\.jp/user/|piapro\.jp/(?:my_page/\?view=profile&pid=)?|pixiv\.net/(?:users/)?|skeb\.jp/@?|soundcloud\.com/|bsky\.app/profile/)([^\s/?#)）」]+)", re.I)


def classify_labels(text: str) -> list[str]:
    toks = [t for t in re.split(CONN, text, flags=re.I) if t.strip()]
    roles = []
    for t in toks:
        t = t.strip()
        for role, rx in _ROLE_TO_RE.items():
            if rx.match(t):
                if role not in roles:
                    roles.append(role)
                break
    return roles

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


def _people(text: str) -> list[str]:
    ids = [h.lower() for h in HANDLE_RE.findall(text)] + [u.lower() for u in URL_RE.findall(text)]
    if ids:
        return list(dict.fromkeys(ids))
    name = re.split(r"\s*(?:https?://|@|\(|（)", text)[0].strip(" 　・、,()（）[]【】「」*")
    name = re.sub(r"\s*(?:様|さん|くん|氏)$", "", name)
    if name and len(name) <= 40 and not re.match(r"^(?:twitter|x|youtube|instagram|tiktok)\b", name, re.I):
        return [name.lower()]
    return []


def parse_description(desc: str) -> dict:
    lines = [l.strip() for l in norm(desc).splitlines()]
    roles: dict[str, list[str]] = {}
    for i, line in enumerate(lines):
        if not line or len(line) > 120:
            continue
        m = LABEL_RE.match(line)
        if not m:
            continue
        rs = classify_labels(m.group("labels"))
        if "original" in rs:  # 「作詞・作曲・編曲」は原曲側のクレジット
            rs = [r for r in rs if r not in ("inst", "vocal")]
        if line.lstrip().startswith(("#", "＃")):  # ハッシュタグ行は除く
            continue
        if not rs:
            continue
        rest = (m.group("rest") or m.group("rest2") or "").strip()
        people = _people(rest) if len(re.sub(r"\W", "", rest)) >= 1 else []
        j = i + 1
        while not people and j < len(lines) and j <= i + 3:
            nxt = lines[j]
            if nxt and LABEL_RE.match(nxt) and classify_labels(LABEL_RE.match(nxt).group("labels")):
                break
            if nxt and not re.fullmatch(DECO + "+", nxt):
                people = _people(nxt)
            j += 1
        if rs == ["vocal"] and rest and len(people) <= 1 and not HANDLE_RE.search(rest) and not URL_RE.search(rest):
            parts = [x for x in re.split(r"\s*(?:×|&|＆|、|,|\s/\s|\sand\s)\s*", rest) if x.strip()]
            if len(parts) >= 2:
                people = list(dict.fromkeys(q for x in parts for q in _people(x)))
        for r in rs:
            if people:
                roles.setdefault(r, [])
                for p in people:
                    if p not in roles[r]:
                        roles[r].append(p)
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
                "n_external": len(staff - set(roles.get("vocal", []))),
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
