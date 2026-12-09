"use strict";

const sources = {
  prometheus: {
    name: "Prometheus",
    description: "接入时序指标，查询故障发生前后的变化。",
    example: "http://127.0.0.1:9090",
    testingMessage: "正在执行 Prometheus 探测查询…",
  },
  pyroscope: {
    name: "Pyroscope",
    description: "配置持续剖析数据源，用于查询 CPU 热点和调用栈。",
    example: "http://127.0.0.1:4040",
    pending: "已保存的连接可在诊断聊天中用于查询 CPU Profile。",
  },
  loki: {
    name: "Loki",
    description: "配置日志数据源，用于按时间窗口和关键词回查。",
    example: "http://127.0.0.1:3100",
    pending: "已保存的连接可在诊断聊天中用于执行 LogQL 查询。",
  },
  llm: {
    name: "LLM",
    description: "配置兼容 OpenAI API 的模型地址、模型名和凭据。",
    example: "https://api.example.com/v1",
    testingMessage: "正在请求已保存的模型…",
    pending: "测试连接会向所选模型发送一条简短请求，用于验证接口地址、凭据和模型名。",
  },
};

const byId = (id) => document.getElementById(id);
const connectionForm = byId("connection-form");
const queryForm = byId("query-form");
const navButtons = document.querySelectorAll("[data-source]");
const state = {
  source: "prometheus",
  configs: {},
  loading: true,
  dirty: false,
  saving: new Set(),
  testing: new Set(),
  querying: false,
};

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.detail || "请求失败，请稍后重试。");
  }
  return payload;
}

const jsonRequest = (method, value) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(value),
});

function notice(element, message, kind = "") {
  element.textContent = message;
  element.hidden = !message;
  element.className = kind ? "notice " + kind : "notice";
}

function syncAuthFields() {
  const auth = byId("auth").value;
  const saved = state.configs[state.source];
  const sameTarget = saved?.has_secret && saved.auth === auth
    && saved.url === byId("url").value.trim().replace(/\/+$/, "")
    && saved.username === byId("username").value.trim();
  byId("username-field").hidden = auth !== "basic";
  byId("username").required = auth === "basic";
  byId("secret-field").hidden = auth === "none";
  byId("secret").required = auth !== "none" && !sameTarget;
  byId("secret-label").textContent = auth === "basic" ? "密码" : "Token / API Key";
  byId("secret-hint").textContent = sameTarget
    ? "已保存凭据。留空保留现有值。"
    : "凭据保存在当前实例，页面只显示是否已保存。";
}

function updateControls() {
  const saving = state.saving.has(state.source);
  const currentReady = !!state.configs[state.source] && !state.dirty && !saving;
  const testing = state.testing.has(state.source);
  byId("save-button").disabled = state.loading || saving;
  byId("save-button").textContent = saving ? "保存中…" : "保存配置";
  connectionForm.querySelectorAll("input, select").forEach((field) => {
    field.disabled = state.loading || saving;
  });
  byId("test-button").disabled = !currentReady || testing;
  byId("test-button").textContent = testing ? "测试中…" : "测试连接";
  byId("query-button").disabled = state.source !== "prometheus" || !currentReady || state.querying;
  byId("query-button").textContent = state.querying ? "查询中…" : "运行查询";

  const badge = byId("save-state");
  badge.textContent = state.loading ? "读取中"
    : state.dirty ? "有未保存修改"
    : state.configs[state.source] ? "已保存" : "尚未配置";
  badge.classList.toggle("saved", !!state.configs[state.source] && !state.dirty);
}

function updateNavigation() {
  for (const button of navButtons) {
    const source = button.dataset.source;
    if (source === state.source) {
      button.setAttribute("aria-current", "true");
    } else {
      button.removeAttribute("aria-current");
    }
    button.querySelector(".nav-status").classList.toggle("configured", !!state.configs[source]);
  }
}

