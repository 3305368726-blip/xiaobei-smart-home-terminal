import type { AuthStatus, HomeSnapshot } from "./types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  if (init.method && init.method !== "GET") {
    headers.set("X-Xiaobei-CSRF", "1");
  }
  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "same-origin",
  });
  if (!response.ok) {
    let message = `请求失败（${response.status}）`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) {
        message = payload.detail;
      }
    } catch {
      // Keep the HTTP fallback message.
    }
    throw new ApiError(response.status, message);
  }
  return (await response.json()) as T;
}

export function getAuthStatus(): Promise<AuthStatus> {
  return request<AuthStatus>("/v1/dashboard/auth");
}

export function login(password: string): Promise<AuthStatus> {
  return request<AuthStatus>("/v1/dashboard/login", {
    method: "POST",
    body: JSON.stringify({ password }),
  });
}

export function logout(): Promise<AuthStatus> {
  return request<AuthStatus>("/v1/dashboard/logout", { method: "POST" });
}

export function getState(): Promise<HomeSnapshot> {
  return request<HomeSnapshot>("/v1/dashboard/state");
}

export function setAppliance(applianceId: string, on: boolean): Promise<HomeSnapshot> {
  return request<HomeSnapshot>(
    `/v1/dashboard/appliances/${encodeURIComponent(applianceId)}/state`,
    {
      method: "POST",
      body: JSON.stringify({ on }),
    },
  );
}

export function setRoomSimulation(
  roomId: string,
  occupied: boolean,
  dark: boolean,
): Promise<HomeSnapshot> {
  return request<HomeSnapshot>(
    `/v1/dashboard/rooms/${encodeURIComponent(roomId)}/simulation`,
    {
      method: "POST",
      body: JSON.stringify({ occupied, dark }),
    },
  );
}

export function updateAutomation(payload: {
  auto_light_enabled: boolean;
  auto_vacuum_enabled: boolean;
  auto_purifier_enabled: boolean;
  purifier_aqi_threshold: number;
  dark_threshold_raw: number;
  dark_when: "below" | "above";
  occupancy_off_delay_seconds: number;
}): Promise<HomeSnapshot> {
  return request<HomeSnapshot>("/v1/dashboard/automation", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function openDashboardStream(
  onSnapshot: (snapshot: HomeSnapshot) => void,
  onConnection: (connected: boolean) => void,
): () => void {
  let socket: WebSocket | null = null;
  let reconnectTimer: number | null = null;
  let stopped = false;

  const connect = () => {
    if (stopped) {
      return;
    }
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${protocol}://${window.location.host}/v1/dashboard/stream`);
    socket.addEventListener("open", () => onConnection(true));
    socket.addEventListener("message", (event) => {
      try {
        const message = JSON.parse(String(event.data)) as {
          type?: string;
          data?: HomeSnapshot;
        };
        if (message.type === "snapshot" && message.data) {
          onSnapshot(message.data);
        }
      } catch {
        // Ignore malformed frames and wait for the next snapshot.
      }
    });
    socket.addEventListener("close", () => {
      onConnection(false);
      if (!stopped) {
        reconnectTimer = window.setTimeout(connect, 2000);
      }
    });
    socket.addEventListener("error", () => socket?.close());
  };

  connect();
  return () => {
    stopped = true;
    if (reconnectTimer !== null) {
      window.clearTimeout(reconnectTimer);
    }
    socket?.close();
  };
}
