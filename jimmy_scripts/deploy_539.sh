#!/bin/bash
# 今彩539 一鍵更新並部署到 GitHub Pages
# 用法: bash deploy_539.sh
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/_load_pat.sh"
source "$SCRIPT_DIR/_deploy_git.sh"
REPO="yaojing277/lotto539"

echo "=== 今彩539 更新部署 ==="

# 1. 爬取最新開獎資料
echo "① 抓取最新開獎資料..."
python3 "$SCRIPT_DIR/lottery_539_scraper.py"

# 2. 產生最新 HTML
echo "② 產生網頁..."
python3 "$SCRIPT_DIR/generate_539_html.py"

# 3. 推送到 GitHub Pages
echo "③ 部署到 GitHub Pages..."
# 原本假設 /tmp/lotto539_deploy 已存在、從不 clone——/tmp 一被清就直接失敗
deploy_prepare lotto539 "$REPO"
cp "$SCRIPT_DIR/../docs/lottery_539_viewer.html" "$DEPLOY_DIR/index.html"
deploy_push "更新開獎資料：$(date '+%Y-%m-%d')"

echo ""
echo "✓ 完成！網頁已更新："
echo "  https://yaojing277.github.io/lotto539/"
