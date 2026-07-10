"""Party Parrot フォントのビルドスクリプト。

入力 (すべてローカルファイル。ネットワークへはアクセスしない):
  - build/intermediate/cluster-data.json  (generate_cluster_data.py の出力)
  - build/intermediate/frames.json        (extract_frames.py の出力)
  - source/font.ufo                       (.notdef/space/blank マスターとフォント情報)
  - source/features.fea.tmpl              (GSUB ルールのテンプレート)
  - source/build-config.json              (クラスごとの複製グリフ数・命名・出力名)

出力:
  - build/<output_basename>.ttf  (COLRv0/CPAL カラーフォント)
  - build/intermediate/features.generated.fea
  - build/intermediate/build-report.json

設計の中核:
  全 Unicode をマップすると cmap が巨大になるため、「連続する符号位置を
  クラスごとの size 個の複製グリフ (連番 GID) へ巡回割当」して cmap Format 12 を
  圧縮する。複製グリフの実体は「party parrot の1フレームを参照する COLR base
  glyph」で、複製番号 i にフレーム (i % フレーム数) を連番で割り当てる。
  連続するコードポイントを打つと parrot の首振りが順コマで進む。

グリフ構成:
  - fNN.lMM : フレーム NN のレイヤー MM (単色の閉ポリゴン群アウトライン。glyf)
  - fNN     : フレーム NN の全レイヤーを重ねたコンポジット。COLR 非対応環境の
              モノクロフォールバック用シルエットを兼ねる
  - 複製グリフ (b0000 等) / parrot / zwj / .notdef :
              fNN へのコンポジット + COLR base glyph

使い方:
    python scripts/build_font.py
"""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPointPen
from fontTools.ufoLib import UFOReader

from common import (
    BUILD_DIR,
    INTERMEDIATE_DIR,
    PROJECT_ROOT,
    iter_sequence_lines,
    load_fetch_log,
    load_sources,
    source_local_path,
    total_in_ranges,
)

CONFIG_PATH = PROJECT_ROOT / "source" / "build-config.json"
CLUSTER_DATA_PATH = INTERMEDIATE_DIR / "cluster-data.json"
FRAMES_PATH = INTERMEDIATE_DIR / "frames.json"

# blank 系グリフ: クラスタ2文字目以降の置換先。名前は features.fea.tmpl と対応。
BLANK_GLYPHS = [
    "blank",
    "blank.pict",
    "blank.cons",
    "blank.lnk",
    "blank.ri",
    "blank.hL",
    "blank.hV",
    "blank.hT",
]


def read_master_glyphs(ufo_path):
    """UFO からマスターグリフ (TT グリフオブジェクトと送り幅) を読み込む。"""
    reader = UFOReader(ufo_path)
    glyphset = reader.getGlyphSet()
    info = SimpleNamespace()
    reader.readInfo(info)

    masters = {}
    for name in (".notdef", "space", "blank"):
        obj = SimpleNamespace()
        pen = TTGlyphPointPen(None)
        glyphset.readGlyph(name, obj, pen)
        masters[name] = (pen.glyph(), int(getattr(obj, "width", 0)))
    return info, masters


def make_composite(base_name: str):
    # TTGlyphPointPen はコンポーネント参照先の存在確認に glyphSet を使う
    pen = TTGlyphPointPen({base_name: None})
    pen.addComponent(base_name, (1, 0, 0, 1, 0, 0))
    return pen.glyph()


def make_empty():
    return TTGlyphPointPen(None).glyph()


def make_contours_glyph(contours):
    """閉ポリゴン (頂点列) の列を1つのアウトライングリフにする。"""
    pen = TTGlyphPointPen(None)
    for contour in contours:
        pen.beginPath()
        for x, y in contour:
            pen.addPoint((x, y), "line")
        pen.endPath()
    return pen.glyph()


def frame_glyph_name(frame_index: int) -> str:
    return f"f{frame_index:02d}"


def layer_xmin(contours) -> int:
    return min((x for contour in contours for x, _y in contour), default=0)


