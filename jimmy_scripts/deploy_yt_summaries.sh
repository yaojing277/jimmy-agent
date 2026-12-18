#!/bin/bash
# 影片摘要庫 一鍵部署到 GitHub Pages
# 用法: bash deploy_yt_summaries.sh
# repo 不存在會自動建立（public）；Pages 未啟用會自動啟用
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/_load_pat.sh"
source "$SCRIPT_DIR/_deploy_git.sh"
SRC_DIR="$SCRIPT_DIR/yt_summaries"
REPO="yaojing277/yt-summaries"

echo "=== 影片摘要庫 部署 ==="

[ -f "$SRC_DIR/index.html" ] || { echo "✗ 找不到 $SRC_DIR/index.html，請先跑過 yt_summary.py"; exit 1; }

# 1. repo 不存在就自動建立
STATUS=$(curl -s -o /dev/null -w "%{http_code}" -H "Authorization: token $PAT" \
  "https://api.github.com/repos/${REPO}")
if [ "$STATUS" != "200" ]; then
  echo "① repo 不存在，自動建立 ${REPO}..."
  curl -s -o /dev/null -X POST "https://api.github.com/user/repos" \
    -H "Authorization: token $PAT" -H "Accept: application/vnd.github+json" \
    -d '{"name":"yt-summaries","description":"YouTube 影片 AI 摘要庫（yt_summary.py 產生）","auto_init":true}'
  sleep 3
else
  echo "① repo 已存在"
fi

# 2. 工作複本＝遠端 main 最新版（壞掉自動重新 clone，見 _deploy_git.sh）
deploy_prepare yt-summaries "$REPO"

# 3. 同步摘要庫（含刪除遠端已不存在的舊摘要頁）
echo "③ 複製摘要庫..."
rsync -a --delete --exclude='.git' "$SRC_DIR/" "$DEPLOY_DIR/"

# 4. 推送
echo "④ 推送到 GitHub..."
deploy_push "更新摘要庫：$(date '+%Y-%m-%d %H:%M')"

# 5. 確保 GitHub Pages 已啟用（main 分支根目錄）
echo "⑤ 檢查 GitHub Pages 設定..."
STATUS=$(curl -s -o /dev/null -w "%{http_code}" -H "Authorization: token $PAT" \
  "https://api.github.com/repos/${REPO}/pages")
if [ "$STATUS" != "200" ]; then
  curl -s -o /dev/null -X POST "https://api.github.com/repos/${REPO}/pages" \
    -H "Authorization: token $PAT" -H "Accept: application/vnd.github+json" \
    -d '{"source":{"branch":"main","path":"/"}}'
  echo "  已啟用 Pages（首次建置約需 1~2 分鐘）"
fi

echo ""
echo "✓ 完成！摘要庫網址："
echo "  https://yaojing277.github.io/yt-summaries/"
