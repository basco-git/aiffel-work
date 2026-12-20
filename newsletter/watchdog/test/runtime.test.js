import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { Miniflare, convertV4MiniflareOptions } from "miniflare";

const source = await readFile(new URL("../src/index.js", import.meta.url), "utf8");
// Use the actual deployed scheduled handler and SQLite Durable Object. The only
// test shim is a local HTTP entrypoint; it is NEVER deployed to Cloudflare.
const script = source.replace("export default {", "const deployed = {") + `
export default { async fetch(request, env) {
  try { await deployed.scheduled({cron: env.VERIFY_CRON}, env); return new Response('verified'); }
  catch { return new Response('verification_failed', {status:503}); }
}};`;

for (const status of [200, 302, 403]) {
  test(`Cloudflare runtime: read-only inspection and heartbeat with repository HTTP ${status}`, async () => {
    const calls = [];
    const mf = new Miniflare(convertV4MiniflareOptions({
      modules: true, script, compatibilityDate: "2026-12-19",
      durableObjects: { RECOVERY: { className: "RecoveryCoordinator", useSQLite: true } },
      bindings: {
        GITHUB_REPOSITORY: "owner/repo", GITHUB_TOKEN: "dummy-not-real",
        RECOVERY_ENABLED: "true", VERIFY_CRON: "*/2 * * * *",
        VERIFY_UNTIL: new Date(Date.now() + 60000).toISOString(),
        WATCHDOG_HEALTHCHECK_URL: "https://hc-ping.com/dummy-not-real",
      },
      outboundService: async (request) => {
        const url = new URL(request.url);
        calls.push({ url: url.href, method: request.method });
        assert.equal(request.method, "GET", "No live dispatch is allowed in verification");
        if (url.hostname === "hc-ping.com") return new Response("OK");
        if (url.pathname.endsWith("/newsletter.yml")) return Response.json({ id: 42, state: "active", path: ".github/workflows/newsletter.yml" });
        if (url.pathname.endsWith("/runs")) return Response.json({ total_count: 1, workflow_runs: [{
          head_branch: "main", workflow_id: 42, head_repository: { full_name: "owner/repo" },
          event: "workflow_dispatch", display_title: "LIVE | workflow_dispatch",
        }] });
        assert.equal(url.pathname, "/repos/owner/repo");
        return status === 200 ? Response.json({ default_branch: "main", archived: false })
          : new Response(null, { status, headers: { Location: "https://must-not-follow.example/" } });
      },
    }));
    try {
      const response = await mf.dispatchFetch("https://local-test/");
      assert.equal(response.status, status === 200 ? 200 : 503);
      assert.equal(calls.some((call) => call.url.startsWith("https://hc-ping.com/")), status === 200);
      assert.equal(calls.some((call) => call.url.includes("must-not-follow")), false);
      assert.equal(calls.some((call) => call.method === "POST"), false);
    } finally {
      await mf.dispose();
    }
  });
}
