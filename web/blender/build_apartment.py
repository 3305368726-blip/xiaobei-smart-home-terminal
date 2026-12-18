from __future__ import annotations

import math
from pathlib import Path

import bpy
from mathutils import Vector

WEB_ROOT = Path(__file__).resolve().parents[1]
BLEND_PATH = WEB_ROOT / "blender" / "xiaobei_apartment.blend"
GLB_PATH = WEB_ROOT / "public" / "models" / "xiaobei_apartment.glb"


def srgb_channel(value: int) -> float:
    channel = value / 255.0
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def hex_color(value: str) -> tuple[float, float, float]:
    raw = value.lstrip("#")
    return (
        srgb_channel(int(raw[0:2], 16)),
        srgb_channel(int(raw[2:4], 16)),
        srgb_channel(int(raw[4:6], 16)),
    )


def material(
    name: str,
    color: str,
    *,
    roughness: float = 0.65,
    metallic: float = 0.0,
    emission: str | None = None,
    emission_strength: float = 0.0,
):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = next(node for node in mat.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    red, green, blue = hex_color(color)
    shader.inputs["Base Color"].default_value = (red, green, blue, 1.0)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metallic
    emission_input = shader.inputs.get("Emission Color") or shader.inputs.get("Emission")
    if emission_input is not None:
        if emission:
            er, eg, eb = hex_color(emission)
            emission_input.default_value = (er, eg, eb, 1.0)
        else:
            emission_input.default_value = (0.0, 0.0, 0.0, 1.0)
    strength_input = shader.inputs.get("Emission Strength")
    if strength_input is not None:
        strength_input.default_value = emission_strength
    return mat


def assign_material(obj, mat) -> None:
    obj.data.materials.append(mat)


def add_box(
    name: str,
    size: tuple[float, float, float],
    location: tuple[float, float, float],
    mat,
    *,
    bevel: float = 0.03,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
    parent=None,
):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.rotation_euler = rotation
    if bevel > 0:
        modifier = obj.modifiers.new("Bevel", "BEVEL")
        modifier.width = bevel
        modifier.segments = 2
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=modifier.name)
    assign_material(obj, mat)
    if parent is not None:
        obj.parent = parent
    return obj


def add_cylinder(
    name: str,
    radius: float,
    depth: float,
    location: tuple[float, float, float],
    mat,
    *,
    vertices: int = 24,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
    parent=None,
):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=depth,
        location=location,
    )
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = rotation
    assign_material(obj, mat)
    if parent is not None:
        obj.parent = parent
    return obj


def add_sphere(
    name: str,
    radius: float,
    location: tuple[float, float, float],
    mat,
    *,
    segments: int = 16,
    rings: int = 8,
    parent=None,
):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=segments,
        ring_count=rings,
        radius=radius,
        location=location,
    )
    obj = bpy.context.object
    obj.name = name
    assign_material(obj, mat)
    if parent is not None:
        obj.parent = parent
    return obj


def add_empty(name: str, location=(0.0, 0.0, 0.0)):
    obj = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(obj)
    obj.empty_display_type = "PLAIN_AXES"
    obj.location = location
    return obj


