#!/opt/homebrew/bin/node
// "go-ios" giả, dùng xcrun devicectl của Apple bên dưới — chạy được cả qua cáp lẫn Wi-Fi
// (go-ios thật chỉ thấy iPhone khi cắm cáp). mobile-mcp gọi file này qua GO_IOS_PATH.
//
// Hỗ trợ đúng các lệnh mobile-mcp 1.0.20 (lib/ios.js) dùng:
//   version | list | info --udid X | --udid X info
//   --udid X launch <bundle> [args...] | kill <bundle> | apps --all --list
//   --udid X install --path <app> | uninstall --bundleid <id> (hoặc uninstall <id>)
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

function devicectl(args, { json = true } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "iosdc-"));
  const out = join(dir, "out.json");
  try {
    execFileSync("xcrun", ["devicectl", ...args, ...(json ? ["--json-output", out] : [])], {
      stdio: ["ignore", "ignore", "pipe"],
      timeout: 120000,
    });
    return json ? JSON.parse(readFileSync(out, "utf8")).result : null;
  } catch (e) {
    let msg = e.stderr?.toString().trim() || e.message;
    try { msg = JSON.parse(readFileSync(out, "utf8")).error?.userInfo?.NSLocalizedDescription?.string || msg; } catch {}
    process.stderr.write(msg + "\n");
    process.exit(1);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

const print = (o) => process.stdout.write((typeof o === "string" ? o : JSON.stringify(o)) + "\n");

// Tách --udid ở bất kỳ vị trí nào
let argv = process.argv.slice(2);
let udid;
const ui = argv.indexOf("--udid");
if (ui >= 0) { udid = argv[ui + 1]; argv.splice(ui, 2); }
const eq = argv.findIndex((a) => a.startsWith("--udid="));
if (eq >= 0) { udid = argv[eq].slice(7); argv.splice(eq, 1); }

function physicalDevices() {
  return devicectl(["list", "devices"]).devices.filter(
    (d) => d.hardwareProperties?.reality === "physical" &&
           d.hardwareProperties?.platform === "iOS" &&
           d.connectionProperties?.tunnelState === "connected",
  );
}
function findDevice(id) {
  const d = physicalDevices().find((x) => x.hardwareProperties.udid === id);
  if (!d) { process.stderr.write(`device ${id} not connected\n`); process.exit(1); }
  return d;
}
const need = () => udid || physicalDevices()[0]?.hardwareProperties.udid ||
  (process.stderr.write("no device\n"), process.exit(1));

const [cmd, ...rest] = argv;
switch (cmd) {
  case "version":
    print({ version: "1.3.2" }); // mobile-mcp chỉ kiểm tra có dạng x.y.z
    break;

  case "list":
    print({ deviceList: physicalDevices().map((d) => d.hardwareProperties.udid) });
    break;

  case "info": {
    const d = findDevice(need());
    print({
      DeviceName: d.deviceProperties.name,
      ProductVersion: d.deviceProperties.osVersionNumber,
      ProductType: d.hardwareProperties.productType,
      UniqueDeviceID: d.hardwareProperties.udid,
      ConnectionType: d.connectionProperties.transportType === "wired" ? "USB" : "Network",
    });
    break;
  }

  case "launch": {
    const [bundle, ...appArgs] = rest;
    devicectl(["device", "process", "launch", "--device", need(), "--terminate-existing", bundle, ...appArgs]);
    print({ msg: "Process launched", bundleID: bundle });
    break;
  }

  case "kill": {
    const bundle = rest[0];
    const dev = need();
    const app = devicectl(["device", "info", "apps", "--device", dev, "--include-all-apps", "--bundle-id", bundle]).apps[0];
    if (!app) { process.stderr.write(`app ${bundle} not installed\n`); process.exit(1); }
    const prefix = decodeURI(app.url).replace(/^file:\/\//, "").replace(/\/$/, "");
    const procs = devicectl(["device", "info", "processes", "--device", dev]).runningProcesses
      .filter((p) => decodeURI(p.executable || "").replace(/^file:\/\//, "").startsWith(prefix + "/"));
    for (const p of procs) devicectl(["device", "process", "terminate", "--device", dev, "--pid", String(p.processIdentifier)]);
    print({ msg: procs.length ? "killed" : "not running", bundleID: bundle });
    break;
  }

  case "apps": {
    const apps = devicectl(["device", "info", "apps", "--device", need(), "--include-all-apps"]).apps;
    // mobile-mcp tách mỗi dòng bằng dấu cách: "<bundleId> <tên>"
    print(apps.map((a) => `${a.bundleIdentifier} ${a.name}`).join("\n"));
    break;
  }

  case "install": {
    const pi = rest.indexOf("--path");
    const path = pi >= 0 ? rest[pi + 1] : (rest.find((a) => a.startsWith("--path=")) || "").slice(7);
    devicectl(["device", "install", "app", "--device", need(), path]);
    print({ msg: "installed", path });
    break;
  }

  case "uninstall": {
    const bi = rest.indexOf("--bundleid");
    const bundle = bi >= 0 ? rest[bi + 1] : rest[0];
    devicectl(["device", "uninstall", "app", "--device", need(), bundle]);
    print({ msg: "uninstalled", bundleID: bundle });
    break;
  }

  default:
    process.stderr.write(`ios-devicectl: lệnh không hỗ trợ: ${argv.join(" ")}\n`);
    process.exit(2);
}
