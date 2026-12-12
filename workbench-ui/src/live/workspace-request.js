"use strict";

function bindWorkbenchRequest(session) {
  return async function api(route, input, { raw = false, signal } = {}) {
    if (typeof route !== "string" || !/^\/api\/[a-z0-9-]+(?:\/[a-z0-9-]+)*$/.test(route)) {
      throw new Error("仅允许访问工作台内部接口。");
    }
    const options = { headers: { Authorization: "Local01Browser " + session }, cache: "no-store",
      redirect: "error", mode: "same-origin", signal };
    if (input !== undefined) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(input);
    }
    const response = await fetch(route, options);
    if (raw && response.ok) return response;
    const data = await response.json();
    if (!response.ok) {
      const message = {
        restricted_request: "已拦截，未发送给模型。请只输入设计内容或研究主题。工作台禁止操作 GitHub、获取程序或压缩包、访问其他目录或删除文件。普通资料请用「网页与下载」。",
        browser_scope: "此请求超出工作台范围。请重新打开已授权项目和会话。",
      }[data.error?.code];
      const error = new Error(message || data.error?.message || "工作台无法执行此操作");
      error.code = data.error?.code;
      error.details = data.error?.details;
      error.status = response.status;
      throw error;
    }
    return data;
  };
}
