// ADR-0035. One read-only challenge for an ambiguous denial on an already paired invitation.
// Never acquire a new ticket, replace the original browser marker, or replay the denied request.
async function confirmInvitedPage(api, session) {
  const body = document.body;
  const status = document.getElementById("connection");
  const previous = status.textContent;
  const initial = api.operation;
  const same = () => !api.closed && api.operation === initial && sessionStorage.getItem("local01.session") === session;
  let diagnostic = "P3";
  // ADR-0035. Allow a brief burst of unclassified 403s on the two fixed GETs only.
  // Both stages share the same budget. Access stays suspended until both succeed.
  const grace = [1200, 3000];
  let retryAvailable = true;
  const read = async (path, stage) => {
    for (;;) {
      if (!same()) { diagnostic = "P3"; return null; }
      const signal = AbortSignal.timeout(9000);
      let retryable = false;
      let denied = false;
      try {
        const response = await fetch(path, {
          method:"GET", headers:{Authorization:"Local01Browser " + session},
          mode:"same-origin", redirect:"error", cache:"no-store", signal,
        });
        if (response.ok) {
          const data = await response.json();
          diagnostic = "P3";
          return data;
        }
        if (response.status === 401 || response.status === 403) {
          denied = true;
          const text = await response.text();
          let error;
          try { error = JSON.parse(text)?.error; } catch { /* Empty or HTML is not identity evidence. */ }
          if (response.status === 401) api.close(error?.code, 401);
          else {
            const ref = typeof error?.ref === "string" && /^(R[1-3]|G[1-7])$/.test(error.ref)
              ? error.ref : text.trim() && !error ? "P4" : "P1";
            const ambiguous = !text.trim() || error?.code === "invitation_required" && error.ref == null;
            if (ambiguous && grace.length && same()) {
              diagnostic = "P1";
              retryAvailable = false;
              status.textContent = "正在恢复工作台，已保留草稿…";
              await new Promise(resolve => setTimeout(resolve, grace.shift()));
              continue;
            }
            api.close("invitation_required", 403, ref);
          }
          return null;
        }
        diagnostic = "P2-" + stage + "-" + response.status;
        retryable = [502,503,504,520,521,522,523,524].includes(response.status);
      } catch (error) {
        const timeout = signal.aborted || error?.name === "TimeoutError";
        const network = error?.name === "TypeError";
        diagnostic = "P2-" + stage + "-" + (timeout ? "TIME" : network ? "NET" : "DATA");
        retryable = !denied && (timeout || network);
      }
      if (!retryable || !retryAvailable || !same()) return null;
      retryAvailable = false;
      grace.length = 0;
      status.textContent = "正在恢复工作台，已保留草稿…";
      await new Promise(resolve => setTimeout(resolve, 700));
    }
  };
  const wasInert = body.inert;
  const focused = document.activeElement;
  body.inert = true;
  body.dataset.verifying = "true";
  status.textContent = "正在重新核对访问权限…";
  let verified = false;
  try {
    const identity = await read("/api/browser/identity", "ID");
    if (!same() || !identity || identity.workspace_id !== api.pairedWorkspace ||
        identity.instance_id !== api.pairedInstance) return false;
    const access = await read("/api/operation", "ROLE");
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
    if (verified && !api.closed && !wasInert && focused?.isConnected && document.activeElement === body)
      focused.focus({preventScroll:true});
  }
}

// Only locally defined categories or a bounded HTTP status, never a response body.
function invitationCheckHint(ref) {
  if (typeof ref !== "string") return;
  const parts = /^P2-(ID|ROLE)-(TIME|NET|DATA|[345][0-9]{2})$/.exec(ref);
  if (!parts) return;
  const label = parts[1] === "ID" ? "登录身份核验" : "访问角色核验";
  const reason = {
    TIME: "超时，请稍后重新打开工作台。",
    NET: "连接中断，请检查网络后从首页重新进入。",
    DATA: "未收到有效结果，请从首页重新进入。",
  }[parts[2]] || "收到 HTTP " + parts[2] + "，请稍后重新打开工作台。";
  return label + reason;
}
