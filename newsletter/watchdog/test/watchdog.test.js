import test from "node:test";
import assert from "node:assert/strict";
import worker, { inspect, koreanClock, recover, RecoveryCoordinator } from "../src/index.js";

const env = { GITHUB_REPOSITORY: "owner/repo", GITHUB_TOKEN: "private-test-token", RECOVERY_ENABLED: "true" };
const morning = () => new Date("2026-12-19T23:40:00Z");
const workflow = { id: 42, state: "active", path: ".github/workflows/newsletter.yml" };
const run = (extra = {}) => ({
  head_branch: "main", workflow_id: 42, head_repository: { full_name: "owner/repo" },
  event: "schedule", display_title: "LIVE | schedule", status: "completed", conclusion: "success", ...extra,
});

function storage() {
  const values = new Map();
  const store = { get: async (k) => values.get(k), put: async (k, v) => values.set(k, v) };
  // Serialize transactions like Durable Object storage.
  let tail = Promise.resolve();
  store.transaction = (fn) => {
    const result = tail.then(() => fn(store));
    tail = result.catch(() => {});
    return result;
  };
  return store;
}

function api(runs = [], options = {}) {
  const calls = [];
  let lookups = 0;
  const fetcher = async (input, init) => {
    calls.push({ input: String(input), init });
    assert.equal(init.redirect, "manual");
    if (String(input).endsWith("/dispatches")) {
      if (options.timeout) throw new Error("secret transport failure");
      return new Response(null, { status: options.dispatchStatus ?? 204 });
    }
    if (options.apiStatus) return new Response(null, { status: options.apiStatus });
    if (String(input).includes("/runs?")) {
      lookups++;
      const items = options.appears && lookups > 1 ? [run()] : runs;
      return Response.json({ total_count: options.total ?? items.length, workflow_runs: items });
    }
    if (String(input).endsWith("newsletter.yml")) return Response.json({ ...workflow, ...options.workflow });
    assert.equal(String(input), `https://api.github.com/repos/${env.GITHUB_REPOSITORY}`,
      "Repository metadata endpoint must not have a trailing slash (GitHub returns 404)");
    return Response.json({ default_branch: options.branch ?? "main", archived: false });
  };
  return { fetcher, calls, posts: () => calls.filter((c) => c.init.method === "POST") };
}

test("Korean date boundary and out-of-window events", async () => {
  assert.equal(koreanClock(new Date("2026-12-19T15:00:00Z")).day, "2026-12-20");
  const a = api();
  assert.equal(await recover(env, storage(), () => new Date("2026-12-20T00:10:00Z"), a.fetcher), "outside_recovery_window");
  assert.equal(a.calls.length, 0);
});

test("missing schedule dispatches once with LIVE input", async () => {
  const a = api(); const s = storage();
  assert.equal(await recover(env, s, morning, a.fetcher), "recovery_requested");
  assert.equal(await recover(env, s, morning, a.fetcher), "daily_attempt_already_claimed");
  assert.equal(a.posts().length, 1);
  assert.deepEqual(JSON.parse(a.posts()[0].init.body), { ref: "main", inputs: { dry_run: false } });
  assert.match(a.calls[2].input, /2026-12-20T00/);
});

test("concurrent cron invocations share a single persistent claim", async () => {
  const a = api(); const s = storage();
  await Promise.all([recover(env, s, morning, a.fetcher), recover(env, s, morning, a.fetcher)]);
  assert.equal(a.posts().length, 1);
});

test("observation is the default and never consumes a claim", async () => {
  const a = api(); const s = storage();
  assert.equal(await recover({ ...env, RECOVERY_ENABLED: "false" }, s, morning, a.fetcher), "observe_only_missing_run");
  assert.equal(a.posts().length, 0);
  assert.equal(await s.get("lastAttempt"), undefined);
});

test("repository metadata uses GitHub's canonical endpoint without trailing slash", async () => {
  const a = api();
  assert.equal(await inspect(env, "2026-12-20", a.fetcher), "no_live_attempt");
  assert.equal(a.calls[1].input, "https://api.github.com/repos/owner/repo");
});

