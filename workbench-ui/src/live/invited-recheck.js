// ADR-0035. One read-only challenge for an ambiguous denial on an already paired invitation.
// Never acquire a new ticket, replace the original browser marker, or replay the denied request.
async function confirmInvitedPage(api, session) {
  const body = document.body;
  const status = document.getElementById("connection");
  const previous = status.textContent;
  const initial = api.operation;
  const same = () => !api.closed && api.operation === initial && sessionStorage.getItem("local01.session") === session;
  let diagnostic = "P3";
  const read = async (path, signal) => {
    const response = await fetch(path, {
      method:"GET", headers:{Authorization:"Local01Browser " + session},
      mode:"same-origin", redirect:"error", cache:"no-store", signal,
    });
    if (response.ok) return response.json();
    const text = await response.text();
    let error;
    try { error = JSON.parse(text)?.error; } catch { /* Empty or HTML responses are not identity evidence. */ }
    if (response.status === 401) api.close(error?.code, 401);
    else if (response.status === 403) {
      const ref = typeof error?.ref === "string" && /^(R[1-3]|G[1-7])$/.test(error.ref)
        ? error.ref : text.trim() && !error ? "P4" : "P1";
      api.close("invitation_required", 403, ref);
    } else diagnostic = "P2";
    return null;
  };
  const wasInert = body.inert;
  body.inert = true;
  body.dataset.verifying = "true";
  status.textContent = "正在重新核对访问权限…";
  let verified = false;
  try {
    const signal = AbortSignal.timeout(9000);
    if (!same()) return false;
    const identity = await read("/api/browser/identity", signal);
    if (!same() || !identity || identity.workspace_id !== api.pairedWorkspace ||
        identity.instance_id !== api.pairedInstance) return false;
    const access = await read("/api/operation", signal);
    verified = same() && !!access && !access.local && access.role === initial.role &&
      (access.role === "observer" || access.role === "operator" &&
       /^[a-f0-9]{64}$/.test(initial.storage_id) && access.storage_id === initial.storage_id);
    return verified;
  } catch {
    diagnostic = "P2";
    return false;
  } finally {
    if (!verified) api.close("invitation_required", 403, diagnostic);
    if (!api.closed) status.textContent = previous;
    delete body.dataset.verifying;
    body.inert = wasInert;
  }
}