def build_frame_glyphs(frames_data):
    """frames.json からレイヤーグリフ・フレームコンポジット・COLR 定義を作る。

    返り値:
      glyph_order  : 追加するグリフ名 (レイヤー -> フレームの順)
      glyphs       : name -> TT グリフ
      colr_layers  : フレーム番号 -> [(レイヤーグリフ名, パレット番号), ...]
      frame_lsb    : フレーム番号 -> xMin (フレームコンポジットの LSB に使う)
      layer_lsb    : レイヤーグリフ名 -> そのレイヤー自身の xMin
                     (hmtx の LSB は glyf の xMin と一致させる必要がある。
                      ずれているとレンダラーがレイヤーを水平にシフトして
                      くちばし等が本体から離れて描画される)
    """
    glyph_order: list[str] = []
    glyphs = {}
    colr_layers: dict[int, list[tuple[str, int]]] = {}
    frame_lsb: dict[int, int] = {}
    layer_lsb: dict[str, int] = {}

    layer_names_all: list[list[str]] = []
    for fi, frame in enumerate(frames_data["frames"]):
        layer_names = []
        xmin = None
        for li, layer in enumerate(frame["layers"]):
            name = f"{frame_glyph_name(fi)}.l{li:02d}"
            glyphs[name] = make_contours_glyph(layer["contours"])
            layer_names.append(name)
            lx = layer_xmin(layer["contours"])
            layer_lsb[name] = lx
            xmin = lx if xmin is None else min(xmin, lx)
        colr_layers[fi] = [
            (name, layer["paletteIndex"])
            for name, layer in zip(layer_names, frame["layers"])
        ]
        frame_lsb[fi] = xmin or 0
        layer_names_all.append(layer_names)
        glyph_order.extend(layer_names)

    # モノクロフォールバック用シルエット (全レイヤーのコンポジット)
    for fi, layer_names in enumerate(layer_names_all):
        name = frame_glyph_name(fi)
        pen = TTGlyphPointPen({n: None for n in layer_names})
        for layer_name in layer_names:
            pen.addComponent(layer_name, (1, 0, 0, 1, 0, 0))
        glyphs[name] = pen.glyph()
        glyph_order.append(name)

    return glyph_order, glyphs, colr_layers, frame_lsb, layer_lsb


