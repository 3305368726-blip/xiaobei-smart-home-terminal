import {
  ApiError,
  getAuthStatus,
  getState,
  login,
  logout,
  openDashboardStream,
  setAppliance,
  setRoomSimulation,
  updateAutomation,
} from "./api";
import { ApartmentScene } from "./scene";
import "./styles.css";
import type {
  ApplianceSnapshot,
  AutomationSettings,
  HomeSnapshot,
  RoomSnapshot,
} from "./types";

function byId<T extends HTMLElement>(id: string): T {
  const element = document.getElementById(id);
  if (!element) {
    throw new Error(`missing element: ${id}`);
  }
  return element as T;
}

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

const loginView = byId<HTMLElement>("login-view");
const dashboardView = byId<HTMLElement>("dashboard-view");
const loginForm = byId<HTMLFormElement>("login-form");
const loginPassword = byId<HTMLInputElement>("login-password");
const loginButton = byId<HTMLButtonElement>("login-button");
const loginError = byId<HTMLParagraphElement>("login-error");
const connectionBadge = byId<HTMLSpanElement>("connection-badge");
const clockLabel = byId<HTMLSpanElement>("clock-label");
const refreshButton = byId<HTMLButtonElement>("refresh-button");
const logoutButton = byId<HTMLButtonElement>("logout-button");
const sceneHost = byId<HTMLElement>("scene-host");
const applianceList = byId<HTMLElement>("appliance-list");
const roomList = byId<HTMLElement>("room-list");
const automationForm = byId<HTMLFormElement>("automation-form");
const autoEnabled = byId<HTMLInputElement>("auto-enabled");
const autoVacuumEnabled = byId<HTMLInputElement>("auto-vacuum-enabled");
const autoPurifierEnabled = byId<HTMLInputElement>("auto-purifier-enabled");
const darkThreshold = byId<HTMLInputElement>("dark-threshold");
const darkWhen = byId<HTMLSelectElement>("dark-when");
const offDelay = byId<HTMLInputElement>("off-delay");
const purifierThreshold = byId<HTMLInputElement>("purifier-threshold");
const toast = byId<HTMLElement>("toast");

let currentSnapshot: HomeSnapshot | null = null;
let scene: ApartmentScene | null = null;
let stopStream: (() => void) | null = null;
let toastTimer: number | null = null;
let automationDirty = false;
let clockOffsetMs = 0;

function updateClockLabel(): void {
  const current = new Date(Date.now() + clockOffsetMs);
  clockLabel.textContent = current.toLocaleTimeString("zh-CN", { hour12: false });
}

window.setInterval(updateClockLabel, 1000);

function showToast(message: string, error = false): void {
  toast.textContent = message;
  toast.classList.toggle("error", error);
  toast.classList.remove("hidden");
  if (toastTimer !== null) {
    window.clearTimeout(toastTimer);
  }
  toastTimer = window.setTimeout(() => toast.classList.add("hidden"), 3200);
}

function setConnectionBadge(text: string, connected: boolean): void {
  connectionBadge.textContent = text;
  connectionBadge.classList.toggle("online", connected);
  connectionBadge.classList.toggle("offline", !connected);
}

function showLogin(message = ""): void {
  stopStream?.();
  stopStream = null;
  scene?.dispose();
  scene = null;
  currentSnapshot = null;
  loginError.textContent = message;
  loginPassword.value = "";
  dashboardView.classList.add("hidden");
  loginView.classList.remove("hidden");
  window.setTimeout(() => loginPassword.focus(), 0);
}

async function showDashboard(): Promise<void> {
  loginView.classList.add("hidden");
  dashboardView.classList.remove("hidden");
  if (!scene) {
    scene = new ApartmentScene(sceneHost, {
      onApplianceClick: (applianceId) => {
        void toggleAppliance(applianceId);
      },
      onError: (message) => showToast(message, true),
    });
  }
  setConnectionBadge("正在同步", false);
  await loadState();
  startStream();
}

