#!/bin/zsh
# Kiểm tra WDA còn sống không, gọi thẳng IP tunnel CoreDevice (cáp hoặc Wi-Fi), không qua cầu nối.
# Lấy IP từ devicectl vì tên *.coredevice.local qua mDNS đôi khi không phân giải được.
cd "${0:A:h}/.."
source scripts/lib/common.sh
IP=$(devicectl_field details connectionProperties.tunnelIPAddress)
[ -z "$IP" ] && { echo "Không lấy được IP tunnel (iPhone chưa kết nối?)"; exit 1; }
echo "WDA: http://[$IP]:8100"
curl -s -m 5 "http://[$IP]:8100/status" || { echo "WDA không phản hồi"; exit 1; }
