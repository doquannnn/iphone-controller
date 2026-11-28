#!/bin/zsh
# Khởi động mọi thứ mobile-mcp cần cho iPhone thật:
#   1. tunnel go-ios (userspace, không cần sudo)  -> localhost:60105
#   2. chuyển tiếp cổng                          -> localhost:8100 = WDA trên iPhone
#   3. WebDriverAgent trên iPhone (xcodebuild)
# Giữ cửa sổ Terminal này mở. Ctrl+C dừng tất cả.
cd "${0:A:h}/.."
UDID="${UDID:-00008150-0019256E1AE1401C}"
IOS=./tools/go-ios/ios
mkdir -p logs

pids=()
cleanup() { echo "\nĐang dừng..."; kill $pids 2>/dev/null; wait 2>/dev/null; exit 0; }
trap cleanup INT TERM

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
xcodebuild -project WebDriverAgent/WebDriverAgent.xcodeproj -scheme WebDriverAgentRunner \
  -destination "id=$UDID" -derivedDataPath ./build test-without-building \
  > logs/wda-run.log 2>&1 &
pids+=$!

warned=0
while true; do
  if curl -s -m 2 http://localhost:8100/status | grep -q '"ready" : true'; then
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
