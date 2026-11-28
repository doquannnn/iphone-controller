#!/opt/homebrew/bin/node
// Cầu nối để mobile-mcp chạy qua Wi-Fi (hoặc cáp) mà không cần go-ios:
//   127.0.0.1:8100  -> [IP tunnel CoreDevice của iPhone]:8100  (WDA)
//   127.0.0.1:60105 -> chỉ mở cổng: mobile-mcp kiểm tra cổng này để biết "tunnel đang chạy";
//                      tunnel thật là tunnel CoreDevice do macOS tự dựng.
import net from "node:net";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const UDID = process.env.UDID || "00008150-0019256E1AE1401C";
const WDA_PORT = 8100;
let cachedIp = null;
let lastLogged;

function tunnelIp() {
  const dir = mkdtempSync(join(tmpdir(), "bridge-"));
  try {
    execFileSync("xcrun", ["devicectl", "device", "info", "details", "--device", UDID,
      "--json-output", join(dir, "o.json")], { stdio: "ignore", timeout: 60000 });
    const cp = JSON.parse(readFileSync(join(dir, "o.json"), "utf8")).result.connectionProperties;
    return { ip: cp.tunnelIPAddress, transport: cp.transportType };
  } catch { return { ip: null }; }
  finally { rmSync(dir, { recursive: true, force: true }); }
}

function refresh() {
  const { ip, transport } = tunnelIp();
const state = ip ? `${transport}/${ip}` : "none";
  if (state !== lastLogged) {
    console.log(ip ? `[bridge] iPhone qua ${transport === "wired" ? "cáp" : "Wi-Fi"}, tunnel ${ip}`
                   : "[bridge] chưa thấy iPhone (khoá máy? khác Wi-Fi?)");
    lastLogged = state;
  }
  cachedIp = ip;
  return ip;
}

function relay(client, retried = false) {
  const ip = cachedIp || refresh();
  if (!ip) return client.destroy();
  const up = net.connect({ host: ip, port: WDA_PORT, family: 6 });
  up.setNoDelay(true); client.setNoDelay(true);
  up.once("connect", () => { client.pipe(up); up.pipe(client); });
  up.once("error", () => {
    // IP tunnel có thể đổi khi iPhone đổi cáp <-> Wi-Fi: lấy lại một lần
    if (!retried) { cachedIp = null; relay(client, true); } else client.destroy();
  });
  client.once("error", () => up.destroy());
  client.once("close", () => up.destroy());
  up.once("close", () => client.destroy());
}

net.createServer((c) => relay(c)).listen(WDA_PORT, "127.0.0.1", () =>
  console.log(`[bridge] 127.0.0.1:${WDA_PORT} -> WDA trên iPhone`));
net.createServer((c) => c.end()).listen(60105, "127.0.0.1", () =>
  console.log("[bridge] 127.0.0.1:60105 mở (báo tunnel cho mobile-mcp)"));
refresh();
setInterval(refresh, 30000);
