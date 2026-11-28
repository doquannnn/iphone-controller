#!/bin/zsh
# Chạy WebDriverAgent trên iPhone (bản đã build sẵn trong ./build).
# Giữ cửa sổ Terminal này mở; Ctrl+C để dừng WDA.
set -e
cd "${0:A:h}/.."
UDID="${UDID:-00008150-0019256E1AE1401C}"
mkdir -p logs
echo "Mở khoá iPhone và để màn hình sáng. Log: logs/wda-run.log"
xcodebuild -project WebDriverAgent/WebDriverAgent.xcodeproj \
  -scheme WebDriverAgentRunner \
  -destination "id=$UDID" \
  -derivedDataPath ./build \
  test-without-building 2>&1 | tee logs/wda-run.log | grep --line-buffered -E 'ServerURLHere|error|Testing failed|\*\* TEST'
