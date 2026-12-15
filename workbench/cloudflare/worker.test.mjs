// Offline synthetic checks for the Cloudflare boundary (ADR-0019, ADR-0031, ADR-0035).
import assert from "node:assert/strict";
import { test } from "node:test";
import worker from "./worker.mjs";
import { configuration } from "./configure.mjs";

const input = {
  hostname: "sample.personal-test.workers.dev",
  team_name: "sample-team",
  audience: "d".repeat(64),
  emails: ["test@example.org"],
  tunnel_id: "00000000-0000-4000-a000-000000000001",
};
const origin = "https://" + input.hostname;
const service = "00000000-0000-4000-a000-000000000002";
const auth = "Local01Browser " + "s".repeat(43) + "." + "c".repeat(64);
const { vars } = configuration(input, service);
const headers = { "Cf-Access-Jwt-Assertion": "synthetic.test.token" };
const ctx = { access: { aud: input.audience, getIdentity: async () => ({ email: "TEST@example.org" }) } };

async function invoke({ url = origin + "/", init = { headers }, bindings, context = ctx, response } = {}) {
  const sent = [];
  const env = { ...vars, ...bindings, LOCAL01: {
    async fetch(target, options) {
      sent.push({ target, options });
      return response ? response() : new Response("ok");
    },
  } };
  const result = await worker.fetch(new Request(url, init), env, context);
  return { sent, result };
}

async function denied(options, status = 403) {
  const { result, sent } = await invoke(options);
  assert.equal(result.status, status);
  assert.equal(sent.length, 0);
  assert.match(result.headers.get("Cache-Control"), /no-store/);
}

function post(overrides = {}, body = "{}") {
  return { url: origin + "/api/projects/chat/send", init: { method: "POST", body, headers: {
    ...headers, Origin: origin, Authorization: auth, "Sec-Fetch-Site": "same-origin",
    "Content-Type": "application/json", ...overrides,
  } } };
}

test("only the selected VPC service is bound and invitations are not stored in plaintext", () => {
  const config = configuration(input, service);
  assert.equal(config.workers_dev, true);
  assert.equal(config.preview_urls, false);
  assert.equal(config.observability.enabled, false);
  assert.deepEqual(config.vpc_services, [{ binding: "LOCAL01", service_id: service }]);
  assert.ok(!JSON.stringify(config).includes(input.emails[0]));
  assert.ok(!JSON.stringify(config).includes(input.tunnel_id));
});

test("invalid invites, ambiguous targets and missing identifiers fail closed", () => {
  for (const changes of [{ hostname: "*.workers.dev" }, { hostname: "localhost" },
    { hostname: "site.example.org" }, { hostname: "http://" + input.hostname },
    { emails: [] }, { emails: ["*@example.org"] }, { emails: ["UPPER@example.org"] },
    { tunnel_id: "00000000-0000-0000-0000-000000000000" }, { emails: ["test@example.org", "test@example.org"] },
    { emails: ["admin@*.com"] }, { team_name: "sample.example" }, { audience: "" },
    { tunnel_id: "XYZ" }, { target: "http://127.0.0.1:8765" }]) {
    assert.throws(() => configuration({ ...input, ...changes }, service));
  }
  assert.throws(() => configuration(input, input.tunnel_id));
  assert.throws(() => configuration(input));
});

test("browser identity, Access audience and a single signed-header shape are required together", async () => {
  await denied({ context: {} });
  await denied({ context: { access: { ...ctx.access, aud: "another-app" } } });
  await denied({ bindings: { EMAIL_HASHES: "" } });
  await denied({ context: { access: { ...ctx.access, getIdentity: async () => { throw Error("unavailable"); } } } });
  await denied({ init: {} });
  await denied({ init: { headers: { "Cf-Access-Jwt-Assertion": "a.b.c,d.e.f" } } });
  const guest = { access: { ...ctx.access, getIdentity: async () => ({ email: "guest@example.org" }) } };
  const { sent, result } = await invoke({ context: guest, response: () => new Response(null, { status: 403 }) });
  assert.equal(sent.length, 1);
  assert.equal(result.status, 403);
});

test("other hosts, preview URLs, plain HTTP, tunnel ambiguity and upgrades never reach the VPC", async () => {
  for (const url of ["http://" + input.hostname, "https://preview-" + input.hostname,
    origin + "/?next=test", origin + "//example.org"]) await denied({ url });
  await denied({ init: { headers: { ...headers, Host: "example.org" } } });
  await denied({ init: { headers: { ...headers, Upgrade: "websocket" } } });
  await denied({ init: { method: "PUT", headers } });
  await denied({ init: { headers: { ...headers, Authorization: "Bearer test" } } });
});

test("POST requests require same origin and JSON with a bounded payload", async () => {
  for (const override of [{ Origin: "null" }, { "Sec-Fetch-Site": "cross-site" },
    { "Content-Type": "text/plain" }, { Authorization: "Local01Browser invalid" },
    { "Content-Encoding": "gzip" }]) await denied(post(override));
  await denied(post({}, "abc".repeat(2200000)), 413);
  await denied(post({}, ""), 413);
});

test("only allowlisted headers and the exact request body travel to the dedicated loopback port", async () => {
  const body = JSON.stringify({ message: "hello" });
  const { result, sent } = await invoke(post({ "X-Local01-Public-Host": "other.example", Cookie: "private",
    "X-Forwarded-For": "private", "Cf-Access-Authenticated-User-Email": "user@example.com" }, body));
  assert.equal(result.status, 200);
  assert.equal(sent.length, 1);
  const { target, options } = sent[0];
  assert.equal(target, "http://127.0.0.1:18765/api/projects/chat/send");
  assert.equal(options.redirect, "manual");
  assert.equal(new TextDecoder().decode(options.body), body);
  assert.deepEqual(Object.fromEntries(options.headers), {
    "x-local01-public-host": input.hostname, "cf-access-jwt-assertion": "synthetic.test.token",
    "content-type": "application/json", "sec-fetch-site": "same-origin", origin, authorization: auth,
  });
});

