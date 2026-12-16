#!/usr/bin/env bash
# 把本项目部署到远端 Docker 主机（默认使用 ~/.ssh/config 中的 aliyun 主机）。
#
# 做的事：同步代码与资产 -> 预置基础镜像 -> 构建镜像 -> 启动 Compose -> 健康检查。
# 数据指纹（emojis.json / index_meta.json / model_int8.onnx）变化时会清空向量卷，
# 由 entrypoint 在新容器里重建索引，保证索引与数据、模型版本一致。
#
# 常用：
#   ./deploy/deploy.sh                  # 同步 + 构建 + 启动 + 校验
#   ./deploy/deploy.sh --reindex        # 数据没变也强制重建索引
#   ./deploy/deploy.sh --no-build       # 只同步并重启，复用已有镜像
#   ./deploy/deploy.sh --dry-run        # 只打印将执行的远端命令
#
# 可用环境变量覆盖默认值：DEPLOY_HOST、DEPLOY_REMOTE_DIR、DEPLOY_PORT、
# DEPLOY_HEALTH_TIMEOUT、PIP_INDEX_URL、DOCKER_MIRRORS。

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

HOST="${DEPLOY_HOST:-aliyun}"
REMOTE_DIR="${DEPLOY_REMOTE_DIR:-/opt/emoji-semantic-search2}"
PORT="${DEPLOY_PORT:-80}"
HEALTH_TIMEOUT="${DEPLOY_HEALTH_TIMEOUT:-900}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}"
DOCKER_MIRRORS="${DOCKER_MIRRORS:-docker.1panel.live,docker.m.daocloud.io}"

SSH_OPTS=(-T -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15)

DO_REINDEX=0
FORCE_REBUILD=0
SKIP_BUILD=0
DRY_RUN=0
NEED_REINDEX=0
HEALTH_BODY=""

if [ -t 1 ]; then
  C_INFO=$'\033[36m'; C_WARN=$'\033[33m'; C_ERR=$'\033[31m'; C_OK=$'\033[32m'; C_OFF=$'\033[0m'
else
  C_INFO=""; C_WARN=""; C_ERR=""; C_OK=""; C_OFF=""
fi

log()  { printf '%s==>%s %s\n' "$C_INFO" "$C_OFF" "$*"; }
ok()   { printf '%s[ok]%s %s\n' "$C_OK" "$C_OFF" "$*"; }
warn() { printf '%s[warn]%s %s\n' "$C_WARN" "$C_OFF" "$*" >&2; }
die()  { printf '%s[error]%s %s\n' "$C_ERR" "$C_OFF" "$*" >&2; exit 1; }

public_url() {
  if [ "$PORT" = 80 ]; then printf 'http://%s' "$1"; else printf 'http://%s:%s' "$1" "$PORT"; fi
}

usage() {
  awk 'NR > 1 && /^set -euo/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"
  cat <<'EOF'

参数：
  -H, --host NAME         SSH 主机别名（默认 aliyun）
  -r, --remote-dir PATH   远端部署目录（默认 /opt/emoji-semantic-search2）
  -p, --port PORT         对外及健康检查端口（默认 80）
      --reindex           忽略指纹，强制重建向量索引
      --no-cache          构建时不使用 Docker 层缓存
      --no-build          跳过镜像构建，仅同步并重启
      --dry-run           只打印远端命令，不执行
  -h, --help              显示帮助
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    -H|--host) HOST="$2"; shift 2 ;;
    -r|--remote-dir) REMOTE_DIR="$2"; shift 2 ;;
    -p|--port) PORT="$2"; shift 2 ;;
    --reindex) DO_REINDEX=1; shift ;;
    --no-cache) FORCE_REBUILD=1; shift ;;
    --no-build) SKIP_BUILD=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "未知参数：$1（--help 查看用法）" ;;
  esac
done

case "$REMOTE_DIR" in
  /?*) ;;
  *) die "远端目录必须是绝对路径：$REMOTE_DIR" ;;
