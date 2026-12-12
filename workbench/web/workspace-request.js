"use strict";

function bindWorkbenchRequest(session) {
  return async function api(route, input, { raw = false, signal } = {}) {
    const options = { headers: { Authorization: "Local01Browser " + session }, cache: "no-store", signal };
    if (input !== undefined) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(input);
    }
    const response = await fetch(route, options);
    if (raw && response.ok) return response;
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(data.error?.message || "工作台无法执行此操作");
      error.code = data.error?.code;
      error.details = data.error?.details;
      error.status = response.status;
      throw error;
    }
    return data;
  };
}
