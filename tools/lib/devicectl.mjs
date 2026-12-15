// Dùng chung cho tools/*.mjs: đọc config/device.env và gọi `xcrun devicectl ... --json-output`.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const ENV_FILE = fileURLToPath(new URL("../../config/device.env", import.meta.url));

// KEY=value từ config/device.env; biến môi trường cùng tên được ưu tiên.
export function deviceConfig(key) {
  if (process.env[key]) return process.env[key];
  for (const line of readFileSync(ENV_FILE, "utf8").split("\n")) {
    const m = line.match(/^\s*([A-Z_]+)=(.*)$/);
    if (m && m[1] === key) return m[2].trim();
  }
}

export const DEFAULT_UDID = deviceConfig("UDID");

// Chạy devicectl, trả `result` của JSON (hoặc null khi json=false). Lỗi: ném Error với thông điệp của devicectl.
export function devicectl(args, { json = true, timeout = 120000 } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "devicectl-"));
  const out = join(dir, "out.json");
  try {
    execFileSync("xcrun", ["devicectl", ...args, ...(json ? ["--json-output", out] : [])], {
      stdio: ["ignore", "ignore", "pipe"],
      timeout,
    });
    return json ? JSON.parse(readFileSync(out, "utf8")).result : null;
  } catch (e) {
    let msg = e.stderr?.toString().trim() || e.message;
    try { msg = JSON.parse(readFileSync(out, "utf8")).error?.userInfo?.NSLocalizedDescription?.string || msg; } catch {}
    throw new Error(msg);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}
