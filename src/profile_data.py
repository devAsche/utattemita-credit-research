"""収集した動画と「動画のクレジット」に、どんな情報が何割含まれているかを集計する（卒論第2章の材料）。

出力: results/data_profile.md
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROLE_JA = {"vocal": "歌（ボーカル）", "mix": "MIX・マスタリング", "illust": "イラスト", "movie": "動画・映像", "inst": "音源・編曲・演奏",
           "design": "デザイン・字幕", "chorus": "コーラス", "recording": "録音", "original": "原曲（本家）"}


def pct(x, n):
    return f"{x}本（{100 * x / n:.1f}%）"


def main(base: str = "data", out: str = "results") -> None:
    base, out = Path(base), Path(out)
    raw = pd.DataFrame([json.loads(l) for l in open(base / "covers_raw.jsonl", encoding="utf-8")])
    cr = pd.read_csv(base / "credits.csv")
    ex = pd.read_csv(base / "exclusion.csv")
    e = pd.read_csv(base / "credit_edges.csv")
    d = raw.merge(cr.drop(columns=["song", "channel_id"]), on="id").merge(ex[["id", "reason"]], on="id")
    L = ["# 収集データと動画のクレジットの内容", ""]
    n = len(d)
    L += [f"## 1. 収集した動画（{n}本）", "", "| 曲 | 本数 | 再生回数の中央値 | 最大 |", "|---|---|---|---|"]
    for s, g in d.groupby("song"):
        L.append(f"| {s} | {len(g)} | {int(g.view_count.median()):,} | {int(g.view_count.max()):,} |")
    L += ["", "取得できた項目と、値が入っていた割合：", ""]
    for col, ja in [("view_count", "再生回数"), ("like_count", "高評価数"), ("comment_count", "コメント数"),
                    ("channel_follower_count", "チャンネル登録者数"), ("duration", "動画の長さ"), ("upload_date", "公開日"),
                    ("tags", "タグ"), ("description", "概要欄")]:
        if col == "description":
            ok = (d[col].fillna("").str.strip() != "").sum()
        elif col == "tags":
            ok = d[col].apply(lambda x: isinstance(x, list) and len(x) > 0).sum()
        else:
            ok = d[col].notna().sum()
        L.append(f"- {ja}：{pct(int(ok), n)}")
    L += ["", "本人の歌唱による1曲のカバーではない動画（タイトルから判定）：", ""]
    for r, c in d["reason"].value_counts().items():
        L.append(f"- {r}：{c}本")
    L.append(f"- 合計 {int(d.reason.notna().sum())}本を除外し、{int(d.reason.isna().sum())}本を分析対象とした")

    t = d[d.reason.isna()]
    m = len(t)
    L += ["", f"## 2. 動画のクレジット（分析対象 {m}本）", "",
          "概要欄に「役割名＋区切り記号＋名前（またはリンク）」の形で書かれた行を、動画のクレジットとして自動抽出した。", "",
          "| 役割 | クレジットがある動画 |", "|---|---|"]
    roles_by_vid = e.groupby("id")["role"].apply(set)
    for r in ["original", "vocal", "mix", "illust", "movie", "inst", "design", "chorus", "recording"]:
        k = t["id"].map(lambda i: r in roles_by_vid.get(i, set())).sum()
        L.append(f"| {ROLE_JA[r]} | {pct(int(k), m)} |")
    L += ["", f"- 制作スタッフ（MIX・イラスト・動画などのいずれか）のクレジットがある動画：{pct(int(t.has_credit.sum()), m)}"]
    vc = t["n_roles"].value_counts().sort_index()
    L.append("- 書かれていた制作の役割の数：" + "、".join(f"{k}役割 {v}本" for k, v in vc.items()))
    ext = t["n_external"].clip(upper=4).value_counts().sort_index()
    L.append("- 歌い手以外の制作者の人数：" + "、".join(f"{'4人以上' if k == 4 else f'{k}人'} {v}本" for k, v in ext.items()))
    selfmix = t.apply(lambda r: r.has_mix and r.n_external == 0, axis=1).sum()
    L.append(f"- MIXのクレジットがあり、MIX担当が歌い手本人だけの動画（自分でMIX）：{int(selfmix)}本")
    L.append(f"- 複数の歌い手（コラボ）のクレジットがある動画：{pct(int((t.n_vocal >= 2).sum()), m)}")
    tv = e[e.id.isin(t.id) & e.role.isin(["mix", "illust", "movie", "inst", "design", "chorus", "recording"])]
    url_like = tv.person.str.match(r"^[a-z0-9_.\-]+$").mean()
    L.append(f"- 制作スタッフのクレジットのうち、名前ではなくXやYouTubeのアカウント（リンク）で書かれていたもの：{100 * url_like:.1f}%")
    top = tv.groupby("person")["id"].nunique().sort_values(ascending=False)
    L.append(f"- 制作スタッフとして登場した人（アカウント）は {len(top)}人。2本以上に登場したのは {int((top >= 2).sum())}人、5本以上は {int((top >= 5).sum())}人")
    L += ["", "## 3. 使用ツール", "",
          f"- ツール辞書との照合で「あり」となった動画：{pct(int(t.has_tool.sum()), m)}",
          "- 全1,074本の概要欄を目視で確認した結果、実際に録音機材・DAW・映像ソフトが書かれていたのは14本（約1.3%）。弾き語り、カラオケ音源、合成音声のカバーなど、典型的な歌ってみたではない動画が多かった。",
          "- → 使用ツールは回帰分析の変数にせず、集計にとどめる。"]
    (out / "data_profile.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main(*sys.argv[1:])
