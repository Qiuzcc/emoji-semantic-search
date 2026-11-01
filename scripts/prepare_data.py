#!/usr/bin/env python3
"""Normalize the Emojibase compact dataset into the project schema.

Derived from emojibase-data (MIT) and Unicode CLDR annotations (Unicode
License V3); see docs/DATA_SOURCES.md for the upstream notices.
"""

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"
RAW = RAW_DIR / "emojibase-zh-compact.json"
META = RAW_DIR / "meta.json"

GROUP_NAMES = {
    0: "笑脸与情感",
    1: "人物与身体",
    2: "组件",
    3: "动物与自然",
    4: "食物与饮料",
    5: "旅行与地点",
    6: "活动",
    7: "物品",
    8: "符号",
    9: "旗帜",
}
COMPONENT_GROUP = 2


def normalize_tags(tags):
    seen = set()
    result = []
    for tag in tags or []:
        tag = tag.strip()
        if tag and tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result


def main() -> None:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    meta = json.loads(META.read_text(encoding="utf-8")
                      ) if META.exists() else {}

    previous_entries = {}
    if (OUT_DIR / "emojis.json").exists():
        previous = json.loads(
            (OUT_DIR / "emojis.json").read_text(encoding="utf-8"))
        previous_entries = {
            entry["hexcode"]: entry for entry in previous.get("emojis", [])
        }

    emojis = []
    excluded = Counter()
    for item in raw:
        group = item.get("group")
        if group is None:
            excluded["region_indicator"] += 1
            continue
        if group == COMPONENT_GROUP:
            excluded["component"] += 1
            continue

        hexcode = item["hexcode"].upper()
        previous = previous_entries.get(hexcode, {})
        variants = [
            {
                "hexcode": skin["hexcode"].upper(),
                "emoji": skin["unicode"],
                "label": skin["label"],
            }
            for skin in item.get("skins", [])
        ]
        emojis.append(
            {
                "hexcode": hexcode,
                "emoji": item["unicode"],
                "label": item["label"],
                "tags": normalize_tags(item.get("tags")),
                "extra_keywords": previous.get("extra_keywords", []),
                "description": previous.get("description", ""),
                "group": group,
                "group_name": GROUP_NAMES.get(group, "其他"),
                "order": item.get("order"),
                "emoticon": item.get("emoticon"),
                "variants": variants,
            }
        )

    all_tags = [tag for emoji in emojis for tag in emoji["tags"]]
    stats = {
        "raw_records": len(raw),
        "searchable_emojis": len(emojis),
        "excluded": dict(excluded),
        "emojis_with_tags": sum(1 for emoji in emojis if emoji["tags"]),
        "emojis_without_tags": sum(1 for emoji in emojis if not emoji["tags"]),
        "emojis_with_skin_variants": sum(1 for emoji in emojis if emoji["variants"]),
        "total_skin_variants": sum(len(emoji["variants"]) for emoji in emojis),
        "unique_tags": len(set(all_tags)),
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    output = OUT_DIR / "emojis.json"
    output.write_text(
        json.dumps(
            {"source": meta, "stats": stats, "emojis": emojis},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"wrote {output} ({output.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
