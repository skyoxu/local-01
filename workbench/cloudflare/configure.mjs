// ADR-0019, ADR-0031, ADR-0035. Offline only. No account, DNS, connector or credentials access.
import { createHash } from "node:crypto";
import { copyFileSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, relative, resolve, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
const UUID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const REQUIRED = "audience,emails,hostname,team_name,tunnel_id";
const sha = value => createHash("sha256").update(value).digest("hex");

function requireField(valid, field) {
  if (!valid) throw new Error("Invalid " + field);
}

function emailAddress(email) {
  if (typeof email !== "string" || email.length > 254 || email !== email.trim() || email !== email.toLowerCase()) return false;
  const [local, domain, extra] = email.toLowerCase().split("@");
  return extra === undefined && /^[a-z0-9._+-]{1,64}$/.test(local) &&
    !local.startsWith(".") && !local.endsWith(".") && !local.includes("..") &&
    domain?.includes(".") && domain.split(".").every(label => LABEL.test(label));
}

export function configuration(input, serviceId) {
  requireField(Object.keys(input).sort().join(",") === REQUIRED, "gateway fields");
  const { hostname, team_name, audience, emails, tunnel_id } = input;
  requireField(typeof hostname === "string", "hostname");
  const [name, subdomain, ...suffix] = hostname.split(".");
  requireField(LABEL.test(name) && LABEL.test(subdomain) && suffix.join(".") === "workers.dev", "hostname");
  requireField(typeof team_name === "string" && LABEL.test(team_name), "team name");
  requireField(typeof audience === "string" && /^[0-9a-f]{64}$/.test(audience), "audience");
  requireField(typeof tunnel_id === "string" && UUID.test(tunnel_id) && !/^[-0]+$/.test(tunnel_id), "tunnel ID");
  requireField(typeof serviceId === "string" && /^[A-Za-z0-9_-]{8,96}$/.test(serviceId) &&
    !/^[-0]+$/.test(serviceId) && tunnel_id.toLowerCase() !== serviceId.toLowerCase(), "VPC service ID");
  requireField(Array.isArray(emails) && emails.length > 0 && emails.every(emailAddress), "invitation list");
  const hashes = emails.map(email => sha(email.toLowerCase())).sort();
  requireField(new Set(hashes).size === emails.length, "duplicate email");
  return {
    name, main: "worker.mjs", compatibility_date: "2026-11-02",
    workers_dev: true, preview_urls: false, observability: { enabled: false },
    vpc_services: [{ binding: "LOCAL01", service_id: serviceId }],
    vars: { PUBLIC_HOST: hostname, AUDIENCE: audience, EMAIL_HASHES: hashes.join(",") },
  };
}

function outsideRepository(path) {
  const repo = realpathSync(fileURLToPath(new URL("../../", import.meta.url)));
  const delta = relative(repo, realpathSync(path));
  return isAbsolute(delta) || delta === ".." || delta.startsWith(".." + sep);
}

function run(args) {
  const [command, filename, serviceId, directory] = args;
  requireField(["build", "check"].includes(command) && args.length === 4, "arguments");
  requireField(outsideRepository(filename), "private gateway file location");
  const config = configuration(JSON.parse(readFileSync(filename, "utf8").replace(/^\uFEFF/, "")), serviceId);
  const dir = resolve(directory);
  const source = new URL("worker.mjs", import.meta.url);
  const script = resolve(dir, "worker.mjs");
  const target = resolve(dir, "wrangler.json");
  if (command === "build") {
    requireField(outsideRepository(dirname(dir)), "output location");
    mkdirSync(dir, { mode: 0o700 });
    copyFileSync(source, script);
    writeFileSync(target, JSON.stringify(config, null, 2) + "\n", { flag: "wx", mode: 0o600 });
  }
  requireField(outsideRepository(target) && outsideRepository(script), "deployment location");
  requireField(readFileSync(target, "utf8") === JSON.stringify(config, null, 2) + "\n", "deployment settings");
  requireField(sha(readFileSync(script)) === sha(readFileSync(source)), "worker source");
  console.log("Local Worker bundle verified. Remote Access, MFA and VPC settings remain unverified.");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    run(process.argv.slice(2));
  } catch {
    console.error("Bundle check failed. Review private inputs, service ID and destination. Use a new directory to build.");
    process.exitCode = 1;
  }
}
