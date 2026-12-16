export type ApplianceKind = "light" | "ac" | "vacuum" | "purifier";

export interface OccupancyState {
  available: boolean;
  present: boolean;
  source: "sensor" | "simulation";
  last_motion_at: string | null;
}

export interface DarkState {
  available: boolean;
  is_dark: boolean | null;
}

export interface SimulationState {
  occupied: boolean;
  dark: boolean;
}

export interface ApplianceSnapshot {
  appliance_id: string;
  name: string;
  room_id: string;
  kind: ApplianceKind;
  control: "virtual";
  on: boolean;
  updated_at: string | null;
}

export interface RoomSnapshot {
  room_id: string;
  name: string;
  source: "sensor" | "simulation";
  device_id: string | null;
  online: boolean | null;
  stale: boolean;
  occupancy: OccupancyState;
  dark: DarkState;
  light: {
    valid: boolean;
    raw: number | null;
    millivolts: number | null;
  };
  temperature_c: number | null;
  humidity_pct: number | null;
  aqi: number | null;
  eco2_ppm: number | null;
  tvoc_mg_m3: number | null;
  hcho_mg_m3: number | null;
  simulation: SimulationState | null;
  appliances: Array<{
    appliance_id: string;
    name: string;
    kind: ApplianceKind;
    control: "virtual";
    on: boolean;
    updated_at: string | null;
  }>;
}

export interface AutomationSettings {
  auto_light_enabled: boolean;
  auto_vacuum_enabled: boolean;
  auto_purifier_enabled: boolean;
  purifier_aqi_threshold: number;
  dark_threshold_raw: number;
  dark_when: "below" | "above";
  occupancy_off_delay_seconds: number;
}

export interface HomeSnapshot {
  schema: number;
  home_id: string;
  revision: number;
  server_time: string;
  automation: AutomationSettings;
  rooms: RoomSnapshot[];
  appliances: ApplianceSnapshot[];
}

export interface AuthStatus {
  configured: boolean;
  authenticated: boolean;
}