async function loadState(): Promise<void> {
  try {
    const snapshot = await getState();
    applySnapshot(snapshot);
  } catch (error) {
    handleError(error);
  }
}

function startStream(): void {
  stopStream?.();
  stopStream = openDashboardStream(
    (snapshot) => {
      setConnectionBadge("实时连接", true);
      applySnapshot(snapshot);
    },
    (connected) => {
      setConnectionBadge(connected ? "实时连接" : "重新连接中", connected);
    },
  );
}

function applySnapshot(snapshot: HomeSnapshot): void {
  currentSnapshot = snapshot;
  scene?.applySnapshot(snapshot);
  renderAppliances(snapshot);
  renderRooms(snapshot);
  renderAutomation(snapshot.automation);
  if (snapshot.server_time) {
    const serverTime = Date.parse(snapshot.server_time);
    if (!Number.isNaN(serverTime)) {
      clockOffsetMs = serverTime - Date.now();
      updateClockLabel();
    }
  }
}

function renderAppliances(snapshot: HomeSnapshot): void {
  applianceList.replaceChildren();
  const roomNames = new Map(snapshot.rooms.map((room) => [room.room_id, room.name]));
  for (const appliance of snapshot.appliances) {
    applianceList.appendChild(buildApplianceCard(appliance, roomNames));
  }
}

function buildApplianceCard(
  appliance: ApplianceSnapshot,
  roomNames: Map<string, string>,
): HTMLElement {
  const card = element("article", `appliance-card ${appliance.on ? "active" : ""}`);
  const header = element("div", "appliance-head");
  const icon = element(
    "span",
    `device-icon ${appliance.kind}`,
    appliance.kind === "light"
      ? "灯"
      : appliance.kind === "ac"
        ? "空调"
        : appliance.kind === "vacuum"
          ? "扫地"
          : "净化",
  );
  const titleWrap = element("div", "device-title");
  titleWrap.append(
    element("strong", "", appliance.name),
    element("span", "", roomNames.get(appliance.room_id) ?? appliance.room_id),
  );
  header.append(icon, titleWrap);

  const footer = element("div", "appliance-foot");
  footer.append(
    element(
      "span",
      `state-text ${appliance.on ? "on" : ""}`,
      appliance.kind === "vacuum"
        ? appliance.on
          ? "清扫中"
          : "已停止"
        : appliance.kind === "purifier"
          ? appliance.on
            ? "净化中"
            : "已关闭"
        : appliance.on
          ? "已开启"
          : "已关闭",
    ),
  );
  const button = element(
    "button",
    `switch-button ${appliance.on ? "on" : ""}`,
    appliance.kind === "vacuum" || appliance.kind === "purifier"
      ? appliance.on
        ? "停止"
        : "启动"
      : appliance.on
        ? "关闭"
        : "开启",
  );
  button.type = "button";
  button.addEventListener("click", () => {
    void toggleAppliance(appliance.appliance_id, !appliance.on);
  });
  footer.appendChild(button);
  card.append(header, footer);
  return card;
}

function renderRooms(snapshot: HomeSnapshot): void {
  roomList.replaceChildren();
  for (const room of snapshot.rooms) {
    roomList.appendChild(buildRoomCard(room));
  }
}

