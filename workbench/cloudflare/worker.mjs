// ADR-0019, ADR-0031, ADR-0035. The only remote destination is the dedicated invitation gateway.
const GATEWAY = "http://127.0.0.1:18765";
const MAX_BODY = 6 * 1024 * 1024 + 4096; // workbench/intake.py
const RESPONSE_HEADERS = [
  "Content-Type", "Content-Disposition", "Content-Security-Policy",
  "X-Local01-Workspace", "X-Local01-Project", "X-Local01-Confirmation", "X-Local01-SHA256",
];
const PRIVATE = {
  "Cache-Control": "private, no-store",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
};

function reject(status = 403, ref) {
  const error = status === 502
    ? { code: "gateway_unavailable", message: "The invited workspace is unavailable." }
    : { code: "invitation_required", message: "Use the invited workspace URL and sign in." };
  if (ref) {
    error.ref = ref;
    error.message = "请在同一浏览器直接打开工作台首页。如仍无法进入，请告知管理员排查编号 " + ref;
  }
  return Response.json({ error }, { status, headers: PRIVATE });
}

async function identityHash(access) {
  const identity = await access.getIdentity();
  if (typeof identity?.email !== "string" || !identity.email) return false;
  const email = new TextEncoder().encode(identity.email.toLowerCase());
  const digest = await crypto.subtle.digest("SHA-256", email);
  const hash = Array.from(new Uint8Array(digest), x => x.toString(16).padStart(2, "0")).join("");
  return hash;
}

function allowed(request, url, env) {
  const headers = request.headers;
  const host = url.host;
  const alias = env.PUBLIC_HOST === "local01.example.invalid" && host === "gdd.example.invalid";
  if ((!alias && host !== env.PUBLIC_HOST) || !host || url.origin !== "https://" + host ||
      (headers.has("Host") && headers.get("Host") !== host) ||
      url.search || url.hash || url.username || url.password) return false;
  if (headers.has("Upgrade") || headers.has("Content-Encoding")) return false;
  if (!/^\/[a-zA-Z0-9._/-]*$/.test(url.pathname) || url.pathname.includes("//")) return false;
  if (headers.has("Origin") && headers.get("Origin") !== url.origin) return false;
  if (headers.has("Authorization") &&
      !/^Local01Browser [A-Za-z0-9_-]{43}\.[a-f0-9]{64}$/.test(headers.get("Authorization"))) return false;
  if (request.method === "GET") return true;
  return request.method === "POST" && url.pathname.startsWith("/api/") &&
    headers.get("Origin") === url.origin && headers.get("Sec-Fetch-Site") === "same-origin" &&
    /^application\/json$/i.test(headers.get("Content-Type") || "");
}

async function readBody(request) {
  // A fixed-size body gives the Python JSON reader an exact Content-Length.
  const reader = request.body?.getReader();
  if (!reader) return null;
  const chunks = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  if (!size) return null;
  const payload = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    payload.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return payload;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (!allowed(request, url, env)) return reject(403, "R1");
    const jwt = request.headers.get("Cf-Access-Jwt-Assertion");
    if (!jwt || !/^[\w-]+\.[\w-]+\.[\w-]+$/.test(jwt)) return reject(403, "R2");
    if (!ctx.access || !env.AUDIENCE || ctx.access.aud !== env.AUDIENCE || !env.EMAIL_HASHES) return reject(403, "R3");
    let stage = "G1";
    try {
      // Bind both exact comparisons to the same identity snapshot for this request.
      const emailHash = await identityHash(ctx.access);
      if (!emailHash) return reject(403, "G2");
      if (!env.EMAIL_HASHES.split(",").includes(emailHash)) {
        stage = "G3";
        const proof = await env.LOCAL01.fetch(GATEWAY + "/", {
          method: "GET", redirect: "manual", headers: new Headers({
            "X-Local01-Public-Host": url.host,
            "Cf-Access-Jwt-Assertion": jwt,
            "X-Local01-Grant": "exact-email",
          }),
        });
        if (proof.status !== 204) return reject(403, proof.status === 403 ? "G4" : "G7");
        const hash = proof.headers.get("X-Local01-Approved-Hash");
        if (!hash || !/^[a-f0-9]{64}$/.test(hash)) return reject(403, "G5");
        if (hash !== emailHash) return reject(403, "G6");
      }
    } catch {
      return reject(403, stage);
    }
    const headers = new Headers({
      "X-Local01-Public-Host": url.host,
      "Cf-Access-Jwt-Assertion": jwt, // Independently verified by the gateway.
    });
    for (const key of ["Origin", "Sec-Fetch-Site", "Authorization", "Content-Type"]) {
      if (request.headers.has(key)) headers.set(key, request.headers.get(key));
    }
    try {
      const body = request.method === "POST" ? await readBody(request) : undefined;
      if (body === null) return reject(413);
      const upstream = await env.LOCAL01.fetch(GATEWAY + url.pathname, {
        method: request.method, headers, body, redirect: "manual",
      });
      if (upstream.status < 200 || (upstream.status >= 300 && upstream.status < 400)) return reject(502);
      const responseHeaders = new Headers(PRIVATE);
      for (const key of RESPONSE_HEADERS) {
        if (upstream.headers.has(key)) responseHeaders.set(key, upstream.headers.get(key));
      }
      return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
    } catch {
      return reject(502);
    }
  },
};