for (const extra of [
  {}, { conclusion: "failure" }, { conclusion: "cancelled" },
  { status: "queued", conclusion: null }, { status: "in_progress", conclusion: null },
  { status: "waiting", conclusion: null }, { display_title: "unrecognized run" },
]) {
  test(`any live or unknown attempt blocks recovery: ${JSON.stringify(extra)}`, async () => {
    const a = api([run(extra)]);
    assert.equal(await recover(env, storage(), morning, a.fetcher), "existing_live_attempt");
    assert.equal(a.posts().length, 0);
  });
}

test("only explicit manual DRY_RUN can be ignored", async () => {
  const a = api([run({ event: "workflow_dispatch", display_title: "DRY_RUN | workflow_dispatch" })]);
  assert.equal(await recover(env, storage(), morning, a.fetcher), "recovery_requested");
  const b = api([run({ display_title: "DRY_RUN | schedule" })]);
  assert.equal(await recover(env, storage(), morning, b.fetcher), "existing_live_attempt");
});

test("a run appearing during recovery blocks dispatch", async () => {
  const a = api([], { appears: true });
  assert.equal(await recover(env, storage(), morning, a.fetcher), "live_attempt_appeared");
  assert.equal(a.posts().length, 0);
});

test("dispatch timeout or rejection consumes the daily claim, never blind retries", async () => {
  for (const option of [{ timeout: true }, { dispatchStatus: 403 }]) {
    const a = api([], option); const s = storage();
    await assert.rejects(recover(env, s, morning, a.fetcher));
    assert.equal(await recover(env, s, morning, a.fetcher), "daily_attempt_already_claimed");
    assert.equal(a.posts().length, 1);
  }
});

test("unknown API state, partial history, disabled workflow, wrong repository fail closed", async () => {
  for (const option of [{ apiStatus: 403 }, { total: 1 }, { workflow: { state: "disabled_manually" } }, { branch: "other" }]) {
    const a = api([], option);
    await assert.rejects(recover(env, storage(), morning, a.fetcher));
    assert.equal(a.posts().length, 0);
  }
  const a = api([run({ head_repository: { full_name: "untrusted/repo" } })]);
  await assert.rejects(inspect(env, "2026-12-20", a.fetcher));
});

test("full pages are followed; truncated history blocks", async () => {
  const preview = run({ event: "workflow_dispatch", display_title: "DRY_RUN | workflow_dispatch" });
  const a = api(Array(100).fill(preview), { total: 1001 });
  await assert.rejects(recover(env, storage(), morning, a.fetcher), /pagination/);
  assert.equal(a.posts().length, 0);
});

test("slow inspection cannot dispatch after cutoff", async () => {
  const a = api(); let n = 0;
  const clock = () => n++ === 0 ? morning() : new Date("2026-12-20T00:00:00Z");
  assert.equal(await recover(env, storage(), clock, a.fetcher), "recovery_window_expired");
  assert.equal(a.posts().length, 0);
});

test("public endpoint cannot request recovery", async () => {
  assert.equal((await worker.fetch(new Request("https://example.org/recover"))).status, 404);
});

test("coordinator masks errors instead of logging transport secrets", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: morning().getTime() });
  t.mock.method(console, "error", () => {});
  const coordinator = new RecoveryCoordinator({ storage: storage() }, {});
  const response = await coordinator.fetch();
  assert.equal(response.status, 503);
  assert.doesNotMatch(await response.text(), /private-test-token|secret transport failure/);
});

test("scheduled hook only pings the separate watchdog check", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url) => {
    calls.push(String(url));
    return new Response("OK");
  });
  const bound = { ...env, WATCHDOG_HEALTHCHECK_URL: "https://hc-ping.com/watchdog-test",
    RECOVERY: { idFromName: (name) => name, get: () => ({ fetch: async () => new Response("existing_live_attempt") }) } };
  await worker.scheduled({}, bound);
  assert.deepEqual(calls, ["https://hc-ping.com/watchdog-test"]);
});

