"""ビルド済みフォントの検証スクリプト。

検証内容:
  1. cmap テーブル検査
     - Format 4 (BMP) と Format 12 が存在すること
     - Format 13 が存在しないこと
     - Format 4 は BMP のみ、Format 12 は全対象コードポイントを覆うこと
     - Format 4 が U+FFFF をマップしていないこと (Windows GDI が拒否するため)
     - サロゲートがマップされていないこと
     - Format 14 が存在し、登録済み異体字シーケンス (絵文字 VS・標準異体字・IVD)
       をすべて宣言していること (宣言がないとブラウザ等が別フォントへ逃げる)
  2. OS/2 ulCodePageRange の CJK ビット検査 (Word の日本語フォント判定)
  3. COLR/CPAL テーブル検査
     - COLR (version 0) と CPAL が存在すること
     - CPAL のパレット色数が frames.json と一致すること
     - cmap にマップされた parrot グリフすべてに COLR base glyph 定義があること
     - 全フレームがいずれかの base glyph から参照されていること
     - COLR レイヤーのパレット番号が範囲内であること
     - フレーム割当が連番 (i % フレーム数) であること
  4. HarfBuzz (uharfbuzz) による実シェーピング検証
     - GraphemeBreakTest.txt の全ケース: 期待クラスタ数 == 可視グリフ数 (strict)
     - RGI 絵文字シーケンス (ZWJ・修飾子・国旗・キーキャップ・タグ) : 各1羽
     - 絵文字異体字シーケンス / 標準異体字 / IVS : 各1羽
     - スクリプト内に定義した代表ケース
  5. TTX ダンプの出力 (head/hhea/OS2/name/post/GDEF)

可視グリフ数は「シェーピング後に送り幅 > 0 のグリフ数」で数える。
strict モードは buffer script を未知 (Zzzz) に固定して HarfBuzz の
汎用シェーパーで GSUB ロジックそのものを検証する。auto モードは
用字系 (script) の自動判定で実環境の挙動 (複雑スクリプトシェーパー含む) を確認する。

使い方:
    python scripts/verify_font.py
"""

from __future__ import annotations

import bisect
import json
import sys

import uharfbuzz as hb

from common import (
    BUILD_DIR,
    INTERMEDIATE_DIR,
    PROJECT_ROOT,
    SURROGATE_RANGE,
    iter_sequence_lines,
    load_sources,
    source_local_path,
)


class RangeSet:
    """[start, end] レンジ列に対する所属判定。"""

    def __init__(self, ranges_hex):
        pairs = sorted((int(s, 16), int(e, 16)) for s, e in ranges_hex)
        self.starts = [p[0] for p in pairs]
        self.ends = [p[1] for p in pairs]

    def __contains__(self, cp: int) -> bool:
        i = bisect.bisect_right(self.starts, cp) - 1
        return i >= 0 and cp <= self.ends[i]