function buildRoomCard(room: RoomSnapshot): HTMLElement {
  const card = element("article", "room-card");
  const header = element("div", "room-head");
  const title = element("div");
  title.append(
    element("strong", "", room.name),
    element(
      "span",
      `source-badge ${room.source === "simulation" ? "sim" : "sensor"}`,
      room.source === "simulation" ? "模拟演示" : "真实传感器",
    ),
  );
  header.append(title, buildRoomOnlineBadge(room));
  card.appendChild(header);

  const occupancyText = !room.occupancy.available
    ? "不可用"
    : room.occupancy.present
      ? "有人"
      : "无人";
  const darkText = !room.dark.available
    ? "不可用"
    : room.dark.is_dark
      ? "偏暗"
      : "偏亮";
  const metricUnavailable =
    room.source === "sensor" && (room.online === false || room.stale)
      ? "不可用"
      : "未接入";
  const stateGrid = element("div", "state-grid");
  stateGrid.append(
    buildStatePill("人体", occupancyText, room.occupancy.present),
    buildStatePill("光线", darkText, Boolean(room.dark.is_dark)),
  );
  card.appendChild(stateGrid);

  const metrics = element("div", "metrics-grid");
  metrics.append(
    buildMetric("温度", formatNumber(room.temperature_c, "°C", metricUnavailable)),
    buildMetric("湿度", formatNumber(room.humidity_pct, "%", metricUnavailable)),
    buildMetric("AQI", formatNumber(room.aqi, "", metricUnavailable)),
    buildMetric(
      "光照 ADC",
      formatNumber(room.light.raw, "", metricUnavailable),
    ),
  );
  card.appendChild(metrics);

  if (room.simulation) {
    card.appendChild(buildSimulationControls(room));
  }
  return card;
}

function buildRoomOnlineBadge(room: RoomSnapshot): HTMLElement {
  if (room.source === "simulation") {
    return element("span", "online-badge neutral", "模拟输入");
  }
  if (!room.online) {
    return element("span", "online-badge offline", "离线");
  }
  if (room.stale) {
    return element("span", "online-badge stale", "数据陈旧");
  }
  return element("span", "online-badge online", "在线");
}

function buildStatePill(label: string, value: string, positive: boolean): HTMLElement {
  const wrap = element("div", `state-pill ${positive ? "positive" : ""}`);
  wrap.append(element("span", "", label), element("strong", "", value));
  return wrap;
}

function buildMetric(label: string, value: string): HTMLElement {
  const metric = element("div", "metric");
  metric.append(element("span", "", label), element("strong", "", value));
  return metric;
}

function formatNumber(
  value: number | null,
  suffix: string,
  unavailable = "未接入",
): string {
  if (value === null) {
    return unavailable;
  }
  return `${Number.isInteger(value) ? value : value.toFixed(1)}${suffix}`;
}

function buildSimulationControls(room: RoomSnapshot): HTMLElement {
  const simulation = room.simulation;
  if (!simulation) {
    return element("div");
  }
  const controls = element("div", "simulation-controls");
  const label = element("span", "simulation-label", "演示控制");
  const occupancyRow = element("div", "segmented-row");
  const darkRow = element("div", "segmented-row");

  const addSegment = (
    parent: HTMLElement,
    text: string,
    active: boolean,
    onClick: () => void,
  ) => {
    const button = element("button", `segment-button ${active ? "active" : ""}`, text);
    button.type = "button";
    button.addEventListener("click", onClick);
    parent.appendChild(button);
  };

  addSegment(occupancyRow, "有人", simulation.occupied, () => {
    void changeSimulation(room, { occupied: true, dark: simulation.dark });
  });
  addSegment(occupancyRow, "无人", !simulation.occupied, () => {
    void changeSimulation(room, { occupied: false, dark: simulation.dark });
  });
  addSegment(darkRow, "偏暗", simulation.dark, () => {
    void changeSimulation(room, { occupied: simulation.occupied, dark: true });
  });
  addSegment(darkRow, "偏亮", !simulation.dark, () => {
    void changeSimulation(room, { occupied: simulation.occupied, dark: false });
  });
  controls.append(label, occupancyRow, darkRow);
  return controls;
}

function renderAutomation(settings: AutomationSettings): void {
  if (automationDirty || automationForm.contains(document.activeElement)) {
    return;
  }
  autoEnabled.checked = settings.auto_light_enabled;
  autoVacuumEnabled.checked = settings.auto_vacuum_enabled;
  autoPurifierEnabled.checked = settings.auto_purifier_enabled;
  darkThreshold.value = String(settings.dark_threshold_raw);
  darkWhen.value = settings.dark_when;
  offDelay.value = String(settings.occupancy_off_delay_seconds);
  purifierThreshold.value = String(settings.purifier_aqi_threshold);
}