test("failed inspection does not falsely report watchdog success", async (t) => {
  const network = t.mock.method(globalThis, "fetch", async () => new Response("OK"));
  const bound = { ...env, WATCHDOG_HEALTHCHECK_URL: "https://hc-ping.com/watchdog-test",
    RECOVERY: { idFromName: (name) => name, get: () => ({ fetch: async () => new Response("error", { status: 503 }) }) } };
  await assert.rejects(worker.scheduled({}, bound));
  assert.equal(network.mock.callCount(), 0);
});

test("watchdog ping errors are sanitized", async (t) => {
  t.mock.method(globalThis, "fetch", async () => { throw new Error("private-url-must-not-leak"); });
  const bound = { ...env, WATCHDOG_HEALTHCHECK_URL: "https://hc-ping.com/watchdog-test",
    RECOVERY: { idFromName: (name) => name, get: () => ({ fetch: async () => new Response("ok") }) } };
  await assert.rejects(worker.scheduled({}, bound), (error) => !error.message.includes("private-url"));
});

test("a successful second page is inspected rather than ignored", async () => {
  const base = api();
  const preview = run({ event: "workflow_dispatch", display_title: "DRY_RUN | workflow_dispatch" });
  const fetcher = (url, init) => {
    if (String(url).includes("/runs?")) {
      return Promise.resolve(Response.json({ total_count: 101,
        workflow_runs: new URL(url).searchParams.get("page") === "1" ? Array(100).fill(preview) : [run()],
      }));
    }
    return base.fetcher(url, init);
  };
  assert.equal(await inspect(env, "2026-12-20", fetcher), "existing_live_attempt");
});

test("internal verification reads GitHub but cannot dispatch or write claims", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: morning().getTime() });
  t.mock.method(console, "log", () => {});
  const a = api([run()]);
  t.mock.method(globalThis, "fetch", a.fetcher);
  const s = storage();
  const coordinator = new RecoveryCoordinator({ storage: s }, env);
  const response = await coordinator.fetch(new Request("https://internal/verify"));
  assert.equal(response.status, 200);
  assert.equal(await response.text(), "verification_existing_live_attempt");
  assert.equal(a.posts().length, 0);
  assert.equal(await s.get("lastAttempt"), undefined);
});

test("temporary scheduled verification never invokes the recovery path", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: morning().getTime() });
  const paths = [];
  const bound = { ...env, VERIFY_CRON: "*/2 * * * *", VERIFY_UNTIL: "2026-12-20T00:10:00Z",
    RECOVERY: { idFromName: (name) => name, get: () => ({ fetch: async (url) => {
      paths.push(new URL(url).pathname); return new Response("ok");
    } }) } };
  await worker.scheduled({ cron: "*/2 * * * *" }, bound);
  assert.deepEqual(paths, ["/verify"]);
  paths.length = 0;
  await worker.scheduled({ cron: "*/2 * * * *" }, { ...bound, VERIFY_UNTIL: "invalid" });
  await worker.scheduled({ cron: "*/2 * * * *" }, { ...bound, VERIFY_UNTIL: "2020-01-01" });
  await worker.scheduled({ cron: "unrecognized" }, bound);
  assert.deepEqual(paths, []);
});

test("verification exposes only a safe HTTP status code, not credential details", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: morning().getTime() });
  const log = t.mock.method(console, "error", () => {});
  t.mock.method(globalThis, "fetch", async () => new Response(null, { status: 403 }));
  const coordinator = new RecoveryCoordinator({ storage: storage() }, env);
  const response = await coordinator.fetch(new Request("https://internal/verify"));
  assert.equal(response.status, 503);
  const logged = log.mock.calls[0].arguments.join(" ");
  assert.match(logged, /reason=github_http_403/);
  assert.doesNotMatch(logged, /private-test-token/);
});
