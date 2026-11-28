#!/bin/zsh
# Ký lại WebDriverAgent khi profile Apple ID miễn phí sắp hết hạn (7 ngày), rồi cài lại lên iPhone.
# Chạy được qua cáp hoặc Wi-Fi (Xcode/devicectl dùng tunnel CoreDevice).
#
#   ./scripts/resign-wda.sh            # chỉ ký lại khi còn < DAYS ngày (mặc định 2)
#   ./scripts/resign-wda.sh --force    # ký lại ngay
#   ./scripts/resign-wda.sh --check    # chỉ in hạn còn lại
#
# Yêu cầu: Xcode → Settings → Accounts vẫn đăng nhập Apple ID (Claude không đăng nhập hộ).
# Nếu WDA đang chạy (start-all.sh), dừng nó trước rồi chạy lại sau khi ký xong.
set -e
cd "${0:A:h}/.."
UDID="${UDID:-00008150-0019256E1AE1401C}"
DAYS="${DAYS:-2}"
APP=build/Build/Products/Debug-iphoneos/WebDriverAgentRunner-Runner.app
mkdir -p logs

expiry_epoch() {
  [ -f "$APP/embedded.mobileprovision" ] || { echo 0; return; }
  local d
  d=$(security cms -D -i "$APP/embedded.mobileprovision" 2>/dev/null | plutil -extract ExpirationDate raw -o - -)
  date -j -u -f "%Y-%m-%dT%H:%M:%SZ" "$d" +%s
}

show() {
  local e=$(expiry_epoch)
  if [ "$e" = 0 ]; then echo "Chưa có bản build WDA."; return; fi
  local left=$(( (e - $(date +%s)) / 3600 ))
  echo "Profile WDA hết hạn: $(date -r $e '+%d/%m/%Y %H:%M') (còn ${left} giờ)"
}

show
[ "$1" = "--check" ] && exit 0

if [ "$1" != "--force" ]; then
  e=$(expiry_epoch)
  if [ "$e" != 0 ] && [ $(( e - $(date +%s) )) -gt $(( DAYS * 86400 )) ]; then
    echo "Còn hơn ${DAYS} ngày — không cần ký lại. (Dùng --force để ký ngay.)"
    exit 0
  fi
fi

echo "Kiểm tra iPhone..."
xcrun devicectl device info details --device "$UDID" >/dev/null 2>&1 \
  || { echo "❌ Không thấy iPhone. Mở khoá máy, cùng Wi-Fi với Mac (hoặc cắm cáp)."; exit 1; }

# CHỈ ký khi iPhone đang bật và đã mở khoá. Ký lúc máy khoá có thể làm Apple ID bị đăng xuất khỏi Xcode,
# nên khoá máy => dừng, không thử lại, không chờ.
LJ=$(mktemp -t lockstate)
xcrun devicectl device info lockState --device "$UDID" --json-output "$LJ" >/dev/null 2>&1 || true
LOCKED=$(/usr/bin/python3 -c "import json,sys
try: r=json.load(open(sys.argv[1]))['result']; print('yes' if r.get('passcodeRequired', True) else 'no')
except Exception: print('unknown')" "$LJ")
rm -f "$LJ"
if [ "$LOCKED" != "no" ]; then
  echo "⛔ iPhone đang khoá (hoặc không đọc được trạng thái khoá) — KHÔNG ký. Mở khoá iPhone rồi chạy lại."
  exit 2
fi
echo "iPhone đang mở khoá — tiếp tục."

echo "Build + ký lại (log: logs/wda-resign.log)..."
if ! xcodebuild -project WebDriverAgent/WebDriverAgent.xcodeproj -scheme WebDriverAgentRunner \
     -destination "id=$UDID" -derivedDataPath ./build -allowProvisioningUpdates \
     build-for-testing > logs/wda-resign.log 2>&1; then
  grep -E 'error:' logs/wda-resign.log | sort -u | head -5
  echo "❌ Ký lại thất bại. Thường do Apple ID trong Xcode bị đăng xuất: Xcode → Settings → Accounts → đăng nhập lại, rồi chạy lại script."
  exit 1
fi

echo "Cài lại WDA lên iPhone..."
xcrun devicectl device install app --device "$UDID" "$APP" > logs/wda-install.log 2>&1 \
  || { tail -5 logs/wda-install.log; echo "❌ Cài thất bại (iPhone khoá? hết suất 3 app tự ký?)."; exit 1; }

show
echo "✅ Xong. Chạy ./scripts/start-all.sh để dùng."
