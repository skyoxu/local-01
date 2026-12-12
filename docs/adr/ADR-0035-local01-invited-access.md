# ADR-0035 Local 01 invited access

Accepted amendment, 2026-12-12. Following the isolated exercise, the owner authorized
a separate explicit share of the running desktop for 72 hours from connection. The
application and its sole policy use email OTP, a 72-hour session and no independent MFA.
This increases the impact of mailbox or browser compromise. Do not broaden this policy
or apply it to another account, the admin dashboard or other applications.

## Local invitation policy synchronization

Use the Access application audience and pinned single-use policy ID, not a shared policy.
Keep exact email rules and the original owner. Change only the requested membership,
preserve duration and MFA, and read back before activation. Remote drift blocks edits.
The Worker verifies Access identity and audience and keeps the original owner hash.
For guests only, require an exact match with the private gateway's per-request hash
of a confirmed, signed guest before forwarding any workbench request. The private
probe carries neither request body nor browser marker and returns no guest list. No anonymous
fallback. Keep the scoped API credential in the host user's Windows Credential Manager,
never in the web page, repository, Worker, process arguments or logs.

## Explicit desktop mode

- Pin the verified workspace instance. Stop serving if its record changes, the service
  exits, the connector closes or the independent local deadline expires. Never start
  sharing on normal desktop startup, restart a service, or fall back to another root.
- The owner gets the real browser surface, including project visibility, removal,
  model quota, research, uploads, creator review and exports. The local pairing ticket
  and desktop session stay inside the gateway. Allow the normal browser operations only,
  excluding native account login launches. Keep authorizations on the host. Signing
  H1 remains an explicit creator action. Never sign or send requests automatically.
- The 2026-12-12 local invitation amendment keeps one immutable owner and permits explicitly
  listed test guests sharing the same desktop rights. Only a paired host-side page manages
  invitations. Guests require a confirmed local record on every request, including existing
  browser sessions. Pending, removed and unreadable records grant nothing. Revocation does
  not recall earlier data or in-flight actions. Guest invitations never extend a lease.
  The desktop gateway pins the same application and identity
  checks as the isolated gateway and has a new signing key. A stale acceptance browser
  marker cannot reach desktop operations. Session lifetime is independent of availability.
  Allow no permanent service installation, autostart, token file or payload logging.
  Closing sharing does not cancel already dispatched model work or erase downloaded data.

## Common safeguards and original isolated mode

- AD-2 remains the local trust boundary. The launcher and desktop continue to require loopback
  Host, same-origin browser calls and one-use pairing. No new desktop route or service bearer
  is made available to remote clients. The acceptance gateway starts a fresh WorkspaceServer on an
  ephemeral port under a private temporary root. It uses the normal one-use ticket internally
  with that exact server. It never publishes an instance, looks up the desktop, follows
  local01.toml, or accepts a workspace path. Normal shutdown removes this temporary tree.
- Use one Access-protected production workers.dev Worker, an exact user email and email OTP, with a
  private Workers VPC service bound through a dedicated tunnel to 127.0.0.1 port 18765.
  No public tunnel hostname, anonymous preview, Quick Tunnel or direct desktop routing.
  Workers VPC is beta. Keep the public application disabled unless the binding is supported.
- Verify Access JWT signature, team issuer, application audience, user, time and individual
  email at the gateway. Require an identity-bound browser marker and same-origin POST.
  In acceptance mode allow only the acceptance assets, identity, listing, opening and creating temporary projects.
  Never forward cookies, caller credentials or management calls.
  Stop the gateway and connector to withdraw access immediately. Revoke Access sessions and
  update both allowlists before restarting. Data already viewed or downloaded cannot be recalled.
- In acceptance mode invited users share synthetic data for the life of this gateway process. Seed one
  synthetic project on startup. Block deletion, intake, sign-in, model dispatch, H1,
  exports and management requests. Enforce the route subset at both HTTP layers.
  Disable native adapters in the acceptance service. Do not enter real material.
- The gateway does not enable remote access on normal local startup. Treat the Worker,
  the Cloudflare account, access policies, operator account and this PC as trusted infrastructure.
  Do not commit live addresses, email lists, tokens, or user data. Enable no payload logging.

[Worker Access](https://developers.cloudflare.com/workers/configuration/cloudflare-access/) ·
[Private VPC service](https://developers.cloudflare.com/workers-vpc/get-started/) ·
[Access JWT](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/)

## Workbench operation boundaries

Accepted amendment, 2026-12-12. Apply the same service checks to desktop and
invited browser operations. Keep an explicit allowlist of trusted repository
roots in browser_scope. Only Local 01 is enabled. Do not infer neighboring
checkouts. Future integrations need a reviewed root and a narrow operation
contract. Project data lives under the selected relative project root,
with pinned Windows paths. The browser receives an opaque task reference.
No browser-selected host paths, deletion API, shell, GitHub operation,
arbitrary executor file fetch or redirect. Removal creates a visibility marker.
Failed native publication leaves private staging evidence for local review.

Keep TXT imports as explicit browser-supplied bytes and exports as generated
local handoff bytes. Model inference and fixed-provider textual public research
remain available. References render as text. Deny restricted instructions
before accepting browser input and screen saved prompts before native retries.
Screening is heuristic. Retain tool denial, skill restrictions, provider
selection, project/session ownership and route validation independently.

The running service still uses its own protected Windows storage for identity,
session data and executor state. This policy governs user-directed operations.
It does not sandbox the entire Windows process or establish a network firewall.
A service restart ends existing sharing. Resume manually with the original
deadline and the dedicated connector command. Never store the command here.

## Public materials exception

Accepted amendment, 2026-12-12. A paired user can explicitly preview public
web text or import ordinary reference material through the dedicated project
endpoint. Neither the model nor a citation can dispatch a download. Bind the
request to the current visible project. Verify public HTTPS, pin the resolved
endpoint, validate TLS for the original host, omit cookies and credentials,
and reject redirects, GitHub, scripts, packages and archives. A preview
returns plain text only (2 MiB input, 24,000 characters displayed).

Downloads require a direct supported filename, matching media type and basic
content checks. The limit is 10 MiB. No automatic opening or execution. Use
exclusive creation under the pinned project downloads folder and number
collisions. A second explicit user confirmation can promote a numbered copy
within five minutes. Bind it to the session, project, both names and hashes.
Keep the previous version. Content checks do not certify that a document is
safe to open. No sandbox, account or network configuration change is implied.
