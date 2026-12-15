# Hàm dùng chung cho scripts/*.sh. Mỗi script tự `cd "${0:A:h}/.."` rồi `source scripts/lib/common.sh`.
# Biến: UDID (mặc định trong config/device.env, biến môi trường cùng tên được ưu tiên).

_udid_env="$UDID"
source config/device.env
[ -n "$_udid_env" ] && UDID="$_udid_env"
unset _udid_env
mkdir -p logs

WDA_PROJECT=WebDriverAgent/WebDriverAgent.xcodeproj
WDA_APP=build/Build/Products/Debug-iphoneos/WebDriverAgentRunner-Runner.app

# Tiến trình nền do script bật; Ctrl+C dừng tất cả.
pids=()
cleanup() { echo "\nĐang dừng..."; kill $pids 2>/dev/null; wait 2>/dev/null; exit 0; }
trap_cleanup() { trap cleanup INT TERM; }

device_visible() { xcrun devicectl device info details --device "$UDID" >/dev/null 2>&1; }

wait_for_device() {
  until device_visible; do
    echo "   chưa thấy iPhone — mở khoá máy, bật Wi-Fi cùng mạng với Mac (hoặc cắm cáp). Thử lại sau 5 giây..."
    sleep 5
  done
}

# In một trường của `devicectl device info <kind>` (JSON result), vd: devicectl_field details connectionProperties.tunnelIPAddress
devicectl_field() {
  local kind=$1 field=$2 j
  j=$(mktemp -t devicectl)
  xcrun devicectl device info "$kind" --device "$UDID" --json-output "$j" >/dev/null 2>&1 || true
  /usr/bin/python3 -I -c '
import json, sys
try:
    v = json.load(open(sys.argv[1]))["result"]
    for k in sys.argv[2].split("."):
        v = v[k]
    print(json.dumps(v) if isinstance(v, (bool, dict, list)) else v)
except Exception:
    pass' "$j" "$field"
  rm -f "$j"
}

# Chạy WDA (bản đã build trong ./build) ở nền, log vào logs/wda-run.log.
start_wda_bg() {
  xcodebuild -project "$WDA_PROJECT" -scheme WebDriverAgentRunner \
    -destination "id=$UDID" -derivedDataPath ./build test-without-building \
    > logs/wda-run.log 2>&1 &
  pids+=$!
}

# Chờ WDA trả "ready" tại localhost:8100; báo nếu iPhone khoá hoặc WDA lỗi.
wait_wda_ready() {
  local warned=0
  while true; do
    if curl -s -m 3 http://localhost:8100/status | grep -q '"ready" : true'; then
      echo "✅ WDA sẵn sàng tại http://localhost:8100 — có thể dùng mobile-mcp trong Claude Code."
      return 0
    fi
    if [ $warned = 0 ] && grep -q 'Unlock' logs/wda-run.log; then
      echo "   ⚠️  iPhone đang khoá — hãy mở khoá, xcodebuild đang chờ."
      warned=1
    fi
    if grep -qE 'Testing failed|\*\* TEST (FAILED|EXECUTE FAILED)' logs/wda-run.log; then
      echo "❌ WDA lỗi, xem logs/wda-run.log"
      return 1
    fi
    sleep 1
  done
}
