#!/bin/bash
# 由各 deploy_*.sh 在 `source _load_pat.sh` 之後載入：
#   source "$SCRIPT_DIR/_deploy_git.sh"
#   deploy_prepare <快取名稱> <owner/repo>   # 設好 $DEPLOY_DIR、$REMOTE，內容＝遠端 main 最新版
#   ...把要上線的檔案複製進 $DEPLOY_DIR...
#   deploy_push "<提交訊息>"                  # 推送並向 GitHub 確認真的落地，失敗就 exit 1
#
# 為什麼要這支（2026-12-19）：五支 deploy 腳本原本各寫一套，有三個共同的病——
#
# ① 部署用的工作複本放在 /tmp。macOS 會定期依檔案時間清 /tmp，
#    把 .git/HEAD、.git/config 刪掉卻留下 objects/refs，「目錄還在、但已經不是 repo」。
#    2026-11-13（projects）與 2026-12-19（yt-summaries）各踩一次。
#    → 改放 ~/Library/Caches/jimmy-deploy/<名稱>/（系統不會依時間清）。
#
# ② 用 `[ -d .git ]` 判斷複本能不能用——那只證明「東西在」，不證明「還能用」。
#    → 交給 git 自己判斷；同步失敗（物件缺損也算）就整個砍掉重新 clone 一次。
#
# ③ clone／pull／push 全部 `| grep -v token || true`：錯誤被吞掉，腳本照樣印「✓ 完成」、回傳 0。
#    呼叫端（yt_queue_watch／yt_auto_summary／yt_channel_summary）都有檢查回傳碼，
#    但從來收不到失敗——那幾段「部署失敗」的處理等於死碼。
#    → 每個 git 呼叫保留回傳碼；推完再用 ls-remote 向 GitHub 確認遠端 main ＝ 本機 HEAD
#      （判斷鐵律 4：要打到真正會失敗的那個呼叫，不信 push 自己的輸出）。
#
# 另外兩個順手修掉的：
# - 同步改為 fetch ＋ reset --hard：複本只是「遠端的鏡像」，不該有自己的歷史。
#   舊的 pull 會合併，上次推送失敗留下的本機提交會跟遠端分岔。
#   （projects repo 另有排程 publish_projects.py 在寫 runlog.json，以遠端為準才不會蓋掉它。）
# - token 不再寫進複本的 .git/config：clone 完就把 origin 換成不含 token 的網址，
#   之後每次都明確傳 $REMOTE。所有 git 輸出一律遮掉 token 再印。

DEPLOY_ROOT="${DEPLOY_ROOT:-$HOME/Library/Caches/jimmy-deploy}"
# PAT 失效時 git 會改問帳密：在終端機會卡住等輸入、在 Hammerspoon 底下會怪異地失敗。一律直接報錯。
export GIT_TERMINAL_PROMPT=0

_deploy_err() { echo "✗ $*" >&2; }

# 執行 git，輸出遮掉 token，保留 git 的回傳碼
_deploy_git() {
  local out rc=0
  out=$(git "$@" 2>&1) || rc=$?
  [ -n "$out" ] && printf '%s\n' "$out" | sed -e "s#${PAT}#***#g" -e 's#https://[^@/ ]*@#https://#g' >&2
  return $rc
}

_deploy_clone() {
  rm -rf "$DEPLOY_DIR"
  mkdir -p "$(dirname "$DEPLOY_DIR")"
  _deploy_git clone -q "$REMOTE" "$DEPLOY_DIR" || return 1
  git -C "$DEPLOY_DIR" remote set-url origin "https://github.com/${DEPLOY_REPO}.git"
}

# 複本是不是「這個 repo 的工作目錄」，而且能同步到遠端 main 最新版
_deploy_sync() {
  [ "$(git -C "$DEPLOY_DIR" rev-parse --show-toplevel 2>/dev/null)" = "$DEPLOY_DIR" ] || return 1
  _deploy_git -C "$DEPLOY_DIR" fetch -q "$REMOTE" main || return 1
  _deploy_git -C "$DEPLOY_DIR" reset -q --hard FETCH_HEAD || return 1
  _deploy_git -C "$DEPLOY_DIR" clean -q -fd || return 1
}

deploy_prepare() {
  local name="$1"
  DEPLOY_REPO="$2"
  DEPLOY_DIR="$DEPLOY_ROOT/$name"
  REMOTE="https://${PAT}@github.com/${DEPLOY_REPO}.git"

  if [ -d "$DEPLOY_DIR" ] && _deploy_sync; then
    echo "② 已同步遠端最新版（$DEPLOY_DIR）"
    return 0
  fi
  if [ -d "$DEPLOY_DIR" ]; then
    echo "② 工作複本無法使用，重新 clone..."
  else
    echo "② 首次部署，clone ${DEPLOY_REPO}..."
  fi
  _deploy_clone || { _deploy_err "clone ${DEPLOY_REPO} 失敗（repo 不存在、PAT 失效或網路問題）"; exit 1; }
  _deploy_sync  || { _deploy_err "clone 後仍無法同步 ${DEPLOY_REPO}"; exit 1; }
}

deploy_push() {
  local msg="$1" head remote_head
  cd "$DEPLOY_DIR"
  git add -A
  if git diff --cached --quiet; then
    echo "  (內容與線上相同，不需推送)"
  else
    _deploy_git commit -q -m "$msg" || { _deploy_err "提交失敗"; exit 1; }
    _deploy_git push -q "$REMOTE" HEAD:main || { _deploy_err "推送 ${DEPLOY_REPO} 失敗"; exit 1; }
  fi
  # 不信 push 自己的輸出：直接問 GitHub 遠端 main 現在指到哪
  head=$(git rev-parse HEAD)
  remote_head=$(git ls-remote "$REMOTE" refs/heads/main 2>/dev/null | cut -f1)
  if [ "$remote_head" != "$head" ]; then
    _deploy_err "推送後驗證失敗：遠端 main=${remote_head:-讀不到}、本機=${head}"
    exit 1
  fi
  echo "  ✓ 遠端 main 已是 ${head:0:7}"
}
