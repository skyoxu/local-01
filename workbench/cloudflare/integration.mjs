// ADR-0035. Exercise the production Worker with an isolated HTTP binding and signed fixture.
import { readFileSync } from "node:fs";
import { request } from "node:http";
import { strict as assert } from "node:assert";
import worker from "./worker.mjs";
import { configuration } from "./configure.mjs";

const { config, token, port, other, shared, guest } = JSON.parse(readFileSync(0, "utf8"));
assert.match(String(port), /^[1-9][0-9]{1,4}$/);
const origin = "https://" + config.hostname;
const { vars } = configuration(config, "fixture-only");
const access = { aud: vars.AUDIENCE, getIdentity: async () => ({ email: guest || config.emails[0] }) };
const binding = {
  fetch(url, options) {
    const target = new URL(url);
    assert.equal(target.origin, "http://127.0.0.1:18765");
    const headers = { ...Object.fromEntries(options.headers), host: target.host };
    if (options.body) headers["content-length"] = String(options.body.length);
    return new Promise((resolve, reject) => {
      const local = request({ host: "127.0.0.1", port, path: target.pathname, method: options.method, headers }, res => {
        const chunks = [];
        res.on("data", data => chunks.push(data));
        res.on("end", () => resolve(new Response(res.statusCode === 204 ? null : Buffer.concat(chunks), { status: res.statusCode, headers: res.headers })));
      });
      local.on("error", reject);
      local.end(options.body);
    });
  },
};
let session;
async function open(path, { body, expected = 200, assertion = token, context = access } = {}) {
  const headers = { "Cf-Access-Jwt-Assertion": assertion, "Sec-Fetch-Site": "same-origin" };
  if (session) headers.Authorization = "Local01Browser " + session;
  if (body) Object.assign(headers, { Origin: origin, "Content-Type": "application/json" });
  const req = new Request(origin + path, { headers, method: body ? "POST" : "GET", body: JSON.stringify(body) });
  const res = await worker.fetch(req, { ...vars, LOCAL01: binding }, { access: context });
  assert.equal(res.status, expected, path);
  return res.text();
}
await open("/", { context: {}, expected: 403 });
await open("/", { assertion: other, expected: 403 });
if (guest) {
  const mismatch = { ...access, getIdentity: async () => ({ email: "wrong@example.org" }) };
  await open("/", { context: mismatch, expected: 403 });
  await open("/manage", { expected: 404 });
}
const page = await open("/");
assert.match(page, /src="\/local01-access.js"/);
const script = await open("/local01-access.js");
session = script.match(/"local01.session", "([^"]+)"/)[1];
const identity = JSON.parse(await open("/api/browser/identity"));
assert.equal(identity.address, origin);
const { root_id, projects: initial } = JSON.parse(await open("/api/projects"));
if (shared) {
  assert.deepEqual(initial, []);
  assert.match(page, /id="project-research-options">/);
  assert.match(page, /src="\/workspace.js"/);
  assert.doesNotMatch(page, /acceptance\.js/);
  await open("/api/projects", { body: { root_id, name: "Boat", project_id: null, start_research: true } });
  const { project } = JSON.parse(await open("/api/projects/open", {
    body: { root_id, name: "Boat", project_id: null },
  }));
  assert.equal(project.option_state.choices.research.choice, "enabled");
  assert.equal(JSON.parse(await open("/api/execution/gds-catalog")).opencode_public_research, true);
  await open("/api/opencode/login", { body: {}, expected: 404 });
} else {
  assert.deepEqual(initial.map(item => item.name), ["Synthetic Harbor"]);
  const sample = JSON.parse(await open("/api/projects/open", {
    body: { root_id, name: "Synthetic Harbor", project_id: null },
  }));
  assert.match(sample.project.sources[0].text, /paper boat/);
  for (const path of ["/api/opencode/login", "/api/projects/chat/send", "/api/projects/handoff/confirm"]) {
    await open(path, { body: {}, expected: 404 });
  }
  await open("/api/projects", { body: { root_id, name: "Synthetic Bridge", project_id: null } });
  const { projects } = JSON.parse(await open("/api/projects"));
  assert.deepEqual(projects.map(row => row.name).sort(), ["Synthetic Bridge", "Synthetic Harbor"]);
}
await open("/api/stop", { body: {}, expected: 404 });
await open("/api/browser/ticket", { body: {}, expected: 404 });
await open("/api/projects", { assertion: other, expected: 403 });
assert.equal(JSON.parse(await open("/api/projects")).projects.length, shared ? 1 : 2);
