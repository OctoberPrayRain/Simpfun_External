const serverTitle = document.querySelector("#serverTitle");
const statusDotIndicator = document.querySelector(".status-indicator");
const statusText = document.querySelector("#statusText");
const serverId = document.querySelector("#serverId");
const serverAddress = document.querySelector("#serverAddress");
const serverTask = document.querySelector("#serverTask");
const serverUptime = document.querySelector("#serverUptime");
const logOutput = document.querySelector("#logOutput");
const ruleNote = document.querySelector("#ruleNote");
const refreshButton = document.querySelector("#refreshButton");
const actionButtons = Array.from(document.querySelectorAll(".power-btn"));

let panelToken = localStorage.getItem("simpfun_panel_token") || "";
let authRequired = false;
let currentStatus = "unknown";
let allowedActions = new Set();

const actionLabels = {
  start: "开机",
  stop: "关机",
  restart: "重启",
  kill: "强制关机",
};

function allowedActionsForStatus(status) {
  if (status === "running") {
    return new Set(["stop", "restart", "kill"]);
  }
  if (status === "starting") {
    return new Set(["kill"]);
  }
  if (status === "stopping") {
    return new Set(["kill"]);
  }
  return new Set(["start"]);
}

function writeLog(message, payload) {
  const time = new Date().toLocaleTimeString('en-US', { hour12: false });
  const detail = payload ? `\n${JSON.stringify(payload, null, 2)}` : "";
  logOutput.textContent = `> [${time}] ${message}${detail}\n\n` + logOutput.textContent;
}

function setBusy(isBusy) {
  refreshButton.disabled = isBusy;
  updateActionButtons(isBusy);
}

function headers() {
  const base = { "Content-Type": "application/json" };
  if (panelToken) {
    base["X-Panel-Token"] = panelToken;
  }
  return base;
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {
      ...headers(),
      ...(options.headers || {}),
    },
  });
  const payload = await response.json();

  if (response.status === 401 && authRequired) {
    panelToken = prompt("请输入 SIMPFUN_WEB_TOKEN 面板口令：") || "";
    localStorage.setItem("simpfun_panel_token", panelToken);
    return requestJson(url, options);
  }

  if (!response.ok || !payload.ok) {
    throw new Error(payload.error || `HTTP ${response.status}`);
  }

  return payload;
}

function formatUptime(seconds) {
  if (typeof seconds !== "number") {
    return "-";
  }
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if(hours > 0) return `${hours}h ${minutes}m`;
  return `${minutes}m ${Math.floor(seconds % 60)}s`;
}

function renderStatus(data) {
  currentStatus = data.status || "unknown";
  allowedActions = allowedActionsForStatus(currentStatus);
  
  // Update UI Elements
  serverTitle.textContent = data.name || "未命名服务器";
  
  // Handle styling for status dot
  statusDotIndicator.className = "status-indicator"; // reset
  if (currentStatus === 'running') statusDotIndicator.classList.add('is-running');
  else if (currentStatus === 'starting') statusDotIndicator.classList.add('is-starting');
  else if (currentStatus === 'stopping') statusDotIndicator.classList.add('is-stopping');
  else statusDotIndicator.classList.add('is-stopped');

  statusText.textContent = `${(data.status_text || currentStatus).toUpperCase()}`;
  serverId.textContent = `#${data.id || "-"}`;
  serverAddress.textContent = data.ip && data.port ? `${data.ip}:${data.port}` : "-";
  serverTask.textContent = data.have_task ? "执行中" : "空闲";
  serverUptime.textContent = formatUptime(data.uptime);
  
  updateActionButtons(false);
}

function updateActionButtons(isBusy) {
  const allowedText = Array.from(allowedActions).map((action) => actionLabels[action] || action).join(", ");
  ruleNote.textContent = `[STATE: ${currentStatus.toUpperCase()}] Permitted actions: ${allowedText || "None"}`;

  for (const button of actionButtons) {
    const action = button.dataset.action;
    const isAllowed = allowedActions.has(action);
    button.disabled = isBusy || !isAllowed;
    button.title = isAllowed ? "允许执行" : "当前状态禁用";
  }
}

async function loadActions() {
  const payload = await requestJson("/api/actions");
  authRequired = Boolean(payload.authRequired);
}

async function refreshStatus() {
  setBusy(true);
  try {
    const payload = await requestJson("/api/status");
    renderStatus(payload.data);
    writeLog("Server status sync complete.");
  } catch (error) {
    writeLog(`Sync failed: ${error.message}`);
  } finally {
    refreshButton.disabled = false;
    updateActionButtons(false);
  }
}

async function sendPowerAction(action) {
  if (!allowedActions.has(action)) {
    writeLog(`Action rejected: ${actionLabels[action] || action} is not allowed in ${currentStatus}`);
    return;
  }

  const label = actionLabels[action] || action;
  const warning = action === "kill" ? "⚠️ DANGER: Force kill may cause data loss. Use only if frozen.\n\n" : "";
  if (!confirm(`${warning}Execute ${label}?`)) {
    return;
  }

  setBusy(true);
  try {
    writeLog(`Dispatching ${action} signal...`);
    const payload = await requestJson("/api/power", {
      method: "POST",
      body: JSON.stringify({ action }),
    });
    writeLog(`${label} command accepted.`, payload);
    setTimeout(refreshStatus, 1500);
  } catch (error) {
    writeLog(`Command failed: ${error.message}`);
  } finally {
    refreshButton.disabled = false;
    updateActionButtons(false);
  }
}

refreshButton.addEventListener("click", refreshStatus);
for (const button of actionButtons) {
  button.addEventListener("click", () => sendPowerAction(button.dataset.action));
}

loadActions()
  .then(refreshStatus)
  .catch((error) => writeLog(`Initialization error: ${error.message}`));
