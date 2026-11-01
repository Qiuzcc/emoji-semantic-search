#!/usr/bin/env python3
"""Generate extra Chinese search keywords for emoji via DeepSeek.

The generated text is written back to data/processed/emojis.json; usage of
the output is subject to the DeepSeek platform terms, see docs/DATA_SOURCES.md.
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

SYSTEM_PROMPT = "你是 emoji 检索词标注助手，负责补充 emoji 的搜索触发词。"

USER_PROMPT = """请为下列 emoji 补充 5-10 个中文检索词。每个 emoji 给定 label、tags、description 和 group。

要求：
1. 补充词应覆盖：常见使用场景、同义说法、口语/网络用语，以及软件界面中的功能含义（如 加载中、等待、搜索、设置、删除、刷新、确认、取消、警告、成功、失败 等）。
2. 不要与已有 tags 重复，不要输出 emoji 字符。
3. 每个 emoji 输出 5-10 个词或短语，每个 2-6 个字。
4. 返回 JSON 对象，键为 hexcode，值为字符串数组。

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
                "description": item.get("description", ""),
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
                temperature=0.4,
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
    data.setdefault("stats", {})["keywords_generated"] = sum(
        1 for emoji in emojis if emoji.get("extra_keywords")
    )
    tmp = DATA_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False,
                   indent=2), encoding="utf-8")
    tmp.replace(DATA_PATH)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=3)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise SystemExit("DEEPSEEK_API_KEY is not set in .env")

    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    emojis = data["emojis"]
    pending_all = [
        emoji for emoji in emojis if not emoji.get("extra_keywords")]
    pending = pending_all[: args.limit] if args.limit else pending_all

    print(
        f"total={len(emojis)} with_keywords={len(emojis) - len(pending_all)} "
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

            for hexcode, keywords in result.items():
                emoji = by_hex.get(hexcode.upper())
                if not emoji or not isinstance(keywords, list):
                    continue
                cleaned = []
                for keyword in keywords:
                    keyword = str(keyword).strip()
                    if keyword and keyword not in cleaned:
                        cleaned.append(keyword)
                if cleaned:
                    emoji["extra_keywords"] = cleaned[:12]
                    done += 1

            save(data, emojis)
            elapsed = time.time() - started
            print(
                f"batch {index + 1}/{len(batches)} done, "
                f"generated={done}, failed={failed}, elapsed={elapsed:.0f}s"
            )

    save(data, emojis)
    missing = sum(1 for emoji in emojis if not emoji.get("extra_keywords"))
    print(
        f"finished: generated={len(emojis) - missing}, still_missing={missing}")


if __name__ == "__main__":
    main()
