# utattemita-credit-research

卒業研究「『歌ってみた』動画の再生回数の規定要因に関する分析 ― クレジット情報から見た制作体制に着目した重回帰分析 ―」（仮）の、データ収集・クレジット抽出・分析コード。

## 構成
- `src/collect_ytdlp.py` … yt-dlp で対象曲の歌ってみた動画のメタデータを集める（APIキー不要）
- `src/extract_credits.py` … 概要欄から「役割ラベル＋区切り＋名前」のクレジット行と使用ツール表記を抽出
- `src/filter_covers.py` … 本人の歌唱による1曲のカバーでない動画（合成音声・マッシュアップ・演奏のみ等）に除外理由を付ける
- `src/validate_utaitedb.py` … 自動抽出をUtaiteDBの役割付きクレジットと照合し、適合率・再現率を出す
- `src/profile_data.py` … データと動画のクレジットに含まれる情報の割合を集計（results/data_profile.md）
- `src/analyze.py` … 基本変数 → ＋クレジット変数 → ＋協力ネットワーク変数の段階的重回帰、VIF
- `data/` … 収集データと抽出結果
- `results/` … 回帰結果

## 実行
```
python src/extract_credits.py data/covers_raw.jsonl data
python src/filter_covers.py
python src/validate_utaitedb.py data results
python src/profile_data.py data results
python src/analyze.py data results 2026-11-26 90
```
