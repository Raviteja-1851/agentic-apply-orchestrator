// Notion integration webhook -> Cursor routine webhook relay (Cloudflare Worker).
// Secrets/bindings (never hard-code):
//   ROUTINE_WEBHOOK_SECRET   (secret)  Bearer secret for the routine URL
//   NOTION_VERIFICATION_TOKEN(secret)  set AFTER Notion's handshake; enables signature check
//   RELAY_PATH_SECRET        (secret)  random string; Notion URL must be https://<worker>/n/<this>
// Vars (wrangler.toml): ROUTINE_URL, ALLOWED_EVENTS, DATA_SOURCE_ID, DATABASE_ID

const enc = new TextEncoder();

// Structured logs only. Never include the request path (it embeds RELAY_PATH_SECRET),
// the webhook body, the verification token, or the bearer secret.
function log(level, event, fields) {
  const line = JSON.stringify(fields ? { event, ...fields } : { event });
  if (level === "error") console.error(line);
  else console.log(line);
}

async function hmacHex(key, body) {
  const k = await crypto.subtle.importKey("raw", enc.encode(key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", k, enc.encode(body));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function safeEqual(a, b) {
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

async function forward(env, payload) {
  if (!env.ROUTINE_WEBHOOK_SECRET) {
    log("error", "routine_secret_missing");
    return;
  }
  const res = await fetch(env.ROUTINE_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${env.ROUTINE_WEBHOOK_SECRET}`,
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) log("error", "routine_forward_failed", { status: res.status });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method !== "POST") return new Response("ok", { status: 200 });
    if (env.RELAY_PATH_SECRET && url.pathname !== `/n/${env.RELAY_PATH_SECRET}`) {
      return new Response("not found", { status: 404 });
    }

    const raw = await request.text(); // raw bytes needed for signature
    let body;
    try { body = JSON.parse(raw); } catch { return new Response("bad json", { status: 400 }); }

    // 1) One-time subscription handshake: body = {"verification_token": "..."}
    //    Forward it to the routine so the agent can read it and hand it to the user
    //    (also visible in `wrangler tail`). No signature exists yet at this point.
    if (body.verification_token) {
      log("info", "notion_handshake");
      ctx.waitUntil(forward(env, { source: "notion-handshake", verification_token: body.verification_token }));
      return new Response("ok", { status: 200 });
    }

    // 2) Signature check; fail closed until NOTION_VERIFICATION_TOKEN is set
    if (!env.NOTION_VERIFICATION_TOKEN) return new Response("not configured", { status: 401 });
    {
      const expected = "sha256=" + (await hmacHex(env.NOTION_VERIFICATION_TOKEN, raw));
      const got = request.headers.get("X-Notion-Signature") || "";
      if (!safeEqual(expected, got)) return new Response("bad signature", { status: 401 });
    }

    // 3) Filter: event type + our database only
    const allowed = (env.ALLOWED_EVENTS || "page.created,page.properties_updated").split(",");
    if (!allowed.includes(body.type)) return new Response("ignored", { status: 200 });
    const parent = body.data && body.data.parent;
    const want = [env.DATA_SOURCE_ID, env.DATABASE_ID].filter(Boolean);
    if (want.length && parent) {
      const ids = [parent.id, parent.data_source_id].filter(Boolean).map((s) => s.replace(/-/g, ""));
      if (!want.some((w) => ids.includes(w.replace(/-/g, "")))) return new Response("ignored", { status: 200 });
    }

    // 4) Forward minimal event, ack Notion immediately (must be 2xx)
    ctx.waitUntil(forward(env, {
      source: "notion",
      event_id: body.id,
      type: body.type,
      timestamp: body.timestamp,
      page_id: body.entity && body.entity.id,
      parent,
      authors: body.authors,
      updated_properties: body.data && body.data.updated_properties,
    }));
    return new Response("ok", { status: 200 });
  },
};
