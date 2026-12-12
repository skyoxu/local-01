// ADR-0019, ADR-0031, ADR-0035. Exercise the CLI inside a disposable model checkout.
import assert from "node:assert/strict";
import { test } from "node:test";
import { spawnSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

test("bundle check catches edits and never overwrites an existing directory", t => {
  const root = mkdtempSync(fileURLToPath(new URL("./.test-", import.meta.url)));
  const repo = join(root, "repo");
  const bench = join(repo, "workbench");
  const folder = join(bench, "cloudflare");
  const output = join(root, "bundle");
  const gateway = join(root, "gateway.json");
  const script = join(folder, "configure.mjs");
  const source = join(folder, "worker.mjs");
  const service = "00000000-0000-4000-a000-000000000002";
  const config = join(output, "wrangler.json");
  const bundled = join(output, "worker.mjs");
  t.after(() => {
    for (const file of [script, source, gateway, config, bundled]) {
      try { unlinkSync(file); } catch (err) { if (err.code !== "ENOENT") throw err; }
    }
    for (const dir of [output, folder, bench, repo, root]) {
      try { rmdirSync(dir); } catch (err) { if (err.code !== "ENOENT") throw err; }
    }
  });
  mkdirSync(folder, { recursive: true });
  copyFileSync(new URL("configure.mjs", import.meta.url), script);
  copyFileSync(new URL("worker.mjs", import.meta.url), source);
  writeFileSync(gateway, JSON.stringify({
    emails: ["fixture@example.org"], hostname: "sample.personal-test.workers.dev",
    team_name: "test-team", audience: "d".repeat(64), tunnel_id: "00000000-0000-4000-a000-000000000001",
  }));
  function cli(cmd, destination = output) {
    const proc = spawnSync(process.execPath, [script, cmd, gateway, service, destination], { encoding: "utf8" });
    assert.doesNotMatch(proc.stdout + proc.stderr, /fixture@example\.org/);
    return proc.status;
  }
  assert.equal(cli("build", join(repo, "secrets")), 1);
  assert.equal(cli("build"), 0);
  assert.equal(cli("check"), 0);
  assert.equal(cli("build"), 1);
  const original = readFileSync(config, "utf8");
  writeFileSync(config, original.replace("LOCAL01", "OTHER"));
  assert.equal(cli("check"), 1);
  writeFileSync(config, original);
  writeFileSync(bundled, "export default {};\n");
  assert.equal(cli("check"), 1);
});