def build_floor_and_walls() -> None:
    base = material("Mat_Base", "#1F2937", roughness=0.8)
    living_floor = material("Mat_Floor_Living", "#C89B6D", roughness=0.75)
    master_floor = material("Mat_Floor_Master", "#A7B5C2", roughness=0.75)
    second_floor = material("Mat_Floor_Second", "#B9B0A0", roughness=0.75)
    wall = material("Mat_Wall", "#E8E3DA", roughness=0.85)
    trim = material("Mat_Trim", "#D3CBC0", roughness=0.8)

    add_box("base_slab", (13.4, 8.4, 0.18), (0.0, 0.0, -0.13), base, bevel=0.05)
    add_box("floor_living", (6.5, 8.0, 0.08), (-3.25, 0.0, 0.01), living_floor, bevel=0.0)
    add_box("floor_master", (6.5, 4.0, 0.08), (3.25, 2.0, 0.01), master_floor, bevel=0.0)
    add_box("floor_second", (6.5, 4.0, 0.08), (3.25, -2.0, 0.01), second_floor, bevel=0.0)

    add_box("wall_north", (13.2, 0.16, 1.05), (0.0, 4.08, 0.525), wall, bevel=0.02)
    add_box("wall_south", (13.2, 0.16, 1.05), (0.0, -4.08, 0.525), wall, bevel=0.02)
    add_box("wall_west", (0.16, 8.16, 1.05), (-6.58, 0.0, 0.525), wall, bevel=0.02)
    add_box("wall_east", (0.16, 8.16, 1.05), (6.58, 0.0, 0.525), wall, bevel=0.02)
    add_box("wall_ac_living", (2.5, 0.16, 2.6), (-3.25, 4.08, 1.3), wall, bevel=0.02)
    add_box("wall_ac_master", (2.5, 0.16, 2.6), (3.3, 4.08, 1.3), wall, bevel=0.02)
    add_box("wall_living_north", (0.14, 3.0, 0.95), (0.0, 2.5, 0.475), wall, bevel=0.02)
    add_box("wall_living_south", (0.14, 3.0, 0.95), (0.0, -2.5, 0.475), wall, bevel=0.02)
    add_box("wall_bedroom_west", (1.0, 0.14, 0.95), (0.5, 0.0, 0.475), wall, bevel=0.02)
    add_box("wall_bedroom_east", (4.5, 0.14, 0.95), (4.25, 0.0, 0.475), wall, bevel=0.02)

    add_box("baseboard_north", (13.0, 0.06, 0.12), (0.0, 3.97, 0.09), trim, bevel=0.01)
    add_box("baseboard_south", (13.0, 0.06, 0.12), (0.0, -3.97, 0.09), trim, bevel=0.01)


def build_furniture() -> None:
    fabric = material("Mat_Sofa", "#60758C", roughness=0.9)
    fabric_light = material("Mat_Bedding", "#E7E1D7", roughness=0.9)
    wood = material("Mat_Wood", "#8C5E3C", roughness=0.7)
    dark_wood = material("Mat_DarkWood", "#513B2E", roughness=0.7)
    metal = material("Mat_Metal", "#4B5563", roughness=0.35, metallic=0.7)
    screen = material("Mat_Screen", "#101827", roughness=0.2, metallic=0.2)
    rug = material("Mat_Rug", "#B9C4C9", roughness=0.95)
    plant = material("Mat_Plant", "#4F7A55", roughness=0.9)
    pot = material("Mat_Pot", "#8B5E4A", roughness=0.85)

    add_box("living_rug", (3.2, 2.2, 0.025), (-3.3, 0.7, 0.075), rug, bevel=0.02)
    add_box("sofa_base", (2.6, 0.95, 0.42), (-3.2, 2.75, 0.32), fabric, bevel=0.12)
    add_box("sofa_back", (2.6, 0.22, 0.85), (-3.2, 3.18, 0.68), fabric, bevel=0.1)
    add_box("sofa_arm_left", (0.22, 0.95, 0.58), (-4.45, 2.75, 0.48), fabric, bevel=0.08)
    add_box("sofa_arm_right", (0.22, 0.95, 0.58), (-1.95, 2.75, 0.48), fabric, bevel=0.08)
    add_box("coffee_table_top", (1.6, 0.8, 0.08), (-3.2, 0.7, 0.42), wood, bevel=0.04)
    add_box("coffee_table_leg", (0.16, 0.16, 0.34), (-3.2, 0.7, 0.24), dark_wood, bevel=0.02)
    add_box("tv_console", (2.4, 0.45, 0.48), (-3.2, -3.55, 0.32), dark_wood, bevel=0.05)
    add_box("tv_screen", (1.7, 0.08, 0.92), (-3.2, -3.72, 1.0), screen, bevel=0.03)
    add_cylinder("plant_pot", 0.27, 0.42, (-5.55, -2.8, 0.25), pot)
    add_sphere("plant_leaves", 0.55, (-5.55, -2.8, 0.95), plant, segments=12, rings=8)

    add_box("master_bed_base", (2.1, 2.05, 0.42), (3.3, 2.2, 0.3), dark_wood, bevel=0.08)
    add_box("master_mattress", (1.98, 1.92, 0.2), (3.3, 2.2, 0.61), fabric_light, bevel=0.12)
    add_box("master_headboard", (2.16, 0.16, 0.88), (3.3, 3.3, 0.62), wood, bevel=0.08)
    add_box("master_pillow_left", (0.62, 0.38, 0.16), (2.75, 2.88, 0.79), fabric_light, bevel=0.08)
    add_box("master_pillow_right", (0.62, 0.38, 0.16), (3.85, 2.88, 0.79), fabric_light, bevel=0.08)
    add_box("master_nightstand", (0.52, 0.48, 0.42), (4.85, 3.05, 0.28), wood, bevel=0.04)
    add_box("master_wardrobe", (0.55, 2.2, 1.3), (5.95, 1.35, 0.72), wood, bevel=0.04)

    add_box("second_bed_base", (1.9, 1.55, 0.4), (3.4, -2.3, 0.28), dark_wood, bevel=0.08)
    add_box("second_mattress", (1.8, 1.45, 0.18), (3.4, -2.3, 0.57), fabric_light, bevel=0.1)
    add_box("second_headboard", (1.96, 0.14, 0.76), (3.4, -1.5, 0.55), wood, bevel=0.06)
    add_box("second_pillow", (0.7, 0.36, 0.14), (3.4, -1.78, 0.74), fabric_light, bevel=0.07)
    add_box("second_desk", (1.5, 0.58, 0.08), (1.25, -3.42, 0.82), wood, bevel=0.04)
    add_box("second_desk_leg_left", (0.1, 0.5, 0.76), (0.62, -3.42, 0.45), dark_wood, bevel=0.02)
    add_box("second_desk_leg_right", (0.1, 0.5, 0.76), (1.88, -3.42, 0.45), dark_wood, bevel=0.02)
    add_box("second_chair_seat", (0.52, 0.52, 0.08), (1.25, -2.75, 0.5), fabric, bevel=0.04)
    add_box("second_chair_back", (0.52, 0.08, 0.58), (1.25, -2.5, 0.78), fabric, bevel=0.04)
    for index, (offset_x, offset_y) in enumerate(
        ((-0.22, -0.22), (0.22, -0.22), (-0.22, 0.22), (0.22, 0.22)),
        start=1,
    ):
        add_box(
            f"second_chair_leg_{index}",
            (0.06, 0.06, 0.46),
            (1.25 + offset_x, -2.75 + offset_y, 0.23),
            dark_wood,
            bevel=0.012,
        )


