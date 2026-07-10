"""Unicode / Emoji / IVD データファイルの取得スクリプト。

data/unicode-sources.json (人間が管理する定義ファイル) に登録された URL から
ローカル保存先へダウンロードする。取得日・URL・サイズなどの実績は
data/unicode/fetch-log.json に自動記録する。定義ファイル側は書き換えない。

通常ビルドはネットワークへアクセスしない。データを更新したいときだけ実行する:

    python scripts/fetch_unicode_data.py            # 未取得・URL変更分だけ取得
    python scripts/fetch_unicode_data.py --force    # すべて再取得
"""

from __future__ import annotations

import argparse
import datetime
import sys
import urllib.error
import urllib.request

from common import PROJECT_ROOT, load_fetch_log, load_sources, save_fetch_log

USER_AGENT = "party-parrot-font/1.0"


def fetch(url: str, dest) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as f:
        f.write(data)
    return len(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="取得済みのファイルも再取得する")
    args = parser.parse_args()

    registry = load_sources()
    log = load_fetch_log()
    today = datetime.date.today().isoformat()
    failures = []

    for entry in registry["sources"]:
        name = entry["name"]
        dest = PROJECT_ROOT / entry["local"]
        logged = log.get(name, {})
        up_to_date = dest.exists() and logged.get("url") == entry["url"]
        if up_to_date and not args.force:
            print(f"[SKIP] {name} (取得済み: {logged.get('retrieved')})")
            continue
        print(f"[GET ] {name} <- {entry['url']}")
        try:
            size = fetch(entry["url"], dest)
        except (urllib.error.URLError, OSError) as e:
            level = "FAIL" if entry.get("required", True) else "WARN"
            print(f"[{level}] {name}: {e}")
            if entry.get("required", True):
                failures.append(name)
            continue
        log[name] = {
            "retrieved": today,
            "url": entry["url"],
            "version": entry["version"],
            "bytes": size,
        }
        print(f"       -> {entry['local']} ({size:,} bytes)")

    save_fetch_log(log)

    if failures:
        print(f"必須データの取得に失敗しました: {', '.join(failures)}")
        return 1
    print("完了しました。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
