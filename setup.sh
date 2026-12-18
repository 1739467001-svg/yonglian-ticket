#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
if [ -e .env ]; then
  printf '%s\n' '.env 已存在，保留原配置与口令。'
  exit 0
fi
command -v openssl >/dev/null || { echo '请先安装 openssl'; exit 1; }
sample=0
case "${1:-}" in
  --sample) sample=1 ;;
  "") ;;
  *) echo '用法 sh setup.sh [--sample]'; exit 2 ;;
esac
tmp=$(mktemp .env.XXXXXX)
trap 'rm -f "$tmp"' EXIT
{
  echo 'DEMO=0'
  echo "SEED_SAMPLE=$sample"
  printf 'SECRET_KEY='
  openssl rand -hex 40
  for role in TICKET OPS LEADER; do
    printf 'PASS_%s=' "$role"
    openssl rand -hex 12
  done
  echo 'BIND_IP=127.0.0.1'
  echo 'PORT=8317'
  echo 'COOKIE_SECURE=0'
  echo 'AI_URL='
  echo 'AI_KEY='
  echo 'AI_MODEL='
} >"$tmp"
ln "$tmp" .env
printf '%s\n' '已在本机 .env 生成 3 个独立岗位口令。仅由部署人查看，切勿分享整个文件。'
