#!/bin/bash
# Claude Code Stop hook：收工前跑網頁 E2E 測試，沒過就擋回去修（2026-12-19）
#
#   exit 0 → 放行
#   exit 2 → 擋下，stderr 的內容會回傳給 Claude 當作「還要修的事」
#
# 觸發範圍只限 WATCH 清單裡的網頁（這個 repo 大部分工作是股票腳本，與網頁測試無關）。
# 同一份改動已經通過過就不重跑（以改動內容的指紋判斷），純問答與其他檔案的改動一律放行。
# 連續失敗 MAX_FAIL 次就放行並要求人工確認，避免無限迴圈。

set -u
ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
cd "$ROOT" || exit 0
HOOK_DIR="$ROOT/.claude/hooks"
COUNT_FILE="$HOOK_DIR/.e2e_fail_count"
PASS_FILE="$HOOK_DIR/.e2e_last_pass"
LOG_FILE="$HOOK_DIR/.e2e_last_run.log"
E2E_DIR="$ROOT/jimmy_scripts/e2e"
MAX_FAIL=3

# ⚠ 新增受測網頁時要加進來（CLAUDE.md「網頁 E2E 測試」）
WATCH=(
  docs/drop_stats_web.html
  jimmy_scripts/chess_mahjong_server/server.js
  jimmy_scripts/chess_mahjong_server/public
  jimmy_scripts/yt_serve.py
  jimmy_scripts/e2e
)

# hook 的 JSON 輸入（目前只記錄；防無限迴圈改用連續失敗次數，比 stop_hook_active 寬容）
INPUT="$(cat)"
: "$INPUT"

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

# 1) 這些檔案有沒有未提交的改動（排除 .md 文件）
CHANGED="$(git status --porcelain -- "${WATCH[@]}" 2>/dev/null | grep -vE '\.md"?$' || true)"
[ -z "$CHANGED" ] && exit 0

# 2) 指紋：已追蹤檔的 diff ＋ 未追蹤檔的內容。跟上次通過時一樣就不重跑
FP="$( { git diff HEAD -- "${WATCH[@]}" 2>/dev/null
         git ls-files --others --exclude-standard -z -- "${WATCH[@]}" 2>/dev/null \
           | xargs -0 shasum 2>/dev/null; } | shasum | cut -d' ' -f1 )"
# ⚠ 略過時也要把失敗計數歸零：改壞再改回原樣，會走這條路而不是重跑，計數不歸零的話下次只要再錯更少次就被放行
if [ -f "$PASS_FILE" ] && [ "$(cat "$PASS_FILE")" = "$FP" ]; then
  echo 0 >"$COUNT_FILE"
  exit 0
fi

if ! command -v npm >/dev/null || [ ! -d "$E2E_DIR/node_modules" ]; then
  echo "⚠ E2E 測試環境不完整（找不到 npm 或 $E2E_DIR/node_modules），請先 cd jimmy_scripts/e2e && npm install。本次放行。" >&2
  exit 0
fi

# 3) 跑測試
( cd "$E2E_DIR" && npx playwright test --reporter=line ) >"$LOG_FILE" 2>&1
RC=$?

if [ $RC -eq 0 ]; then
  echo 0 >"$COUNT_FILE"
  echo "$FP" >"$PASS_FILE"
  exit 0
fi

N=$(( $(cat "$COUNT_FILE" 2>/dev/null || echo 0) + 1 ))
echo "$N" >"$COUNT_FILE"

{
  echo "❌ 網頁 E2E 測試沒過（第 $N 次）。請修「程式」再收工，不准改鬆斷言、加 skip 或拉長逾時。"
  echo "--- 失敗摘要（完整紀錄：.claude/hooks/.e2e_last_run.log）---"
  # 失敗的測試名稱與錯誤訊息（去掉色碼、只取重點行）
  sed -E 's/\x1b\[[0-9;]*m//g' "$LOG_FILE" \
    | grep -E '^\s*[0-9]+\) |Error:|Expected|Received|expect\(|›|passed|failed|flaky' \
    | grep -vE 'WebServer|^\[[0-9]+/[0-9]+\]' | head -40
  SHOTS="$(find "$E2E_DIR/test-results" -name '*.png' 2>/dev/null | head -5)"
  [ -n "$SHOTS" ] && { echo "--- 失敗截圖 ---"; echo "$SHOTS"; }
  echo "重跑：cd jimmy_scripts/e2e && npm run test:e2e"
} >&2

if [ "$N" -ge "$MAX_FAIL" ]; then
  echo 0 >"$COUNT_FILE"
  echo "⚠ 已重試 $MAX_FAIL 次仍失敗，請人工確認。本次放行，回報時務必說明測試沒過。" >&2
  exit 0
fi
exit 2
