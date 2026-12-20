// Run an expiring, read-only scheduled integration check on the deployed Worker.
// Credentials remain in Cloudflare Secrets. Never stream raw tail logs.
import { spawn } from "node:child_process";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const cli = path.join(root, "node_modules/wrangler/bin/wrangler.js");
const baseFile = path.join(root, "wrangler.jsonc");
const temporary = path.join(root, ".wrangler/verify-live.json");
const config = JSON.parse(await readFile(baseFile, "utf8"));
const recoveryState = config.vars.RECOVERY_ENABLED === "true" ? "enabled" : "disabled";
const until = new Date(Date.now() + 30 * 60 * 1000).toISOString();
config.main = path.join(root, config.main);
config.triggers.crons.push("*/2 * * * *");
config.vars.VERIFY_CRON = "*/2 * * * *";
config.vars.VERIFY_UNTIL = until;
await mkdir(path.dirname(temporary), { recursive: true });
await writeFile(temporary, JSON.stringify(config, null, 2));

async function deploy(file) {
  await new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [cli, "deploy", "--config", file], {
      cwd: root, stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, WRANGLER_SEND_METRICS: "false" },
    });
    // Avoid logging returned env/config. Wrangler already masks secrets, but keep
    // this harness's output restricted to fixed status messages regardless.
    child.stdout.resume(); child.stderr.resume();
    child.on("error", reject);
    child.on("close", (code) => code === 0 ? resolve() : reject(new Error("Deployment failed; inspect Cloudflare dashboard")));
  });
}

let tail;
let timer;
let restoreNeeded = false;
try {
  let buffer = "";
  const event = new Promise((resolve, reject) => {
    tail = spawn(process.execPath, [cli, "tail", config.name, "--format", "json"], {
      cwd: root, stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, WRANGLER_SEND_METRICS: "false" },
    });
    tail.stderr.resume();
    tail.on("error", reject);
    tail.on("close", () => reject(new Error("Live log connection ended before verification")));
    tail.stdout.on("data", (chunk) => {
      buffer = (buffer + chunk.toString()).slice(-131072);
      if (buffer.includes("verification_existing_live_attempt")
          && buffer.includes("watchdog: verification heartbeat confirmed")) resolve();
      if (buffer.includes("watchdog_error") || buffer.includes("watchdog: inspection/recovery unconfirmed")) {
        const code = buffer.match(/reason=([a-z0-9_]+)/)?.[1] ?? "unknown";
        reject(new Error(`Read-only GitHub inspection failed (${code}); no dispatch requested`));
      }
    });
    timer = setTimeout(() => reject(new Error("No verified event within 30 minutes")), 30 * 60 * 1000);
  });
  // Attach rejection handling before deployment, so early tail failure is safe.
  const outcome = event.then(() => null, (error) => error);
  restoreNeeded = true;
  await deploy(temporary);
  console.log(`Temporary read-only test deployed; expires at ${until}. Waiting for scheduled event (up to 30 minutes).`);
  const error = await outcome;
  if (error) throw error;
  console.log("VERIFIED: deployed Worker read today's existing LIVE attempt and received a successful watchdog ping response. No dispatch requested.");
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
} finally {
  clearTimeout(timer);
  if (tail) tail.kill();
  if (restoreNeeded) {
    try {
      await deploy(baseFile);
      console.log(`RESTORED: only the normal 08:40 KST schedule remains; recovery is ${recoveryState} as configured.`);
    } catch {
      console.error("CLEANUP FAILED: restore wrangler.jsonc deployment. Test path automatically expires after 30 minutes and cannot dispatch.");
      process.exitCode = 1;
    }
  }
}