esac

# 远端执行一条命令；dry-run 时只打印。
remote() {
  if [ "$DRY_RUN" = 1 ]; then
    printf '[dry-run] ssh %s %s\n' "$HOST" "$1"
    return 0
  fi
  ssh "${SSH_OPTS[@]}" "$HOST" "$1"
}

hash_stream() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum | awk '{print $1}'
  else
    openssl dgst -sha256 | awk '{print $NF}'
  fi
}

file_sha() { hash_stream < "$1"; }

check_local() {
  local missing=0 f
  for f in app/main.py deploy/Dockerfile deploy/docker-compose.yml deploy/entrypoint.sh \
           data/processed/emojis.json data/processed/vocab.json data/processed/index_meta.json \
           models/gte-base-zh-int8/config.json models/gte-base-zh-int8/tokenizer.json \
           models/gte-base-zh-int8/model_int8.onnx; do
    [ -f "$ROOT_DIR/$f" ] || { warn "缺少 $f"; missing=1; }
  done
  [ "$missing" -eq 0 ] || die "本地资产不全：请先按 README 准备 data/processed 与 ONNX 模型"
  command -v ssh >/dev/null 2>&1 || die "本机缺少 ssh"
  command -v tar >/dev/null 2>&1 || die "本机缺少 tar"
}

check_remote() {
  log "检查远端环境（${HOST}）"
  ssh "${SSH_OPTS[@]}" "$HOST" "true" >/dev/null 2>&1 \
    || die "无法通过 ssh 连接 ${HOST}，请检查 ~/.ssh/config 与密钥"
  remote "command -v docker >/dev/null" || die "远端未安装 docker"
  remote "docker compose version >/dev/null" || die "远端缺少 docker compose 插件"
  remote "mkdir -p '$REMOTE_DIR'"

  local avail
  avail=$(remote "df -Pk '$REMOTE_DIR' | awk 'NR==2 {print \$4}'")
  if [ -n "$avail" ] && [ "$avail" -lt 4194304 ] 2>/dev/null; then
    warn "远端剩余磁盘不足 4 GB（$((avail / 1024)) MB），构建可能失败"
  fi
}

read_state() {
  [ "$DRY_RUN" = 1 ] && { printf ''; return 0; }
  remote "cat '$REMOTE_DIR/.deploy/data.sha256' 2>/dev/null" || true
}

write_state() {
  remote "mkdir -p '$REMOTE_DIR/.deploy' && printf '%s\n' '$1' > '$REMOTE_DIR/.deploy/data.sha256'"
}

sync_code() {
  log "同步代码与数据 -> $HOST:$REMOTE_DIR"
  if [ "$DRY_RUN" = 1 ]; then
    printf '[dry-run] tar czf - app scripts deploy docs/DATA_SOURCES.md data/processed requirements-onnx.txt models/{config,tokenizer}* | ssh %s tar xzf - -C %s\n' "$HOST" "$REMOTE_DIR"
    return 0
  fi
  COPYFILE_DISABLE=1 tar czf - -C "$ROOT_DIR" \
      --exclude='__pycache__' --exclude='*.pyc' --exclude='.DS_Store' \
      app scripts deploy docs/DATA_SOURCES.md data/processed requirements-onnx.txt \
      models/gte-base-zh-int8/config.json \
      models/gte-base-zh-int8/tokenizer.json \
      models/gte-base-zh-int8/tokenizer_config.json \
    | ssh "${SSH_OPTS[@]}" "$HOST" "mkdir -p '$REMOTE_DIR' && tar xzf - -C '$REMOTE_DIR'"
  ok "代码与数据已同步"
}

