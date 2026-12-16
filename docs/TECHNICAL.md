# 技术文档

本文档描述系统的数据管线、检索算法、索引结构、量化方案与部署方式。使用指南见 [README](../README.md)。

## 1. 系统架构

```text
离线阶段
  Emojibase ──▶ 原始 JSON ──▶ 清洗 ──▶ 索引文本
                                          │
                            DeepSeek ─────┤ 描述 / 扩展关键词
                                          │
                        ┌─────────────────┴─────────────────┐
                        ▼                                   ▼
                  GTE 编码 (dense)                 jieba + BM25 (sparse)
                        └─────────────────┬─────────────────┘
                                          ▼
                                     Qdrant 集合

在线阶段
  浏览器 ──▶ FastAPI ──┬── dense 召回 (cosine)
                       └── sparse 召回 (BM25 权重)
                                │
                                ▼
                           RRF 融合 ──▶ Top-K 结果
```

- 服务端：FastAPI + Uvicorn
- 向量库：Qdrant（开发用本地模式，部署用服务模式）
- 前端：原生 HTML / CSS / JavaScript，无构建步骤
- 编码后端：torch（开发）或 ONNX Runtime（生产，INT8）

## 2. 数据管线

### 2.1 数据获取

`scripts/fetch_data.py` 从 npm registry 查询 Emojibase 最新版本，再从 jsDelivr（失败时回退 unpkg）下载 `zh/compact.json`，保存到 `data/raw/`。

原始数据规模：1958 条记录。字段包括 `hexcode`、`label`、`unicode`、`group`、`order`、`tags`、`emoticon`、`skins`。

数据来源与许可：Emojibase 18.0.0（MIT），其中中文 `label` 与 `tags` 来自 Unicode CLDR（Unicode License V3）；向量模型 gte-base-zh 为 MIT。分发数据、索引或镜像时需保留版权与许可声明，详见 [DATA_SOURCES.md](DATA_SOURCES.md)。

### 2.2 清洗规则

`scripts/prepare_data.py` 将原始记录标准化为 `data/processed/emojis.json`：

| 规则                 | 说明                                                           |
| -------------------- | -------------------------------------------------------------- |
| `unicode` → `emoji`  | Emojibase compact 格式使用 `unicode` 字段                      |
| 排除 `group is None` | 26 个区域指示符组件（`1F1E6`–`1F1FF`）无法独立展示             |
| 排除 `group == 2`    | 9 个组件类 emoji（如肤色、发色组件）                           |
| 读取嵌套 `skins`     | 生成 `variants` 列表，共 332 个 emoji 带变体，合计 2040 个变体 |

清洗后得到 **1923 个可搜索 emoji**，全部带有标签和描述。

脚本可重复执行：按 `hexcode` 保留已有的 `description` 与 `extra_keywords`，不会覆盖已生成内容。

### 2.3 LLM 增强

`scripts/generate_descriptions.py` 为每个 emoji 生成约 30–80 字的中文描述，覆盖外观、情绪、使用场景以及标签之外的语义。

`scripts/generate_keywords.py` 生成 5–10 个扩展搜索词，重点补充界面/功能类说法（加载中、等待、搜索、设置、删除、刷新、确认、取消、警告、成功、失败等）。

两个脚本的共同行为：

- 通过 `.env` 读取 `DEEPSEEK_API_KEY`，调用 OpenAI 兼容的 Chat Completions 接口，`response_format` 为 `json_object`
- 默认 `batch_size=20`、`concurrency=3`、`temperature=0.3`
- 每批完成后原子写回（`.json.tmp` + `replace`），中断不会损坏数据
- 已生成的内容会跳过，可安全断点续跑
- 失败重试 3 次，退避时间 `2^attempt` 秒

### 2.4 索引文本

`app/text.py` 中的 `build_index_text` 将以下字段用空格拼接：

```text
label + tags + extra_keywords + description
```

分词使用 jieba，并过滤停用词（的、了、和、用于、表示……）以及不含字母数字的 token。停用词表包含单字「中」，避免「加载中」「中国」被拆出噪声 token。

## 3. 稠密检索

- 模型：`thenlper/gte-base-zh`
- 维度：768
- 池化：CLS pooling（模型自带 `1_Pooling/config.json` 中 `pooling_mode_cls_token=true`）
- 归一化：L2 归一化，Qdrant 距离使用 cosine
- 最大长度：ONNX 推理固定 padding 到 128，便于固定图与批处理

编码器抽象位于 `app/encoder.py`，通过 `ENCODER_BACKEND` 选择：

- `torch`：`app/dense_encoder.py`，使用 sentence-transformers
- `onnx`：`app/onnx_encoder.py`，使用 onnxruntime，手动执行 CLS 池化与归一化

## 4. 稀疏检索（BM25）

不使用 Qdrant 内置的 IDF modifier，而是在建库时把 BM25 权重直接写入稀疏向量，查询时点积即得分。