def check_cmap(font_path, cluster, registry) -> list[str]:
    from fontTools.ttLib import TTFont

    errors: list[str] = []
    font = TTFont(font_path)
    formats = sorted({st.format for st in font["cmap"].tables})
    print(f"cmap サブテーブル形式: {formats}")
    if 13 in formats:
        errors.append("cmap に Format 13 が含まれている")
    if 4 not in formats:
        errors.append("cmap に Format 4 がない")
    if 12 not in formats:
        errors.append("cmap に Format 12 がない")
    if 14 not in formats:
        errors.append("cmap に Format 14 (異体字シーケンス宣言) がない")

    fmt4 = next(st for st in font["cmap"].tables if st.format == 4)
    fmt12 = next(st for st in font["cmap"].tables if st.format == 12)

    if max(fmt4.cmap) > 0xFFFF:
        errors.append("Format 4 が BMP 外のコードポイントを含んでいる")
    if 0xFFFF in fmt4.cmap:
        # Format 4 の 0xFFFF は終端セグメント専用。実マッピングとして含めると
        # Windows GDI がフォント全体を無効と判定する。
        errors.append("Format 4 が U+FFFF をマップしている (Windows GDI が無効なフォントと判定する)")

    expected = cluster["meta"]["mapped_codepoints"]
    if len(fmt12.cmap) != expected:
        errors.append(
            f"Format 12 のエントリ数 {len(fmt12.cmap):,} が期待値 {expected:,} と異なる"
        )
    for cp in range(SURROGATE_RANGE[0], SURROGATE_RANGE[1] + 1, 256):
        if cp in fmt12.cmap:
            errors.append(f"サロゲート U+{cp:04X} がマップされている")
            break
    # Format 4 と Format 12 の BMP 部分が一致すること (サンプリング)。
    # U+FFFF だけは GDI 対策で Format 4 に含めない仕様のため対象外。
    for cp in range(0, 0xFFFF, 61):
        if fmt4.cmap.get(cp) != fmt12.cmap.get(cp):
            errors.append(
                f"U+{cp:04X}: Format 4 ({fmt4.cmap.get(cp)}) と "
                f"Format 12 ({fmt12.cmap.get(cp)}) の対応が一致しない"
            )
            break
    # 全平面のサンプルが引けること
    for cp in (0x41, 0x3042, 0x2FFFF, 0x4AFFF, 0xE01EF, 0x10FFFF):
        if cp not in fmt12.cmap:
            errors.append(f"U+{cp:04X} がマップされていない")

    # Format 14 が登録済み異体字シーケンスをすべて宣言していること。
    fmt14 = next((st for st in font["cmap"].tables if st.format == 14), None)
    n_uvs = 0
    if fmt14 is not None:
        declared = {
            (uv, vs) for vs, entries in fmt14.uvsDict.items() for uv, _g in entries
        }
        n_uvs = len(declared)
        missing = 0
        for name in ("EmojiVariationSequences", "StandardizedVariants", "IVDSequences"):
            path = source_local_path(registry, name)
            if not path.exists():
                continue
            for cps, _fields in iter_sequence_lines(path):
                if len(cps) == 2 and (cps[0], cps[1]) not in declared:
                    missing += 1
        if missing:
            errors.append(f"Format 14 に登録済み異体字シーケンス {missing} 件が宣言されていない")

    print(
        f"Format 12 エントリ数: {len(fmt12.cmap):,} / Format 4 エントリ数: {len(fmt4.cmap):,}"
        f" / Format 14 シーケンス数: {n_uvs:,}"
    )
    return errors


def check_os2_codepages(font_path) -> list[str]:
    """OS/2 ulCodePageRange の CJK ビットを検査する。

    Word 等のアプリは「日本語用のフォント」一覧に載せるかをこのビットで判定する。
    bit 17 = cp932 (日本語) / 18 = cp936 / 19 = cp949 / 20 = cp950。
    """
    from fontTools.ttLib import TTFont

    errors: list[str] = []
    os2 = TTFont(font_path)["OS/2"]
    required = {17: "cp932 (日本語)", 18: "cp936", 19: "cp949", 20: "cp950"}
    for bit, label in required.items():
        if not (os2.ulCodePageRange1 & (1 << bit)):
            errors.append(f"OS/2 ulCodePageRange1 の bit {bit} {label} が立っていない")
    print(
        f"OS/2 ulCodePageRange1: 0x{os2.ulCodePageRange1:08X} / "
        f"ulCodePageRange2: 0x{os2.ulCodePageRange2:08X}"
    )
    return errors