def build_light(appliance_id: str, name: str, center: tuple[float, float, float]) -> None:
    glow_material = material(
        f"Mat_Glow_{appliance_id}",
        "#FFF2CC",
        roughness=0.35,
        emission="#FFD36A",
        emission_strength=0.0,
    )
    fixture_material = material(f"Mat_Fixture_{appliance_id}", "#30343B", roughness=0.5)
    parent = add_empty(f"appliance_{appliance_id}")
    parent["appliance_id"] = appliance_id
    x, y, z = center
    shade = add_cylinder(
        f"light_{name}_glow",
        0.38,
        0.2,
        (x, y, z),
        glow_material,
        vertices=24,
        parent=parent,
    )
    shade["appliance_id"] = appliance_id
    cord = add_cylinder(
        f"light_{name}_cord",
        0.025,
        0.72,
        (x, y, z + 0.45),
        fixture_material,
        vertices=12,
        parent=parent,
    )
    cord["appliance_id"] = appliance_id
    cap = add_cylinder(
        f"light_{name}_cap",
        0.14,
        0.06,
        (x, y, z + 0.82),
        fixture_material,
        vertices=16,
        parent=parent,
    )
    cap["appliance_id"] = appliance_id


def build_ac(appliance_id: str, name: str, location: tuple[float, float, float]) -> None:
    body_material = material(f"Mat_AC_{appliance_id}", "#E6E8EB", roughness=0.48)
    vent_material = material(f"Mat_ACVent_{appliance_id}", "#31353B", roughness=0.6)
    indicator_material = material(
        f"Mat_ACIndicator_{appliance_id}",
        "#314047",
        roughness=0.35,
        emission="#263238",
        emission_strength=0.0,
    )
    fan_material = material(f"Mat_ACFan_{appliance_id}", "#20262D", roughness=0.5)
    parent = add_empty(f"appliance_{appliance_id}")
    parent["appliance_id"] = appliance_id
    x, y, z = location
    unit = add_box(
        f"ac_{name}_unit",
        (1.45, 0.34, 0.46),
        (x, y, z),
        body_material,
        bevel=0.06,
        parent=parent,
    )
    unit["appliance_id"] = appliance_id
    vent = add_box(
        f"ac_{name}_vent",
        (1.18, 0.03, 0.12),
        (x, y - 0.185, z - 0.12),
        vent_material,
        bevel=0.02,
        parent=parent,
    )
    vent["appliance_id"] = appliance_id
    indicator = add_sphere(
        f"ac_{name}_indicator",
        0.035,
        (x + 0.55, y - 0.18, z + 0.1),
        indicator_material,
        segments=12,
        rings=6,
        parent=parent,
    )
    indicator["appliance_id"] = appliance_id

    fan = add_empty(f"ac_{name}_fan", (x - 0.46, y - 0.215, z + 0.08))
    fan.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    fan.parent = parent
    hub = add_cylinder(
        f"ac_{name}_fan_hub",
        0.034,
        0.025,
        (0.0, 0.0, 0.0),
        fan_material,
        vertices=12,
        parent=fan,
    )
    hub.location = (0.0, 0.0, 0.0)
    for index in range(3):
        angle = index * (2.0 * math.pi / 3.0)
        blade = add_box(
            f"ac_{name}_fan_blade_{index + 1}",
            (0.11, 0.036, 0.012),
            (0.065 * math.cos(angle), 0.065 * math.sin(angle), 0.0),
            fan_material,
            bevel=0.008,
            rotation=(0.0, 0.0, angle),
            parent=fan,
        )
        blade.location = (
            0.065 * math.cos(angle),
            0.065 * math.sin(angle),
            0.0,
        )


