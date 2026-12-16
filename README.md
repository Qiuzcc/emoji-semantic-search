# Emoji 语义搜索

**用自然语言描述你想表达的意思，找到更贴切的 emoji。** 体验链接：http://emoji.timegogo.top

![](https://qiuzcc-typora-images.oss-cn-shenzhen.aliyuncs.com/images/20261101211811809.gif)

例如输入「尴尬但保持微笑」「加载中」「庆祝一下」，返回一组语义相关的 emoji，支持点击复制，也支持选择肤色等变体。

- 面向中文场景，覆盖 1923 个可搜索 emoji
- 语义召回 + 关键词召回双路融合，既能理解自然语言，也能命中精确词
- 每个 emoji 配有中文描述和扩展搜索词，界面/功能类说法也能搜到（如「删除」「搜索」「加载中」）
- 提供网页界面和 HTTP API
- 生产环境使用 INT8 量化模型，资源占用低

## 快速开始

### 方式一：Docker Compose（推荐）

前置条件：

- 已安装 Docker 与 Docker Compose
- 已生成 ONNX 模型目录 `models/gte-base-zh-int8/`（见下方“生成 ONNX 模型”）

启动：

```bash
cd deploy
docker compose up -d --build
```

打开 <http://localhost:8000>。

首次启动会自动把 1923 个 emoji 写入 Qdrant，之后再重启会直接复用已有索引。

停止与查看日志：

```bash
cd deploy
docker compose logs -f api
docker compose down
```

### 方式二：本地开发

前置条件：Python 3.12（推荐使用 [uv](https://docs.astral.sh/uv/)）。

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt

cp .env.example .env
# 如需重新生成描述/关键词，在 .env 中填入 DEEPSEEK_API_KEY

# 首次使用：准备数据并建索引
python scripts/fetch_data.py
python scripts/prepare_data.py
python scripts/generate_descriptions.py
python scripts/generate_keywords.py
python scripts/build_index.py

# 启动服务
uvicorn app.main:app --reload
```

打开 <http://127.0.0.1:8000>。

本地默认使用 torch 后端；如果已有量化模型（需安装 `requirements-export.txt` 中的 onnxruntime），也可以：

```bash
ENCODER_BACKEND=onnx python scripts/build_index.py
ENCODER_BACKEND=onnx uvicorn app.main:app --reload
```

> 建索引和搜索必须使用同一种后端，否则向量空间会不一致。

### 本地访问地址

本地开发时，前端页面和后端 API 由同一个 Uvicorn 进程提供，不需要单独启动前端服务：

| 用途                | 地址                                      |
| ------------------- | ----------------------------------------- |
| 前端页面            | <http://127.0.0.1:8000/>                  |
| 搜索接口            | <http://127.0.0.1:8000/api/search?q=咖啡> |
| 健康检查            | <http://127.0.0.1:8000/api/health>        |
| 接口文档（Swagger） | <http://127.0.0.1:8000/docs>              |

前端请求使用相对路径 `/api/search`，与页面同源，因此访问地址换成本机 IP 或域名时无需额外配置。若启动时指定了 `--host 0.0.0.0`（或在 Docker 中访问），把 `127.0.0.1` 换成本机/服务器 IP 即可，端口仍为 8000。

### 生成 ONNX 模型（部署前）

部署镜像内置 INT8 模型，因此需要先生成模型目录：

```bash
uv pip install -r requirements.txt -r requirements-export.txt
python scripts/export_onnx.py
```

输出 `models/gte-base-zh-int8/model.onnx`（fp32）和 `model_int8.onnx`（INT8，约 98 MB）。该目录已在 `.gitignore` 中，不会提交到仓库。

### 部署到远端服务器

`deploy/deploy.sh` 把项目发布到任意可 SSH 访问的 Docker 主机，默认使用 `~/.ssh/config` 中的 `aliyun`：

```bash
./deploy/deploy.sh              # 同步 + 构建 + 启动 + 健康检查
./deploy/deploy.sh --reindex    # 数据没变也强制重建向量索引
./deploy/deploy.sh --no-build   # 只同步并重启，复用已有镜像
./deploy/deploy.sh --dry-run    # 只打印远端命令
```

脚本会用 tar 管道同步代码与数据（INT8 模型按 sha256 比对，未变化时跳过传输），基础镜像缺失时自动走镜像加速源，数据指纹变化时清空 Qdrant 卷重建索引，最后轮询 `/api/health` 并做一次搜索冒烟检查。

可用环境变量覆盖默认值：

| 变量                    | 默认值                                    | 说明                 |
| ----------------------- | ----------------------------------------- | -------------------- |
| `DEPLOY_HOST`           | `aliyun`                                  | SSH 主机别名         |
| `DEPLOY_REMOTE_DIR`     | `/opt/emoji-semantic-search2`             | 远端部署目录         |
| `DEPLOY_PORT`           | `8000`                                    | 对外端口             |
| `DEPLOY_HEALTH_TIMEOUT` | `900`                                     | 健康检查超时（秒）   |
| `PIP_INDEX_URL`         | 阿里云 PyPI                               | 构建期 pip 源        |
| `DOCKER_MIRRORS`        | `docker.1panel.live,docker.m.daocloud.io` | 镜像加速源，逗号分隔 |

> 低配 ECS（2 核 1.6 GB）首次建库约需 10 分钟；建库批次由 `deploy/docker-compose.yml` 的 `BUILD_BATCH_SIZE`（默认 16）控制，调大更快但更吃内存。

## 使用说明

- **搜索**：输入关键词或一句话，停顿约 350 ms 自动搜索，也可以按回车或点击「搜索」。
- **复制**：点击结果卡片复制主 emoji；卡片内的变体 emoji 可单独点击复制。
- **结果为空或失败**：结果区会显示明确提示；请求超过 15 秒会提示超时，不会一直卡住。

## 配置

本地运行与数据脚本通过 `.env` 读取配置（Docker 部署的环境变量在 `deploy/docker-compose.yml` 中设置），参考 `.env.example`：

| 变量                | 默认值                     | 说明                                       |
| ------------------- | -------------------------- | ------------------------------------------ |
| `DEEPSEEK_API_KEY`  | 空                         | 仅重新生成描述/关键词时需要                |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | DeepSeek API 地址                          |
| `DEEPSEEK_MODEL`    | `deepseek-chat`            | 使用的模型                                 |
| `ENCODER_BACKEND`   | `torch`                    | `torch` 或 `onnx`；容器内固定为 `onnx`     |
| `ONNX_MODEL_DIR`    | `models/gte-base-zh-int8`  | 量化模型目录                               |
| `QDRANT_URL`        | 空                         | 设置后使用 Qdrant 服务；留空则使用本地存储 |
| `QDRANT_PATH`       | `qdrant_storage`           | 本地模式存储目录                           |
| `COLLECTION_NAME`   | `emoji`                    | Qdrant 集合名                              |
| `BUILD_BATCH_SIZE`  | `16`（容器内）             | 建库编码批次，越小内存峰值越低             |
| `BAIDU_TONGJI_ID`   | 空                         | 百度统计站点 ID；留空则不加载统计脚本      |

### 埋点统计（百度统计）

设置环境变量 `BAIDU_TONGJI_ID` 为百度统计对应的站点 ID（`hm.js?` 后面的字符串）后，首页会注入百度统计脚本；留空时完全不加载。Docker 部署时在远端 `deploy/.env` 写入 `BAIDU_TONGJI_ID=...` 或在部署环境导出该变量即可。

除 PV/UV 外，前端还会上报以下自定义事件（类别 / 动作 / 标签）：

| 类别       | 动作      | 标签         | 说明                       |
| ---------- | --------- | ------------ | -------------------------- |
| `search`   | `hit`     | 搜索词       | 有结果，事件值 = 结果数量  |
| `search`   | `empty`   | 搜索词       | 无结果                     |
| `search`   | `timeout` | 搜索词       | 请求超时                   |
| `search`   | `error`   | 搜索词       | 请求失败                   |
| `copy`     | `card`    | emoji 与名称 | 复制主 emoji               |
| `copy`     | `variant` | emoji 与名称 | 复制肤色等变体             |
| `outbound` | `click`   | 目标链接     | 点击页脚外部链接           |

## 常用命令

```bash
# 重新构建索引（torch / onnx）
python scripts/build_index.py --backend torch
python scripts/build_index.py --backend onnx

# 索引已存在时跳过（部署启动脚本使用）
python scripts/build_index.py --backend onnx --if-empty

# 检索质量评测（20 条中文查询，输出 hit@N）
python scripts/evaluate.py --backend onnx --limit 5

# 编码器延迟基准（fp32 vs INT8，可指定线程数与 padding 长度）
python scripts/bench_onnx.py --threads 1,2 --max-length 16,128
```

数据管线脚本：

| 脚本                               | 作用                         |
| ---------------------------------- | ---------------------------- |
| `scripts/fetch_data.py`            | 下载 Emojibase 中文数据      |
| `scripts/prepare_data.py`          | 清洗、补全字段并生成变体信息 |
| `scripts/generate_descriptions.py` | 调用 DeepSeek 生成中文描述   |
| `scripts/generate_keywords.py`     | 调用 DeepSeek 生成扩展搜索词 |
| `scripts/build_index.py`           | 构建 Qdrant 稠密 + 稀疏索引  |
| `scripts/evaluate.py`              | 小规模检索评测               |
| `scripts/export_onnx.py`           | 导出并量化 ONNX 模型         |
| `scripts/bench_onnx.py`            | fp32 / INT8 编码器延迟基准   |

描述与关键词生成脚本支持 `--limit`、`--batch-size`、`--concurrency`，已存在的内容会跳过，可安全重复执行。

## 项目结构

```text
app/                  服务代码与前端静态页面
  static/             原生 HTML / CSS / JS 页面
scripts/              数据获取、清洗、生成、建库、评测、模型导出
deploy/               Dockerfile、docker-compose.yml、启动脚本
data/raw/             原始数据（不提交）
data/processed/       清洗结果、词表、索引元信息（不提交）
models/               ONNX 模型目录（不提交）
qdrant_storage/       本地 Qdrant 存储（不提交）
```

## 数据与模型

| 数据 / 模型      | 来源                                                                | 版本                 | 许可                     | 用途                             |
| ---------------- | ------------------------------------------------------------------- | -------------------- | ------------------------ | -------------------------------- |
| Emoji 数据集     | [Emojibase](https://emojibase.dev/)（npm 包 `emojibase-data`）      | 18.0.0，`zh/compact` | MIT                      | label、tags、group、skins 等字段 |
| 中文名称与关键词 | Unicode [CLDR](https://cldr.unicode.org/) 注释（经 Emojibase 分发） | 随数据包版本         | Unicode License V3       | `label` 与 `tags` 的原始来源     |
| 向量模型         | [thenlper/gte-base-zh](https://huggingface.co/thenlper/gte-base-zh) | `gte-base-zh`        | MIT                      | 中文向量编码，导出后做 INT8 量化 |
| 中文分词         | [jieba](https://github.com/fxsjy/jieba)                             | >= 0.42              | MIT                      | 稀疏检索 BM25 分词               |
| 描述与关键词     | [DeepSeek](https://www.deepseek.com/) API 生成                      | `DEEPSEEK_MODEL`     | 受 DeepSeek 平台条款约束 | 语义描述与扩展搜索词             |

Emojibase（MIT）与 Unicode CLDR（Unicode License V3）都要求分发时保留版权声明与许可原文，完整的来源说明、许可原文与署名位置见 [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)。

## 常见问题

**Docker 构建时拉取基础镜像超时**

为 Docker 配置镜像加速，或先从可用镜像源拉取并打标签：

```bash
docker pull docker.m.daocloud.io/library/python:3.12-slim
docker tag docker.m.daocloud.io/library/python:3.12-slim python:3.12-slim
```

**页面打开后搜索没有反应**

先强制刷新（Cmd+Shift+R / Ctrl+F5）或关闭旧标签页，排除浏览器缓存了旧版脚本的情况。

**点击卡片复制失败**

浏览器的剪贴板 API（`navigator.clipboard`）只在 HTTPS 或 localhost 这类安全上下文下可用。通过 `http://服务器IP:8000` 或明文域名访问时，页面会自动降级到 `execCommand("copy")` 兜底，正常情况下仍能复制；如果浏览器已经移除该接口导致仍提示失败，建议给域名配上 HTTPS，或手动选择文本复制。

**首次启动比较慢**

容器第一次启动需要把 1923 个 emoji 编码并写入 Qdrant，通常一两分钟；之后重启会跳过建库。

## 技术文档

架构、算法、索引结构、量化与部署细节见 [docs/TECHNICAL.md](docs/TECHNICAL.md)。

## 许可证

本项目以 [MIT 许可证](LICENSE) 开源。项目内使用的第三方 Emoji 数据、模型与分词库遵循各自的许可（Emojibase、CLDR、gte-base-zh、jieba 等），来源与许可原文见上方「数据与模型」一节及 [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)。