BM25 参数：`k1 = 1.5`，`b = 0.75`。

文档侧权重：

```text
idf(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
weight(t, d) = idf(t) * tf(t,d) * (k1 + 1) / (tf(t,d) + k1 * (1 - b + b * |d| / avgdl))
```

查询侧权重固定为 `1.0`，同一 token 去重。

词表、IDF 参数与 `avgdl` 在建库时写入 `data/processed/vocab.json`：

- 词表大小：11419
- 平均文档长度：35.307
- 文档数：1923

## 5. 融合与排序

采用 Reciprocal Rank Fusion（RRF）：

```text
score(d) = Σ  weight_route / (k + rank_route(d))
```

参数：

| 参数                     | 值            |
| ------------------------ | ------------- |
| `RRF_K`                  | 8             |
| 稠密权重                 | 1.0           |
| 稀疏权重                 | 1.0           |
| 每路候选数 `CANDIDATE_K` | 50            |
| API 默认返回             | 20（最大 50） |
| 前端请求                 | 24            |

RRF 的 `k` 选 8 而不是常见的 60：在只有约 2000 个文档、双路召回规模相近的情况下，较小的 `k` 能让单路第一名保持更强优势，实测 20 条中文查询 hit@5 达到 20/20。

融合实现见 `app/retrieval.py` 的 `rrf_fuse`。

## 6. 索引结构

Qdrant 集合 `emoji` 使用命名向量：

| 名称     | 类型   | 配置             |
| -------- | ------ | ---------------- |
| `dense`  | dense  | 768 维，cosine   |
| `sparse` | sparse | 自定义 BM25 权重 |

点 ID 为数据中的序号（从 1 开始）。payload 字段：

```text
hexcode, emoji, label, tags, description,
group, group_name, emoticon, variants
```

建库时若集合已存在会先删除再重建，随后按 128 条一批写入（`wait=True`）。

## 7. 服务与 API

### 7.1 启动流程

`app/main.py` 的 lifespan：

1. 读取 `vocab.json`
2. 根据 `ENCODER_BACKEND` 加载编码器
3. 有 `QDRANT_URL` 时连接 Qdrant 服务，否则使用本地模式（`QDRANT_PATH`）
4. 构造 `EmojiSearch` 实例

### 7.2 接口

`GET /api/search`

| 参数    | 类型   | 约束       | 默认 |
| ------- | ------ | ---------- | ---- |
| `q`     | string | 1–100 字符 | 必填 |
| `limit` | int    | 1–50       | 20   |

响应：

```json
{
  "query": "加载中",
  "results": [
    {
      "emoji": "⏳",
      "label": "沙正往下流的沙漏",
      "hexcode": "23F3",
      "tags": ["沙", "沙漏", "等待"],
      "description": "……",
      "group": "旅行与地点",
      "variants": [],
      "score": 0.111111
    }
  ]
}
```

`score` 为 RRF 融合分数，不是余弦相似度。

`GET /api/health`

返回状态、集合名与文档数，可用于健康检查。

### 7.3 缓存策略

`app/main.py` 中的中间件统一设置：

- `/` 与 `/api/*`：`Cache-Control: no-store`
- `/static/*`：`Cache-Control: no-cache`，依赖 ETag 重新校验

前端静态资源 URL 带 `?v=` 版本号，避免旧页面与新脚本混用。

### 7.4 前端交互

`app/static/app.js`：

- 输入防抖 350 ms 自动搜索；回车与按钮走表单提交
- 每次搜索创建新的 `AbortController`，新请求会取消旧请求
- 15 秒超时，超时与网络错误分别给出提示
- 只有当前请求结束时才恢复按钮状态，避免旧请求干扰
- 空结果、失败、超时都会在结果区渲染可见提示块
- 结果使用 `textContent` 渲染，避免 XSS
- 首页由后端读取 `index.html` 并替换 `<!-- baidu-tongji -->` 占位符：仅在配置了合法的 `BAIDU_TONGJI_ID` 时注入百度统计脚本；前端通过 `window._hmt.push(["_trackEvent", ...])` 上报搜索、复制、外链点击事件，未启用统计时为空操作

## 8. ONNX 导出与 INT8 量化

### 8.1 导出

`scripts/export_onnx.py`：

1. 用 `AutoModel.from_pretrained(..., dtype=torch.float32)` 加载模型

   GTE 的 `config.json` 中 `torch_dtype` 为 `float16`，若直接加载会导出含 fp16 常量的图，动态量化后模型在加载时报 `INVALID_GRAPH`。因此必须显式指定 float32。

2. 包装模型只输出 `last_hidden_state`，输入为 `input_ids`、`attention_mask`、`token_type_ids`
3. 使用 legacy TorchScript exporter（`dynamo=False`），opset 17，动态 batch/sequence 轴
4. 保存 tokenizer 与 config 到模型目录

### 8.2 量化

