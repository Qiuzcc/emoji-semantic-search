import warnings

# jieba uses regex escapes that trigger SyntaxWarning on Python 3.12+.
warnings.filterwarnings("ignore", category=SyntaxWarning, module="jieba")

import jieba

STOPWORDS = {
    "的",
    "了",
    "和",
    "与",
    "及",
    "或",
    "是",
    "在",
    "有",
    "我",
    "你",
    "他",
    "她",
    "它",
    "这",
    "那",
    "一个",
    "一种",
    "可以",
    "用于",
    "表示",
    "表达",
    "常",
    "常用",
    "中",
    "适合",
    "以及",
    "等",
    "让",
    "被",
    "把",
    "对",
    "为",
    "也",
    "都",
    "就",
    "很",
    "更",
    "非常",
    "比较",
    "并",
    "而",
    "但",
    "如果",
    "因为",
    "所以",
}


def build_index_text(emoji: dict) -> str:
    parts = [
        emoji.get("label", ""),
        " ".join(emoji.get("tags", [])),
        " ".join(emoji.get("extra_keywords", [])),
        emoji.get("description", ""),
    ]
    return " ".join(part.strip() for part in parts if part and part.strip())


def tokenize(text: str) -> list[str]:
    tokens = []
    for token in jieba.cut(text.lower()):
        token = token.strip()
        if not token or token in STOPWORDS:
            continue
        if not any(char.isalnum() for char in token):
            continue
        tokens.append(token)
    return tokens
