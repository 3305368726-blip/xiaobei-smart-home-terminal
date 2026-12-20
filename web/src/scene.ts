import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";

import { deriveSceneState, type RoomLightingVisual } from "./scene-state";
import type { HomeSnapshot, RoomSnapshot } from "./types";

export interface ApartmentSceneOptions {
  onApplianceClick: (applianceId: string) => void;
  onError?: (message: string) => void;
}

interface RoomLabelEntry {
  object: CSS2DObject;
  element: HTMLDivElement;
  roomId: string;
}

const LIGHT_GLOW_NODES: Record<string, string> = {
  living_light: "light_living_glow",
  master_light: "light_master_glow",
  second_light: "light_second_glow",
};

const AC_NODES: Record<
  string,
  { indicator: string; fan: string; unit: string }
> = {
  living_ac: {
    indicator: "ac_living_indicator",
    fan: "ac_living_fan",
    unit: "ac_living_unit",
  },
  master_ac: {
    indicator: "ac_master_indicator",
    fan: "ac_master_fan",
    unit: "ac_master_unit",
  },
};

const OCCUPANCY_NODES: Record<string, string> = {
  living: "occupancy_living_marker",
  master: "occupancy_master_marker",
  second: "occupancy_second_marker",
};

const VACUUM_NODES: Record<string, { root: string; led: string }> = {
  robot_vacuum: {
    root: "appliance_robot_vacuum",
    led: "vacuum_robot_led",
  },
};

const PURIFIER_NODES: Record<string, { fan: string; led: string }> = {
  air_purifier: {
    fan: "purifier_air_fan",
    led: "purifier_air_led",
  },
};

const ROOM_LABEL_NODES: Array<{ roomId: string; node: string }> = [
  { roomId: "living_room", node: "label_living" },
  { roomId: "master_bedroom", node: "label_master" },
  { roomId: "second_bedroom", node: "label_second" },
];

const ROOM_FLOOR_NODES: Record<string, string> = {
  living: "floor_living",
  master: "floor_master",
  second: "floor_second",
};

interface RoomMaterialBinding {
  material: THREE.MeshStandardMaterial;
  baseColor: THREE.Color;
}

export class ApartmentScene {
  private readonly container: HTMLElement;
  private readonly options: ApartmentSceneOptions;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly labelRenderer: CSS2DRenderer;
  private readonly scene: THREE.Scene;
  private readonly camera: THREE.PerspectiveCamera;
  private readonly controls: OrbitControls;
  private readonly raycaster = new THREE.Raycaster();
  private readonly pointer = new THREE.Vector2();
  private readonly timer = new THREE.Timer();
  private readonly resizeObserver: ResizeObserver;
  private readonly lightMaterials = new Map<string, THREE.MeshStandardMaterial>();
  private readonly lightSources = new Map<string, THREE.PointLight>();
  private readonly acIndicators = new Map<string, THREE.MeshStandardMaterial>();
  private readonly acUnits = new Map<string, THREE.MeshStandardMaterial>();
  private readonly acFans = new Map<string, THREE.Object3D>();
  private readonly runningAc = new Set<string>();
  private readonly vacuumLeds = new Map<string, THREE.MeshStandardMaterial>();
  private readonly vacuumRoots = new Map<string, THREE.Object3D>();
  private readonly vacuumRestPositions = new Map<string, THREE.Vector3>();
  private readonly runningVacuums = new Set<string>();
  private readonly purifierLeds = new Map<string, THREE.MeshStandardMaterial>();
  private readonly purifierFans = new Map<string, THREE.Object3D>();
  private readonly runningPurifiers = new Set<string>();
  private readonly occupancyMarkers = new Map<string, THREE.Object3D>();
  private readonly roomLabels = new Map<string, RoomLabelEntry>();
  private readonly roomFillLights = new Map<string, THREE.PointLight>();
  private readonly roomFloorBounds = new Map<string, THREE.Box3>();
  private readonly roomMaterials = new Map<string, RoomMaterialBinding[]>();
  private readonly pickables: THREE.Mesh[] = [];
  private modelRoot: THREE.Object3D | null = null;
  private snapshot: HomeSnapshot | null = null;
  private loaded = false;
  private vacuumPhase = 0;
  private pointerDown: { x: number; y: number } | null = null;