async function toggleAppliance(applianceId: string, desired?: boolean): Promise<void> {
  if (!currentSnapshot) {
    return;
  }
  const appliance = currentSnapshot.appliances.find(
    (item) => item.appliance_id === applianceId,
  );
  if (!appliance) {
    return;
  }
  const target = desired ?? !appliance.on;
  try {
    const snapshot = await setAppliance(applianceId, target);
    applySnapshot(snapshot);
    if (appliance.kind === "vacuum" || appliance.kind === "purifier") {
      showToast(`${appliance.name}${target ? "已启动" : "已停止"}`);
    } else {
      showToast(`${appliance.name}${target ? "已打开" : "已关闭"}`);
    }
  } catch (error) {
    handleError(error);
  }
}

async function changeSimulation(
  room: RoomSnapshot,
  values: { occupied: boolean; dark: boolean },
): Promise<void> {
  try {
    const snapshot = await setRoomSimulation(
      room.room_id,
      values.occupied,
      values.dark,
    );
    applySnapshot(snapshot);
  } catch (error) {
    handleError(error);
  }
}

function handleError(error: unknown): void {
  if (error instanceof ApiError && error.status === 401) {
    showLogin("登录已过期，请重新输入管理员密码。");
    return;
  }
  const message = error instanceof Error ? error.message : "操作失败";
  showToast(message, true);
}

loginForm.addEventListener("submit", (event) => {
  event.preventDefault();
  loginButton.disabled = true;
  loginError.textContent = "";
  void (async () => {
    try {
      await login(loginPassword.value);
      loginPassword.value = "";
      await showDashboard();
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.status === 401) {
          loginError.textContent = "管理员密码不正确。";
        } else if (error.status === 429) {
          loginError.textContent = "尝试次数过多，请 5 分钟后再试。";
        } else if (error.status === 503) {
          loginError.textContent = "管理员密码尚未在服务器上配置。";
        } else {
          loginError.textContent = error.message;
        }
      } else {
        loginError.textContent = "无法连接云端服务，请稍后重试。";
      }
    } finally {
      loginButton.disabled = false;
    }
  })();
});

logoutButton.addEventListener("click", () => {
  void (async () => {
    try {
      await logout();
    } catch {
      // Clearing the local session view is still safe on logout failure.
    }
    showLogin();
  })();
});

refreshButton.addEventListener("click", () => {
  void loadState().then(() => showToast("状态已刷新"));
});

automationForm.addEventListener("input", () => {
  automationDirty = true;
});

automationForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void (async () => {
    try {
      const snapshot = await updateAutomation({
        auto_light_enabled: autoEnabled.checked,
        auto_vacuum_enabled: autoVacuumEnabled.checked,
        auto_purifier_enabled: autoPurifierEnabled.checked,
        purifier_aqi_threshold: Number(purifierThreshold.value),
        dark_threshold_raw: Number(darkThreshold.value),
        dark_when: darkWhen.value === "above" ? "above" : "below",
        occupancy_off_delay_seconds: Number(offDelay.value),
      });
      automationDirty = false;
      applySnapshot(snapshot);
      showToast("自动灯光设置已保存");
    } catch (error) {
      handleError(error);
    }
  })();
});

async function bootstrap(): Promise<void> {
  try {
    const auth = await getAuthStatus();
    if (!auth.configured) {
      showLogin("管理员密码尚未在服务器上配置。");
      return;
    }
    if (auth.authenticated) {
      await showDashboard();
    } else {
      showLogin();
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : "未知错误";
    showLogin(`无法连接云端服务：${message}`);
  }
}

void bootstrap();