function renderSource() {
  const source = sources[state.source];
  const saved = state.configs[state.source] || {};
  const isPrometheus = state.source === "prometheus";
  const isModel = state.source === "llm";

  byId("source-title").textContent = source.name;
  byId("source-description").textContent = source.description;
  byId("url").placeholder = source.example;
  byId("url").value = saved.url ?? "";
  byId("url-hint").textContent = isModel
    ? "填写兼容 Chat Completions 的 API 基础地址，例如网关提供的 /v1 地址。"
    : "如有反向代理路径前缀，可一并填写。";
  byId("auth").value = saved.auth ?? "none";
  byId("username").value = saved.username ?? "";
  byId("secret").value = "";
  byId("tenant").value = saved.tenant ?? "";
  byId("timeout").value = saved.timeout ?? 10;
  byId("model").value = saved.model ?? "";
  byId("model").required = isModel;
  byId("model-field").hidden = !isModel;
  byId("tenant-field").hidden = isModel;

  byId("test-button").hidden = !source.testingMessage;
  byId("query-panel").hidden = !isPrometheus;
  byId("pending-panel").hidden = isPrometheus;
  byId("pending-text").textContent = source.pending ?? "";
  state.dirty = false;
  notice(byId("connection-message"), "");
  syncAuthFields();
  updateNavigation();
  updateControls();
}

for (const button of navButtons) {
  button.addEventListener("click", () => {
    if (button.dataset.source === state.source) return;
    state.source = button.dataset.source;
    renderSource();
  });
}

connectionForm.addEventListener("input", () => {
  state.dirty = true;
  syncAuthFields();
  updateControls();
});

connectionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const source = state.source;
  const auth = byId("auth").value;
  const payload = {
    url: byId("url").value,
    model: source === "llm" ? byId("model").value.trim() : "",
    auth,
    username: auth === "basic" ? byId("username").value.trim() : "",
    secret: auth === "none" ? "" : byId("secret").value,
    tenant: source === "llm" ? "" : byId("tenant").value.trim(),
    timeout: Number(byId("timeout").value),
  };
  state.saving.add(source);
  updateControls();
  try {
    state.configs[source] = await api("/api/connections/" + source, jsonRequest("PUT", payload));
    updateNavigation();
    if (source === "prometheus") {
      byId("query-results").hidden = true;
      notice(byId("query-message"), "");
    }
    if (state.source === source) {
      renderSource();
      notice(byId("connection-message"), "配置已保存。");
    }
  } catch (error) {
    if (state.source === source) {
      notice(byId("connection-message"), error.message, "error");
    }
  } finally {
    state.saving.delete(source);
    updateControls();
  }
});

byId("test-button").addEventListener("click", async () => {
  const source = state.source;
  const connection = state.configs[source];
  const isCurrent = () =>
    state.source === source && !state.dirty && state.configs[source] === connection;

  state.testing.add(source);
  updateControls();
  notice(byId("connection-message"), sources[source].testingMessage, "neutral");
  try {
    const result = await api("/api/" + source + "/test", { method: "POST" });
    if (isCurrent()) {
      notice(byId("connection-message"), result.message);
    }
  } catch (error) {
    if (isCurrent()) {
      notice(byId("connection-message"), error.message, "error");
    }
  } finally {
    state.testing.delete(source);
    updateControls();
  }
});

queryForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const connection = state.configs.prometheus;
  state.querying = true;
  updateControls();
  byId("query-results").hidden = true;
  notice(byId("query-message"), "正在查询 Prometheus…", "neutral");
  try {
    const result = await api("/api/prometheus/query", jsonRequest("POST", {
      query: byId("expression").value,
      minutes: Number(byId("minutes").value),
      step_seconds: Number(byId("step").value),
    }));
    if (connection !== state.configs.prometheus) return;
    notice(byId("query-message"), result.result.length
      ? "查询完成，返回 " + result.result.length + " 条时间序列。"
      : "查询完成，当前时间窗没有匹配的数据。", result.result.length ? "" : "neutral");
    const start = new Date(result.start).toLocaleString("zh-CN");
    const end = new Date(result.end).toLocaleString("zh-CN");
    byId("query-window").textContent = start + " 至 " + end
      + " · 步长 " + result.step_seconds + " 秒"
      + " · 最多返回 " + result.series_limit + " 条序列";
    byId("query-json").textContent = JSON.stringify(result.result, null, 2);
    byId("query-results").hidden = false;
  } catch (error) {
    if (connection === state.configs.prometheus) {
      notice(byId("query-message"), error.message, "error");
    }
  } finally {
    state.querying = false;
    updateControls();
  }
});

async function initialize() {
  renderSource();
  try {
    state.configs = await api("/api/connections");
  } catch (error) {
    state.loading = false;
    updateControls();
    notice(byId("connection-message"), "读取配置失败：" + error.message, "error");
    return;
  }
  state.loading = false;
  renderSource();
  if (state.configs.prometheus) notice(byId("query-message"), "");
}

initialize();
