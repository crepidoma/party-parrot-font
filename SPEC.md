# Party Parrot Font 仕様 (SPEC)

## 概要

全ての文字を **Party Parrot** で表示する、全 Unicode カバレッジのジョークフォントを
生成するプロジェクト。文字を打つと、1 書記素クラスタ (extended grapheme cluster)
ごとに「傾き・色の違う party parrot」が 1 羽ずつ並ぶ。

- 全 Unicode カバレッジ (Unicode 17.0 / Emoji 17.0、サロゲートを除く全コードポイント)。
- **COLRv0 / CPAL** のベクター色フォント。COLR 非対応環境ではモノクロ
  シルエットにフォールバックする。
- アニメーションはしない。現行フォント規格では OS のテキスト描画エンジンが
  アニメ再生に非対応なため。代わりに GIF の各フレームを静止画として切り出し、
  文字に **連番で** 割り当てる。
- 配布物は 1 ファイル (`build/PartyParrot-Regular.ttf`、Regular 単体)。

## 確定事項

| 項目 | 内容 |
|---|---|
| フォント名 (family) | `Party Parrot` |
| スタイル | `Regular` |
| PostScript 名 | `PartyParrot-Regular` |
| 出力 | `build/PartyParrot-Regular.ttf` (COLRv0/CPAL、全 Unicode、単一ファイル) |
| ライセンス | **SIL Open Font License 1.1** (`OFL.txt` を同梱、name テーブルにも反映) |
| 著作権表示 | `Copyright (c) 2026 yabpaseri.` (+ parrot アートの出典) |
| Vendor ID (OS/2 achVendID) | `YPSR` |
| 制作者 (manufacturer / designer) | `yabpaseri` |
| Vendor / Designer URL | `https://github.com/crepidoma/party-parrot-font` |
| UPM | 1000 |
| 描画スタイル | ドット絵を **同色連結領域=1 ポリゴン**へ統合 (継ぎ目/横線なし) |
| フレーム割当 | **連番** (`frame = i % フレーム数`) |
| Unicode データ | ビルド時にネットワーク取得 (リポジトリに同梱しない) |

## クレジット / ライセンス

- フォント本体: SIL OFL 1.1。`OFL.txt` をリポジトリ直下に置き、name テーブルの
  license (ID 13) と licenseURL (ID 14) にも反映する。Reserved Font Name は
  設定しない (将来の派生を容易にするため)。
