#!/bin/zsh
# Khởi động mọi thứ để Claude Code (mobile-mcp) điều khiển iPhone — qua Wi-Fi hoặc cáp:
#   1. cầu nối tools/wifi-bridge.mjs: localhost:8100 -> WDA qua tunnel CoreDevice của macOS,
#      và mở localhost:60105 (mobile-mcp kiểm tra cổng này)
#   2. WebDriverAgent trên iPhone (xcodebuild, cũng đi qua tunnel CoreDevice)
# Không cần go-ios. Giữ cửa sổ Terminal này mở. Ctrl+C dừng tất cả.
# (Bản cũ dùng go-ios, chỉ chạy qua cáp: scripts/start-all-goios-usb.sh)
cd "${0:A:h}/.."
source scripts/lib/common.sh
trap_cleanup

echo "[0/2] Tìm iPhone (cáp hoặc cùng Wi-Fi với Mac)..."
wait_for_device

if nc -z localhost 8100 2>/dev/null; then
  echo "⚠️  Cổng 8100 đang bị chiếm (start-all cũ hoặc go-ios forward?). Dừng nó rồi chạy lại."; exit 1
fi
echo "[1/2] Bật cầu nối localhost:8100 / :60105..."
UDID=$UDID ./tools/wifi-bridge.mjs 2>&1 | tee logs/wifi-bridge.log &
pids+=$!
sleep 1

echo "[2/2] Chạy WDA — MỞ KHOÁ iPhone và để màn hình sáng."
start_wda_bg
wait_wda_ready
wait
