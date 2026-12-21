// 로컬 LLM 데일리 정시 실행 Worker.
// 예약 시각에 GitHub Actions workflow_dispatch를 한 번 요청한다.
// 중복 발송을 막기 위해 실패해도 다시 요청하지 않는다(늦게 오는 GitHub 예약이 예비로 남아 있음).

export const WORKFLOW = "local-llm-news.yml";
export const MAX_LATE_MS = 30 * 60 * 1000; // 30분 넘게 늦은 예약은 실행하지 않는다

export async function dispatch(env, fetchImpl = fetch) {
  if (!env.GITHUB_TOKEN) throw new Error("GITHUB_TOKEN 비밀값이 없습니다.");
  const url = `https://api.github.com/repos/${env.GITHUB_REPOSITORY}/actions/workflows/${WORKFLOW}/dispatches`;
  const response = await fetchImpl(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "local-llm-news-trigger",
    },
    body: JSON.stringify({ ref: "main", inputs: { dry_run: "false", trigger: "cloudflare" } }),
    signal: AbortSignal.timeout(15000),
  });
  if (response.status !== 204) throw new Error(`GitHub 실행 요청 실패: HTTP ${response.status}`);
}

export async function handleScheduled(event, env, fetchImpl = fetch, now = Date.now()) {
  const lateMs = now - event.scheduledTime;
  if (lateMs > MAX_LATE_MS) {
    console.log(`trigger: 예약보다 ${Math.round(lateMs / 60000)}분 늦어 실행하지 않음`);
    return "skipped";
  }
  await dispatch(env, fetchImpl);
  console.log("trigger: local-llm-news 실행 요청 완료");
  return "dispatched";
}

export default {
  fetch() {
    return new Response("Not found", { status: 404 });
  },
  async scheduled(event, env) {
    await handleScheduled(event, env);
  },
};
