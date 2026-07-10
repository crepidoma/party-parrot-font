"""Unicode 公式データから cmap / GSUB 生成用の中間データを生成する。

data/unicode-sources.json に登録されたローカル保存済みデータだけを読み、
build/intermediate/cluster-data.json を出力する。ネットワークへはアクセスしない。

全コードポイント (U+0000..U+10FFFF、サロゲート除外) を、書記素クラスタ処理に
必要な粒度の「マッピングクラス」へ分類する:

- CONTROL     : GCB = Control / CR / LF           -> 幅ゼロ不可視グリフ
- EXTEND      : GCB = Extend かつ InCB = Extend    -> 単独では parrot、基底の後では潰す
- EXTEND_X    : GCB = Extend かつ InCB = Extend でない (ZWNJ 等)
                                                   -> EXTEND と同様だが GB9c の連鎖を打ち切る
- LINKER      : InCB = Linker (ヴィラーマ類)       -> EXTEND と同様 + GB9c の状態管理
- ZWJ         : U+200D                             -> GB9/GB11 用
- RI          : GCB = Regional_Indicator           -> 2つ1組で1羽 (GB12/13)
- PREPEND     : GCB = Prepend                      -> 後続クラスタ開始文字があれば潰す (GB9b)
- SPACINGMARK : GCB = SpacingMark                  -> EXTEND と同様 (GB9a)
- HANG_L/V/T/LV/LVT : ハングル字母・音節            -> GB6-8
- PICT        : Extended_Pictographic              -> GB11 (絵文字 ZWJ シーケンス)
- CONS        : InCB = Consonant                   -> GB9c (インド系結合子)
- WS          : White_Space                        -> parrot ではなく空白グリフ
- BASE        : 上記以外すべて (未割当・非文字を含む)

使い方:
    python scripts/generate_cluster_data.py
"""

from __future__ import annotations

import datetime
import json
import sys

from common import (
    INTERMEDIATE_DIR,
    MAX_CODEPOINT,
    SURROGATE_RANGE,
    iter_ucd_ranges,
    load_fetch_log,
    load_sources,
    source_local_path,
)

CLASS_NAMES = [
    "BASE",
    "CONTROL",
    "EXTEND",
    "EXTEND_X",
    "LINKER",
    "ZWJ",
    "RI",
    "PREPEND",
    "SPACINGMARK",
    "HANG_L",
    "HANG_V",
    "HANG_T",
    "HANG_LV",
    "HANG_LVT",
    "PICT",
    "CONS",
    "WS",
    "SURROGATE",  # cmap から除外するための番兵クラス
]
CLASS_ID = {name: i for i, name in enumerate(CLASS_NAMES)}

GCB_TO_CLASS = {
    "Control": "CONTROL",
    "CR": "CONTROL",
    "LF": "CONTROL",
    "Extend": "EXTEND",
    "ZWJ": "ZWJ",
    "Regional_Indicator": "RI",
    "Prepend": "PREPEND",
    "SpacingMark": "SPACINGMARK",
    "L": "HANG_L",
    "V": "HANG_V",
    "T": "HANG_T",
    "LV": "HANG_LV",
    "LVT": "HANG_LVT",
}


def paint(table: bytearray, start: int, end: int, cls: str) -> None:
    table[start : end + 1] = bytes([CLASS_ID[cls]]) * (end - start + 1)


def collect_ranges(table: bytearray) -> dict[str, list[list[str]]]:
    """クラス ID テーブルをクラスごとの [startHex, endHex] レンジ一覧へ変換する。"""
    result: dict[str, list[list[str]]] = {name: [] for name in CLASS_NAMES}
    prev_id = -1
    run_start = 0
    for cp in range(len(table) + 1):
        cid = table[cp] if cp < len(table) else -2
        if cid != prev_id:
            if prev_id >= 0:
                result[CLASS_NAMES[prev_id]].append(
                    [f"{run_start:04X}", f"{cp - 1:04X}"]
                )
            prev_id = cid
            run_start = cp
    result.pop("SURROGATE")
    return result


def count_assigned(unicode_data_path) -> int:
    """UnicodeData.txt から割当済み (gc != Cn) コードポイント数を数える。"""
    total = 0
    range_first = None
    with open(unicode_data_path, encoding="utf-8") as f:
        for line in f:
            fields = line.rstrip("\n").split(";")
            if len(fields) < 3:
                continue
            cp = int(fields[0], 16)
            name = fields[1]
            if name.endswith(", First>"):
                range_first = cp
            elif name.endswith(", Last>"):
                total += cp - range_first + 1
                range_first = None
            else:
                total += 1
    return total


