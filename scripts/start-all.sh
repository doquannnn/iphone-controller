#!/bin/zsh
# Khởi động mọi thứ để Claude Code (mobile-mcp) điều khiển iPhone — qua Wi-Fi hoặc cáp:
#   1. cầu nối tools/wifi-bridge.mjs: localhost:8100 -> WDA qua tunnel CoreDevice của macOS,
#      và mở localhost:60105 (mobile-mcp kiểm tra cổng này)
#   2. WebDriverAgent trên iPhone (xcodebuild, cũng đi qua tunnel CoreDevice)
# Không cần go-ios. Giữ cửa sổ Terminal này mở. Ctrl+C dừng tất cả.
# (Bản cũ dùng go-ios, chỉ chạy qua cáp: scripts/start-all-goios-usb.sh)
cd "${0:A:h}/.."
UDID="${UDID:-00008150-0019256E1AE1401C}"
mkdir -p logs

pids=()
cleanup() { echo "\nĐang dừng..."; kill $pids 2>/dev/null; wait 2>/dev/null; exit 0; }
trap cleanup INT TERM

echo "[0/2] Tìm iPhone (cáp hoặc cùng Wi-Fi với Mac)..."
until xcrun devicectl device info details --device "$UDID" >/dev/null 2>&1; do
  echo "   chưa thấy iPhone — mở khoá máy, bật Wi-Fi cùng mạng với Mac. Thử lại sau 5 giây..."
  sleep 5
done

if nc -z localhost 8100 2>/dev/null; then
  echo "⚠️  Cổng 8100 đang bị chiếm (start-all cũ hoặc go-ios forward?). Dừng nó rồi chạy lại."; exit 1
fi
echo "[1/2] Bật cầu nối localhost:8100 / :60105..."
UDID=$UDID ./tools/wifi-bridge.mjs 2>&1 | tee logs/wifi-bridge.log &
pids+=$!
sleep 1

echo "[2/2] Chạy WDA — MỞ KHOÁ iPhone và để màn hình sáng."
xcodebuild -project WebDriverAgent/WebDriverAgent.xcodeproj -scheme WebDriverAgentRunner \
  -destination "id=$UDID" -derivedDataPath ./build test-without-building \
  > logs/wda-run.log 2>&1 &
pids+=$!

warned=0
while true; do
  if curl -s -m 3 http://localhost:8100/status | grep -q '"ready" : true'; then
    echo "✅ WDA sẵn sàng tại http://localhost:8100 — có thể dùng mobile-mcp trong Claude Code."
    break
  fi
  if [ $warned = 0 ] && grep -q 'Unlock' logs/wda-run.log; then
    echo "   ⚠️  iPhone đang khoá — hãy mở khoá, xcodebuild đang chờ."
    warned=1
  fi
  grep -qE 'Testing failed|\*\* TEST (FAILED|EXECUTE FAILED)' logs/wda-run.log && { echo "❌ WDA lỗi, xem logs/wda-run.log"; break; }
  sleep 1
done

wait