def build_glyph_plan(cluster, config, masters, frames_data):
    """グリフ順・グリフ実体・メトリクス・cmap 辞書・COLR 定義を組み立てる。"""
    advance = config["advance_width"]
    notdef_advance = config.get("notdef_advance_width", advance)
    n_frames = len(frames_data["frames"])

    frame_order, frame_glyphs, colr_layers, frame_lsb, layer_lsb = build_frame_glyphs(
        frames_data
    )

    def frame_of(index: int) -> int:
        # 連番割当: 連続する複製グリフ番号 (= 連続するコードポイント) に
        # アニメの隣接フレームが並び、テキスト全体が波打つコンガ状になる
        return index % n_frames

    # 代表グリフ parrot / zwj / .notdef はフレーム0
    rep_frame = 0

    glyph_order = [".notdef", "parrot", "space", *BLANK_GLYPHS, "zwj", *frame_order]
    glyphs = {
        ".notdef": make_composite(frame_glyph_name(rep_frame)),
        "parrot": make_composite(frame_glyph_name(rep_frame)),
        "space": masters["space"][0],
        "zwj": make_composite(frame_glyph_name(rep_frame)),
        **frame_glyphs,
    }
    metrics = {
        ".notdef": (notdef_advance, frame_lsb[rep_frame]),
        "parrot": (advance, frame_lsb[rep_frame]),
        "space": (advance, 0),
        "zwj": (advance, frame_lsb[rep_frame]),
    }
    for name in BLANK_GLYPHS:
        glyphs[name] = make_empty()
        metrics[name] = (0, 0)
    for fi in range(n_frames):
        for layer_name, _pi in colr_layers[fi]:
            metrics[layer_name] = (advance, layer_lsb[layer_name])
        metrics[frame_glyph_name(fi)] = (advance, frame_lsb[fi])

    # COLR base glyph -> [(レイヤーグリフ, パレット番号), ...]
    color_glyphs: dict[str, list[tuple[str, int]]] = {
        ".notdef": colr_layers[rep_frame],
        "parrot": colr_layers[rep_frame],
        "zwj": colr_layers[rep_frame],
    }
    for fi in range(n_frames):
        color_glyphs[frame_glyph_name(fi)] = colr_layers[fi]

    classes = cluster["classes"]
    class_glyph_names: dict[str, list[str]] = {"ZWJ": ["zwj"]}
    cmap: dict[int, str] = {}

    for class_name, run in config["run_classes"].items():
        ranges = classes.get(class_name, [])
        total = total_in_ranges(ranges)
        if total == 0:
            raise SystemExit(
                f"クラス {class_name} のコードポイントが0です。"
                "cluster-data.json と build-config.json の run_classes を確認してください。"
            )
        size = min(run["size"], total)
        names = [f"{run['prefix']}{i:04d}" for i in range(size)]
        class_glyph_names[class_name] = names

        shape = run["shape"]
        for i, name in enumerate(names):
            if shape == "parrot":
                fi = frame_of(i)
                glyphs[name] = make_composite(frame_glyph_name(fi))
                metrics[name] = (advance, frame_lsb[fi])
                color_glyphs[name] = colr_layers[fi]
            elif shape == "space":
                glyphs[name] = make_empty()
                metrics[name] = (advance, 0)
            else:  # invisible
                glyphs[name] = make_empty()
                metrics[name] = (0, 0)
        glyph_order.extend(names)

        # コードポイントを複製グリフ列 (連番 GID) へ巡回しながら割り当てる。
        # 連続するコードポイントに連番の GID が付くため、cmap Format 12/4 は
        # size 個ごとの折り返しで区切りながら1グループずつに圧縮できる。
        i = 0
        for start_hex, end_hex in ranges:
            for cp in range(int(start_hex, 16), int(end_hex, 16) + 1):
                cmap[cp] = names[i % size]
                i += 1

    # ZWJ (単一コードポイント)
    for start_hex, end_hex in classes.get("ZWJ", []):
        for cp in range(int(start_hex, 16), int(end_hex, 16) + 1):
            cmap[cp] = "zwj"

    return glyph_order, glyphs, metrics, cmap, class_glyph_names, color_glyphs


def build_uvs_dict(registry, cmap):
    """cmap Format 14 (異体字シーケンス) 用の uvsDict を組み立てる。

    シェーパーやブラウザ (Chromium 等) は「フォントがその異体字シーケンスに
    対応しているか」を cmap Format 14 で判定し、未対応ならフォントを飛ばして
    別フォントへフォールバックする。parrot フォントがスキップされないように、
    登録済みの異体字シーケンス (絵文字 VS15/16・標準異体字・IVD) をすべて
    「基底文字と同じグリフ」として宣言する。
    """
    pairs: set[tuple[int, int]] = set()
    for name in ("EmojiVariationSequences", "StandardizedVariants", "IVDSequences"):
        path = source_local_path(registry, name)
        if not path.exists():
            print(f"[WARN] {name} が未取得のため cmap Format 14 に含めません")
            continue
        for cps, _fields in iter_sequence_lines(path):
            if len(cps) == 2:
                pairs.add((cps[0], cps[1]))

    uvs_dict: dict[int, list[tuple[int, str]]] = {}
    for base, vs in sorted(pairs):
        glyph = cmap.get(base)
        if glyph is None:
            continue
        uvs_dict.setdefault(vs, []).append((base, glyph))
    return uvs_dict


def make_uvs_subtable(uvs_dict):
    from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

    sub = CmapSubtable.newSubtable(14)
    sub.platformID = 0
    sub.platEncID = 5
    sub.language = 0
    sub.cmap = {}
    sub.uvsDict = {vs: sorted(entries) for vs, entries in uvs_dict.items()}
    return sub