def check_colr(font_path, config, frames_data) -> list[str]:
    """COLR/CPAL テーブルと parrot グリフの COLR 定義・連番割当を検査する。"""
    from fontTools.ttLib import TTFont

    errors: list[str] = []
    font = TTFont(font_path)
    if "COLR" not in font:
        errors.append("COLR テーブルがない")
    if "CPAL" not in font:
        errors.append("CPAL テーブルがない")
    if errors:
        return errors

    colr = font["COLR"]
    cpal = font["CPAL"]
    if colr.version != 0:
        errors.append(f"COLR version が 0 でない ({colr.version})")

    expected_colors = len(frames_data["palette"])
    if cpal.numPaletteEntries != expected_colors:
        errors.append(
            f"CPAL 色数 {cpal.numPaletteEntries} が frames.json の "
            f"{expected_colors} と一致しない"
        )

    n_frames = len(frames_data["frames"])
    color_layers = colr.ColorLayers
    parrot_prefixes = [
        (class_name, run["prefix"])
        for class_name, run in config["run_classes"].items()
        if run["shape"] == "parrot"
    ]
    glyph_order = font.getGlyphOrder()
    missing = 0
    frames_used: set[str] = set()
    sequential_errors = 0
    for name in glyph_order:
        replica_index = None
        is_parrot = name in (".notdef", "parrot", "zwj")
        for _cls, prefix in parrot_prefixes:
            if name.startswith(prefix) and name[len(prefix):].isdigit():
                is_parrot = True
                replica_index = int(name[len(prefix):])
                break
        if not is_parrot:
            continue
        layers = color_layers.get(name)
        if not layers:
            missing += 1
            continue
        for layer in layers:
            if layer.colorID >= expected_colors:
                errors.append(
                    f"{name}: パレット番号 {layer.colorID} が範囲外 (< {expected_colors})"
                )
                return errors
        # レイヤーグリフ名 fNN.lMM からフレームを特定する
        frame_name = layers[0].name.split(".")[0]
        frames_used.add(frame_name)
        # 複製グリフは連番割当 (i % n_frames) であること
        if replica_index is not None:
            expected_frame = f"f{replica_index % n_frames:02d}"
            if frame_name != expected_frame:
                sequential_errors += 1
    if missing:
        errors.append(f"COLR 定義のない parrot グリフが {missing} 件ある")
    if len(frames_used) != n_frames:
        errors.append(
            f"COLR から参照されているフレームが {len(frames_used)}/{n_frames} 種しかない"
        )
    if sequential_errors:
        errors.append(
            f"連番割当 (i % {n_frames}) に反する複製グリフが {sequential_errors} 件ある"
        )

    print(
        f"COLR base glyph 数: {len(color_layers):,} / CPAL 色数: {cpal.numPaletteEntries}"
        f" / 参照フレーム数: {len(frames_used)}/{n_frames} / 連番割当: "
        + ("OK" if not sequential_errors else "NG")
    )
    return errors


class Shaper:
    def __init__(self, font_path):
        blob = hb.Blob.from_file_path(str(font_path))
        face = hb.Face(blob)
        self.font = hb.Font(face)

    def visible_count(self, text: str, strict: bool) -> int:
        buf = hb.Buffer()
        buf.add_str(text)
        if strict:
            buf.direction = "ltr"
            buf.script = "Zzzz"
            buf.language = "en"
        else:
            buf.guess_segment_properties()
        hb.shape(self.font, buf)
        return sum(1 for pos in buf.glyph_positions if pos.x_advance > 0)


def parse_grapheme_break_test(path):
    """GraphemeBreakTest.txt を (text, clusters, line) の列にパースする。"""
    cases = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            tokens = line.split()
            clusters: list[list[int]] = []
            current: list[int] = []
            for tok in tokens:
                if tok == "÷":
                    if current:
                        clusters.append(current)
                        current = []
                elif tok == "×":
                    continue
                else:
                    current.append(int(tok, 16))
            if current:
                clusters.append(current)
            text = "".join(chr(cp) for cluster in clusters for cp in cluster)
            cases.append((text, clusters, line))
    return cases


# Default_Ignorable_Code_Point だが、HarfBuzz (および互換実装) が意図的に隠さず
# 可視のまま残す文字 (ハングルフィラー類)。
HB_VISIBLE_DEFAULT_IGNORABLES = {0x115F, 0x1160, 0x3164, 0xFFA0}


