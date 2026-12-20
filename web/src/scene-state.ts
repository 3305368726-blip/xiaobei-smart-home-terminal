import type { ApplianceSnapshot, HomeSnapshot, RoomSnapshot } from "./types";

export interface OccupancyVisual {
  visible: boolean;
  simulated: boolean;
}

export interface RoomLightingVisual {
  level: "dark" | "bright" | "unavailable";
  materialFactor: number;
  lightIntensity: number;
}

export interface SceneVisualState {
  lights: Record<string, boolean>;
  airConditioners: Record<string, boolean>;
  vacuums: Record<string, boolean>;
  purifiers: Record<string, boolean>;
  occupancy: Record<string, OccupancyVisual>;
  roomLighting: Record<string, RoomLightingVisual>;
}

export const APPLIANCE_ROOM_IDS: Record<string, string> = {
  living_light: "living",
  living_ac: "living",
  master_light: "master",
  master_ac: "master",
  second_light: "second",
  robot_vacuum: "living",
  air_purifier: "living",
};

export const ROOM_VISUAL_IDS: Record<string, string> = {
  living_room: "living",
  master_bedroom: "master",
  second_bedroom: "second",
};

export function applianceById(
  appliances: ApplianceSnapshot[],
): Record<string, ApplianceSnapshot> {
  return Object.fromEntries(appliances.map((item) => [item.appliance_id, item]));
}

export function roomById(rooms: RoomSnapshot[]): Record<string, RoomSnapshot> {
  return Object.fromEntries(rooms.map((item) => [item.room_id, item]));
}

export function deriveSceneState(snapshot: HomeSnapshot): SceneVisualState {
  const lights: Record<string, boolean> = {};
  const airConditioners: Record<string, boolean> = {};
  const vacuums: Record<string, boolean> = {};
  const purifiers: Record<string, boolean> = {};
  const roomLighting: Record<string, RoomLightingVisual> = {};
  for (const appliance of snapshot.appliances) {
    if (appliance.kind === "light") {
      lights[appliance.appliance_id] = appliance.on;
    } else if (appliance.kind === "ac") {
      airConditioners[appliance.appliance_id] = appliance.on;
    } else if (appliance.kind === "vacuum") {
      vacuums[appliance.appliance_id] = appliance.on;
    } else {
      purifiers[appliance.appliance_id] = appliance.on;
    }
  }
  const occupancy: Record<string, OccupancyVisual> = {};
  for (const room of snapshot.rooms) {
    const visualId = ROOM_VISUAL_IDS[room.room_id];
    if (!visualId) {
      continue;
    }
    occupancy[visualId] = {
      visible: room.occupancy.available && room.occupancy.present,
      simulated: room.source === "simulation",
    };
    roomLighting[visualId] = roomLightingFor(room);
  }
  return { lights, airConditioners, vacuums, purifiers, occupancy, roomLighting };
}

function roomLightingFor(room: RoomSnapshot): RoomLightingVisual {
  if (!room.dark.available || room.dark.is_dark === null) {
    return {
      level: "unavailable",
      materialFactor: 0.75,
      lightIntensity: 2,
    };
  }
  if (room.dark.is_dark) {
    return {
      level: "dark",
      materialFactor: 0.35,
      lightIntensity: 0.15,
    };
  }
  return {
    level: "bright",
    materialFactor: 1,
    lightIntensity: 6,
  };
}
