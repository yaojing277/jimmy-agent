#!/bin/bash
# 中越翻譯網頁 一鍵部署到 GitHub Pages
# 用法: bash deploy_translate.sh
# 前置：GitHub 上需已有 yaojing277/zh-vi-translate repo（public、含 main 分支）
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/_load_pat.sh"
source "$SCRIPT_DIR/_deploy_git.sh"
REPO="yaojing277/zh-vi-translate"

echo "=== 中越翻譯 部署 ==="

# 1. 工作複本＝遠端 main 最新版（壞掉自動重新 clone，見 _deploy_git.sh）
deploy_prepare zh-vi-translate "$REPO"

# 2. 複製網頁
echo "② 複製網頁..."
cp "$SCRIPT_DIR/../docs/translate_zh_vi.html" "$DEPLOY_DIR/index.html"

# 3. 推送
echo "③ 推送到 GitHub..."
deploy_push "更新中越翻譯：$(date '+%Y-%m-%d %H:%M')"

# 4. 確保 GitHub Pages 已啟用（main 分支根目錄）
echo "④ 檢查 GitHub Pages 設定..."
STATUS=$(curl -s -o /dev/null -w "%{http_code}" -H "Authorization: token $PAT" \
  "https://api.github.com/repos/${REPO}/pages")
if [ "$STATUS" != "200" ]; then
  curl -s -o /dev/null -X POST "https://api.github.com/repos/${REPO}/pages" \
    -H "Authorization: token $PAT" -H "Accept: application/vnd.github+json" \
    -d '{"source":{"branch":"main","path":"/"}}'
  echo "  已啟用 Pages（首次建置約需 1~2 分鐘）"
fi

echo ""
echo "✓ 完成！網頁網址："
echo "  https://yaojing277.github.io/zh-vi-translate/"
