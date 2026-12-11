#!/usr/bin/env bash
# 跑一次简报：同步仓库 → 生成并发送 → 提交 state。
#   run.sh [info_sender 参数，如 --dry-run --since-hours 48]
set -euo pipefail

: "${GITHUB_REPO:?GITHUB_REPO 未设置（如 owner/info-sender）}"
: "${GITHUB_TOKEN:?GITHUB_TOKEN 未设置}"
REPO_DIR=/data/repo
BRANCH="${GITHUB_BRANCH:-main}"
REMOTE="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPO}.git"

dry_run=false
for a in "$@"; do [ "$a" = "--dry-run" ] && dry_run=true; done

log() { echo "[run] $*"; }

# ---- 同步仓库（本地副本只用来跑，唯一会改的是 state/state.json）----
if [ ! -d "$REPO_DIR/.git" ]; then
  log "首次克隆 $GITHUB_REPO"
  git clone --quiet --branch "$BRANCH" "$REMOTE" "$REPO_DIR"
fi
cd "$REPO_DIR"
git remote set-url origin "$REMOTE"
git config user.name "info-sender bot (self-hosted)"
git config user.email "info-sender@localhost"
git fetch --quiet origin "$BRANCH"
git reset --quiet --hard "origin/$BRANCH"
log "代码版本 $(git rev-parse --short HEAD)"

uv sync --frozen --quiet || uv sync --quiet

# ---- 等 RSSHub 起来 ----
for i in $(seq 1 60); do
  curl -fs "${RSSHUB_BASE%/}/healthz" >/dev/null && break
  [ "$i" = 60 ] && { log "RSSHub 没有响应，继续运行（RSSHub 源会失败，之后自动补发）"; break; }
  sleep 2
done

# ---- 生成并发送 ----
uv run python -m info_sender --out /out "$@"

# ---- 提交 state ----
if $dry_run; then
  log "dry-run，不提交 state"
  exit 0
fi
git add state/state.json
if git diff --cached --quiet; then
  log "state 无变化"
  exit 0
fi
git commit --quiet -m "chore: update digest state (self-hosted)"
for i in 1 2 3; do
  if git push --quiet origin "HEAD:$BRANCH"; then log "state 已推送"; exit 0; fi
  log "推送失败，rebase 后重试（$i/3）"
  git pull --quiet --rebase origin "$BRANCH" || true
done
log "state 推送失败：简报已发出，但下次可能会重复发送部分内容"
exit 1
