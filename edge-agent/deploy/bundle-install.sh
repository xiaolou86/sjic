#!/bin/bash
# 在客户 Jetson 上执行。工作目录是解压后的交付包，不需要源码。
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "请用 root 执行。" >&2
  exit 1
fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT=/opt/sjic
VERSION="$(tr -d '[:space:]' < "$HERE/VERSION")"
PKG="$HERE/sjic-edge-${VERSION}.tar.gz"
IMAGE_TAR="$HERE/images/sjic-edge-jetson.tar"
if [ ! -f "$IMAGE_TAR" ] && [ -f "$HERE/../sjic-edge-jetson.tar" ]; then
  IMAGE_TAR="$HERE/../sjic-edge-jetson.tar"
fi
STAGING=""

compose() {
  if command -v docker-compose >/dev/null 2>&1; then
    docker-compose -p sjic-edge "$@"
  elif docker compose version 2>/dev/null | grep -qi compose; then
    docker compose -p sjic-edge "$@"
  else
    echo "未找到 Docker Compose。请安装 docker-compose 1.x 或 Docker Compose 插件。" >&2
    return 1
  fi
}

cleanup() {
  if [ -n "$STAGING" ] && [ -d "$STAGING" ]; then
    rm -rf "$STAGING"
  fi
}
trap cleanup EXIT

if [ ! -f "$PKG" ]; then
  echo "缺少 $PKG" >&2
  exit 1
fi

if [ -f "$IMAGE_TAR" ]; then
  echo "正在导入 $(basename "$IMAGE_TAR")"
  docker load -i "$IMAGE_TAR"
fi
if ! docker image inspect sjic-edge:jetson >/dev/null 2>&1; then
  echo "缺少镜像 sjic-edge:jetson。请把 sjic-edge-jetson.tar 和 setup 包放在同一目录后重试。" >&2
  exit 1
fi

mkdir -p "$ROOT/updater" "$ROOT/incoming" "$ROOT/releases" "$ROOT/edge/updater" \
  "$ROOT/edge/models" "$ROOT/edge/alerts" "$ROOT/edge/logs"

install_file() {
  local src="$1"
  local dest="$2"
  local mode="$3"
  sed 's/\r$//' "$src" > "$dest"
  chmod "$mode" "$dest"
}

install_file "$HERE/updater/verify_release.py" "$ROOT/updater/verify_release.py" 644
install_file "$HERE/updater/apply-package.sh" "$ROOT/updater/apply-package.sh" 755
install_file "$HERE/updater/apply-edge.sh" "$ROOT/updater/apply-edge.sh" 755
install_file "$HERE/updater/docker-compose.yml" "$ROOT/edge/updater/docker-compose.yml" 644
if [ -f "$HERE/updater/platform-docker-compose.yml" ] && \
   { [ ! -f "$ROOT/updater/docker-compose.yml" ] || \
     ! grep -qE '^[[:space:]]+backend:' "$ROOT/updater/docker-compose.yml"; }; then
  install_file "$HERE/updater/platform-docker-compose.yml" "$ROOT/updater/docker-compose.yml" 644
fi

if [ ! -f "$ROOT/edge/config.yaml" ]; then
  sed 's/\r$//' "$HERE/config.yaml.example" > "$ROOT/edge/config.yaml"
  echo "已写入 $ROOT/edge/config.yaml"
fi

if [ -e "$ROOT/edge/current" ] && [ ! -L "$ROOT/edge/current" ]; then
  echo "$ROOT/edge/current 已存在且不是符号链接。为避免覆盖现有数据，停止安装。" >&2
  exit 1
fi

if [ ! -L "$ROOT/edge/current" ]; then
  STAGING="$(mktemp -d "$ROOT/incoming/staging.XXXXXX")"
  tar -xzf "$PKG" -C "$STAGING"
  SJIC_ROOT="$ROOT" SJIC_EDGE_INLINE=1 bash "$STAGING/install.sh"
  echo "边缘 ${VERSION} 已启动。平台地址在 $ROOT/edge/config.yaml，修改后执行: docker restart sjic-edge"
else
  echo "已存在 /opt/sjic/edge/current，不覆盖应用和配置。已导入镜像并更新升级器，正在重建容器。"
  compose -f "$ROOT/edge/updater/docker-compose.yml" up -d --force-recreate
  echo "容器已按现有应用重建。当前应用版本见 $ROOT/edge/current/VERSION。平台地址在 $ROOT/edge/config.yaml。"
fi