def build_vacuum(appliance_id: str, name: str, dock: tuple[float, float, float]) -> None:
    body_material = material(f"Mat_Vacuum_{appliance_id}", "#D7DCE2", roughness=0.38)
    top_material = material(f"Mat_VacuumTop_{appliance_id}", "#303741", roughness=0.45)
    led_material = material(
        f"Mat_VacuumLed_{appliance_id}",
        "#314047",
        roughness=0.3,
        emission="#22B8AA",
        emission_strength=0.0,
    )
    dock_material = material("Mat_VacuumDock", "#20262D", roughness=0.55)
    x, y, _ = dock
    add_box("vacuum_dock", (0.58, 0.18, 0.34), (x, y - 0.42, 0.18), dock_material, bevel=0.05)

    root = add_empty(f"appliance_{appliance_id}", location=dock)
    root["appliance_id"] = appliance_id
    body = add_cylinder(
        f"vacuum_{name}_body",
        0.36,
        0.16,
        (0.0, 0.0, 0.16),
        body_material,
        vertices=32,
        parent=root,
    )
    body.location = (0.0, 0.0, 0.16)
    top = add_cylinder(
        f"vacuum_{name}_top",
        0.27,
        0.045,
        (0.0, 0.0, 0.255),
        top_material,
        vertices=28,
        parent=root,
    )
    top.location = (0.0, 0.0, 0.255)
    sensor = add_cylinder(
        f"vacuum_{name}_sensor",
        0.075,
        0.055,
        (0.0, 0.0, 0.305),
        top_material,
        vertices=18,
        parent=root,
    )
    sensor.location = (0.0, 0.0, 0.305)
    bumper = add_box(
        f"vacuum_{name}_bumper",
        (0.46, 0.07, 0.09),
        (0.0, -0.34, 0.17),
        top_material,
        bevel=0.025,
        parent=root,
    )
    bumper.location = (0.0, -0.34, 0.17)
    led = add_cylinder(
        f"vacuum_{name}_led",
        0.045,
        0.02,
        (0.0, 0.13, 0.292),
        led_material,
        vertices=20,
        parent=root,
    )
    led.location = (0.0, 0.13, 0.292)
    led["appliance_id"] = appliance_id


