#!/bin/zsh
# 編譯並安裝「連線 K7.app」到 repo 的 docs/（Dock 與桌面連結指向那裡，勿搬動）。改完 main.swift 重跑這支即可。
# ⚠ 採 ad-hoc 簽章，重新編譯後 macOS 可能會再問一次藍牙權限。
set -euo pipefail
cd "$(dirname "$0")"
APP="${K7_APP:-$(cd ../../docs && pwd)/連線 K7.app}"   # K7_APP 可改輸出位置（測試編譯用）
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
B="$TMP/app.app/Contents"
mkdir -p "$B/MacOS" "$B/Resources" "$TMP/i.iconset"

swiftc -O -swift-version 5 main.swift -o "$B/MacOS/k7_connect"
swiftc -swift-version 5 make_icon.swift -o "$TMP/make_icon"
"$TMP/make_icon" "$TMP/i.iconset"
iconutil -c icns "$TMP/i.iconset" -o "$B/Resources/icon.icns"

cat > "$B/Info.plist" <<'P'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>com.jimmy.k7connect</string>
  <key>CFBundleName</key><string>連線 K7</string>
  <key>CFBundleExecutable</key><string>k7_connect</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>K7DeviceName</key><string>Keychron K7</string>
  <key>NSBluetoothAlwaysUsageDescription</key><string>用來把 Keychron K7 鍵盤重新連線到這台 Mac。</string>
</dict></plist>
P
plutil -lint -s "$B/Info.plist"
codesign --force --sign - "$TMP/app.app"
rm -rf "$APP"; ditto "$TMP/app.app" "$APP"
echo "已安裝：$APP"
