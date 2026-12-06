import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import test from "node:test";

import worker from "./src/index.js";

const DATA_SOURCE = "00000000-0000-0000-0000-000000000000";

function baseEnv(overrides = {}) {
  return {
    ROUTINE_URL: "https://example.com/your-agent-webhook",
    ROUTINE_WEBHOOK_SECRET: "test-bearer",
    RELAY_PATH_SECRET: "test-path",
    NOTION_VERIFICATION_TOKEN: "test-verification",
    DATA_SOURCE_ID: DATA_SOURCE,
    ALLOWED_EVENTS: "page.created,page.properties_updated",
    ...overrides,
  };
}

function signedBody(raw, token = "test-verification") {
  const digest = createHmac("sha256", token).update(raw).digest("hex");
  return `sha256=${digest}`;
}

function pageEvent(overrides = {}) {
  return JSON.stringify({
    id: "evt-1",
    type: "page.created",
    timestamp: "2026-12-06T12:00:00.000Z",
    entity: { id: "page-1" },
    authors: [],
    data: {
      parent: { id: "db-1", data_source_id: DATA_SOURCE },
      updated_properties: ["Status"],
    },
    ...overrides,
  });
}

function installFetch() {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response("ok");
  };
  return calls;
}

function requestContext() {
  const pending = [];
  return {
    ctx: {
      waitUntil(promise) {
        pending.push(promise);
      },
    },
    drain() {
      return Promise.all(pending);
    },
  };
}

function post(raw, { path = "/n/test-path", signature } = {}) {
  return new Request(`https://relay.example${path}`, {
    method: "POST",
    body: raw,
    headers: signature ? { "X-Notion-Signature": signature } : {},
  });
}

async function invoke(raw, env, { path, signature } = {}) {
  const calls = installFetch();
  const { ctx, drain } = requestContext();
  const response = await worker.fetch(post(raw, { path, signature }), env, ctx);
  await drain();
  return { response, calls };
}

function captureLogs(fn) {
  const logs = [];
  const errors = [];
  const originalLog = console.log;
  const originalError = console.error;
  console.log = (line) => logs.push(String(line));
  console.error = (line) => errors.push(String(line));
  return Promise.resolve()
    .then(fn)
    .finally(() => {
      console.log = originalLog;
      console.error = originalError;
    })
    .then((value) => ({ value, logs, errors }));
}

test("forwards a signed page event and acks Notion", async () => {
  const raw = pageEvent();
  const { response, calls } = await invoke(raw, baseEnv(), { signature: signedBody(raw) });
  assert.equal(response.status, 200);
  assert.equal(await response.text(), "ok");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "https://example.com/your-agent-webhook");
  assert.equal(calls[0].options.headers.Authorization, "Bearer test-bearer");
  assert.equal(calls[0].options.headers["Content-Type"], "application/json");
  const forwarded = JSON.parse(calls[0].options.body);
  assert.equal(forwarded.source, "notion");
  assert.equal(forwarded.event_id, "evt-1");
  assert.equal(forwarded.type, "page.created");
  assert.equal(forwarded.page_id, "page-1");
  assert.deepEqual(forwarded.updated_properties, ["Status"]);
  assert.equal(Object.hasOwn(forwarded, "verification_token"), false);
});

test("rejects a bad signature and does not forward", async () => {
  const raw = pageEvent();
  const { response, calls } = await invoke(raw, baseEnv(), { signature: "sha256=deadbeef" });
  assert.equal(response.status, 401);
  assert.equal(await response.text(), "bad signature");
  assert.equal(calls.length, 0);
});

test("fails closed until the Notion verification token is configured", async () => {
  const raw = pageEvent();
  const env = baseEnv({ NOTION_VERIFICATION_TOKEN: "" });
  const { response, calls } = await invoke(raw, env, { signature: signedBody(raw) });
  assert.equal(response.status, 401);
  assert.equal(await response.text(), "not configured");
  assert.equal(calls.length, 0);
});

test("unknown path is a 404 and the path secret is not logged", async () => {
  const raw = pageEvent();
  const secret = "test-path";
  const captured = await captureLogs(() =>
    invoke(raw, baseEnv(), { path: "/n/someone-else", signature: signedBody(raw) }),
  );
  assert.equal(captured.value.response.status, 404);
  assert.equal(captured.value.calls.length, 0);
  const combined = [...captured.logs, ...captured.errors].join("\n");
  assert.equal(combined.includes(secret), false);
  assert.equal(combined.includes("someone-else"), false);
});

test("ignores a different database after a valid signature", async () => {
  const raw = pageEvent({
    id: "evt-2",
    data: { parent: { id: "other-database", data_source_id: "11111111-1111-1111-1111-111111111111" } },
  });
  const { response, calls } = await invoke(raw, baseEnv(), { signature: signedBody(raw) });
  assert.equal(response.status, 200);
  assert.equal(await response.text(), "ignored");
  assert.equal(calls.length, 0);
});

test("matches a database id with or without dashes", async () => {
  const raw = pageEvent({
    data: { parent: { id: "aaaaaaaabbbbccccddddeeeeeeeeeeee" } },
  });
  const env = baseEnv({
    DATA_SOURCE_ID: "",
    DATABASE_ID: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
  });
  const { response, calls } = await invoke(raw, env, { signature: signedBody(raw) });
  assert.equal(response.status, 200);
  assert.equal(calls.length, 1);
});

test("ignores event types outside ALLOWED_EVENTS", async () => {
  const raw = pageEvent({ type: "page.deleted" });
  const { response, calls } = await invoke(raw, baseEnv(), { signature: signedBody(raw) });
  assert.equal(response.status, 200);
  assert.equal(await response.text(), "ignored");
  assert.equal(calls.length, 0);
});

test("forwards the one-time handshake without a signature and does not log the token", async () => {
  const token = "handshake-token";
  const raw = JSON.stringify({ verification_token: token });
  const captured = await captureLogs(() => invoke(raw, baseEnv({ NOTION_VERIFICATION_TOKEN: "" })));
  assert.equal(captured.value.response.status, 200);
  assert.equal(captured.value.calls.length, 1);
  const forwarded = JSON.parse(captured.value.calls[0].options.body);
  assert.equal(forwarded.source, "notion-handshake");
  assert.equal(forwarded.verification_token, token);
  const combined = [...captured.logs, ...captured.errors].join("\n");
  assert.match(combined, /notion_handshake/);
  assert.equal(combined.includes(token), false);
});

test("acks Notion when the bearer secret is missing and does not call the agent", async () => {
  const raw = pageEvent();
  const env = baseEnv({ ROUTINE_WEBHOOK_SECRET: "" });
  const captured = await captureLogs(() => invoke(raw, env, { signature: signedBody(raw) }));
  assert.equal(captured.value.response.status, 200);
  assert.equal(captured.value.calls.length, 0);
  assert.match(captured.errors.join("\n"), /routine_secret_missing/);
});

test("rejects malformed JSON", async () => {
  const { response, calls } = await invoke("{", baseEnv(), { signature: "sha256=irrelevant" });
  assert.equal(response.status, 400);
  assert.equal(calls.length, 0);
});

test("non-POST requests ack without forwarding", async () => {
  const calls = installFetch();
  const { ctx, drain } = requestContext();
  const response = await worker.fetch(new Request("https://relay.example/n/test-path"), baseEnv(), ctx);
  await drain();
  assert.equal(response.status, 200);
  assert.equal(calls.length, 0);
});