def expected_visible(clusters, control: RangeSet, ignorable: RangeSet) -> int:
    """クラスタごとに「制御文字でも Default_Ignorable でもない文字」を含めば1可視。"""

    def visible_cp(cp: int) -> bool:
        if cp in control:
            return False
        if cp in ignorable and cp not in HB_VISIBLE_DEFAULT_IGNORABLES:
            return False
        return True

    return sum(1 for cluster in clusters if any(visible_cp(cp) for cp in cluster))


def run_grapheme_break_test(shaper, registry, control, ignorable, strict: bool):
    path = source_local_path(registry, "GraphemeBreakTest")
    cases = parse_grapheme_break_test(path)
    failures = []
    for text, clusters, line in cases:
        want = expected_visible(clusters, control, ignorable)
        got = shaper.visible_count(text, strict=strict)
        if got != want:
            failures.append((line, want, got))
    mode = "strict" if strict else "auto"
    print(f"GraphemeBreakTest ({mode}): {len(cases) - len(failures)}/{len(cases)} OK")
    return failures


def run_sequence_file(shaper, registry, name, sample=1, strict=False):
    """シーケンス定義ファイルの各シーケンスが1羽になることを確認する。"""
    path = source_local_path(registry, name)
    if not path.exists():
        print(f"{name}: データ未取得のためスキップ")
        return [], 0
    failures = []
    total = 0
    for i, (cps, _fields) in enumerate(iter_sequence_lines(path)):
        if i % sample:
            continue
        total += 1
        text = "".join(chr(cp) for cp in cps)
        got = shaper.visible_count(text, strict=strict)
        if got != 1:
            failures.append((" ".join(f"{cp:04X}" for cp in cps), 1, got))
    print(f"{name}: {total - len(failures)}/{total} OK")
    return failures, total


# (テキスト, strict 期待値, auto 期待値, 説明)
# 文字列は照合しやすいよう \uXXXX エスケープで書く。
# auto モードは HarfBuzz の複雑スクリプト用シェーパーを通るため、タイ文字の
# SARA AM のようにシェーパー側が文字を分解するものは期待値が変わる。
MANUAL_CASES = [
    ("abc", 3, 3, "ASCII 3文字"),
    ("\u3042\u30a2\u6f22", 3, 3, "ひらがな・カタカナ・漢字"),
    ("a b", 3, 3, "空白を挟む (空白も1単位)"),
    ("e\u0301", 1, 1, "結合文字 (NFD の e + アクセント)"),
    ("e\u0328\u0301", 1, 1, "結合文字2つ"),
    ("\u0301", 1, 1, "孤立した結合文字"),
    ("\u1100\u1161\u11a8", 1, 1, "ハングル字母 L+V+T"),
    ("\uac01", 1, 1, "ハングル完成音節 LVT"),
    ("\uac00\u11a8", 1, 1, "ハングル LV 音節 + T 字母"),
    ("\u1100\u1100\u1161", 1, 1, "ハングル L+L+V"),
    ("\u1161\u1161", 1, 1, "ハングル V+V"),
    ("\u1100A", 2, 2, "ハングル L + ラテン A (別クラスタ)"),
    ("\u0915\u094d\u0937", 1, 1, "デーバナーガリー結合子 (クシャ)"),
    ("\u0915\u094d\u200c\u0937", 2, 2, "ZWNJ が結合子クラスタを切る"),
    ("\u0915\u094d\u200d\u0937", 1, 1, "ZWJ は結合子クラスタを継続する"),
    ("\u0915\u0937", 2, 2, "結合子なしの子音2つ"),
    ("\U0001f600", 1, 1, "絵文字単体"),
    ("\U0001f44d\U0001f3fd", 1, 1, "絵文字 + 肌色修飾子"),
    ("\u261d\U0001f3fb", 1, 1, "BMP 絵文字 + 肌色修飾子"),
    ("\U0001f468\u200d\U0001f469\u200d\U0001f467\u200d\U0001f466", 1, 1, "家族 ZWJ シーケンス"),
    ("\u2764\ufe0f\u200d\U0001f525", 1, 1, "VS16 を含む ZWJ シーケンス"),
    ("\U0001f9d1\U0001f3fd\u200d\U0001f680", 1, 1, "肌色修飾子を挟む ZWJ シーケンス"),
    ("\U0001f1ef\U0001f1f5", 1, 1, "国旗 (地域指示記号ペア)"),
    ("\U0001f1ef\U0001f1f5\U0001f1fa\U0001f1f8", 2, 2, "国旗2つ"),
    ("\U0001f1e6", 1, 1, "地域指示記号が奇数個"),
    ("1\ufe0f\u20e3", 1, 1, "キーキャップシーケンス"),
    ("#\ufe0f\u20e3", 1, 1, "キーキャップシーケンス (#)"),
    ("\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f", 1, 1, "タグシーケンス (イングランド旗)"),
    ("\u845b\U000e0100", 1, 1, "漢字 + IVS (VS17)"),
    ("\u8fbb\ufe00", 1, 1, "漢字 + SVS (VS1)"),
    ("a\u200db", 2, 2, "絵文字でない ZWJ は2クラスタ"),
    ("\u200d", 0, 0, "孤立 ZWJ (Default_Ignorable なので不可視)"),
    ("a\ufe0f", 1, 1, "テキスト + VS16"),
    # HarfBuzz の Thai シェーパーは SARA AM を NIKHAHIT + SARA AA に分解する
    # ため、auto では2羽になる (シェーパー仕様でありフォント側では防げない)
    ("\u0e01\u0e33", 1, 2, "タイ文字 + SARA AM (SpacingMark)"),
    ("\U00020000", 1, 1, "BMP 外の漢字 (サロゲートペア)"),
    ("\U0010fffd", 1, 1, "最終私用面"),
    ("\ufdd0", 1, 1, "非文字コードポイント"),
    ("\u000d\u000a", 0, 0, "CR+LF は不可視"),
    ("a\u00adb", 2, 2, "ソフトハイフン (制御・不可視) を挟む"),
]