  constructor(container: HTMLElement, options: ApartmentSceneOptions) {
    this.container = container;
    this.options = options;

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: "high-performance",
    });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.renderer.domElement.className = "scene-canvas";
    this.container.appendChild(this.renderer.domElement);

    this.labelRenderer = new CSS2DRenderer();
    this.labelRenderer.domElement.className = "scene-label-layer";
    this.labelRenderer.domElement.style.position = "absolute";
    this.labelRenderer.domElement.style.inset = "0";
    this.labelRenderer.domElement.style.pointerEvents = "none";
    this.container.appendChild(this.labelRenderer.domElement);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color("#07111c");
    this.scene.fog = new THREE.FogExp2("#07111c", 0.014);

    this.camera = new THREE.PerspectiveCamera(38, 16 / 10, 0.1, 120);
    this.camera.position.set(10.5, 11.5, 12.5);
    this.camera.lookAt(0, 0.8, 0);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(0, 0.8, 0);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.06;
    this.controls.minDistance = 6;
    this.controls.maxDistance = 28;
    this.controls.minPolarAngle = 0.25;
    this.controls.maxPolarAngle = Math.PI * 0.48;
    this.controls.update();

    const hemisphere = new THREE.HemisphereLight("#d7ebff", "#101821", 2.4);
    this.scene.add(hemisphere);
    const sun = new THREE.DirectionalLight("#fff3df", 3.1);
    sun.position.set(8, 16, 9);
    sun.castShadow = true;
    sun.shadow.mapSize.set(1536, 1536);
    sun.shadow.camera.left = -12;
    sun.shadow.camera.right = 12;
    sun.shadow.camera.top = 12;
    sun.shadow.camera.bottom = -12;
    sun.shadow.bias = -0.0004;
    this.scene.add(sun);
    const fill = new THREE.DirectionalLight("#5ea8ff", 0.9);
    fill.position.set(-10, 6, -8);
    this.scene.add(fill);

    this.renderer.domElement.addEventListener("pointerdown", this.handlePointerDown);
    this.renderer.domElement.addEventListener("pointerup", this.handlePointerUp);
    this.renderer.domElement.addEventListener("pointermove", this.handlePointerMove);

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.container);
    this.resize();

    this.timer.connect(document);
    this.renderer.setAnimationLoop((timestamp) => this.renderFrame(timestamp));
    void this.loadModel();
  }

  applySnapshot(snapshot: HomeSnapshot): void {
    this.snapshot = snapshot;
    if (!this.loaded) {
      return;
    }
    const visual = deriveSceneState(snapshot);
    for (const [visualId, lighting] of Object.entries(visual.roomLighting)) {
      this.applyRoomLighting(visualId, lighting);
    }
    for (const [applianceId, on] of Object.entries(visual.lights)) {
      this.applyLightState(applianceId, on);
    }
    for (const [applianceId, on] of Object.entries(visual.airConditioners)) {
      this.applyAcState(applianceId, on);
    }
    for (const [applianceId, on] of Object.entries(visual.vacuums)) {
      this.applyVacuumState(applianceId, on);
    }
    for (const [applianceId, on] of Object.entries(visual.purifiers)) {
      this.applyPurifierState(applianceId, on);
    }
    for (const [visualId, occupancy] of Object.entries(visual.occupancy)) {
      const marker = this.occupancyMarkers.get(visualId);
      if (marker) {
        marker.visible = occupancy.visible;
      }
    }
    for (const room of snapshot.rooms) {
      this.updateRoomLabel(room);
    }
  }

  dispose(): void {
    this.renderer.setAnimationLoop(null);
    this.resizeObserver.disconnect();
    this.renderer.domElement.removeEventListener("pointerdown", this.handlePointerDown);
    this.renderer.domElement.removeEventListener("pointerup", this.handlePointerUp);
    this.renderer.domElement.removeEventListener("pointermove", this.handlePointerMove);
    this.controls.dispose();
    this.timer.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
    this.labelRenderer.domElement.remove();
  }

  private async loadModel(): Promise<void> {
    try {
      const gltf = await new GLTFLoader().loadAsync("/models/xiaobei_apartment.glb");
      this.modelRoot = gltf.scene;
      gltf.scene.updateMatrixWorld(true);
      gltf.scene.traverse((object) => {
        if (!(object instanceof THREE.Mesh)) {
          return;
        }
        object.castShadow = true;
        object.receiveShadow = true;
        const original = object.material;
        object.material = Array.isArray(original)
          ? original.map((item) => item.clone())
          : original.clone();
        const applianceId = this.findApplianceId(object);
        if (applianceId) {
          object.userData.applianceId = applianceId;
          this.pickables.push(object);
        }
      });
      this.scene.add(gltf.scene);
      gltf.scene.updateMatrixWorld(true);
      this.bindSceneNodes();
      this.bindRoomLighting();
      this.loaded = true;
      this.container.dataset.modelLoaded = "true";
      if (this.snapshot) {
        this.applySnapshot(this.snapshot);
      }
    } catch (error) {
      this.container.dataset.modelLoaded = "error";
      const message = error instanceof Error ? error.message : "未知错误";
      this.options.onError?.(`3D 模型加载失败：${message}`);
    }
  }

  private bindSceneNodes(): void {
    for (const [applianceId, nodeName] of Object.entries(LIGHT_GLOW_NODES)) {
      const mesh = this.findNamed(nodeName);
      if (!(mesh instanceof THREE.Mesh)) {
        continue;
      }
      const material = mesh.material as THREE.MeshStandardMaterial;
      this.lightMaterials.set(applianceId, material);
      const position = mesh.getWorldPosition(new THREE.Vector3());
      const source = new THREE.PointLight("#ffd27a", 0, 6, 2);
      source.position.copy(position);
      source.position.y -= 0.15;
      this.scene.add(source);
      this.lightSources.set(applianceId, source);
    }

    for (const [applianceId, nodes] of Object.entries(AC_NODES)) {
      const indicator = this.findNamed(nodes.indicator);
      if (indicator instanceof THREE.Mesh) {
        this.acIndicators.set(
          applianceId,
          indicator.material as THREE.MeshStandardMaterial,
        );
      }
      const unit = this.findNamed(nodes.unit);
      if (unit instanceof THREE.Mesh) {
        this.acUnits.set(applianceId, unit.material as THREE.MeshStandardMaterial);
      }
      const fan = this.findNamed(nodes.fan);
      if (fan) {
        this.acFans.set(applianceId, fan);
      }
    }

    for (const [applianceId, nodes] of Object.entries(VACUUM_NODES)) {
      const root = this.findNamed(nodes.root);
      if (root) {
        this.vacuumRoots.set(applianceId, root);
        this.vacuumRestPositions.set(applianceId, root.position.clone());
      }
      const led = this.findNamed(nodes.led);
      if (led instanceof THREE.Mesh) {
        this.vacuumLeds.set(
          applianceId,
          led.material as THREE.MeshStandardMaterial,
        );
      }
    }

    for (const [applianceId, nodes] of Object.entries(PURIFIER_NODES)) {
      const led = this.findNamed(nodes.led);
      if (led instanceof THREE.Mesh) {
        this.purifierLeds.set(
          applianceId,
          led.material as THREE.MeshStandardMaterial,
        );
      }
      const fan = this.findNamed(nodes.fan);
      if (fan) {
        this.purifierFans.set(applianceId, fan);
      }
    }

    for (const [visualId, nodeName] of Object.entries(OCCUPANCY_NODES)) {
      const marker = this.findNamed(nodeName);
      if (marker) {
        marker.visible = false;
        this.occupancyMarkers.set(visualId, marker);
      }
    }

    for (const { roomId, node } of ROOM_LABEL_NODES) {
      const anchor = this.findNamed(node);
      if (!anchor) {
        continue;
      }
      const element = document.createElement("div");
      element.className = "room-label";
      const object = new CSS2DObject(element);
      anchor.add(object);
      this.roomLabels.set(roomId, { object, element, roomId });
    }
  }

  private findNamed(name: string): THREE.Object3D | null {
    return this.modelRoot?.getObjectByName(name) ?? null;
  }

  private bindRoomLighting(): void {
    for (const [visualId, nodeName] of Object.entries(ROOM_FLOOR_NODES)) {
      const floor = this.findNamed(nodeName);
      if (!(floor instanceof THREE.Mesh)) {
        continue;
      }
      const bounds = new THREE.Box3().setFromObject(floor);
      if (bounds.isEmpty()) {
        continue;
      }
      this.roomFloorBounds.set(visualId, bounds);
      const center = bounds.getCenter(new THREE.Vector3());
      const light = new THREE.PointLight("#fff1d4", 2, 9, 2);
      light.position.set(center.x, bounds.max.y + 1.8, center.z);
      this.scene.add(light);
      this.roomFillLights.set(visualId, light);
      this.roomMaterials.set(visualId, []);
    }

    this.modelRoot?.traverse((object) => {
      if (!(object instanceof THREE.Mesh) || object.name.startsWith("wall_")) {
        return;
      }
      if (this.findApplianceId(object)) {
        return;
      }
      const material = Array.isArray(object.material)
        ? null
        : object.material instanceof THREE.MeshStandardMaterial
          ? object.material
          : null;
      if (!material) {
        return;
      }
      const center = new THREE.Box3()
        .setFromObject(object)
        .getCenter(new THREE.Vector3());
      const visualId = this.roomAt(center);
      if (!visualId) {
        return;
      }
      this.roomMaterials.get(visualId)?.push({
        material,
        baseColor: material.color.clone(),
      });
    });
  }

  private roomAt(point: THREE.Vector3): string | null {
    for (const [visualId, bounds] of this.roomFloorBounds) {
      if (
        point.x >= bounds.min.x - 0.1 &&
        point.x <= bounds.max.x + 0.1 &&
        point.z >= bounds.min.z - 0.1 &&
        point.z <= bounds.max.z + 0.1
      ) {
        return visualId;
      }
    }
    return null;
  }

  private applyRoomLighting(
    visualId: string,
    lighting: RoomLightingVisual,
  ): void {
    const source = this.roomFillLights.get(visualId);
    if (source) {
      source.intensity = lighting.lightIntensity;
      source.color.set(lighting.level === "dark" ? "#8fb4ff" : "#fff1d4");
    }
    for (const binding of this.roomMaterials.get(visualId) ?? []) {
      binding.material.color
        .copy(binding.baseColor)
        .multiplyScalar(lighting.materialFactor);
    }
  }

  private findApplianceId(object: THREE.Object3D): string | null {
    let current: THREE.Object3D | null = object;
    while (current) {
      const value = current.userData.appliance_id;
      if (typeof value === "string" && value) {
        return value;
      }
      if (current.name.startsWith("appliance_")) {
        return current.name.slice("appliance_".length);
      }
      current = current.parent;
    }
    return null;
  }

  private applyLightState(applianceId: string, on: boolean): void {
    const material = this.lightMaterials.get(applianceId);
    if (material) {
      material.color.set(on ? "#ffe7b0" : "#48505a");
      material.emissive.set("#ffd36a");
      material.emissiveIntensity = on ? 2.8 : 0;
      material.needsUpdate = true;
    }
    const source = this.lightSources.get(applianceId);
    if (source) {
      source.intensity = on ? 12 : 0;
    }
  }

  private applyAcState(applianceId: string, on: boolean): void {
    const indicator = this.acIndicators.get(applianceId);
    if (indicator) {
      indicator.color.set(on ? "#34d399" : "#4b5563");
      indicator.emissive.set(on ? "#10b981" : "#1f2937");
      indicator.emissiveIntensity = on ? 2.4 : 0.15;
      indicator.needsUpdate = true;
    }
    const unit = this.acUnits.get(applianceId);
    if (unit) {
      unit.color.set(on ? "#effdf8" : "#d5dbe1");
      unit.needsUpdate = true;
    }
    if (on) {
      this.runningAc.add(applianceId);
    } else {
      this.runningAc.delete(applianceId);
    }
  }

  private applyVacuumState(applianceId: string, on: boolean): void {
    const led = this.vacuumLeds.get(applianceId);
    if (led) {
      led.color.set(on ? "#5ff4d6" : "#34424b");
      led.emissive.set(on ? "#20d8b8" : "#18272d");
      led.emissiveIntensity = on ? 2.6 : 0.1;
      led.needsUpdate = true;
    }
    if (on) {
      this.runningVacuums.add(applianceId);
    } else {
      this.runningVacuums.delete(applianceId);
    }
  }

  private applyPurifierState(applianceId: string, on: boolean): void {
    const led = this.purifierLeds.get(applianceId);
    if (led) {
      led.color.set(on ? "#7de7ff" : "#34424b");
      led.emissive.set(on ? "#2dbfe8" : "#18272d");
      led.emissiveIntensity = on ? 2.8 : 0.1;
      led.needsUpdate = true;
    }
    if (on) {
      this.runningPurifiers.add(applianceId);
    } else {
      this.runningPurifiers.delete(applianceId);
    }
  }

  private updateRoomLabel(room: RoomSnapshot): void {
    const entry = this.roomLabels.get(room.room_id);
    if (!entry) {
      return;
    }
    let occupancy = "状态不可用";
    if (room.occupancy.available) {
      const suffix = room.occupancy.source === "simulation" ? " · 模拟" : "";
      occupancy = room.occupancy.present ? `有人${suffix}` : `无人${suffix}`;
    }
    entry.element.textContent = `${room.name} · ${occupancy}`;
  }

  private renderFrame(timestamp: number): void {
    this.timer.update(timestamp);
    const delta = Math.min(this.timer.getDelta(), 0.1);
    for (const applianceId of this.runningAc) {
      this.acFans.get(applianceId)?.rotateZ(delta * 5.0);
    }
    for (const applianceId of this.runningPurifiers) {
      this.purifierFans.get(applianceId)?.rotateY(delta * 5.5);
    }
    if (this.runningVacuums.size > 0) {
      this.vacuumPhase += delta;
      const phase = this.vacuumPhase * 0.95;
      for (const applianceId of this.runningVacuums) {
        const root = this.vacuumRoots.get(applianceId);
        const rest = this.vacuumRestPositions.get(applianceId);
        if (!root || !rest) {
          continue;
        }
        root.position.set(
          -3.4 + Math.sin(phase * 1.08) * 1.65,
          rest.y,
          0.1 + Math.sin(phase * 0.82) * 2.2,
        );
        root.rotation.y += delta * 1.35;
      }
    } else {
      const blend = 1 - Math.exp(-delta * 2.8);
      for (const [applianceId, root] of this.vacuumRoots) {
        if (this.runningVacuums.has(applianceId)) {
          continue;
        }
        const rest = this.vacuumRestPositions.get(applianceId);
        if (rest) {
          root.position.lerp(rest, blend);
        }
      }
    }
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.labelRenderer.render(this.scene, this.camera);
  }

  private resize(): void {
    const width = Math.max(this.container.clientWidth, 1);
    const height = Math.max(this.container.clientHeight, 1);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height, false);
    this.labelRenderer.setSize(width, height);
  }

  private updatePointer(event: PointerEvent): void {
    const bounds = this.renderer.domElement.getBoundingClientRect();
    this.pointer.x = ((event.clientX - bounds.left) / bounds.width) * 2 - 1;
    this.pointer.y = -((event.clientY - bounds.top) / bounds.height) * 2 + 1;
  }

  private pickAppliance(event: PointerEvent): string | null {
    this.updatePointer(event);
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const hits = this.raycaster.intersectObjects(this.pickables, false);
    if (hits.length === 0) {
      return null;
    }
    const value = hits[0].object.userData.applianceId;
    return typeof value === "string" ? value : null;
  }

  private handlePointerDown = (event: PointerEvent): void => {
    this.pointerDown = { x: event.clientX, y: event.clientY };
  };

  private handlePointerUp = (event: PointerEvent): void => {
    if (!this.pointerDown) {
      return;
    }
    const distance = Math.hypot(
      event.clientX - this.pointerDown.x,
      event.clientY - this.pointerDown.y,
    );
    this.pointerDown = null;
    if (distance > 6) {
      return;
    }
    const applianceId = this.pickAppliance(event);
    if (applianceId) {
      this.options.onApplianceClick(applianceId);
    }
  };

  private handlePointerMove = (event: PointerEvent): void => {
    if (event.buttons !== 0) {
      return;
    }
    const applianceId = this.pickAppliance(event);
    this.renderer.domElement.style.cursor = applianceId ? "pointer" : "grab";
  };
}
