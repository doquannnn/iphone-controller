#!/bin/zsh
# Dựng lại môi trường sau khi clone repo này về máy mới (mọi thứ nằm trong thư mục repo):
#   - WebDriverAgent v16.15.3 + patch ký app (Team Personal, Bundle ID com.doquan.WebDriverAgentRunner)
#   - mobile-mcp 1.0.20 vào ./mcp
# Sau đó: build WDA (xem README, mục "Ký lại") rồi ./scripts/start-all.sh
set -e
cd "${0:A:h}/.."

if [ ! -d WebDriverAgent ]; then
  git clone --depth 1 --branch v16.15.3 https://github.com/appium/WebDriverAgent.git WebDriverAgent
  git -C WebDriverAgent apply "$PWD/patches/wda-v16.15.3-signing.patch"
  echo "✅ WebDriverAgent đã clone + áp patch ký app."
  echo "   Nếu dùng Apple ID khác: mở WebDriverAgent/WebDriverAgent.xcodeproj, đổi Team và Bundle ID."
else
  echo "WebDriverAgent/ đã có — bỏ qua."
fi

if [ ! -d mcp/node_modules/@mobilenext/mobile-mcp ]; then
  npm install --prefix ./mcp --no-fund --no-audit @mobilenext/mobile-mcp@1.0.20
else
  echo "mcp/ đã có — bỏ qua."
fi

chmod +x scripts/*.sh tools/*.mjs
echo "Tiếp theo: ./scripts/resign-wda.sh --force   (build + ký + cài WDA; iPhone phải đang mở khoá)"
