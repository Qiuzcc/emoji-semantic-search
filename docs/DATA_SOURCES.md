# 数据来源与第三方许可

本项目使用的 Emoji 数据来自 Emojibase（MIT），其中的中文名称与关键词又源自 Unicode CLDR；向量模型 gte-base-zh 同样是 MIT 许可。这两类许可都要求在分发数据、模型或其衍生数据时保留版权声明与许可原文，因此集中记录在本文件。本文档就是本项目对上游数据的署名位置。

## 1. 清单

| 外部数据 / 模型        | 来源                                                                                           | 版本                     | 许可                                                      | 在本项目中的用途                                                                                                     |
| ---------------------- | ---------------------------------------------------------------------------------------------- | ------------------------ | --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| Emoji 数据集           | [Emojibase](https://emojibase.dev/)（npm 包 `emojibase-data`，作者 Miles Johnson）             | 18.0.0，`zh/compact`     | MIT                                                       | `data/raw/emojibase-zh-compact.json` 的 `hexcode`、`label`、`unicode`、`group`、`order`、`tags`、`emoticon`、`skins` |
| Emoji 中文名称与关键词 | Unicode [CLDR](https://cldr.unicode.org/) 注释数据（经 Emojibase 打包分发）                    | 随数据包版本             | [Unicode License V3](https://www.unicode.org/license.txt) | `label` 与 `tags` 的原始来源，即 CLDR 的中文注释                                                                     |
| 中文向量模型           | [thenlper/gte-base-zh](https://huggingface.co/thenlper/gte-base-zh)（阿里巴巴达摩院 GTE 系列） | `gte-base-zh`            | MIT                                                       | 由 `scripts/export_onnx.py` 导出并动态量化为 INT8，作为稠密检索编码器                                                |
| 中文分词               | [jieba](https://github.com/fxsjy/jieba)                                                        | >= 0.42                  | MIT                                                       | 稀疏检索 BM25 的分词                                                                                                 |
| 描述与扩展关键词       | DeepSeek API 生成                                                                              | 由 `DEEPSEEK_MODEL` 指定 | 受 DeepSeek 平台服务条款约束                              | 不是第三方数据集，由本项目调用接口生成后写入 `data/processed/emojis.json`                                            |

补充说明：

- `data/raw/`、`data/processed/`、`models/` 均在 `.gitignore` 中，不在仓库里分发；但 Docker 镜像包含由这些数据派生的 Qdrant 索引与 ONNX 模型，因此仍需保留本声明。
- Emoji 字符本身属于 Unicode 标准字符，使用字符不需要额外授权。
- 本项目不对上述数据主张任何所有权，仅做清洗、补全与向量化。

## 2. 署名出现在哪些地方

| 位置                                                                                                             | 内容                                                                                            |
| ---------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| `README.md`「数据与模型」                                                                                        | 数据与模型来源、版本、许可表格，并指向本文件                                                    |
| 页面底部                                                                                                         | Emojibase / Unicode CLDR / gte-base-zh 的一行署名与链接                                         |
| `scripts/fetch_data.py`、`prepare_data.py`、`export_onnx.py`、`generate_descriptions.py`、`generate_keywords.py` | docstring 中标注上游来源与许可                                                                  |
| `docs/TECHNICAL.md`「数据获取」                                                                                  | 说明数据来源，并指向本文件                                                                      |
| Docker 镜像 `/app/DATA_SOURCES.md`                                                                               | 镜像内随附本文件（`deploy/Dockerfile` 拷入，`deploy/deploy.sh` 同步时带上），保证分发物自带声明 |

## 3. 许可原文

### 3.1 Emojibase（MIT）

覆盖：npm 包 `emojibase-data` 及其衍生的 `data/raw/`、`data/processed/` 数据。

```text
MIT License

Copyright (c) 2017-2019 Miles Johnson

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### 3.2 Unicode License V3

覆盖：Emojibase 数据中来自 Unicode CLDR 的中文 `label` 与 `tags` 注释，以及由它们派生的描述、关键词与向量索引。

```text
UNICODE LICENSE V3

COPYRIGHT AND PERMISSION NOTICE

Copyright © 1991-2026 Unicode, Inc.

NOTICE TO USER: Carefully read the following legal agreement. BY
DOWNLOADING, INSTALLING, COPYING OR OTHERWISE USING DATA FILES, AND/OR
SOFTWARE, YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND BY, ALL OF THE
TERMS AND CONDITIONS OF THIS AGREEMENT. IF YOU DO NOT AGREE, DO NOT
DOWNLOAD, INSTALL, COPY, DISTRIBUTE OR USE THE DATA FILES OR SOFTWARE.

Permission is hereby granted, free of charge, to any person obtaining a
copy of data files and any associated documentation (the "Data Files") or
software and any associated documentation (the "Software") to deal in the
Data Files or Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, and/or sell
copies of the Data Files or Software, and to permit persons to whom the
Data Files or Software are furnished to do so, provided that either (a)
this copyright and permission notice appear with all copies of the Data
Files or Software, or (b) this copyright and permission notice appear in
associated Documentation.

THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF
THIRD PARTY RIGHTS.

IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS NOTICE
BE LIABLE FOR ANY CLAIM, OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL DAMAGES,
OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS,
WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THE DATA
FILES OR SOFTWARE.

Except as contained in this notice, the name of a copyright holder shall
not be used in advertising or otherwise to promote the sale, use or other
dealings in these Data Files or Software without prior written
authorization of the copyright holder.
```

### 3.3 gte-base-zh（MIT）

覆盖：`models/gte-base-zh-int8/` 中的 ONNX 模型（含 INT8 量化产物）及其在镜像中的分发。

上游模型卡标注 `license: mit`，版权归阿里巴巴达摩院 GTE 团队（Hugging Face 仓库 `thenlper/gte-base-zh`）。本项目只是导出与量化，未改动权重语义；分发模型文件时请保留上游的许可声明。

```text
MIT License

Copyright (c) gte-base-zh 作者（阿里巴巴达摩院 GTE 团队）

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 4. 二次分发与更新

- 若要把本项目的数据、索引或模型单独分发（例如发布数据包、上传镜像），需要同时带上本文件或等价的版权与许可声明。
- 商用前请自行确认 DeepSeek 平台条款对生成内容的授权范围；本项目只用它生成描述与关键词，未复制其他受版权保护的语料。
- 升级数据或模型时（例如换 Emojibase 大版本、换编码模型），同步更新第 1 节的版本与 `data/raw/meta.json` 中的记录。
