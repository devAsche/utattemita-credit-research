"""チャンネル内比較：同じ歌い手チャンネルの中で、クレジットあり/なしの動画の再生回数を比べる。

チャンネル固定効果（C(channel_id)）を入れると、登録者数や事務所の有無など
「チャンネルごとにほぼ一定の要因」が吸収される。
入力・前処理は analyze.py と同じ。出力: results/within_channel.txt
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

sys.path.insert(0, str(Path(__file__).parent))
from analyze import load  # noqa: E402


def fit(d: pd.DataFrame, f: str, term: str, cluster: bool = True):
    m = smf.ols(f, data=d)
    r = m.fit(cov_type="cluster", cov_kwds={"groups": d["channel_id"]}) if cluster else m.fit(cov_type="HC3")
    return r.params[term], r.pvalues[term], r.bse[term], int(r.nobs)


def main(base: str = "data", out: str = "results", ref: str = "2026-11-26", min_days: int = 90) -> None:
    base, out = Path(base), Path(out)
    df = load(base, date.fromisoformat(ref))
    df = df[df["reason"].isna()]
    d = df[(df["days"] >= int(min_days)) & (df["view_count"] > 0) & df["channel_follower_count"].notna()].copy()
    d["log_views"] = np.log(d["view_count"])
    d["log_days"] = np.log(d["days"])
    d["log_dur"] = np.log(d["duration"].clip(lower=1))
    d["log_subs"] = np.log1p(d["channel_follower_count"])

    L = [f"対象: {len(d)}本 / {d['channel_id'].nunique()}チャンネル（公開{min_days}日以上）"]
    per = d.groupby("channel_id").agg(n=("id", "size"), yes=("has_credit", "sum"))
    multi = per[per["n"] >= 2]
    mixed = per[(per["yes"] > 0) & (per["yes"] < per["n"])]
    L.append(f"2本以上あるチャンネル: {len(multi)}（動画{int(multi['n'].sum())}本）")
    L.append(f"クレジットあり・なし両方の動画があるチャンネル: {len(mixed)}（動画{int(mixed['n'].sum())}本）← チャンネル内比較に効くのはここだけ")
    L.append("")

    dm = d[d["channel_id"].isin(multi.index)].copy()
    base_f = "log_views ~ log_days + log_dur + short + C(song)"
    rows = []
    for label, f, data, term in [
        ("A 従来（固定効果なし・全体）", base_f + " + log_subs + has_credit", d, "has_credit"),
        ("B 従来（固定効果なし・2本以上のチャンネルのみ）", base_f + " + log_subs + has_credit", dm, "has_credit"),
        ("C チャンネル固定効果＋クレジット有無", base_f + " + C(channel_id) + has_credit", dm, "has_credit"),
        ("D チャンネル固定効果＋外部スタッフ数", base_f + " + C(channel_id) + n_external", dm, "n_external"),
    ]:
        c, p, se, n = fit(data, f, term)
        rows.append({"model": label, "term": term, "n": n, "coef": c, "倍率": np.exp(c), "p": p, "se": se})
    t = pd.DataFrame(rows)
    L.append("## 係数（標準誤差はチャンネル単位のクラスタ頑健）")
    L.append(t.round(4).to_string(index=False))
    L.append("")

    L.append("## 規模別（クレジットあり・なし両方を持つチャンネルの数と、固定効果モデルの係数）")
    dm["band"] = pd.cut(dm["channel_follower_count"], [-1, 1e5, 1e6, 1e12], labels=["10万未満", "10万〜100万", "100万以上"])
    brows = []
    for b, g in dm.groupby("band", observed=True):
        pg = g.groupby("channel_id")["has_credit"].agg(["size", "sum"])
        nmix = int(((pg["sum"] > 0) & (pg["sum"] < pg["size"])).sum())
        try:
            c, p, se, n = fit(g, base_f + " + C(channel_id) + has_credit", "has_credit")
        except Exception:
            c = p = se = np.nan; n = len(g)
        brows.append({"band": str(b), "動画": len(g), "混在チャンネル": nmix, "coef": c, "倍率": np.exp(c), "p": p})
    L.append(pd.DataFrame(brows).round(4).to_string(index=False))
    L.append("")

    # 混在チャンネルごとの単純比較（あり/なしの再生回数中央値の比）
    g = dm[dm["channel_id"].isin(mixed.index)]
    med = g.groupby(["channel_id", "has_credit"])["view_count"].median().unstack()
    ratio = (med[1] / med[0]).dropna()
    L.append(f"## 混在チャンネルごとの単純比（あり中央値/なし中央値） n={len(ratio)}")
    L.append(f"比の中央値 {ratio.median():.2f}、ありの方が多いチャンネル {int((ratio > 1).sum())}/{len(ratio)}")

    txt = "\n".join(L)
    (out / "within_channel.txt").write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main(*sys.argv[1:])
