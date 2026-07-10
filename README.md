# Party Parrot Font

全ての文字が **party parrot** になる、全 Unicode カバレッジのジョークフォントです。
文字を打つと、1文字 (正確には1書記素クラスタ) ごとに傾きも色も違う parrot が
並びます。
連続するコードポイントにはアニメの隣接フレームが連番で割り当てられるため、
`abcdefg...` のように連続する文字を打つと parrot の首振りが順コマで進み、
テキスト全体が波打つコンガになります。

- 全 Unicode カバレッジ (Unicode 17.0.0 / Emoji 17.0、サロゲートを除く全コードポイント)
- COLRv0/CPAL のベクター色フォント。COLR 非対応環境ではモノクロのシルエットで表示
- アニメーションはしません (現行のフォント規格では OS のテキスト描画エンジンで
  アニメ再生できないため)。代わりに party parrot GIF の全10フレームを静止画として
  切り出し、連番で文字に割り当てています
- 配布は `build/PartyParrot-Regular.ttf` の1ファイル (Regular 単体)

仕様の背景と確定事項は [SPEC.md](SPEC.md) を参照してください。

## 仕組み

- **cmap Format 12 の圧縮**: 連続する符号位置をクラスごとの複製グリフ (連番 GID)
  へ巡回割当することで、全 Unicode をマップしながら cmap を小さく保ちます。
- **parrot 化**: 複製グリフの実体は「parrot の1フレームを参照する COLR base
  glyph」です。複製グリフ番号 `i` にフレーム `i % フレーム数` を連番で割り当てる
  ため、隣り合う文字が首振りの隣コマになります。
- **1書記素クラスタ = 1羽**: GSUB `ccmp` でクラスタの2文字目以降を空グリフへ
  折り畳みます。ZWJ 絵文字・異体字・結合文字・国旗ペアも1羽になります。
- **フレーム抽出 (クリーンベクター)**: `source/parrot.gif` の各フレームについて、
  同色ピクセルの連結領域を1つの閉ポリゴン (外周 + 穴) に統合して COLR レイヤーに
  載せます。行ごとの矩形分割をしないため、拡大しても継ぎ目 (横線) が出ません。
  ドット絵の階段状エッジはそのまま保ちます。アンチエイリアス由来の少数派色は
  最寄りの主要色へ丸めます。

## ビルド手順

Python 3.12 以降 (Windows で動作確認)。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 0. Unicode データの取得 (最初に1回。ネットワークアクセスあり)
python scripts/fetch_unicode_data.py

# 1. 書記素クラスタ分類データの生成 (以降はネットワーク不要)
python scripts/generate_cluster_data.py

# 2. parrot GIF のフレーム抽出 (source/parrot.gif -> frames.json)
python scripts/extract_frames.py

# 3. フォント生成
python scripts/build_font.py

# 4. 検証 (cmap / COLR / HarfBuzz シェーピング)
python scripts/verify_font.py
```

成果物: `build/PartyParrot-Regular.ttf`

### CI (GitHub Actions)

push / PR で [.github/workflows/build.yml](.github/workflows/build.yml) が
上記パイプラインを実行し、検証まで通った TTF を artifact として保存します。
`v*` 形式のタグを push すると GitHub Release に TTF が添付されます。
Unicode データは `data/unicode-sources.json` のハッシュをキーにキャッシュされ、
定義を変えない限り再ダウンロードしません。

Unicode データの取得元とバージョンは `data/unicode-sources.json` で管理します。
バージョンを更新する場合はこのファイルを書き換えて `fetch_unicode_data.py` を
再実行します。

## 検証

`scripts/verify_font.py` が以下を自動検証します。

1. cmap: Format 12/4/14 があり Format 13 がないこと、全平面のマップ、
   登録済み異体字シーケンスの宣言、Format 4 が U+FFFF を含まないこと
2. OS/2: 日本語・中韓コードページビットの宣言 (Word のフォント一覧判定)
3. COLR/CPAL: テーブルの存在、全 parrot グリフの COLR 定義、全フレームの参照、
   パレット色数・番号の妥当性、フレーム割当が連番であること
4. HarfBuzz 実シェーピング: GraphemeBreakTest 全766ケース、RGI 絵文字シーケンス、
   異体字シーケンス、代表ケースで「1クラスタ = 1可視グリフ」

補足: script 自動判定 (auto) モードでは、HarfBuzz の複雑スクリプト用シェーパーが
孤立した結合記号などへ dotted circle を挿入するため、一部のテストケースが
strict モードと異なる結果になります。これはシェーパーの仕様であり、フォント側の
GSUB ロジックの誤りではありません (strict モードで全件検証しています)。

視覚確認は `docs/test-samples.html` をローカル HTTP サーバー経由で開きます
(ブラウザは COLR を描画します):

```powershell
python -m http.server 8000
# -> http://localhost:8000/docs/test-samples.html
```

## ディレクトリ構成

| パス | 内容 |
|---|---|
| `scripts/common.py` | パス解決・sources 読込・UCD パーサ (共通ユーティリティ) |
| `scripts/fetch_unicode_data.py` | Unicode/Emoji/IVD データ取得 (ネットワークあり) |
| `scripts/generate_cluster_data.py` | 書記素クラスタ分類 (UAX #29) |
| `scripts/extract_frames.py` | GIF → `frames.json` (連結領域ポリゴン + CPAL パレット) |
| `scripts/build_font.py` | フォント生成 (cmap/COLR/CPAL/GSUB) |
| `scripts/verify_font.py` | 検証 (cmap/COLR/HarfBuzz) |
| `source/build-config.json` | 複製グリフ数・parrot 描画パラメータ・出力名 |
| `source/features.fea.tmpl` | GSUB クラスタ折り畳みルール |
| `source/font.ufo` | `.notdef`/`space`/`blank` マスターとフォント情報 |
| `source/parrot.gif` | party parrot GIF (プロジェクト内に同梱した入力資源) |
| `data/unicode-sources.json` | Unicode データの取得元・バージョン定義 |
| `data/unicode/` | 取得した Unicode データ (gitignore 対象) |
| `build/` | 生成物 (gitignore 対象) |

## ライセンス / クレジット

- フォントおよび生成スクリプトは [SIL Open Font License 1.1](OFL.txt) です。
- Party Parrot アートワークは [Cult of the Party Parrot](https://cultofthepartyparrot.com/)
  由来の `parrot.gif` から生成しています。オリジナルの Party Parrot は
  Sirocco (ニュージーランドのカカポ) のミームに基づくコミュニティ作品です。