```python
quantize_dynamic(
    fp32_path,
    int8_path,
    weight_type=QuantType.QUInt8,
    per_channel=True,
)
```

关键点：

- **必须使用 `per_channel=True`**。per-tensor 量化会把嵌入向量余弦相似度压到约 0.66；per-channel 下与 fp32 的相似度为 0.94–0.98。
- 使用 `QUInt8` 而非 `QInt8`，在 CPU 上精度略好。
- `reduce_range=True` 会显著劣化结果，不要开启。

量化结果：

| 指标                       | 数值      |
| -------------------------- | --------- |
| fp32 模型                  | 388.1 MB  |
| INT8 模型                  | 98.1 MB   |
| fp32 vs torch 余弦         | 约 1.000  |
| INT8 vs fp32 余弦          | 0.94–0.98 |
| 模型加载耗时（M 系列 Mac） | 约 0.14 s |

## 9. 部署

### 9.1 镜像

`deploy/Dockerfile`：

- 基础镜像 `python:3.12-slim`
- 运行时依赖使用 `requirements-onnx.txt`，不安装 torch
- 内置 `app/`、`scripts/`、`data/processed/emojis.json`、`vocab.json`、`index_meta.json`
- 内置 `models/gte-base-zh-int8/`（`.dockerignore` 排除 388 MB 的 fp32 模型）
- 环境变量 `ENCODER_BACKEND=onnx`、`HF_HUB_OFFLINE=1`
- 构建期可用 `--build-arg PIP_INDEX_URL=...` 指定 pip 镜像源

构建产物约 989 MB。

### 9.2 启动脚本

`deploy/entrypoint.sh`：

1. 轮询 `${QDRANT_URL}/healthz` 等待 Qdrant 就绪
2. 执行 `python scripts/build_index.py --backend onnx --if-empty --batch-size $BUILD_BATCH_SIZE`
3. 启动 `uvicorn`

`--if-empty` 只在集合点数与 `emojis.json` 条数一致时跳过，因此重启不会重复建库，而建库中断留下的残缺索引会自动重建。`--batch-size` 控制编码批次（compose 中默认 16），批次越小内存峰值越低。

### 9.3 Compose

| 服务     | 镜像                    | 端口      | 内存上限 |
| -------- | ----------------------- | --------- | -------- |
| `qdrant` | `qdrant/qdrant:v1.20.0` | 内部 6333 | 640 MB   |
| `api`    | 本地构建                | 80（容器内 8000） | 1024 MB  |

实测内存：api 约 365 MB，Qdrant 约 330 MB，合计约 700 MB，适合 2 核 2 GB 的机器。

### 9.4 部署脚本

`deploy/deploy.sh` 把本项目发布到任意可 SSH 访问的 Docker 主机，默认使用 `~/.ssh/config` 中的 `aliyun`：

```bash
./deploy/deploy.sh              # 同步 + 构建 + 启动 + 健康检查
./deploy/deploy.sh --reindex    # 强制重建向量索引
./deploy/deploy.sh --no-build   # 只同步并重启
./deploy/deploy.sh --dry-run    # 只打印远端命令
```

关键行为：

- 用 tar 管道同步 `app/ scripts/ deploy/ data/processed/ requirements-onnx.txt`，INT8 模型按 sha256 比对后按需传输
- 基础镜像缺失时依次尝试 `DOCKER_MIRRORS` 中的加速源，再回退 Docker Hub
- 数据指纹（`emojis.json`、`index_meta.json`、`model_int8.onnx`）变化时清空 Qdrant 卷重建索引，否则复用
- 构建完成后轮询 `/api/health`，再用 `/api/search` 冒烟校验，最后从本机验证公网可达

### 9.5 索引迁移注意事项

Qdrant 本地模式的存储目录与 Qdrant 服务端格式不兼容。因此部署时不挂载开发机的 `qdrant_storage/`，而是在容器启动时连接 Qdrant 服务重新建库。

## 10. 评测与性能

`scripts/evaluate.py` 内置 20 条中文查询，覆盖情绪、操作、物品、场景等类别，按标签/描述关键字判断是否命中。

当前结果：

| 后端      | hit@5 |
| --------- | ----- |
| torch     | 20/20 |
| ONNX INT8 | 20/20 |

本机（M 系列 Mac，CPU）实测：

| 指标                      | 数值    |
| ------------------------- | ------- |
| 单次搜索延迟 p50          | 29.4 ms |
| 单次搜索延迟 p95          | 32.0 ms |
| 建库耗时（1923 条，ONNX） | 约 37 s |

## 11. 已知限制

- 仅支持中文查询与中文数据。
- 否定语义处理较弱，例如「不开心」会命中含「开心」的结果。
- 通用图标可能被性别/肤色等变体排在后面，例如「跑步」。
- 现有评测集规模较小（20 条），hit@5 只能作为回归基线，不代表真实分布上的指标。
- 稀疏路依赖 jieba 分词；未登录词只能依赖稠密路召回。