def render_features(config, class_glyph_names, glyph_order) -> str:
    template_path = PROJECT_ROOT / config["feature_template"]
    with open(template_path, encoding="utf-8") as f:
        text = f.read()

    languagesystems = "\n".join(
        f"languagesystem {tag} dflt;" for tag in config["languagesystems"]
    )

    lines = []
    for class_name, names in sorted(class_glyph_names.items()):
        lines.append(f"@GC_{class_name} = [{' '.join(names)}];")
    gdef_base = [g for g in glyph_order if g != ".notdef"]
    lines.append(f"@GDEF_BASE = [{' '.join(gdef_base)}];")
    classes = "\n".join(lines)

    text = text.replace("{{LANGUAGESYSTEMS}}", languagesystems)
    text = text.replace("{{CLASSES}}", classes)
    text = text.replace("{{GDEF_BASE}}", "@GDEF_BASE")
    return text


def main() -> int:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = json.load(f)
    if not CLUSTER_DATA_PATH.exists():
        raise SystemExit(
            "build/intermediate/cluster-data.json がありません。"
            "先に scripts/generate_cluster_data.py を実行してください。"
        )
    with open(CLUSTER_DATA_PATH, encoding="utf-8") as f:
        cluster = json.load(f)
    if not FRAMES_PATH.exists():
        raise SystemExit(
            "build/intermediate/frames.json がありません。"
            "先に scripts/extract_frames.py を実行してください。"
        )
    with open(FRAMES_PATH, encoding="utf-8") as f:
        frames_data = json.load(f)
    registry = load_sources()

    ufo_path = PROJECT_ROOT / config["ufo"]
    info, masters = read_master_glyphs(ufo_path)

    glyph_order, glyphs, metrics, cmap, class_glyph_names, color_glyphs = (
        build_glyph_plan(cluster, config, masters, frames_data)
    )
    n_frames = len(frames_data["frames"])
    print(
        f"グリフ数: {len(glyph_order):,} / cmap 対象: {len(cmap):,} コードポイント"
        f" / parrot {n_frames} フレーム / COLR base {len(color_glyphs):,} グリフ"
    )

    fea_text = render_features(config, class_glyph_names, glyph_order)
    INTERMEDIATE_DIR.mkdir(parents=True, exist_ok=True)
    fea_path = INTERMEDIATE_DIR / "features.generated.fea"
    with open(fea_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fea_text)
    print(f"生成: {fea_path}")

    upm = int(info.unitsPerEm)
    version = f"{info.versionMajor}.{info.versionMinor:03d}"
    ps_name = info.postscriptFontName

    fb = FontBuilder(upm, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    # cmap Format 4 の 0xFFFF は終端セグメント専用の値で、実際のマッピングとして
    # 含めると Windows GDI (フォントビューアー等) がフォント全体を無効と判定する。
    # Format 4 からだけ取り除く。U+FFFF (非文字) は Format 12 では引き続きマップされる。
    for subtable in fb.font["cmap"].tables:
        if subtable.format == 4:
            subtable.cmap.pop(0xFFFF, None)
    # 異体字シーケンス対応の宣言 (cmap Format 14)。サブテーブルは
    # platformID / platEncID 順に並べる必要があるため、挿入後にソートする。
    uvs_dict = build_uvs_dict(registry, cmap)
    if uvs_dict:
        n_seq = sum(len(v) for v in uvs_dict.values())
        print(f"cmap Format 14: 異体字シーケンス {n_seq:,} 件を宣言")
        tables = fb.font["cmap"].tables
        tables.append(make_uvs_subtable(uvs_dict))
        tables.sort(key=lambda t: (t.platformID, t.platEncID))
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(
        ascent=info.openTypeHheaAscender,
        descent=info.openTypeHheaDescender,
        lineGap=info.openTypeHheaLineGap,
    )
    fb.setupNameTable(
        {
            "copyright": info.copyright,
            "familyName": info.familyName,
            "styleName": info.styleName,
            "uniqueFontIdentifier": f"{version};{info.openTypeOS2VendorID};{ps_name}",
            "fullName": info.familyName,
            "version": f"Version {version}",
            "psName": ps_name,
            "manufacturer": info.openTypeNameManufacturer,
            "designer": info.openTypeNameDesigner,
            "description": info.openTypeNameDescription,
            "vendorURL": info.openTypeNameManufacturerURL,
            "designerURL": info.openTypeNameDesignerURL,
            "licenseDescription": info.openTypeNameLicense,
            "licenseInfoURL": info.openTypeNameLicenseURL,
        },
        mac=False,
    )
    # OS/2 ulCodePageRange: fontinfo.plist のビット番号リストから組み立てる。
    # 既定 (Latin 1 のみ) のままだと Word 等が日本語・中韓フォントとして扱わず、
    # 「日本語用のフォント」一覧に表示されない。
    cp_bits = getattr(info, "openTypeOS2CodePageRanges", None) or []
    cp_range1 = 0
    cp_range2 = 0
    for bit in cp_bits:
        if bit < 32:
            cp_range1 |= 1 << bit
        else:
            cp_range2 |= 1 << (bit - 32)
    fb.setupOS2(
        version=4,
        ulCodePageRange1=cp_range1,
        ulCodePageRange2=cp_range2,
        sTypoAscender=info.openTypeOS2TypoAscender,
        sTypoDescender=info.openTypeOS2TypoDescender,
        sTypoLineGap=info.openTypeOS2TypoLineGap,
        usWinAscent=info.openTypeOS2WinAscent,
        usWinDescent=info.openTypeOS2WinDescent,
        usWeightClass=info.openTypeOS2WeightClass,
        usWidthClass=info.openTypeOS2WidthClass,
        achVendID=info.openTypeOS2VendorID,
        sxHeight=info.xHeight,
        sCapHeight=info.capHeight,
        fsType=0,
        fsSelection=0x0040,
    )
    fb.setupPost(
        underlinePosition=info.postscriptUnderlinePosition,
        underlineThickness=info.postscriptUnderlineThickness,
    )
    fb.updateHead(fontRevision=float(version))

    # COLRv0 / CPAL: parrot の色レイヤー定義。
    # CPAL は RGBA float (0..1)、COLRv0 は base glyph -> [(layer, paletteIndex)]。
    palette = [tuple(v / 255 for v in rgba) for rgba in frames_data["palette"]]
    fb.font["CPAL"] = buildCPAL([palette])
    fb.font["COLR"] = buildCOLR(color_glyphs, version=0)
    print(f"COLR/CPAL: パレット {len(palette)} 色 / base glyph {len(color_glyphs):,} 件")

    print("GSUB / GDEF をコンパイルしています...")
    addOpenTypeFeaturesFromString(fb.font, fea_text, filename=str(fea_path))

    fb.font["OS/2"].recalcUnicodeRanges(fb.font)

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    out_path = BUILD_DIR / f"{config['output_basename']}.ttf"
    print("保存しています (cmap Format 12 の構築に少し時間がかかります)...")
    fb.save(out_path)
    print(f"出力: {out_path} ({out_path.stat().st_size:,} bytes)")

    report = {
        "output": str(out_path.relative_to(PROJECT_ROOT)),
        "unicode_version": cluster["meta"]["unicode_version"],
        "emoji_version": cluster["meta"]["emoji_version"],
        "cluster_data_generated_at": cluster["meta"]["generated_at"],
        "glyph_count": len(glyph_order),
        "mapped_codepoints": len(cmap),
        "font_version": version,
        "family_name": info.familyName,
        "postscript_name": ps_name,
        "parrot_frame_count": n_frames,
        "frame_assignment": "sequential (i % frame_count)",
        "cpal_color_count": len(palette),
        "colr_base_glyph_count": len(color_glyphs),
        "class_glyph_counts": {k: len(v) for k, v in class_glyph_names.items()},
        "sources_retrieved": {
            e["name"]: load_fetch_log().get(e["name"], {}).get("retrieved")
            for e in registry["sources"]
        },
    }
    report_path = INTERMEDIATE_DIR / "build-report.json"
    with open(report_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"生成: {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
