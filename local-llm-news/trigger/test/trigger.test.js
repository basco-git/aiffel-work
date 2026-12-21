import { test } from "node:test";
import assert from "node:assert/strict";
import { dispatch, handleScheduled, MAX_LATE_MS } from "../src/index.js";

const env = { GITHUB_TOKEN: "test-token", GITHUB_REPOSITORY: "basco-git/aiffel-work" };

test("정시 예약이면 workflow_dispatch를 한 번 요청한다", async () => {
  const calls = [];
  const fake = async (url, init) => { calls.push({ url, init }); return { status: 204 }; };
  const result = await handleScheduled({ scheduledTime: 1000 }, env, fake, 1000 + 60_000);
  assert.equal(result, "dispatched");
  assert.equal(calls.length, 1);
  assert.match(calls[0].url, /actions\/workflows\/local-llm-news\.yml\/dispatches$/);
  const body = JSON.parse(calls[0].init.body);
  assert.deepEqual(body, { ref: "main", inputs: { dry_run: "false", trigger: "cloudflare" } });
});

test("30분 넘게 늦은 예약은 요청하지 않는다", async () => {
  let called = false;
  const fake = async () => { called = true; return { status: 204 }; };
  const result = await handleScheduled({ scheduledTime: 0 }, env, fake, MAX_LATE_MS + 1);
  assert.equal(result, "skipped");
  assert.equal(called, false);
});

test("GitHub가 204가 아니면 실패로 끝내고 다시 요청하지 않는다", async () => {
  let count = 0;
  const fake = async () => { count += 1; return { status: 403 }; };
  await assert.rejects(dispatch(env, fake), /HTTP 403/);
  assert.equal(count, 1);
});

test("토큰이 없으면 요청하지 않는다", async () => {
  await assert.rejects(dispatch({ GITHUB_REPOSITORY: "x/y" }, async () => ({ status: 204 })), /GITHUB_TOKEN/);
});
