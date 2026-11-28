#!/bin/zsh
# Kiểm tra WDA còn sống không, qua tunnel CoreDevice (cáp hoặc Wi-Fi đều được).
# Lấy IP tunnel từ devicectl (tên *.coredevice.local qua mDNS đôi khi không phân giải được).
UDID="${UDID:-00008150-0019256E1AE1401C}"
J=$(mktemp -t devinfo)
xcrun devicectl device info details --device "$UDID" --json-output "$J" >/dev/null 2>&1
IP=$(/usr/bin/python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['result']['connectionProperties'].get('tunnelIPAddress',''))" "$J" 2>/dev/null)
rm -f "$J"
[ -z "$IP" ] && { echo "Không lấy được IP tunnel (iPhone chưa kết nối?)"; exit 1; }
echo "WDA: http://[$IP]:8100"
curl -s -m 5 "http://[$IP]:8100/status" || { echo "WDA không phản hồi"; exit 1; }
