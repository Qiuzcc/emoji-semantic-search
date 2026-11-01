#!/usr/bin/env python3
"""Generate Chinese semantic descriptions for emoji via DeepSeek.

The generated text is written back to data/processed/emojis.json; usage of
the output is subject to the DeepSeek platform terms, see
docs/DATA_SOURCES.md.
"""

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "processed" / "emojis.json"

SYSTEM_PROMPT = "你是 emoji 语义标注助手，负责为 emoji 生成用于语义检索的中文描述。"

USER_PROMPT = """请为下列 emoji 生成中文语义描述。每个 emoji 给定 label（官方向名称）、tags（官方关键词）、group（分类）。

要求：
1. 每条描述 30-80 个汉字，1-2 句话。
2. 覆盖画面内容、传达的情绪或语气、常见使用场景，以及 label/tags 之外可能被搜索到的语义。
3. 不要逐字罗列 tags，不要输出 emoji 字符，不要编造画面中不存在的元素。
4. 返回一个 JSON 对象，键为输入的 hexcode，值为描述字符串。

输入：
{items}"""


def extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        text = text.rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in response")
    return json.loads(text[start: end + 1])


def request_batch(client: OpenAI, model: str, batch: list[dict]) -> dict:
    items = json.dumps(
        [
            {
                "hexcode": item["hexcode"],
                "label": item["label"],
                "tags": item["tags"],
                "group": item["group_name"],
            }
            for item in batch
        ],
        ensure_ascii=False,
    )
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": USER_PROMPT.format(
                        items=items)},
                ],
                response_format={"type": "json_object"},
                temperature=0.3,
                max_tokens=4096,
            )
            return extract_json(response.choices[0].message.content or "")
        except Exception as exc:  # noqa: BLE001 - retry transient API errors
            last_error = exc
            if attempt < 3:
                time.sleep(2**attempt)
    raise RuntimeError(
        f"batch failed after retries: {last_error}") from last_error


def save(data: dict, emojis: list[dict]) -> None:
    data["emojis"] = emojis
    data.setdefault("stats", {})["described"] = sum(
        1 for emoji in emojis if emoji.get("description")
    )
    tmp = DATA_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False,
                   indent=2), encoding="utf-8")
    tmp.replace(DATA_PATH)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0,
                        help="only process N entries")
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true",
                        help="print one batch prompt")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise SystemExit("DEEPSEEK_API_KEY is not set in .env")

    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    emojis = data["emojis"]
    pending_all = [emoji for emoji in emojis if not emoji.get("description")]
    pending = pending_all[: args.limit] if args.limit else pending_all

    print(
        f"total={len(emojis)} described={len(emojis) - len(pending_all)} "
        f"pending={len(pending)}"
    )
    if not pending:
        return

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    )
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

    batches = [
        pending[index: index + args.batch_size]
        for index in range(0, len(pending), args.batch_size)
    ]

    if args.dry_run:
        print(USER_PROMPT.format(items=json.dumps(
            [
                {
                    "hexcode": item["hexcode"],
                    "label": item["label"],
                    "tags": item["tags"],
                    "group": item["group_name"],
                }
                for item in batches[0]
            ],
            ensure_ascii=False,
        )))
        return

    by_hex = {emoji["hexcode"]: emoji for emoji in emojis}
    done = 0
    failed = 0
    started = time.time()

    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures = {
            executor.submit(request_batch, client, model, batch): index
            for index, batch in enumerate(batches)
        }
        for future in as_completed(futures):
            index = futures[future]
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001 - keep going on failed batches
                failed += len(batches[index])
                print(
                    f"batch {index + 1}/{len(batches)} failed: {exc}", file=sys.stderr)
                continue

            for hexcode, description in result.items():
                emoji = by_hex.get(hexcode.upper())
                if emoji and isinstance(description, str) and description.strip():
                    emoji["description"] = description.strip()
                    done += 1

            save(data, emojis)
            elapsed = time.time() - started
            print(
                f"batch {index + 1}/{len(batches)} done, "
                f"described={done}, failed={failed}, elapsed={elapsed:.0f}s"
            )

    save(data, emojis)
    missing = sum(1 for emoji in emojis if not emoji.get("description"))
    print(
        f"finished: described={len(emojis) - missing}, still_missing={missing}")


if __name__ == "__main__":
    main()
