#!/bin/bash
# 开发用 Jetson 联调用，会从当前目录拷贝代码。客户盒子不要执行。
# 交给运维的安装方式见 docs/初次打包与部署.md。
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "请用 root 执行。" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_DEPLOY="$(cd "$SCRIPT_DIR/../.." && pwd)/deploy"
ROOT=/opt/sjic
EDGE_ROOT="$ROOT/edge"
EDGE_CURRENT="$EDGE_ROOT/current"
DEST="$EDGE_ROOT/releases/initial"
EDGE_ARCH="${EDGE_ARCH:-jetson}"
if [ "$EDGE_ARCH" = "x86" ]; then
  EDGE_IMAGE=sjic-edge:x86
  COMPOSE_SRC="$SCRIPT_DIR/docker-compose.x86.yml"
  ARCH_HINT="x86"
else
  EDGE_IMAGE=sjic-edge:jetson
  COMPOSE_SRC="$SCRIPT_DIR/docker-compose.yml"
  ARCH_HINT="jetson"
fi

compose() {
  # Docker 18.09 没有 compose 插件；`docker compose --version` 会误打成 Docker 版本。
  # 优先独立的 docker-compose 1.x。
  if command -v docker-compose >/dev/null 2>&1; then
    docker-compose "$@"
  elif docker compose version 2>/dev/null | grep -qi compose; then
    docker compose "$@"
  else
    echo "需要 docker-compose 1.x。Docker 18.09 不支持 --profile，请安装: pip install 'docker-compose<2'" >&2
    exit 1
  fi
}

if ! docker image inspect "$EDGE_IMAGE" >/dev/null 2>&1; then
  if [ "$EDGE_ARCH" = "x86" ]; then
    echo "缺少镜像 $EDGE_IMAGE。请先在 edge-agent 目录执行: docker-compose -f docker-compose.x86.yml build" >&2
  else
    echo "缺少镜像 $EDGE_IMAGE。请先在 edge-agent 目录执行: docker-compose build" >&2
  fi
  exit 1
fi

if [ ! -f "$REPO_DEPLOY/verify_release.py" ] || [ ! -f "$REPO_DEPLOY/apply-package.sh" ] || \
   [ ! -f "$REPO_DEPLOY/platform/docker-compose.yml" ]; then
  echo "缺少 deploy/verify_release.py、deploy/apply-package.sh 或 deploy/platform/docker-compose.yml。" >&2
  exit 1
fi

mkdir -p "$ROOT/updater" "$ROOT/incoming" "$ROOT/releases" \
  "$EDGE_ROOT/updater" "$EDGE_ROOT/releases" \
  "$ROOT/edge/models" "$ROOT/edge/alerts" "$ROOT/edge/logs"

install_file() {
  local src="$1"
  local dest="$2"
  local mode="$3"
  sed 's/\r$//' "$src" > "$dest"
  chmod "$mode" "$dest"
}

if [ ! -f "$ROOT/updater/docker-compose.yml" ] || \
   ! grep -qE '^[[:space:]]+backend:' "$ROOT/updater/docker-compose.yml"; then
  install_file "$REPO_DEPLOY/platform/docker-compose.yml" "$ROOT/updater/docker-compose.yml" 644
fi

install_file "$REPO_DEPLOY/verify_release.py" "$ROOT/updater/verify_release.py" 644
install_file "$REPO_DEPLOY/apply-package.sh" "$ROOT/updater/apply-package.sh" 755
install_file "$SCRIPT_DIR/apply-edge.sh" "$ROOT/updater/apply-edge.sh" 755
install_file "$COMPOSE_SRC" "$EDGE_ROOT/updater/docker-compose.yml" 644

if [ ! -f "$ROOT/edge/config.yaml" ]; then
  sed 's/\r$//' "$AGENT_DIR/config.yaml" > "$ROOT/edge/config.yaml"
  echo "已写入 $ROOT/edge/config.yaml。请确认 architecture 为 $ARCH_HINT，并填写平台地址。"
fi

if [ -e "$EDGE_CURRENT" ] && [ ! -L "$EDGE_CURRENT" ]; then
  echo "$EDGE_CURRENT 已存在且不是符号链接。为避免覆盖现有数据，停止安装。" >&2
  exit 1
fi

if [ ! -L "$EDGE_CURRENT" ]; then
  rm -rf "$DEST"
  mkdir -p "$DEST/edge-agent"
  cp -a "$AGENT_DIR"/. "$DEST/edge-agent"/
  rm -rf "$DEST/edge-agent/deploy" "$DEST/edge-agent/tests" "$DEST/edge-agent/logs" \
    "$DEST/edge-agent/models" "$DEST/edge-agent/alerts" "$DEST/edge-agent/__pycache__"
  rm -f "$DEST/edge-agent/config.yaml"
  if [ ! -f "$DEST/edge-agent/VERSION" ]; then
    printf '1.0.0\n' > "$DEST/edge-agent/VERSION"
  fi
  printf '1.0.0\n' > "$DEST/VERSION"
  ln -sfn "$DEST" "$EDGE_CURRENT"
fi

compose -f "$EDGE_ROOT/updater/docker-compose.yml" up -d
echo "$ARCH_HINT Agent 已按 $EDGE_CURRENT/edge-agent 挂载启动。之后由管理平台页面下发升级。"
