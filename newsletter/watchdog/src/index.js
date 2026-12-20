// No public recovery endpoint. The GitHub token stays in Worker Secrets.
export function koreanClock(now) {
  const local = new Date(now.getTime() + 9 * 60 * 60 * 1000);
  return { day: local.toISOString().slice(0, 10), minute: local.getUTCHours() * 60 + local.getUTCMinutes() };
}

async function github(env, path, options = {}, fetcher = fetch) {
  const response = await fetcher(`https://api.github.com/repos/${env.GITHUB_REPOSITORY}${path ? `/${path}` : ""}`, {
    ...options,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "labor-newsletter-watchdog",
      "Content-Type": "application/json",
    },
    redirect: "manual",
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw Object.assign(new Error("GitHub request failed"), { safeCode: `github_http_${response.status}` });
  return response.status === 204 ? null : response.json();
}

export async function inspect(env, day, fetcher = fetch) {
  if (!/^[\w.-]+\/[\w.-]+$/.test(env.GITHUB_REPOSITORY) || !env.GITHUB_TOKEN) {
    throw Object.assign(new Error("Missing or invalid configuration"), { safeCode: "configuration_invalid" });
  }
  const workflow = await github(env, "actions/workflows/newsletter.yml", {}, fetcher);
  if (workflow.state !== "active" || workflow.path !== ".github/workflows/newsletter.yml") {
    throw Object.assign(new Error("Workflow is not active at expected path"), { safeCode: "workflow_inactive" });
  }
  const repo = await github(env, "", {}, fetcher);
  if (repo.default_branch !== "main" || repo.archived) throw Object.assign(new Error("Unexpected repository state"), { safeCode: "repository_state" });
  let count = 0;
  let total = 0;
  let foundLive = false;
  for (let page = 1; page <= 10; page++) {
    const query = new URLSearchParams({
      branch: "main", created: `>=${day}T00:00:00+09:00`, per_page: "100", page: String(page),
    });
    const data = await github(env, `actions/workflows/newsletter.yml/runs?${query}`, {}, fetcher);
    if (!Array.isArray(data.workflow_runs) || !Number.isInteger(data.total_count) || data.total_count < 0) {
      throw Object.assign(new Error("Invalid run response"), { safeCode: "run_response_invalid" });
    }
    total = Math.max(total, data.total_count);
    for (const run of data.workflow_runs) {
      if (run.head_branch !== "main" || run.workflow_id !== workflow.id
          || run.head_repository?.full_name !== env.GITHUB_REPOSITORY
          || typeof run.display_title !== "string") throw Object.assign(new Error("Unexpected run record"), { safeCode: "run_record_unexpected" });
      // Only explicitly named manual previews can be ignored; unknown runs block recovery.
      if (!(run.event === "workflow_dispatch" && run.display_title.startsWith("DRY_RUN |"))) {
        foundLive = true;
      }
    }
    count += data.workflow_runs.length;
    if (data.workflow_runs.length < 100) {
      if (count < total) throw Object.assign(new Error("Incomplete run history"), { safeCode: "run_history_incomplete" });
      return foundLive ? "existing_live_attempt" : "no_live_attempt";
    }
  }
  throw Object.assign(new Error("Run history pagination limit reached"), { safeCode: "run_history_limit" });
}

export async function recover(env, storage, clock = () => new Date(), fetcher = fetch) {
  const now = clock();
  const { day, minute } = koreanClock(now);
  // Do not dispatch stale cron events or run late after the email deadline.
  if (minute < 8 * 60 + 40 || minute >= 9 * 60) return "outside_recovery_window";
  const status = await inspect(env, day, fetcher);
  if (status !== "no_live_attempt") return status;
  if (env.RECOVERY_ENABLED !== "true") return "observe_only_missing_run";
  // Persist BEFORE the external side effect. Timeout/crash never causes a second POST.
  const claimed = await storage.transaction(async (txn) => {
    const previous = await txn.get("lastAttempt");
    if (previous && previous.day >= day) return false;
    await txn.put("lastAttempt", { day, claimedAt: now.toISOString() });
    return true;
  });
  if (!claimed) return "daily_attempt_already_claimed";
  // Close most of the inspection/dispatch race. The workflow's own concurrency and
  // persistent delivery checks remain the final guard if a schedule starts now.
  if (await inspect(env, day, fetcher) !== "no_live_attempt") return "live_attempt_appeared";
  const current = koreanClock(clock());
  if (current.day !== day || current.minute >= 9 * 60) return "recovery_window_expired";
  await github(env, "actions/workflows/newsletter.yml/dispatches", {
    method: "POST", body: JSON.stringify({ ref: "main", inputs: { dry_run: false } }),
  }, fetcher);
  return "recovery_requested"; // Accepted is NOT the same as delivered.
}

export class RecoveryCoordinator {
  constructor(state, env) { this.state = state; this.env = env; }

  async fetch(request = new Request("https://internal/check")) {
    // Do not print exception messages: transport errors may contain credentials.
    try {
      const result = new URL(request.url).pathname === "/verify"
        ? `verification_${await inspect(this.env, koreanClock(new Date()).day)}`
        : await recover(this.env, this.state.storage);
      console.log(JSON.stringify({ day: koreanClock(new Date()).day, result }));
      return new Response(result);
    } catch (error) {
      const allowed = new Set(["configuration_invalid", "workflow_inactive", "repository_state", "run_response_invalid",
        "run_record_unexpected", "run_history_incomplete", "run_history_limit"]);
      const reason = allowed.has(error.safeCode) || /^github_http_[1-5][0-9]{2}$/.test(error.safeCode ?? "")
        ? error.safeCode : "unexpected_error";
      console.error(`watchdog: inspection/recovery unconfirmed; reason=${reason}; no automatic retry.`);
      return new Response("watchdog_error", { status: 503 });
    }
  }
}

export default {
  fetch() { return new Response("Not found", { status: 404 }); },
  async scheduled(_event, env) {
    // Temporary integration checks can only read GitHub. Even when recovery is
    // enabled, this path never reaches recover() or writes a recovery claim.
    const verification = _event.cron === env.VERIFY_CRON && Boolean(env.VERIFY_CRON);
    if (verification) {
      const until = Date.parse(env.VERIFY_UNTIL);
      if (!Number.isFinite(until) || Date.now() > until) return;
    } else if (_event.cron && _event.cron !== "40 23 * * *") {
      return;
    }
    const id = env.RECOVERY.idFromName(env.GITHUB_REPOSITORY);
    const response = await env.RECOVERY.get(id).fetch(`https://internal/${verification ? "verify" : "check"}`);
    if (!response.ok) throw new Error("Watchdog check failed; independent missed-ping email remains active");
    // Separate check for the watchdog itself; never ping the delivery check here.
    if (env.WATCHDOG_HEALTHCHECK_URL) {
      try {
        const url = new URL(env.WATCHDOG_HEALTHCHECK_URL);
        if (url.origin !== "https://hc-ping.com" || url.username || url.password
            || url.search || url.hash || !/^\/[^/]+$/.test(url.pathname)) {
          throw new Error("Invalid watchdog monitoring URL");
        }
        const ping = await fetch(url, { redirect: "manual", signal: AbortSignal.timeout(10000) });
        if (!ping.ok) throw new Error("Watchdog heartbeat unconfirmed");
        console.log(verification ? "watchdog: verification heartbeat confirmed" : "watchdog: scheduled heartbeat confirmed");
      } catch {
        throw new Error("Watchdog heartbeat unconfirmed; check monitoring settings");
      }
    }
  },
};
