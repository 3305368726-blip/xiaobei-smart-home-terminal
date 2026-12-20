import { describe, expect, it } from "vitest";

import { deriveSceneState } from "../src/scene-state";
import type { HomeSnapshot } from "../src/types";

const snapshot: HomeSnapshot = {
  schema: 1,
  home_id: "home-01",
  revision: 3,
  server_time: "2026-12-16T10:00:00+00:00",
  automation: {
    auto_light_enabled: true,
    auto_vacuum_enabled: true,
    auto_purifier_enabled: true,
    purifier_aqi_threshold: 100,
    dark_threshold_raw: 1500,
    dark_when: "below",
    occupancy_off_delay_seconds: 120,
  },
  rooms: [
    {
      room_id: "living_room",
      name: "客厅",
      source: "sensor",
      device_id: "xiaobei-01",
      online: true,
      stale: false,
      occupancy: {
        available: true,
        present: true,
        source: "sensor",
        last_motion_at: "2026-12-16T10:00:00+00:00",
      },
      dark: { available: true, is_dark: true },
      light: { valid: true, raw: 500, millivolts: 400 },
      temperature_c: 23.4,
      humidity_pct: 51.2,
      aqi: 30,
      eco2_ppm: 600,
      tvoc_mg_m3: 0.1,
      hcho_mg_m3: 0.01,
      simulation: null,
      appliances: [],
    },
    {
      room_id: "master_bedroom",
      name: "主卧",
      source: "simulation",
      device_id: null,
      online: null,
      stale: false,
      occupancy: {
        available: true,
        present: false,
        source: "simulation",
        last_motion_at: null,
      },
      dark: { available: true, is_dark: true },
      light: { valid: false, raw: null, millivolts: null },
      temperature_c: null,
      humidity_pct: null,
      aqi: null,
      eco2_ppm: null,
      tvoc_mg_m3: null,
      hcho_mg_m3: null,
      simulation: { occupied: false, dark: true },
      appliances: [],
    },
  ],
  appliances: [
    {
      appliance_id: "living_light",
      name: "客厅灯",
      room_id: "living_room",
      kind: "light",
      control: "virtual",
      on: true,
      updated_at: null,
    },
    {
      appliance_id: "master_ac",
      name: "主卧空调",
      room_id: "master_bedroom",
      kind: "ac",
      control: "virtual",
      on: false,
      updated_at: null,
    },
    {
      appliance_id: "robot_vacuum",
      name: "扫地机器人",
      room_id: "living_room",
      kind: "vacuum",
      control: "virtual",
      on: true,
      updated_at: null,
    },
    {
      appliance_id: "air_purifier",
      name: "空气净化器",
      room_id: "living_room",
      kind: "purifier",
      control: "virtual",
      on: true,
      updated_at: null,
    },
  ],
};

describe("deriveSceneState", () => {
  it("maps appliances and occupancy into scene identifiers", () => {
    const state = deriveSceneState(snapshot);
    expect(state.lights.living_light).toBe(true);
    expect(state.airConditioners.master_ac).toBe(false);
    expect(state.vacuums.robot_vacuum).toBe(true);
    expect(state.purifiers.air_purifier).toBe(true);
    expect(state.occupancy.living).toEqual({ visible: true, simulated: false });
    expect(state.occupancy.master).toEqual({ visible: false, simulated: true });
    expect(state.roomLighting.living).toEqual({
      level: "dark",
      materialFactor: 0.35,
      lightIntensity: 0.15,
    });
    expect(state.roomLighting.master).toEqual({
      level: "dark",
      materialFactor: 0.35,
      lightIntensity: 0.15,
    });
  });

  it("turns a simulated room visually brighter when its input switches", () => {
    const brightSnapshot: HomeSnapshot = {
      ...snapshot,
      rooms: snapshot.rooms.map((room) =>
        room.room_id === "master_bedroom"
          ? {
              ...room,
              dark: { available: true, is_dark: false },
              simulation: { occupied: false, dark: false },
            }
          : room,
      ),
    };

    const state = deriveSceneState(brightSnapshot);

    expect(state.roomLighting.master).toEqual({
      level: "bright",
      materialFactor: 1,
      lightIntensity: 6,
    });
  });
});