test("CSP and download integrity survive while cookies, CORS and public caching do not", async () => {
  const keep = { "Content-Security-Policy": "default-src 'self'", "X-Local01-Project": "project",
    "X-Local01-Confirmation": "one", "X-Local01-SHA256": "abc", "X-Local01-Workspace": "workspace",
    "Content-Disposition": "attachment", "Content-Type": "application/zip" };
  const { result } = await invoke({ response: () => new Response("payload", { headers: {
    ...keep, "Set-Cookie": "internal", "Cache-Control": "public", "Access-Control-Allow-Origin": "*",
  } }) });
  assert.equal(await result.text(), "payload");
  for (const [key, value] of Object.entries(keep)) assert.equal(result.headers.get(key), value);
  assert.equal(result.headers.has("Set-Cookie"), false);
  assert.equal(result.headers.has("Access-Control-Allow-Origin"), false);
  assert.match(result.headers.get("Cache-Control"), /no-store/);
});

test("redirects and private connector failures never expose an internal destination", async () => {
  for (const response of [() => Response.redirect("http://localhost"), () => { throw Error("private"); }]) {
    const { result, sent } = await invoke({ response });
    assert.equal(sent.length, 1);
    assert.equal(result.status, 502);
    assert.equal(result.headers.has("Location"), false);
    assert.doesNotMatch(await result.text(), /localhost|private/);
  }
});

test("guest requires the exact approved hash for that signed identity before any workbench call", async () => {
  const email = "guest@example.org";
  const context = { access: { ...ctx.access, getIdentity: async () => ({ email }) } };
  const approved = configuration({ ...input, emails: [email] }, service).vars.EMAIL_HASHES;
  for (const proof of ["0".repeat(64), approved, "", approved + "," + approved]) {
    const response = () => new Response(null, { status: 204, headers: { "X-Local01-Approved-Hash": proof } });
    const { sent, result } = await invoke({ ...post(), context, response });
    assert.equal(sent.length, proof === approved ? 2 : 1);
    assert.equal(sent[0].options.method, "GET");
    assert.equal(sent[0].options.headers.get("X-Local01-Grant"), "exact-email");
    assert.equal(sent[0].options.headers.get("Authorization"), null);
    assert.equal(sent[0].options.body, undefined);
    assert.equal(result.headers.get("X-Local01-Approved-Hash"), null);
    assert.equal(result.status, proof === approved ? 204 : 403);
  }
});

test("one Access identity read per guest request even with a single-use provider", async () => {
  const email = "valid@example.org";
  const approved = configuration({ ...input, emails: [email] }, service).vars.EMAIL_HASHES;
  let reads = 0;
  const context = { access: { ...ctx.access, async getIdentity() {
    if (++reads !== 1) throw new Error("identity already read");
    return { email };
  } } };
  let step = 0;
  const response = () => ++step === 1
    ? new Response(null, { status: 204, headers: { "X-Local01-Approved-Hash": approved } })
    : new Response("ok");
  const { result } = await invoke({ context, response });
  assert.equal(result.status, 200);
  assert.equal(reads, 1);
  assert.equal(step, 2);
});

test("guest diagnostics distinguish denial and transport without leaking data", async () => {
  const context = { access: { ...ctx.access, getIdentity: async () => ({ email: "guest@example.org" }) } };
  for (const [response, ref] of [
    [() => new Response(null, { status: 403 }), "G4"],
    [() => new Response(null, { status: 204 }), "G5"],
    [() => new Response(null, { status: 204, headers: { "X-Local01-Approved-Hash": "a".repeat(64) } }), "G6"],
    [() => { throw Error("private"); }, "G3"],
  ]) {
    const { result, sent } = await invoke({ context, response });
    assert.equal(result.status, 403);
    assert.equal(sent.length, 1);
    const body = await result.json();
    assert.equal(body.error.ref, ref);
    assert.doesNotMatch(JSON.stringify(body), /private|example.org|synthetic.test.token|127.0.0.1/);
  }
});

test("ADR-0035: exact GDD alias keeps identity, origin and audience checks", async () => {
  const host = "gdd.example.invalid", alias = "https://" + host;
  const bindings = { PUBLIC_HOST: "local01.example.invalid" };
  const options = { ...post({ Origin: alias }), url: alias + "/api/projects/chat/send", bindings };
  const { result, sent } = await invoke(options);
  assert.equal(result.status, 200);
  assert.equal(sent[0].options.headers.get("X-Local01-Public-Host"), host);
  assert.equal(sent[0].options.headers.get("Origin"), alias);
  await denied({ ...options, bindings: {} });
  await denied({ ...options, context: { access: { ...ctx.access, aud: "other" } } });
  await denied({ ...options, init: post({ Origin: "https://" + bindings.PUBLIC_HOST }).init });
  await denied({ ...options, init: post({ Origin: alias, Host: bindings.PUBLIC_HOST }).init });
  await denied({ ...options, init: post({ Origin: alias, "Cf-Access-Jwt-Assertion": "" }).init });
  for (const value of [alias.replace("gdd.", ""), alias + ".invalid", alias + ":8443", "http://" + host])
    await denied({ url: value + "/", bindings });
  assert.equal((await invoke({ url: "https://" + bindings.PUBLIC_HOST + "/", bindings })).result.status, 200);
});