def build_purifier(
    appliance_id: str,
    name: str,
    location: tuple[float, float, float],
) -> None:
    body_material = material(f"Mat_Purifier_{appliance_id}", "#DDE5EA", roughness=0.42)
    vent_material = material(f"Mat_PurifierVent_{appliance_id}", "#2B333B", roughness=0.55)
    led_material = material(
        f"Mat_PurifierLed_{appliance_id}",
        "#314047",
        roughness=0.3,
        emission="#22B8AA",
        emission_strength=0.0,
    )
    root = add_empty(f"appliance_{appliance_id}", location=location)
    root["appliance_id"] = appliance_id
    body = add_cylinder(
        f"purifier_{name}_body",
        0.25,
        0.78,
        (0.0, 0.0, 0.43),
        body_material,
        vertices=30,
        parent=root,
    )
    body.location = (0.0, 0.0, 0.43)
    base = add_cylinder(
        f"purifier_{name}_base",
        0.28,
        0.08,
        (0.0, 0.0, 0.08),
        vent_material,
        vertices=30,
        parent=root,
    )
    base.location = (0.0, 0.0, 0.08)
    top = add_cylinder(
        f"purifier_{name}_top",
        0.21,
        0.06,
        (0.0, 0.0, 0.85),
        vent_material,
        vertices=28,
        parent=root,
    )
    top.location = (0.0, 0.0, 0.85)
    led = add_cylinder(
        f"purifier_{name}_led",
        0.17,
        0.025,
        (0.0, 0.0, 0.885),
        led_material,
        vertices=26,
        parent=root,
    )
    led.location = (0.0, 0.0, 0.885)
    led["appliance_id"] = appliance_id

    fan = add_empty(f"purifier_{name}_fan", (0.0, 0.0, 0.905))
    fan.parent = root
    fan.location = (0.0, 0.0, 0.905)
    hub = add_cylinder(
        f"purifier_{name}_fan_hub",
        0.035,
        0.025,
        (0.0, 0.0, 0.0),
        vent_material,
        vertices=12,
        parent=fan,
    )
    hub.location = (0.0, 0.0, 0.0)
    for index in range(3):
        angle = index * (2.0 * math.pi / 3.0)
        blade = add_box(
            f"purifier_{name}_fan_blade_{index + 1}",
            (0.16, 0.035, 0.012),
            (0.09 * math.cos(angle), 0.09 * math.sin(angle), 0.0),
            vent_material,
            bevel=0.01,
            rotation=(0.0, 0.0, angle),
            parent=fan,
        )
        blade.location = (
            0.09 * math.cos(angle),
            0.09 * math.sin(angle),
            0.0,
        )
def build_occupancy_marker(room_id: str, center: tuple[float, float, float]) -> None:
    color = material(
        f"Mat_Occupancy_{room_id}",
        "#37D4C4",
        roughness=0.4,
        emission="#22B8AA",
        emission_strength=0.8,
    )
    parent = add_empty(f"occupancy_{room_id}_marker")
    x, y, _ = center
    add_cylinder(
        f"occupancy_{room_id}_ring",
        0.55,
        0.03,
        (x, y, 0.11),
        color,
        vertices=40,
        parent=parent,
    )
    add_sphere(
        f"occupancy_{room_id}_head",
        0.18,
        (x, y, 0.72),
        color,
        segments=16,
        rings=8,
        parent=parent,
    )
    add_cylinder(
        f"occupancy_{room_id}_body",
        0.22,
        0.72,
        (x, y, 0.43),
        color,
        vertices=16,
        parent=parent,
    )


def build_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("XiaobeiWorld")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs[0].default_value = (0.025, 0.035, 0.05, 1.0)
        background.inputs[1].default_value = 0.6

    build_floor_and_walls()
    build_furniture()
    build_light("living_light", "living", (-3.25, 0.0, 2.25))
    build_light("master_light", "master", (3.25, 2.0, 2.15))
    build_light("second_light", "second", (3.25, -2.0, 2.15))
    build_ac("living_ac", "living", (-3.25, 3.82, 2.05))
    build_ac("master_ac", "master", (3.3, 3.82, 2.05))
    build_vacuum("robot_vacuum", "robot", (-1.15, -2.85, 0.0))
    build_purifier("air_purifier", "air", (-5.85, 0.35, 0.0))

    build_occupancy_marker("living", (-3.25, -1.55, 0.0))
    build_occupancy_marker("master", (1.2, 2.0, 0.0))
    build_occupancy_marker("second", (1.1, -1.15, 0.0))

    add_empty("label_living", (-3.25, -1.55, 1.85))
    add_empty("label_master", (1.2, 2.0, 1.75))
    add_empty("label_second", (1.1, -1.15, 1.75))

    BLEND_PATH.parent.mkdir(parents=True, exist_ok=True)
    GLB_PATH.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    bpy.ops.export_scene.gltf(
        filepath=str(GLB_PATH),
        export_format="GLB",
        export_extras=True,
        export_apply=True,
        export_cameras=False,
        export_lights=False,
        use_selection=False,
    )
    print(f"Saved {BLEND_PATH}")
    print(f"Exported {GLB_PATH}")


if __name__ == "__main__":
    build_scene()
