#!/bin/zsh
# Bản cũ, chỉ chạy qua cáp. Khởi động mọi thứ mobile-mcp cần cho iPhone thật:
#   1. tunnel go-ios (userspace, không cần sudo)  -> localhost:60105
#   2. chuyển tiếp cổng                          -> localhost:8100 = WDA trên iPhone
#   3. WebDriverAgent trên iPhone (xcodebuild)
# Cần tools/go-ios/ios và GO_IOS_PATH trong .mcp.json trỏ tới nó. Giữ cửa sổ Terminal này mở. Ctrl+C dừng tất cả.
cd "${0:A:h}/.."
source scripts/lib/common.sh
trap_cleanup
IOS=./tools/go-ios/ios

if nc -z localhost 60105 2>/dev/null; then
  echo "[1/3] Tunnel go-ios đã chạy sẵn"
else
  echo "[1/3] Khởi động tunnel go-ios..."
  $IOS tunnel start --userspace --udid "$UDID" > logs/go-ios-tunnel.log 2>&1 &
  pids+=$!
  for i in {1..20}; do nc -z localhost 60105 2>/dev/null && break; sleep 1; done
fi

if nc -z localhost 8100 2>/dev/null; then
  echo "[2/3] Cổng 8100 đã được chuyển tiếp sẵn"
else
  echo "[2/3] Chuyển tiếp localhost:8100 -> iPhone:8100..."
  $IOS forward 8100 8100 --udid "$UDID" > logs/go-ios-forward.log 2>&1 &
  pids+=$!
fi

echo "[3/3] Chạy WDA — MỞ KHOÁ iPhone và để màn hình sáng."
start_wda_bg
wait_wda_ready
wait