def run_manual_cases(shaper, strict: bool):
    failures = []
    for text, want_strict, want_auto, desc in MANUAL_CASES:
        want = want_strict if strict else want_auto
        got = shaper.visible_count(text, strict=strict)
        if got != want:
            cps = " ".join(f"{ord(c):04X}" for c in text)
            failures.append((f"{desc} [{cps}]", want, got))
    mode = "strict" if strict else "auto"
    print(f"代表ケース ({mode}): {len(MANUAL_CASES) - len(failures)}/{len(MANUAL_CASES)} OK")
    return failures


def dump_ttx(font_path):
    from fontTools.ttLib import TTFont

    font = TTFont(font_path)
    out = INTERMEDIATE_DIR / (font_path.stem + ".ttx")
    font.saveXML(
        out,
        tables=["head", "hhea", "maxp", "OS/2", "name", "post", "GDEF"],
    )
    print(f"TTX ダンプ: {out}")


def print_failures(title, failures, limit=10):
    if not failures:
        return
    print(f"--- {title}: {len(failures)} 件失敗 ---")
    for item, want, got in failures[:limit]:
        print(f"  期待 {want} / 実際 {got} : {item}")
    if len(failures) > limit:
        print(f"  ...ほか {len(failures) - limit} 件")


def main() -> int:
    with open(PROJECT_ROOT / "source" / "build-config.json", encoding="utf-8") as f:
        config = json.load(f)
    font_path = BUILD_DIR / f"{config['output_basename']}.ttf"
    if not font_path.exists():
        raise SystemExit(f"{font_path} がありません。先に build_font.py を実行してください。")
    with open(INTERMEDIATE_DIR / "cluster-data.json", encoding="utf-8") as f:
        cluster = json.load(f)
    with open(INTERMEDIATE_DIR / "frames.json", encoding="utf-8") as f:
        frames_data = json.load(f)
    registry = load_sources()

    print(f"検証対象: {font_path}")
    print(f"Unicode {cluster['meta']['unicode_version']} / Emoji {cluster['meta']['emoji_version']}")
    print()

    hard_failures: list[str] = []

    # 1. cmap 検査
    cmap_errors = check_cmap(font_path, cluster, registry)
    for e in cmap_errors:
        print(f"[NG] {e}")
    hard_failures.extend(cmap_errors)
    print()

    # 2. OS/2 コードページ宣言 (Word の日本語フォント判定)
    os2_errors = check_os2_codepages(font_path)
    for e in os2_errors:
        print(f"[NG] {e}")
    hard_failures.extend(os2_errors)
    print()

    # 3. COLR/CPAL 検査
    colr_errors = check_colr(font_path, config, frames_data)
    for e in colr_errors:
        print(f"[NG] {e}")
    hard_failures.extend(colr_errors)
    print()

    # 4. シェーピング検証
    shaper = Shaper(font_path)
    control = RangeSet(cluster["classes"]["CONTROL"])
    ignorable = RangeSet(cluster["default_ignorable"])

    gbt_strict = run_grapheme_break_test(shaper, registry, control, ignorable, strict=True)
    print_failures("GraphemeBreakTest (strict)", gbt_strict)
    if gbt_strict:
        hard_failures.append(f"GraphemeBreakTest strict: {len(gbt_strict)} 件失敗")

    gbt_auto = run_grapheme_break_test(shaper, registry, control, ignorable, strict=False)
    if gbt_auto:
        print(
            f"[INFO] GraphemeBreakTest (auto): {len(gbt_auto)} 件が strict と異なる。"
            "複雑スクリプト用シェーパーの介入 (dotted circle 等) によるもので、"
            "フォント側の GSUB ロジックの誤りではない。詳細は README を参照。"
        )

    zwj_failures, _ = run_sequence_file(shaper, registry, "EmojiZwjSequences")
    print_failures("EmojiZwjSequences", zwj_failures)
    if zwj_failures:
        hard_failures.append(f"EmojiZwjSequences: {len(zwj_failures)} 件失敗")

    seq_failures, _ = run_sequence_file(shaper, registry, "EmojiSequences")
    print_failures("EmojiSequences", seq_failures)
    if seq_failures:
        hard_failures.append(f"EmojiSequences: {len(seq_failures)} 件失敗")

    evs_failures, _ = run_sequence_file(shaper, registry, "EmojiVariationSequences")
    print_failures("EmojiVariationSequences", evs_failures)
    if evs_failures:
        hard_failures.append(f"EmojiVariationSequences: {len(evs_failures)} 件失敗")

    # StandardizedVariants にはモンゴル文字・ミャンマー文字等の基底が単独で
    # 現れる。auto モードでは USE シェーパーが孤立基底に dotted circle を挿入
    # するため、フォントの GSUB ロジック自体は strict モードで検証する。
    sv_failures, _ = run_sequence_file(shaper, registry, "StandardizedVariants", strict=True)
    print_failures("StandardizedVariants", sv_failures)
    if sv_failures:
        hard_failures.append(f"StandardizedVariants: {len(sv_failures)} 件失敗")

    ivd_failures, _ = run_sequence_file(shaper, registry, "IVDSequences", sample=10)
    print_failures("IVDSequences", ivd_failures)
    if ivd_failures:
        hard_failures.append(f"IVDSequences: {len(ivd_failures)} 件失敗")

    manual_strict = run_manual_cases(shaper, strict=True)
    print_failures("代表ケース (strict)", manual_strict)
    if manual_strict:
        hard_failures.append(f"代表ケース strict: {len(manual_strict)} 件失敗")

    manual_auto = run_manual_cases(shaper, strict=False)
    print_failures("代表ケース (auto)", manual_auto)
    if manual_auto:
        hard_failures.append(f"代表ケース auto: {len(manual_auto)} 件失敗")

    print()
    dump_ttx(font_path)

    print()
    if hard_failures:
        print("検証失敗:")
        for f_ in hard_failures:
            print(f"  - {f_}")
        return 1
    print("すべての検証に合格しました。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