sync_model() {
  local local_sha remote_sha
  local_sha=$(file_sha "$ROOT_DIR/models/gte-base-zh-int8/model_int8.onnx")
  if [ "$DRY_RUN" = 1 ]; then
    printf '[dry-run] 比对并传输 models/gte-base-zh-int8/model_int8.onnx\n'
    return 0
  fi
  remote_sha=$({ remote "sha256sum '$REMOTE_DIR/models/gte-base-zh-int8/model_int8.onnx' 2>/dev/null" || true; } | cut -d' ' -f1)
  if [ "$local_sha" = "$remote_sha" ]; then
    ok "INT8 模型未变化（${local_sha:0:12}），跳过传输"
    return 0
  fi
  log "传输 INT8 模型（约 98 MB），首次或模型更新时较慢"
  COPYFILE_DISABLE=1 tar czf - -C "$ROOT_DIR/models/gte-base-zh-int8" model_int8.onnx \
    | ssh "${SSH_OPTS[@]}" "$HOST" "mkdir -p '$REMOTE_DIR/models/gte-base-zh-int8' && tar xzf - -C '$REMOTE_DIR/models/gte-base-zh-int8'"
  ok "模型已同步"
}

pull_image() {
  local image="$1" normalized candidate prefix
  case "$image" in
    */*) normalized="$image" ;;
    *) normalized="library/$image" ;;
  esac

  if [ "$DRY_RUN" = 1 ]; then
    printf '[dry-run] 确保镜像存在（缺失时从 %s 拉取）：%s\n' "$DOCKER_MIRRORS" "$image"
    return 0
  fi

  if remote "docker image inspect '$image' >/dev/null 2>&1"; then
    ok "镜像已存在：$image"
    return 0
  fi

  local old_ifs="$IFS"
  IFS=','
  for prefix in $DOCKER_MIRRORS; do
    IFS="$old_ifs"
    candidate="$prefix/$normalized"
    log "拉取 $candidate"
    if remote "docker pull '$candidate' >/dev/null && docker tag '$candidate' '$image'"; then
      ok "镜像就绪：$image"
      return 0
    fi
    warn "镜像源 $prefix 不可用，尝试下一个"
    IFS=','
  done
  IFS="$old_ifs"

  warn "加速源均失败，直连 Docker Hub 拉取 $image"
  remote "docker pull '$image'"
}

base_images() {
  local qdrant_image python_image
  qdrant_image=$(awk '/^[[:space:]]+image:/ {print $2; exit}' "$ROOT_DIR/deploy/docker-compose.yml")
  python_image=$(awk '/^FROM / {print $2; exit}' "$ROOT_DIR/deploy/Dockerfile")
  [ -n "$qdrant_image" ] || die "无法从 docker-compose.yml 解析 qdrant 镜像"
  [ -n "$python_image" ] || die "无法从 Dockerfile 解析基础镜像"

  log "预置基础镜像"
  pull_image "$qdrant_image"
  pull_image "$python_image"
}

build_image() {
  if [ "$SKIP_BUILD" = 1 ]; then
    log "跳过镜像构建（--no-build）"
    return 0
  fi
  local flags=""
  [ "$FORCE_REBUILD" = 1 ] && flags="--no-cache"
  log "构建镜像（首次约 5-10 分钟，pip 走 ${PIP_INDEX_URL}）"
  remote "cd '$REMOTE_DIR/deploy' && docker compose build $flags --build-arg PIP_INDEX_URL='$PIP_INDEX_URL'"
  ok "镜像构建完成"
}

deploy_stack() {
  if [ "$NEED_REINDEX" = 1 ]; then
    log "数据/模型指纹变化或首次部署：清空向量卷，启动时重建索引"
    remote "cd '$REMOTE_DIR/deploy' && DEPLOY_PORT='$PORT' docker compose down --volumes --remove-orphans"
  else
    log "数据未变化：保留现有向量索引"
  fi
  log "启动容器"
  remote "cd '$REMOTE_DIR/deploy' && DEPLOY_PORT='$PORT' docker compose up -d --remove-orphans"
}

wait_health() {
  if [ "$DRY_RUN" = 1 ]; then
    log "[dry-run] 跳过健康检查"
    return 0
  fi
  local deadline body docs misses
  deadline=$(( $(date +%s) + HEALTH_TIMEOUT ))
  misses=0
  log "等待服务就绪（最多 ${HEALTH_TIMEOUT}s，低配 ECS 首次建库可能需要 10 分钟）"
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if ! ssh "${SSH_OPTS[@]}" -o ConnectTimeout=8 "$HOST" "true" >/dev/null 2>&1; then
      misses=$((misses + 1))
      warn "SSH 不可达（连续 ${misses} 次）"
      if [ "$misses" -ge 5 ]; then
        warn "主机疑似内存耗尽（低配 ECS 建库时容易触发），请在云控制台重启实例后重跑本脚本"
      fi
      sleep 10
      continue
    fi
    misses=0
    if body=$(remote "curl -fsS 'http://127.0.0.1:$PORT/api/health'" 2>/dev/null); then
      docs=$(printf '%s' "$body" | sed -n 's/.*"documents": *\([0-9][0-9]*\).*/\1/p')
      if [ -n "$docs" ] && [ "$docs" -gt 0 ]; then
        HEALTH_BODY="$body"
        ok "健康检查通过：$body"
        return 0
      fi
    fi
    sleep 5
  done

  warn "服务未在 ${HEALTH_TIMEOUT}s 内就绪，最近日志："
  remote "cd '$REMOTE_DIR/deploy' && docker compose ps -a && docker compose logs --tail=60 api" || true
  die "部署失败：健康检查超时"
}

