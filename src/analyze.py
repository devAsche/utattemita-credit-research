"""段階的重回帰（基本変数 → +クレジット変数 → +ネットワーク変数）。

入力: data/covers_raw.jsonl, data/credits.csv, data/credit_edges.csv
出力: results/ 以下に要約テキストとCSV
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from statsmodels.stats.outliers_influence import variance_inflation_factor

PRODUCTION_ROLES = ["mix", "illust", "movie", "design", "inst", "chorus", "recording"]


def load(base: Path, ref: date) -> pd.DataFrame:
    raw = pd.DataFrame([json.loads(l) for l in open(base / "covers_raw.jsonl", encoding="utf-8")])
    raw = raw.drop_duplicates("id")
    cr = pd.read_csv(base / "credits.csv")
    df = raw.merge(cr.drop(columns=["song", "channel_id"]), on="id")
    df["upload"] = pd.to_datetime(df["upload_date"].astype(str), format="%Y%m%d", errors="coerce")
    df["days"] = (pd.Timestamp(ref) - df["upload"]).dt.days
    df["short"] = (df["duration"] <= 60).astype(int)
    ex = base / "exclusion.csv"
    if ex.exists():
        e = pd.read_csv(ex)
        df = df.merge(e[["id", "reason"]], on="id", how="left")
    else:
        df["reason"] = np.nan
    return df


def network_features(base: Path, df: pd.DataFrame) -> pd.DataFrame:
    """動画ごとに「歌い手チャンネル」と「制作スタッフ」を結ぶ協力ネットワークを作り、
    関わった人の次数・PageRankの最大値を動画の変数にする。"""
    e = pd.read_csv(base / "credit_edges.csv")
    e = e[e["role"].isin(PRODUCTION_ROLES)]
    G = nx.Graph()
    for vid, g in e.groupby("id"):
        ch = "ch:" + str(g["channel_id"].iloc[0])
        people = ["p:" + str(p) for p in g["person"].unique()]
        nodes = [ch] + people
        for i, a in enumerate(nodes):
            for b in nodes[i + 1:]:
                w = G[a][b]["weight"] + 1 if G.has_edge(a, b) else 1
                G.add_edge(a, b, weight=w)
    pr = nx.pagerank(G, weight="weight") if len(G) else {}
    deg = dict(G.degree())
    feats = []
    for vid, g in e.groupby("id"):
        people = ["p:" + str(p) for p in g["person"].unique()]
        feats.append({
            "id": vid,
            "staff_deg_max": max(deg.get(p, 0) for p in people),
            "staff_pr_max": max(pr.get(p, 0) for p in people) * 1e4,
        })
    f = pd.DataFrame(feats)
    out = df.merge(f, on="id", how="left").fillna({"staff_deg_max": 0, "staff_pr_max": 0})
    out.attrs["graph"] = (G.number_of_nodes(), G.number_of_edges())
    return out


def vif(d: pd.DataFrame, cols: list[str]) -> pd.Series:
    X = d[cols].astype(float).assign(const=1.0)
    return pd.Series({c: variance_inflation_factor(X.values, i) for i, c in enumerate(cols)})


def main(base: str = "data", out: str = "results", ref: str = "2026-11-26", min_days: int = 90) -> None:
    base, out = Path(base), Path(out)
    out.mkdir(exist_ok=True)
    min_days = int(min_days)
    df = load(base, date.fromisoformat(ref))
    df = network_features(base, df)
    n_excl = int(df["reason"].notna().sum())
    df = df[df["reason"].isna()]
    d = df[(df["days"] >= min_days) & (df["view_count"] > 0) & df["channel_follower_count"].notna()].copy()
    d["log_views"] = np.log(d["view_count"])
    d["log_subs"] = np.log1p(d["channel_follower_count"])
    d["log_days"] = np.log(d["days"])
    d["log_dur"] = np.log(d["duration"].clip(lower=1))
    d["log_deg"] = np.log1p(d["staff_deg_max"])

    base_f = "log_views ~ log_subs + log_days + log_dur + short + C(song)"
    cand = ["n_external", "has_mix", "has_illust", "has_movie", "has_inst", "n_vocal"]
    cand = [c for c in cand if d[c].nunique() > 1]  # 全動画で同じ値の変数は除く
    credit_terms = " + ".join(cand)
    models = {
        "M1_基本": base_f,
        "M2a_+クレジット有無": f"{base_f} + has_credit",
        "M2b_+外部スタッフ数": f"{base_f} + n_external + n_vocal",
        "M2c_+役割別": f"{base_f} + {credit_terms.replace('n_external + ', '')}",
        "M3_+ネットワーク": f"{base_f} + n_external + n_vocal + log_deg",
    }
    lines = [f"対象: {len(d)}本（公開{min_days}日以上・登録者数あり）/ 除外後 {len(df)}本（除外 {n_excl}本）",
             f"ネットワーク: ノード{df.attrs.get('graph', (0, 0))[0]} エッジ{df.attrs.get('graph', (0, 0))[1]}", ""]
    rows = []
    for name, f in models.items():
        m = smf.ols(f, data=d).fit(cov_type="HC3")
        rows.append({"model": name, "n": int(m.nobs), "R2": m.rsquared, "adjR2": m.rsquared_adj, "AIC": m.aic})
        lines.append(f"## {name}  R2={m.rsquared:.3f} adjR2={m.rsquared_adj:.3f} n={int(m.nobs)}")
        tab = pd.DataFrame({"coef": m.params, "se": m.bse, "p": m.pvalues})
        tab = tab[~tab.index.str.startswith("C(song)")]
        lines.append(tab.round(4).to_string())
        lines.append("")
        tab.to_csv(out / f"coef_{name}.csv", encoding="utf-8-sig")
    # 登録者数の規模別に、クレジット有無の効果を見る
    lines.append("## 登録者数の規模別（クレジット有無の係数）")
    d["subs_band"] = pd.cut(d["channel_follower_count"], [-1, 1e4, 1e5, 1e6, 1e12], labels=["1万未満", "1万〜10万", "10万〜100万", "100万以上"])
    band_rows = []
    for b, g in d.groupby("subs_band", observed=True):
        rate = g["has_credit"].mean()
        try:
            m = smf.ols("log_views ~ log_subs + log_days + log_dur + short + C(song) + has_credit", data=g).fit(cov_type="HC3")
            coef, p = m.params["has_credit"], m.pvalues["has_credit"]
        except Exception:
            coef, p = float("nan"), float("nan")
        med = g.groupby("has_credit")["view_count"].median().to_dict()
        band_rows.append({"band": str(b), "n": len(g), "credit_rate": rate, "coef_has_credit": coef, "p": p,
                          "median_views_no": med.get(0), "median_views_yes": med.get(1)})
    bt = pd.DataFrame(band_rows)
    bt.to_csv(out / "by_subs_band.csv", index=False, encoding="utf-8-sig")
    lines.append(bt.round(3).to_string(index=False))
    lines.append("")
    cols = [c for c in ["log_subs", "log_days", "log_dur", "short"] + cand + ["log_deg"] if d[c].nunique() > 1]
    lines.append("## VIF")
    lines.append(vif(d, cols).round(2).to_string())
    pd.DataFrame(rows).to_csv(out / "model_compare.csv", index=False, encoding="utf-8-sig")
    (out / "regression_summary.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(*sys.argv[1:])
