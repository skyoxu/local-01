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

## Project artifact API contract (E06.1, 2026-12-13)

Implementation scope record only. This adds no grant, deployment or change
to the accepted invitation, session or sharing policy above.

The normal project browser API includes three same-origin POST operations
under `/api/projects/artifacts/`. All bind the selected visible project by
`name` and `project_id` inside the authenticated workspace. `list` returns
verified version metadata and a rejected-group count. `read` takes an exact
`version_id` and returns that verified Markdown original. Neither operation
adopts a version or dispatches work. `revise` binds `operation_id`, displayed
`filename`, `version_id`, original `sha256`, revised `markdown` (64 KiB)
and optional `new_filename`. It appends a draft plus receipt atomically.
An identical replay returns that version. A changed replay or conflicting
name fails. No route accepts a host path, overwrites an original, approves
a draft, signs H1 or exports a package.

The paired desktop and any already authorized explicit desktop gateway
inherit the normal browser route set with existing authentication, project
checks and login exclusions. The isolated invitation gateway retains its
narrow allowlist. This record does not start a gateway or introduce the
future operator and observer roles.

## Project artifact lineage (E06.2, 2026-12-13)

Scope record under the same paired browser contract. Existing permissions,
login exclusions, project visibility and gateway restrictions are unchanged.
The catalog includes captured originals. Exact reads verify the original
bytes separately from decoded preview text. They show the original group,
fixed source versions and distinct subsequent reuse receipts for that
target only. An unknown historical source remains unverified.

The additional same-origin POST `/api/projects/artifacts/reuse` requires
the project, operation ID, literal `verified: true` and exact target and
source references (artifact and version IDs, filename and original SHA-256).
It records a verified brief or research version for the specified design.
Replaying an identical operation returns the original receipt. Browsing,
previewing and saving a draft never create this link. Explicit reuse grants
no adoption, publication, signature, export or execution privileges.

## One operator per workspace (E07.1, 2026-12-13)

This amendment supersedes equal write privileges in explicit desktop mode.
It grants no invitation, new network exposure, account change or lease extension.

- The first authenticated participant reserves the round. Paired local tabs
  and authorized CLI requests represent the local workspace participant.
  Bind an invited session separately to its verified issuer, audience,
  subject and mailbox. Never accept client role fields. Reject legacy
  gateway pairing without trusted provenance. Health, tickets and static
  assets do not elect an operator. Keep isolated mode's smaller route set.
- Persist the round and an opaque subject digest in private workspace state.
  A disconnect, expiry, revocation or service restart does not reassign it.
  Require fresh valid access to resume. Only an authenticated operator's
  explicit POST to /api/operation/end can release it. Invalidate the old
  round for every session. GET /api/operation exposes role and restrictions.
- Recheck access and round at the write boundary, before each new dispatch
  and before registering delegated work. Serialize release with these
  decisions. Keep network calls outside that boundary. Preserve receipts
  for work already sent. No automatic replay or takeover.
- Observers may read published progress, sent messages and verified project
  artifacts. No drafts, login probes, preference writes, project initialization,
  reconciliation, control actions, exports or model calls. Invitation management
  stays on its separate local interface. Keep ADR-0034 login isolation.
- Operation rights never prove creator identity. Require separate current
  proof of the fixed owner before H1 on every entrance, including CLI.
  Fail closed pending real identity binding. Neither host username nor
  pairing nor first login counts. Controlled fixtures are separate from
  real acceptance. Preserve historical records.

## Shared Local 01 delivery decisions (OQ-5, 2026-12-14)

The user explicitly chose shared H1 and export for every signed-in participant.
This replaces the fixed-owner and operator-only delivery conditions of the
preceding amendment, including the corresponding E07 and E11 acceptance cases.
No project ACL, owner key, operating-system account lookup or extra identity
enrollment is involved. No changes to the invitation list, gateway, login or lease.

- Use the trusted paired local participant, live invited subject (including an
  active guest) or authenticated local command session. The opaque participant
  in a receipt identifies a login, not a verified natural person. Local sessions
  share the local participant. The viewed-version token is session-specific.
- An observer may inspect the reviewed combination, explicitly confirm it,
  read decision and generation receipts, and request an exact signed ZIP,
  including historical handoffs signed by somebody else. Recheck live access
  and round at commit and before returning bytes. Keep all other observer
  restrictions, including no selection, preflight, model work or takeover.
- Preserve explicit human consent, passing preflight, current evidence,
  combination and session checks. Never sign on login, restore or model output.
  Keep a single decision per combination. Never relabel the original signer or
  regenerate a snapshot from newer materials. This supersedes the fixed-owner
  language only for Local 01 H1 and delivery exports.

## Single remote operator, independent local editing (2026-12-14)

This amendment supersedes the E07.1 rule that the local participant reserves
a slot. Paired desktop sessions and local commands may edit independently.
Only the first verified invited identity reserves the remote slot. An upgrade
clears a legacy local reservation without changing the epoch or a remote
reservation. No invitation, pairing or identity checks change.

The existing operator role indicates editor capability. A local browser
also receives a server-derived local marker. Both editors can explicitly
end the shared round. A disconnect does not transfer the slot.
Private drafts remain participant-scoped. The original author of a preflight
request remains bound to its replay. Current-round results for the exact
combination stay visible when the remote editor joins. Existing manual
confirmation and export checks still apply.

### 2026-12-15 — Local 01 custom hostname

Keep the original workers.dev hostname as the configuration and invitation registry key.
Only local01.example.invalid may also serve gdd.example.invalid.
Protect both exact hosts with the same Access application, audience, invitation list and
expiry. Verify the alias is covered before adding the Worker custom domain. Forward
the actual checked host. Require matching Origin and bind browser markers to that
origin. No wildcard, additional tunnel route, automatic extension or apex publication.