smoke_test() {
  [ "$DRY_RUN" = 1 ] && return 0
  local out
  out=$(remote "curl -fsS 'http://127.0.0.1:$PORT/api/search?q=coffee&limit=3'" || true)
  printf '%s' "$out" | grep -q '"emoji"' || die "搜索冒烟测试失败：${out:-无响应}"
  ok "搜索接口返回正常"
}

public_check() {
  [ "$DRY_RUN" = 1 ] && return 0
  local ip
  ip=$(ssh -G "$HOST" | awk '/^hostname / {print $2; exit}')
  [ -n "$ip" ] || return 0
  if curl -fsS --max-time 10 "$(public_url "$ip")/api/health" >/dev/null 2>&1; then
    ok "公网可访问：$(public_url "$ip")"
  else
    warn "公网访问 $(public_url "$ip") 不通，请确认 ECS 安全组已放行该端口"
  fi
}

report() {
  local ip docs
  ip=$(ssh -G "$HOST" | awk '/^hostname / {print $2; exit}')
  docs=$(printf '%s' "$HEALTH_BODY" | sed -n 's/.*"documents": *\([0-9][0-9]*\).*/\1/p')
  echo
  printf '%s部署完成%s\n' "$C_OK" "$C_OFF"
  printf '  主机    %s（%s）\n' "$HOST" "$ip"
  printf '  目录    %s\n' "$REMOTE_DIR"
  printf '  地址    %s\n' "$(public_url "$ip")"
  printf '  文档数  %s\n' "${docs:-未知}"
  printf '  索引    %s\n' "$([ "$NEED_REINDEX" = 1 ] && echo '本次已重建' || echo '沿用现有')"
}

main() {
  check_local
  check_remote

  local old_fp new_fp
  old_fp=$(read_state)

  sync_code
  sync_model

  new_fp=$(printf '%s:%s:%s' \
    "$(file_sha "$ROOT_DIR/data/processed/emojis.json")" \
    "$(file_sha "$ROOT_DIR/data/processed/index_meta.json")" \
    "$(file_sha "$ROOT_DIR/models/gte-base-zh-int8/model_int8.onnx")" | hash_stream)

  NEED_REINDEX=0
  if [ "$DO_REINDEX" = 1 ] || [ "$old_fp" != "$new_fp" ]; then
    NEED_REINDEX=1
  fi
  [ "$NEED_REINDEX" = 1 ] || log "数据指纹未变化（${new_fp:0:12}）"

  base_images
  build_image
  deploy_stack
  wait_health
  smoke_test

  write_state "$new_fp"
  public_check
  report
}

main "$@"