- Party Parrot アートワーク: [Cult of the Party Parrot](https://cultofthepartyparrot.com/)
  由来の GIF から生成する。README とフォントの著作権表示に出典を明記する。
  元アートのライセンス条件を README に記載する。

---

## アーキテクチャ

ビルドは 4 段のパイプライン。すべてプロジェクトルート相対パスで完結させ、通常
ビルド (2〜4) はネットワークにアクセスしない。1 のみネットワークを使う。

```
1. fetch_unicode_data.py    Unicode/Emoji/IVD データを DL -> data/unicode/*     [ネットワーク]
2. generate_cluster_data.py UCD を書記素クラスタ分類     -> build/intermediate/cluster-data.json
   extract_frames.py        GIF をベクター化             -> build/intermediate/frames.json
3. build_font.py            TTF 生成 (COLRv0/CPAL)        -> build/PartyParrot-Regular.ttf
4. verify_font.py           cmap/COLR/HarfBuzz 検証
```

### 中核アイデア: cmap Format 12 圧縮と parrot 化の合流

全 Unicode をマップすると cmap が巨大になるため、**「連続する符号位置を、クラス
ごとに用意した `size` 個の複製グリフ (連番 GID) へ巡回割当する」**ことで cmap
Format 12 を圧縮する (連続コードポイント→連続 GID の並びは Format 12 が 1 グループ
に畳める)。

この複製グリフの実体を「1 種類の四角い箱」ではなく **「party parrot の 1 フレームを
参照する COLR base glyph」**にする。連番 GID の並びは保たれるので cmap 圧縮は
そのまま効き、かつ文字ごとに parrot のフレームが変わる。

複製グリフ番号 `i` にどのフレームを割り当てるかは **連番** (`i % フレーム数`)。
これにより、`a b c d …` のように連続するコードポイントを打つと parrot の首振りが
順コマで進み、テキスト全体が波打つ「コンガ」状に見える。

---

## ディレクトリ構成

```
party-parrot-font/
  SPEC.md  CLAUDE.md  README.md  OFL.txt  requirements.txt  .gitignore
  data/
    unicode-sources.json          Unicode データの定義 (URL/version/保存先/用途)
    unicode-sources.schema.json   上記の JSON Schema
    unicode/                      fetch_unicode_data.py が DL (.gitignore 対象)
  scripts/
    common.py                     パス解決・sources 読込・UCD パーサ (共通util)
    fetch_unicode_data.py         UCD/Emoji/IVD 取得         [ネットワーク]
    generate_cluster_data.py      書記素クラスタ分類 (UAX #29)
    extract_frames.py             GIF -> frames.json (連結領域ポリゴン化)
    build_font.py                 TTF 生成 (cmap/COLR/CPAL/GSUB)
    verify_font.py                検証 (cmap/COLR/HarfBuzz)
  source/
    build-config.json             複製グリフ数・描画パラメータ・出力名
    features.fea.tmpl             GSUB クラスタ折り畳みテンプレート
    font.ufo/                     .notdef/space/blank マスター + フォント情報
    parrot.gif                    入力アート (プロジェクト内に同梱する)
  build/                          生成物 (.gitignore 対象)
    intermediate/                 cluster-data.json / frames.json / *.fea / *.ttx
    PartyParrot-Regular.ttf
```

`.gitignore`: `build/`, `data/unicode/`, `.venv/`, `__pycache__/`。
`source/parrot.gif` は入力資産として **コミットする**。

---

## データ (data/unicode-sources.json)

参照 URL・バージョン・保存先・用途は **すべて `unicode-sources.json` に集約**し、
スクリプトや README に URL を直書きしない。`unicode_version: "17.0.0"`,
`emoji_version: "17.0"`。各 source は `name / url / version / local / usage /
required` を持つ。必要な source (name とローカル保存先):

| name | local | required | 用途 |
|---|---|---|---|
| `UnicodeData` | `data/unicode/UnicodeData.txt` | true | 割当済み cp 集計 |
| `GraphemeBreakProperty` | `.../GraphemeBreakProperty.txt` | true | GCB プロパティ (主データ) |
| `GraphemeBreakTest` | `.../GraphemeBreakTest.txt` | true | クラスタ分割の公式テスト |
| `PropList` | `.../PropList.txt` | true | White_Space |
| `DerivedCoreProperties` | `.../DerivedCoreProperties.txt` | true | InCB / Default_Ignorable |
| `EmojiData` | `.../emoji-data.txt` | true | Extended_Pictographic |
| `EmojiVariationSequences` | `.../emoji-variation-sequences.txt` | true | VS15/16 (Format 14) |
| `EmojiSequences` | `.../emoji-sequences.txt` | true | RGI 絵文字シーケンス検証 |
| `EmojiZwjSequences` | `.../emoji-zwj-sequences.txt` | true | RGI ZWJ シーケンス検証 |
| `StandardizedVariants` | `.../StandardizedVariants.txt` | true | 標準異体字 (Format 14) |
| `IVDSequences` | `data/unicode/IVD_Sequences.txt` | false | 漢字 IVS (Format 14) |

URL は Unicode 17.0.0 系の公式配布パス (`https://www.unicode.org/Public/17.0.0/...`、
emoji-sequences/zwj は `.../17.0.0/emoji/...`、IVD は `https://www.unicode.org/ivd/data/<date>/IVD_Sequences.txt`)。
`fetch_unicode_data.py` は取得実績 (取得日・URL・バイト数) を
`data/unicode/fetch-log.json` に自動記録し、`unicode-sources.json` 自体は書き換えない。
`--force` で全再取得。User-Agent は `party-parrot-font/1.0`。

---

## スクリプト仕様

### common.py (共通ユーティリティ)

- パス定数: `PROJECT_ROOT` (このファイルの 2 つ上)、`DATA_DIR`, `SOURCES_PATH`,
  `FETCH_LOG_PATH` (`data/unicode/fetch-log.json`)、`SOURCE_DIR`, `BUILD_DIR`,
  `INTERMEDIATE_DIR` (`build/intermediate`)。
- 定数: `MAX_CODEPOINT = 0x10FFFF`, `SURROGATE_RANGE = (0xD800, 0xDFFF)`。
- `load_sources()`: `unicode-sources.json` を読み、`unicode_version` /
  `emoji_version` / `sources` の存在と各 source の必須キーを検証。
- `load_fetch_log()` / `save_fetch_log()`。
- `source_entry(registry, name)` / `source_local_path(registry, name)`。
- `iter_ucd_ranges(path)`: `XXXX(..YYYY) ; Value(; Value2...)` 形式を
  `(start, end, value)` で列挙 (`#` コメント除去、value はセミコロン以降全体)。
- `iter_sequence_lines(path)`: `10FF 200D … ; type ; desc` 形式を
  `(codepoints: list[int], fields: list[str])` で列挙。先頭が `XXXX..YYYY` の
  範囲形式なら 1 cp ずつ展開。
- `ranges_from_codepoints`, `expand_ranges`, `total_in_ranges` の補助。

### generate_cluster_data.py (書記素クラスタ分類)

`data/unicode/` のローカルデータのみを読み、全コードポイント
(U+0000..U+10FFFF、サロゲート除外) を次のマッピングクラスへ分類して
`build/intermediate/cluster-data.json` を出力する (ネットワーク不使用)。

クラス (UAX #29 拡張書記素クラスタを GSUB で近似するのに必要な粒度):

| クラス | 定義 | 扱い |
|---|---|---|
| `CONTROL` | GCB = Control / CR / LF | 幅ゼロ不可視 |
| `EXTEND` | GCB = Extend かつ InCB = Extend | 単独では parrot、基底の後で潰す |
| `EXTEND_X` | GCB = Extend かつ InCB ≠ Extend (ZWNJ 等) | EXTEND と同様 + GB9c 連鎖を打ち切る |
| `LINKER` | InCB = Linker (ヴィラーマ類) | EXTEND と同様 + GB9c 状態管理 |
| `ZWJ` | U+200D | GB9/GB11 用 |
| `RI` | GCB = Regional_Indicator | 2 つ 1 組で 1 羽 (GB12/13) |
| `PREPEND` | GCB = Prepend | 後続開始文字があれば潰す (GB9b) |
| `SPACINGMARK` | GCB = SpacingMark | EXTEND と同様 (GB9a) |
| `HANG_L/V/T/LV/LVT` | ハングル字母・音節 | GB6-8 |
| `PICT` | Extended_Pictographic (GCB=Other のもの) | GB11 |
| `CONS` | InCB = Consonant (GCB=Other のもの) | GB9c |
| `WS` | White_Space (GCB=Other のもの) | 空白グリフ |
| `BASE` | 上記以外すべて (未割当・非文字含む) | parrot |
| `ZWJ` の別枠 / `SURROGATE` | — | SURROGATE は cmap 除外用の番兵 |

塗り分け手順:
1. 全 cp を `BASE` で初期化し、サロゲート域を `SURROGATE` に。
2. GCB プロパティで CONTROL/EXTEND/ZWJ/RI/PREPEND/SPACINGMARK/HANG_* を塗る。
3. DerivedCoreProperties の InCB: `Linker` は GCB=Extend の cp を `LINKER` に、
   `Consonant` は GCB=Other の cp を `CONS` に。`Extend` の cp 集合を控える。
4. GCB=Extend かつ InCB=Extend でない cp を `EXTEND_X` に分離。
5. emoji-data の Extended_Pictographic のうち `BASE` の cp を `PICT` に。
6. PropList の White_Space のうち `BASE` の cp を `WS` に。
7. クラス ID テーブルを連続レンジ (`[startHex, endHex]`) に圧縮して出力。
   `SURROGATE` は出力から除外する。

出力 `cluster-data.json`: `{ meta: {...}, classes: { CLASS: [[hex,hex],...] },
default_ignorable: [[hex,hex],...] }`。`meta` に unicode/emoji バージョン、
生成時刻、`mapped_codepoints` (= 全クラスの cp 総数)、`class_counts`、警告を含む。
`default_ignorable` は DerivedCoreProperties の Default_Ignorable_Code_Point レンジ
(検証の期待値計算に使う)。

### extract_frames.py (GIF → ベクターフレーム) ★本プロジェクトの新規性

入力: `source/build-config.json` の `parrot` 設定 (GIF パス・`height`・
`alpha_threshold`) と GIF 本体。出力: `build/intermediate/frames.json`。

処理:
1. **フレーム読込**: GIF の全フレームを RGBA 化し、各フレームを
   「不透明ピクセル (alpha ≥ `alpha_threshold`) の `(x,y) -> (r,g,b)`」辞書にする。
2. **量子化**: フレームごとに、出現ピクセル数が `MIN_LAYER_PIXELS` 以上の色を
   「主要色」とし、少数派色 (アンチエイリアスのエッジ由来) を RGB ユークリッド
   距離が最小の主要色へ丸める。主要色が 0 なら最多色 1 つを主要色にする。
   これで 1 フレームあたりのレイヤー (色) 数を数個に抑える。
3. **座標グリッド**: 全フレームの不透明ピクセルの合併バウンディングボックスを
   基準にスケールを決める。基本は高さが `parrot.height` になるスケールだが、
   **その結果の幅が `advance_width` の内側に収まらない場合は、幅が
   `advance_width * 0.94` (左右に約 3% ずつの余白) に収まるようスケールを下げる**
   (縦横で制約の厳しい方に合わせる)。これで parrot を大きくしても隣の parrot と
   水平に衝突しない。ピクセル境界 `0..W` / `0..H` を font 座標へ丸めた配列
   `gx[]`, `gy[]` を作る (全レイヤー・全フレームで共有)。y は画像が下向き・font が
   上向きなので反転し、合併 bbox の下端をベースライン (y=0) に、水平中央を
   `advance_width/2` に合わせる。
   **共有グリッドを使うことで隣接領域に丸め誤差の隙間ができない。**
   `parrot.height` は parrot の見た目の大きさを決める主要な調整つまみ
   (大きくするほど字面が大きくなる)。
4. **★ 連結領域ポリゴン化 (クリーンベクター)**: 各色について、その色のピクセル
   セル集合の**境界を追跡して閉ポリゴン列**にする (従来の「1 行ごとの矩形」では
   なく)。
   - セル集合を「単位セルの和集合」とみなし、内側セルと外側セルを分ける単位辺を
     すべて集める。
   - 単位辺をたどって閉ループ (外周 + 穴) を構成する。各ループは軸並行の矩形折れ線
     になる。連続する共線の頂点はマージして点数を削減する。
   - font 座標へは `gx`/`gy` 経由で変換する。
   - 各ループを glyf の 1 コンターとして出力し、**外周と穴で巻き方向 (winding) を
     逆**にして、non-zero winding で穴が正しく抜ける (=下のレイヤーが覗く) ように
     する。ループの符号付き面積で外周/穴を判定する。
   - **狙い**: 同色の隣接ピクセルが 1 つのコンターに統合されるため、行間に生じて
     いた継ぎ目 (hairline seam) / 横線が消える。ドット絵の階段状エッジは保つ
     (シャープなドット感は維持したまま、内部の線だけ消える)。外部トレーサ
     (potrace 等) は使わず純 Python で完結させる。
5. **パレット**: 全フレーム共通の 1 つの CPAL パレット (RGBA、A=255)。色が初出の
   順に index を振る。レイヤーは面積の大きい色から先に (下へ) 積む。

出力 `frames.json`:
```json
{
  "meta": { "source": "...", "image_size": [W,H], "frame_count": N,
            "alpha_threshold": 128, "min_layer_pixels": 60,
            "target_height": 780, "advance_width": 1000, "scale": <float>,
            "union_bbox_px": [x0,y0,x1,y1] },
  "palette": [[r,g,b,255], ...],
  "frames": [ { "layers": [ { "paletteIndex": i,
                              "contours": [ [[x,y],[x,y],...], ... ] }, ... ] }, ... ]
}
```
> 従来の `rects` (矩形リスト) を **`contours` (ポリゴンの頂点列リスト)** に置き換える。
> build_font.py / verify_font.py もこの形に合わせる。

**入力 GIF について**: `source/parrot.gif` を同梱する。可能なら高解像度版の
クラシック parrot を用いる (連結領域ポリゴンの輪郭が滑らかに=綺麗になる)。

### build_font.py (フォント生成)

入力: `cluster-data.json`, `frames.json`, `source/font.ufo`,
`source/features.fea.tmpl`, `source/build-config.json`。出力: `.ttf` と
`build/intermediate/{features.generated.fea, build-report.json}`。
fontTools (`FontBuilder`, `colorLib.builder.buildCOLR/buildCPAL`,
`feaLib`, `pens.ttGlyphPen`, `ufoLib`) を使う。

グリフ構成:
- `fNN.lMM` : フレーム NN のレイヤー MM (単色ポリゴン群のアウトライン、glyf)。
- `fNN` : フレーム NN の全レイヤーを重ねたコンポジット。COLR 非対応環境の
  モノクロ・シルエットのフォールバックを兼ねる。
- 複製グリフ `<prefix><NNNN>` (4 桁) / `parrot` / `zwj` / `.notdef`:
  `fNN` へのコンポジット + COLR base glyph。
- `space` : 送り幅ありの空グリフ。`blank` 系 : 幅ゼロの空グリフ。

命名の注意: 代表用の単一グリフ名は **`parrot`** とする (features.fea が参照)。
`.notdef` は **フレーム 0 の parrot** を実体にする (箱ではなく parrot。COLR も付与)。

フレーム割当: `frame_of(i) = i % n_frames` (**連番**、salt なし)。`parrot` と
`zwj`、`.notdef` はフレーム 0 を使う。

グリフプラン (`build-config.json` の `run_classes` 順に):
- 各クラスの複製数 `size = min(config size, クラスの総 cp 数)`。名前
  `<prefix>0000..`。shape に応じて parrot / space / invisible を作る。
- コードポイントを、そのクラスのレンジ順に複製グリフ列へ **巡回割当**
  (`cmap[cp] = names[i % size]`、`i` はクラス内通し番号)。連続 cp に連番 GID が
  付き、cmap Format 12 が畳める。
- `ZWJ` クラス (U+200D) は `zwj` グリフへ直接マップ。

hmtx / メトリクス:
- `advance_width = 1000`。parrot/`fNN`/`fNN.lMM` の advance は 1000。space=1000、
  blank 系=0、CONTROL=0。
- **LSB は必ずそのグリフ自身の glyf xMin と一致させる。** ずれると一部レンダラー
  (Chrome/Skia 等) がグリフを水平シフトし、COLR レイヤー (くちばし等) が本体から
  離れる。レイヤーグリフごとに個別 xMin を LSB に使う。コンポジット (`fNN` /
  複製 / parrot / zwj / .notdef) はフレームの xMin を使う。

cmap:
- Format 12 (3,10) + Format 4 (3,1) + Format 14 (0,5)。**Format 13 は作らない。**
- **Format 4 から U+FFFF を除去する** (Format 4 の 0xFFFF は終端専用値。実マップ
  として含めると Windows GDI がフォント全体を無効判定する)。Format 12 には残す。
- **Format 14 (異体字シーケンス)**: 登録済みの VS シーケンス (EmojiVariation /
  StandardizedVariants / IVD) をすべて「基底文字と同じグリフ」として宣言する。
  宣言がないと、シェーパー/ブラウザが「このフォントは当該 VS 非対応」とみなして
  別フォントへフォールバックし parrot にならない。サブテーブルは
  (platformID, platEncID) 昇順に並べる。

name テーブル: family/style/psName/version/copyright/manufacturer/designer/
description/vendorURL/designerURL を UFO の fontinfo から設定。license (13) /
licenseURL (14) に OFL を設定。uniqueID = `version;VendorID;psName`。

OS/2 (version 4):
- `ulCodePageRange1/2` を fontinfo の `openTypeOS2CodePageRanges` ビット番号
  リストから組み立てる。**既定 (Latin-1 のみ) のままにしない** — Word 等は
  bit 17 = cp932 (日本語) や中韓ビットで「日本語用フォント」一覧掲載を判定する。
  全 Unicode をカバーするので定義済み全コードページ (31=Symbol を除く) を宣言。
- `achVendID = YPSR`, `fsType = 0` (埋め込み制限なし), `fsSelection = 0x0040`
  (Regular)。typo/win/weight/width の各値は UFO fontinfo から。
- 生成後に `recalcUnicodeRanges` を呼ぶ。

COLRv0 / CPAL:
- CPAL は 1 パレット、RGBA float (0..1)。COLRv0 は不透明色前提。
- COLR は `base glyph -> [(layerGlyphName, paletteIndex), ...]` (下から上)。

GSUB / GDEF: `features.fea.tmpl` のプレースホルダ (`{{LANGUAGESYSTEMS}}`,
`{{CLASSES}}`, `{{GDEF_BASE}}`) を埋めて `feaLib` でコンパイル。`@GC_<CLASS>` は
各クラスの複製グリフ名一覧、`@GDEF_BASE` は `.notdef` 以外の全グリフ。

`build-report.json` にバージョン・グリフ数・cp 数・フレーム数・色数などを記録。

### verify_font.py (検証)

`uharfbuzz` と `fontTools` を使い、以下を検証して失敗があれば exit 1:

1. **cmap**: Format 4/12/14 が存在し 13 が無い。Format 4 が BMP のみで U+FFFF を
   含まない。Format 12 のエントリ数 = `cluster.meta.mapped_codepoints`。サロゲート
   未マップ。Format 4 と Format 12 の BMP 部分が一致 (U+FFFF 除く、サンプリング)。
   代表 cp (0x41,0x3042,0x2FFFF,0x4AFFF,0xE01EF,0x10FFFF) がマップ済み。Format 14
   が登録済み VS シーケンスを全宣言。
2. **OS/2 コードページ**: `ulCodePageRange1` の bit 17/18/19/20 (cp932/936/949/950)
   が立っている。
3. **COLR/CPAL**: COLR v0 と CPAL が存在。CPAL 色数 = `frames.json` の色数。cmap に
   載る parrot グリフ (全複製 + parrot/zwj) すべてに COLR 定義がある。全フレームが
   いずれかの base glyph から参照される。レイヤーのパレット番号が範囲内。
4. **HarfBuzz 実シェーピング** (可視グリフ数 = 送り幅 > 0 のグリフ数):
   - `GraphemeBreakTest.txt` 全ケースで「期待クラスタ数 == 可視グリフ数」
     (strict モード: buffer script を `Zzzz` 固定で GSUB ロジックそのものを検証)。
   - RGI 絵文字シーケンス (`EmojiZwjSequences`, `EmojiSequences`)、VS シーケンス
     (`EmojiVariationSequences`, `StandardizedVariants` は strict, `IVDSequences` は
     サンプリング) が各 1 羽。
   - スクリプト内の代表ケース群 (ASCII/CJK/結合/ハングル/インド系/絵文字/国旗/
     キーキャップ/タグ/IVS/非文字/CRLF 等) を strict と auto の両モードで検証。
   - 期待値の算出: クラスタ内に「CONTROL でも Default_Ignorable でもない cp」が
     あれば 1 可視。ただし HarfBuzz が可視に残すハングルフィラー類
     (U+115F,1160,3164,FFA0) は例外扱い。
   - auto モードでは複雑スクリプトシェーパーの介入 (Thai SARA AM 分解、孤立基底
     への dotted circle 挿入等) で strict と差が出るケースがある。これはシェーパー
     仕様でフォント側の誤りではない旨を扱い分ける (GraphemeBreakTest auto の差分は
     INFO 表示、StandardizedVariants は strict で判定)。
5. head/hhea/maxp/OS2/name/post/GDEF の TTX ダンプを `build/intermediate` に出力。

---

## source/build-config.json

```json
{
  "output_basename": "PartyParrot-Regular",
  "ufo": "source/font.ufo",
  "feature_template": "source/features.fea.tmpl",
  "advance_width": 1000,
  "notdef_advance_width": 1000,
  "parrot": { "gif": "source/parrot.gif", "height": 860, "alpha_threshold": 128 },
  "run_classes": {
    "BASE":        { "prefix": "b",   "size": 1024, "shape": "parrot" },
    "EXTEND":      { "prefix": "ex",  "size": 256,  "shape": "parrot" },
    "EXTEND_X":    { "prefix": "xn",  "size": 8,    "shape": "parrot" },
    "LINKER":      { "prefix": "lk",  "size": 20,   "shape": "parrot" },
    "SPACINGMARK": { "prefix": "sm",  "size": 64,   "shape": "parrot" },
    "PREPEND":     { "prefix": "pp",  "size": 27,   "shape": "parrot" },
    "RI":          { "prefix": "ri",  "size": 26,   "shape": "parrot" },
    "HANG_L":      { "prefix": "hl",  "size": 125,  "shape": "parrot" },
    "HANG_V":      { "prefix": "hv",  "size": 100,  "shape": "parrot" },
    "HANG_T":      { "prefix": "ht",  "size": 137,  "shape": "parrot" },
    "HANG_LV":     { "prefix": "hlv", "size": 1,    "shape": "parrot" },
    "HANG_LVT":    { "prefix": "hx",  "size": 27,   "shape": "parrot" },
    "PICT":        { "prefix": "pi",  "size": 512,  "shape": "parrot" },
    "CONS":        { "prefix": "cn",  "size": 64,   "shape": "parrot" },
    "CONTROL":     { "prefix": "ct",  "size": 64,   "shape": "invisible" },
    "WS":          { "prefix": "ws",  "size": 11,   "shape": "space" }
  },
  "languagesystems": [ "DFLT", "latn", "grek", "cyrl", "armn", "geor", "hebr",
    "arab", "syrc", "thaa", "nko", "deva", "dev2", "beng", "bng2", "guru", "gur2",
    "gujr", "gjr2", "orya", "ory2", "taml", "tml2", "telu", "tel2", "knda", "knd2",
    "mlym", "mlm2", "sinh", "thai", "lao", "tibt", "mymr", "mym2", "khmr", "hang",
    "kana", "hani", "bopo", "ethi", "cher", "cans", "mong", "olck", "java", "bali",
    "cham", "tale", "talu", "lana", "tfng", "vai" ]
}
```
`size` を大きくすると cmap が小さくなる代わりにグリフ数が増える。上記は
バランスの初期値。

## source/font.ufo (フォント情報とマスターグリフ)

UFO3。`metainfo.plist` の `creator` は
`com.github.crepidoma.party-parrot-font`。`fontinfo.plist` の主な値:

| キー | 値 |
|---|---|
| familyName / styleName | `Party Parrot` / `Regular` |
| unitsPerEm | 1000 |
| ascender / descender | 900 / -100 |
| capHeight / xHeight | 860 / 860 (= `parrot.height`。字面高さの目安として合わせる) |
| openTypeHheaAscender/Descender/LineGap | 900 / -100 / 90 |
| openTypeOS2TypoAscender/Descender/LineGap | 900 / -100 / 90 |
| openTypeOS2WinAscent/WinDescent | 900 / 100 |
| openTypeOS2WeightClass / WidthClass | 400 / 5 |
| openTypeOS2VendorID | `YPSR` |
| openTypeOS2CodePageRanges | `[0,1,2,3,4,5,6,7,8,16,17,18,19,20,21,29,30,48..63]` |
| copyright | `Copyright (c) 2026 yabpaseri. Party Parrot artwork derived from Cult of the Party Parrot.` |
| openTypeNameManufacturer / Designer | `yabpaseri` |
| openTypeNameManufacturerURL / DesignerURL | `https://github.com/crepidoma/party-parrot-font` |
| openTypeNameDescription | Party Parrot が全文字を parrot にする全 Unicode カバレッジのジョーク色フォントである旨 |
| postscriptFontName | `PartyParrot-Regular` |
| postscriptUnderlinePosition / Thickness | -150 / 50 |

マスターグリフ (glyf の実体は build 側でも生成可。UFO には最低限):
- `.notdef`: build 側でフレーム 0 parrot に差し替えるため、UFO 上は空/簡易で可。
- `space`: 幅 1000、輪郭なし。
- `blank`: 幅 0、輪郭なし。

## source/features.fea.tmpl (GSUB クラスタ折り畳み)

UAX #29 拡張書記素クラスタを GSUB `ccmp` で近似する。**クラスタ先頭文字だけを
parrot として残し、2 文字目以降を幅ゼロの blank 系グリフへ置換**する。blank 系は
後続規則が文脈を引き継げるよう状態を持つ:
`blank`, `blank.pict`, `blank.cons`, `blank.lnk`, `blank.ri`, `blank.hL`,
`blank.hV`, `blank.hT`。

lookup 群 (この順で ccmp に登録):
- `PREPEND_COLLAPSE` (GB9b): Prepend × 次クラスタ開始文字 → blank。
- `HANGUL_COLLAPSE` (GB6-8): L/V/T/LV/LVT の結合。
- `EXTEND_COLLAPSE` (GB9/9a/9c 前半): Extend/SpacingMark/Linker/ZWNJ を潰す。
  絵文字後の Extend は `blank.pict` 状態を維持、Consonant+Linker は
  `blank.lnk`/`blank.cons` の状態遷移。
- `PICT_ZWJ` (GB11): 絵文字 ZWJ シーケンス。
- `CONJUNCT` (GB9c 後半): インド系結合子クラスタ。
- `RI_PAIR` (GB12/13): 地域指示記号は 2 つで 1 羽。
- `ZWJ_CLEAN` (GB9): 残った ZWJ を潰す。

グリフクラスの補助定義:
- `@GC_HANGUL = [@GC_HANG_L @GC_HANG_V @GC_HANG_T @GC_HANG_LV @GC_HANG_LVT]`
- `@GC_BLANKS = [blank blank.pict blank.cons blank.lnk blank.ri blank.hL blank.hV blank.hT]`
- `@GC_JOINABLE` = BASE/PICT/CONS/WS/RI/PREPEND/SPACINGMARK/EXTEND/LINKER/HANGUL/
  BLANKS + `parrot` + `space` (生の ZWJ/ZWNJ は含めない)。
- `@GC_STARTER` = BASE/PICT/CONS/WS/RI/PREPEND/HANGUL + `parrot` + `space`。

さらに 2 つの機能を必ず入れる:
- **ダミー GPOS** (`feature kern { position parrot 0; }`): GPOS 非搭載フォントに
  対し HarfBuzz 等は fallback mark positioning を適用し、結合記号 (gc=Mn) の送り幅を
  0 にしてしまう。孤立結合記号や制御文字直後の結合記号も 1 羽で見せるため、効果の
  ない位置調整を 1 つ入れて「位置決めはフォントが担う」と宣言する。
- **GDEF**: 全グリフ (`@GDEF_BASE`) を Base クラスとして宣言し、シェーパーが
  Unicode 一般カテゴリからマーク扱いを合成して送り幅を 0 にするのを防ぐ。

---

## エンドツーエンド検証

1. `fetch_unicode_data.py` → `generate_cluster_data.py` / `extract_frames.py` →
   `build_font.py` → `verify_font.py` が通り、`PartyParrot-Regular.ttf` が生成される。
2. TTX で `COLR`/`CPAL`/`cmap`/`GSUB` を目視。
3. `docs/test-samples.html` を `@font-face` でフォント読込し、ローカル HTTP
   サーバー経由でブラウザ表示 (ブラウザは COLR を描画する)。「文字ごとに傾き・色の
   違う parrot が連番で並ぶ」「継ぎ目/横線が無い」ことをスクリーンショットで確認。
4. (任意) Windows に一時インストールし、メモ帳/ブラウザで色付き parrot が静止表示
   されることを確認。

## 依存 (requirements.txt)

`fonttools`, `Pillow` (GIF 抽出), `uharfbuzz` (検証)。Python 3.12 以降。venv 前提。