def main() -> int:
    registry = load_sources()
    fetch_log = load_fetch_log()

    table = bytearray([CLASS_ID["BASE"]] * (MAX_CODEPOINT + 1))
    paint(table, SURROGATE_RANGE[0], SURROGATE_RANGE[1], "SURROGATE")

    warnings: list[str] = []

    # 1. GCB プロパティ (ファイルにない cp は GCB=Other -> BASE のまま)
    gcb_path = source_local_path(registry, "GraphemeBreakProperty")
    for start, end, value in iter_ucd_ranges(gcb_path):
        cls = GCB_TO_CLASS.get(value)
        if cls is None:
            warnings.append(f"未知の GCB 値を無視: {value} ({start:04X}..{end:04X})")
            continue
        paint(table, start, end, cls)

    # 2. InCB (DerivedCoreProperties)。Linker は GCB=Extend の一部、
    #    Consonant は GCB=Other の一部であることを確認しながら塗り替える。
    #    InCB=Extend は GB9c の [Extend Linker]* に参加できる文字なので集合を控える。
    dcp_path = source_local_path(registry, "DerivedCoreProperties")
    incb_extend: set[int] = set()
    for start, end, value in iter_ucd_ranges(dcp_path):
        if not value.startswith("InCB"):
            continue
        incb = value.split(";", 1)[1].strip() if ";" in value else ""
        if incb == "Extend":
            incb_extend.update(range(start, end + 1))
        elif incb == "Linker":
            for cp in range(start, end + 1):
                if table[cp] == CLASS_ID["EXTEND"]:
                    table[cp] = CLASS_ID["LINKER"]
                else:
                    warnings.append(
                        f"InCB=Linker U+{cp:04X} の GCB が Extend ではない: "
                        f"{CLASS_NAMES[table[cp]]} (Linker 指定をスキップ)"
                    )
        elif incb == "Consonant":
            for cp in range(start, end + 1):
                if table[cp] == CLASS_ID["BASE"]:
                    table[cp] = CLASS_ID["CONS"]
                else:
                    warnings.append(
                        f"InCB=Consonant U+{cp:04X} の GCB が Other ではない: "
                        f"{CLASS_NAMES[table[cp]]} (Consonant 指定をスキップ)"
                    )

    # 2b. GCB=Extend のうち InCB=Extend でないもの (ZWNJ 等) を EXTEND_X に分離する。
    #     GB9c の途中に現れると結合子クラスタを打ち切る文字。
    for cp in range(len(table)):
        if table[cp] == CLASS_ID["EXTEND"] and cp not in incb_extend:
            table[cp] = CLASS_ID["EXTEND_X"]

    # 3. Extended_Pictographic (emoji-data)。GCB=Other のものだけ PICT にする。
    emoji_path = source_local_path(registry, "EmojiData")
    pict_conflicts = 0
    for start, end, value in iter_ucd_ranges(emoji_path):
        if value != "Extended_Pictographic":
            continue
        for cp in range(start, end + 1):
            if table[cp] == CLASS_ID["BASE"]:
                table[cp] = CLASS_ID["PICT"]
            else:
                pict_conflicts += 1
    if pict_conflicts:
        warnings.append(
            f"Extended_Pictographic のうち {pict_conflicts} 個は他クラス優先のため PICT にしない"
        )

    # 4. White_Space (PropList)。GCB=Other のものだけ WS にする (CR/LF 等は CONTROL 優先)。
    proplist_path = source_local_path(registry, "PropList")
    for start, end, value in iter_ucd_ranges(proplist_path):
        if value != "White_Space":
            continue
        for cp in range(start, end + 1):
            if table[cp] == CLASS_ID["BASE"]:
                table[cp] = CLASS_ID["WS"]

    classes = collect_ranges(table)

    # 検証用: Default_Ignorable_Code_Point のレンジ
    di_ranges: list[list[str]] = []
    for start, end, value in iter_ucd_ranges(dcp_path):
        if value == "Default_Ignorable_Code_Point":
            di_ranges.append([f"{start:04X}", f"{end:04X}"])

    assigned = count_assigned(source_local_path(registry, "UnicodeData"))

    counts = {
        name: sum(int(e, 16) - int(s, 16) + 1 for s, e in ranges)
        for name, ranges in classes.items()
    }

    meta = {
        "generator": "scripts/generate_cluster_data.py",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "unicode_version": registry["unicode_version"],
        "emoji_version": registry["emoji_version"],
        "sources": {
            entry["name"]: {
                "version": entry["version"],
                "retrieved": fetch_log.get(entry["name"], {}).get("retrieved"),
                "local": entry["local"],
            }
            for entry in registry["sources"]
            if entry["name"]
            in (
                "GraphemeBreakProperty",
                "DerivedCoreProperties",
                "EmojiData",
                "PropList",
                "UnicodeData",
            )
        },
        "assigned_codepoints": assigned,
        "mapped_codepoints": sum(counts.values()),
        "class_counts": counts,
        "warnings": warnings,
    }

    INTERMEDIATE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = INTERMEDIATE_DIR / "cluster-data.json"
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(
            {"meta": meta, "classes": classes, "default_ignorable": di_ranges},
            f,
            ensure_ascii=False,
            indent=1,
        )
        f.write("\n")

    print(f"出力: {out_path}")
    print(f"Unicode {meta['unicode_version']} / Emoji {meta['emoji_version']}")
    print(f"割当済みコードポイント: {assigned:,}")
    print(f"cmap 対象コードポイント: {meta['mapped_codepoints']:,}")
    for name in CLASS_NAMES:
        if name in counts:
            print(f"  {name:<12} {counts[name]:>9,} cps / {len(classes[name]):>5} ranges")
    for w in warnings[:20]:
        print(f"[WARN] {w}")
    if len(warnings) > 20:
        print(f"[WARN] ...ほか {len(warnings) - 20} 件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
