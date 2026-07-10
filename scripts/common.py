"""ビルドスクリプト共通ユーティリティ。

パス解決、unicode-sources.json の読み込み、UCD 系データファイルのパースを提供する。
仕様 URL やバージョン番号はここには書かず、data/unicode-sources.json に集約する。
パスはすべてプロジェクトルート相対で解決する (絶対パスをコードに書かない)。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SOURCES_PATH = DATA_DIR / "unicode-sources.json"
FETCH_LOG_PATH = DATA_DIR / "unicode" / "fetch-log.json"
SOURCE_DIR = PROJECT_ROOT / "source"
BUILD_DIR = PROJECT_ROOT / "build"
INTERMEDIATE_DIR = BUILD_DIR / "intermediate"

MAX_CODEPOINT = 0x10FFFF
SURROGATE_RANGE = (0xD800, 0xDFFF)

# unicode-sources.json の各 source に必須のキー。
# 厳密な構造定義は data/unicode-sources.schema.json を参照。
_REQUIRED_SOURCE_KEYS = ("name", "url", "version", "local", "usage", "required")


def load_sources() -> dict:
    """unicode-sources.json (人間が管理する定義ファイル) を読み込む。

    外部パッケージに依存しない範囲で最低限の構造チェックを行う。
    """
    with open(SOURCES_PATH, encoding="utf-8") as f:
        registry = json.load(f)
    for key in ("unicode_version", "emoji_version", "sources"):
        if key not in registry:
            raise SystemExit(f"unicode-sources.json に {key} がありません")
    for entry in registry["sources"]:
        missing = [k for k in _REQUIRED_SOURCE_KEYS if k not in entry]
        if missing:
            raise SystemExit(
                f"unicode-sources.json: source {entry.get('name', '(nameなし)')} に "
                f"{', '.join(missing)} がありません"
            )
    return registry


def load_fetch_log() -> dict:
    """fetch_unicode_data.py が自動記録する取得実績を読み込む。

    まだ一度も取得していない場合は空の辞書を返す。
    """
    if not FETCH_LOG_PATH.exists():
        return {}
    with open(FETCH_LOG_PATH, encoding="utf-8") as f:
        return json.load(f)


def save_fetch_log(log: dict) -> None:
    FETCH_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(FETCH_LOG_PATH, "w", encoding="utf-8", newline="\n") as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
        f.write("\n")


def source_entry(registry: dict, name: str) -> dict:
    for entry in registry["sources"]:
        if entry["name"] == name:
            return entry
    raise KeyError(f"unicode-sources.json に {name} が登録されていません")


def source_local_path(registry: dict, name: str) -> Path:
    return PROJECT_ROOT / source_entry(registry, name)["local"]


_RANGE_LINE = re.compile(
    r"^(?P<start>[0-9A-Fa-f]{4,6})(?:\.\.(?P<end>[0-9A-Fa-f]{4,6}))?\s*;\s*(?P<value>[^#]*?)\s*(?:#|$)"
)


def iter_ucd_ranges(path: Path):
    """`XXXX(..YYYY) ; Value(; Value2...)` 形式の UCD データ行を列挙する。

    value はセミコロン以降のフィールド全体 (例: "InCB; Consonant")。
    """
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = _RANGE_LINE.match(line)
            if not m:
                continue
            start = int(m.group("start"), 16)
            end = int(m.group("end"), 16) if m.group("end") else start
            yield start, end, m.group("value").strip()


def iter_sequence_lines(path: Path):
    """`10FF 200D 1234 ; type ; desc` 形式のシーケンス定義行を

    (codepoints: list[int], fields: list[str]) で列挙する。
    先頭フィールドが `XXXX..YYYY` の範囲形式の場合は1コードポイントずつ展開する。
    """
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            fields = [x.strip() for x in line.split(";")]
            first = fields[0]
            rest = fields[1:]
            if ".." in first:
                lo, hi = first.split("..")
                for cp in range(int(lo, 16), int(hi, 16) + 1):
                    yield [cp], rest
            else:
                yield [int(x, 16) for x in first.split()], rest


def total_in_ranges(ranges) -> int:
    """[startHex, endHex] レンジ列の合計コードポイント数。"""
    return sum(int(e, 16) - int(s, 16) + 1 for s, e in ranges)
