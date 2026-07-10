# CLAUDE.md

全ての文字を **party parrot** で表示する COLRv0/CPAL 色フォント
`build/PartyParrot-Regular.ttf` を生成するプロジェクト。要件・アルゴリズムの
詳細は SPEC.md、利用者向け手順は README.md を参照。

## 目的

- 全表示対象文字 (1 書記素クラスタ) に対し、傾き・色の違う party parrot を 1 羽
  表示する。
- アニメーションはしない。GIF の各フレームを静止画として文字へ **連番** で割り当てる
  (`frame = 複製グリフ番号 % フレーム数`)。連続コードポイントで首振りが順コマに進む。

## ビルドパイプライン

venv を有効化し、以下を順に実行する。

1. `python scripts/fetch_unicode_data.py` — Unicode/Emoji/IVD データ取得
   **(ネットワークあり。最初に 1 回、データ更新時のみ)**
2. `python scripts/generate_cluster_data.py` — 書記素クラスタ分類 (ローカル完結)
3. `python scripts/extract_frames.py` — `source/parrot.gif` → `frames.json` (ローカル完結)
4. `python scripts/build_font.py` — TTF 生成 (COLRv0/CPAL、ローカル完結)
5. `python scripts/verify_font.py` — cmap / COLR / HarfBuzz 検証

`fetch_unicode_data.py` 以外はネットワークにアクセスしない。

## 設計の要点

- **cmap Format 12 圧縮と parrot 化の合流**: 連続する符号位置を、クラスごとの
  `size` 個の複製グリフ (連番 GID) へ巡回割当して cmap を圧縮する。複製グリフの
  実体を「party parrot の 1 フレームを参照する COLR base glyph」にする。連番 GID の
  並びは保たれるので圧縮はそのまま効く。
- **グリフ構成**: `fNN.lMM` (フレーム NN のレイヤー MM、単色ポリゴン群) → `fNN`
  (全レイヤーのコンポジット。COLR 非対応環境のモノクロ・シルエット) → 複製グリフ /
  `parrot` / `zwj` / `.notdef` (`fNN` へのコンポジット + COLR エントリ)。
- **フレーム割当は連番**: `frame_of(i) = i % n_frames` (salt なし)。決定的なので
  ビルドは再現可能。`parrot`/`zwj`/`.notdef` はフレーム 0。
- **クリーンベクター (継ぎ目なし)**: `extract_frames.py` は同色ピクセルの**連結領域を
  1 つの閉ポリゴンに統合**して出力する (1 行ごとの矩形にしない)。行間に出ていた
  hairline seam / 横線がこれで消える。穴は逆巻きコンターで抜く (non-zero winding)。
  ドット絵の階段状エッジは保つ。外部トレーサは使わず純 Python で完結。
- **features.fea が参照する代表グリフ名は `parrot`** (箱ではない)。`.notdef` も
  フレーム 0 の parrot にする。

## 崩れやすい不変条件 (必ず守る)

- **hmtx の LSB は必ず各グリフ自身の glyf xMin と一致させる。** ずれていると
  レンダラー (Chrome/Skia 等) がグリフを水平シフトし、COLR レイヤー (くちばし等) が
  本体から離れて描画される。レイヤーグリフごとに個別 xMin を使う。
- **OS/2 ulCodePageRange を全宣言する。** FontBuilder 既定 (Latin-1 のみ) だと
  Word が「日本語用のフォント」一覧に出さない (bit 17 = cp932 が判定基準)。中韓ほか
  定義済み全コードページを宣言する (31=Symbol は除く)。
- **cmap Format 4 に U+FFFF を含めない。** Format 4 の 0xFFFF は終端セグメント専用値で、
  実マッピングとして入れると Windows GDI がフォント全体を無効判定する。Format 12
  には残す。
- **cmap Format 14 (異体字シーケンス) を宣言する。** 登録済み VS シーケンスを
  「基底文字と同じグリフ」として宣言しないと、ブラウザ/シェーパーが「未対応」と
  みなして別フォントへ逃げ、parrot にならない。サブテーブルは
  (platformID, platEncID) 昇順に並べる。
- **cmap は Format 12 + 4 + 14。Format 13 は使わない。**
- **ダミー GPOS と GDEF Base 宣言を入れる。** これが無いとシェーパーの fallback mark
  positioning が結合記号の送り幅を 0 にし、孤立結合記号などが不可視になる (詳細は
  SPEC.md の features 節)。
- **色の量子化**: アンチエイリアス由来の少数派色 (`MIN_LAYER_PIXELS` 未満) は
  フレーム内の最寄り主要色へ丸め、1 フレームあたり数レイヤーに抑える (COLR/glyf
  サイズ削減 + ドット絵化)。CPAL は全フレーム共通の 1 パレット。COLRv0 は不透明色前提。

## プロジェクトの方針

- **プロジェクト外の資源を参照しない。** ビルドに必要な資源は必ずプロジェクト内へ
  複製してから使う。スクリプト・設定・生成物に絶対パスを含めない (パスはすべて
  プロジェクトルート相対で書き、実行時に解決する)。
- **ライセンスは SIL OFL 1.1。** `OFL.txt` を同梱し、name テーブルにも反映する。
  Party Parrot アートの出典 (Cult of the Party Parrot) を README と著作権表示に明記する。
- Unicode データの取得元・バージョンは `data/unicode-sources.json` に集約し、
  コードに URL を直書きしない。取得実績は `fetch-log.json` に自動記録する。
- 生成物 (`build/`) と取得データ (`data/unicode/`) はコミットしない。`source/parrot.gif`
  は入力資産としてコミットする。通常ビルド (generate/extract/build/verify) は同梱資産
  + 取得済みデータだけから再現できる。
- Python は venv で分離し、依存は `requirements.txt` で固定する。

## エージェントへの指示

- フォント生成コードを変更したら `verify_font.py` を必ず実行する。
- 見た目に関わる変更は `docs/test-samples.html` をローカル HTTP サーバー経由で
  ブラウザ表示して視覚確認する (file: 直接開きは不可の環境がある)。特に
  「継ぎ目/横線が出ていないか」「文字ごとに連番で parrot が並ぶか」を確認する。
- Unicode 仕様に関わる判断は推測せず `data/unicode-sources.json` の参照元を確認する。
