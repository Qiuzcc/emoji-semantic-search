#!/usr/bin/env python3
"""Download the Emojibase Chinese compact dataset.

Source: emojibase-data (Emojibase, MIT, (c) 2017-2019 Miles Johnson). Labels
and tags originate from Unicode CLDR (Unicode License V3). Keep the notices in
docs/DATA_SOURCES.md when redistributing the derived data.
"""

import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
REGISTRY_URL = "https://registry.npmjs.org/emojibase-data/latest"
CDN_URL = "https://cdn.jsdelivr.net/npm/emojibase-data@{version}/zh/compact.json"
FALLBACK_URL = "https://unpkg.com/emojibase-data@{version}/zh/compact.json"


def fetch_json(url: str):
    request = urllib.request.Request(
        url, headers={"User-Agent": "emoji-semantic-search/0.1"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    package = fetch_json(REGISTRY_URL)
    version = package["version"]
    print(f"emojibase-data latest: {version}")

    data = None
    for template in (CDN_URL, FALLBACK_URL):
        url = template.format(version=version)
        try:
            data = fetch_json(url)
            print(f"downloaded {len(data)} records from {url}")
            break
        except Exception as exc:  # noqa: BLE001 - try next mirror
            print(f"failed {url}: {exc}", file=sys.stderr)

    if data is None:
        raise SystemExit("all download sources failed")

    output = RAW_DIR / "emojibase-zh-compact.json"
    output.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    meta = {
        "package": "emojibase-data",
        "version": version,
        "locale": "zh",
        "format": "compact",
        "count": len(data),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }
    (RAW_DIR / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"wrote {output} ({output.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
