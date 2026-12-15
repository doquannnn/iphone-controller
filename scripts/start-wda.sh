#!/bin/zsh
# Chỉ chạy WebDriverAgent trên iPhone (bản đã build sẵn trong ./build), không bật cầu nối.
# Giữ cửa sổ Terminal này mở; Ctrl+C để dừng WDA.
set -e
cd "${0:A:h}/.."
source scripts/lib/common.sh
echo "Mở khoá iPhone và để màn hình sáng. Log: logs/wda-run.log"
xcodebuild -project "$WDA_PROJECT" -scheme WebDriverAgentRunner \
  -destination "id=$UDID" -derivedDataPath ./build \
  test-without-building 2>&1 | tee logs/wda-run.log | grep --line-buffered -E 'ServerURLHere|error|Testing failed|\*\* TEST'
