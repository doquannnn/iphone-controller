#!/usr/bin/env -S python3 -I
"""PreToolUse hook: chặn hai việc repo này không cho phép (exit 2 = chặn, stderr gửi lại cho Claude).

1. Đặt lịch chạy tự động scripts/resign-wda.sh (cron, launchd, tác vụ hẹn giờ của Claude):
   ký lại lúc iPhone khoá có thể làm Apple ID bị đăng xuất khỏi Xcode.
2. Ép thêm vào git nội dung Apple đã tải (knowledge/ios/raw/, index.sqlite): bản quyền Apple, chỉ giữ cục bộ.
"""
import json
import re
import sys

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)

tool = data.get("tool_name", "")
inp = json.dumps(data.get("tool_input", {}), ensure_ascii=False)
cmd = data.get("tool_input", {}).get("command", "") if tool == "Bash" else ""


def block(msg: str):
    print(msg, file=sys.stderr)
    sys.exit(2)


SCHEDULERS = re.compile(r"\b(crontab|launchctl|at\s+-|LaunchAgents|LaunchDaemons)\b")
if "resign-wda" in inp and (
    tool in ("CronCreate", "ScheduleWakeup", "RemoteTrigger")
    or tool.startswith("mcp__scheduled-tasks__")
    or (cmd and SCHEDULERS.search(cmd))
):
    block("Không đặt lịch chạy tự động scripts/resign-wda.sh: chỉ ký lại khi người dùng có mặt và iPhone đang mở khoá (xem README).")

if cmd and re.search(r"\bgit\s+add\b.*(\s-f\b|--force)", cmd) and re.search(r"knowledge/ios/(raw|index\.sqlite)|\s\.(\s|$)", cmd):
    block("Không commit knowledge/ios/raw/ hay index.sqlite: nội dung bản quyền Apple, chỉ giữ cục bộ (đã gitignore).")

sys.exit(0)
