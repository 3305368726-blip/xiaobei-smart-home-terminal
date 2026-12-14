"""Xiaobei drone mothership with an enlarged landing platform.

Coordinate system: Z up, dimensions in millimetres.
Print check: cad model dfm "$ID" --process printing --technology fdm --material petg --build-volume 256x256x256
"""

import build123d as bd
from bd_materials import plastics
from bd_materials.processes import fdm
from cad import model

OUTER_X = model.param("outer_x", 250.0, min=240, max=280, unit="mm")
OUTER_Y = model.param("outer_y", 250.0, min=240, max=280, unit="mm")
OUTER_Z = model.param("outer_z", 115.0, min=105, max=135, unit="mm")
WALL = model.param("wall", 4.0, min=3.0, max=5.0, unit="mm")
PLATFORM_X = model.param("platform_x", 205.0, min=190, max=220, unit="mm")
PLATFORM_Y = model.param("platform_y", 205.0, min=190, max=220, unit="mm")
DRONE_X = model.param("drone_x", 160.0, unit="mm")
DRONE_Y = model.param("drone_y", 160.0, unit="mm")
DRONE_Z = model.param("drone_z", 25.0, unit="mm")
DOOR_T = model.param("door_t", 3.0, min=2.5, max=4.0, unit="mm")
DOOR_OPEN_DEG = model.param("door_open_deg", 100.0, min=90, max=105, unit="deg")

PLATFORM_Z = 55.0


def _petg():
    return plastics.petg(process=fdm(layer_height_mm=0.2))


def _tag(shape, label, color, printable=True):
    shape.label = label
    shape.color = color
    if printable:
        shape.material = _petg()
    return shape


def _shell():
    outer = bd.Box(
        OUTER_X,
        OUTER_Y,
        OUTER_Z,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    cavity = bd.Box(
        OUTER_X - 2 * WALL,
        OUTER_Y - 2 * WALL,
        OUTER_Z - WALL,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ).moved(bd.Location((0, 0, WALL)))
    body = outer - cavity
    assert len(body.solids()) == 1
    return _tag(body, "shell_250x250x115", "#34414d")


def platform():
    deck = bd.Box(
        PLATFORM_X,
        PLATFORM_Y,
        4,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.CENTER),
    ).moved(bd.Location((0, 0, PLATFORM_Z)))
    return _tag(deck, "landing_platform_205", "#566773")


def guide_frame():
    rail_w = 5
    rail_h = 8
    half_x = PLATFORM_X / 2 - rail_w / 2
    half_y = PLATFORM_Y / 2 - rail_w / 2
    rails = [
        bd.Box(PLATFORM_X, rail_w, rail_h).moved(
            bd.Location((0, half_y, PLATFORM_Z + 6))
        ),
        bd.Box(PLATFORM_X, rail_w, rail_h).moved(
            bd.Location((0, -half_y, PLATFORM_Z + 6))
        ),
        bd.Box(rail_w, PLATFORM_Y - 2 * rail_w, rail_h).moved(
            bd.Location((half_x, 0, PLATFORM_Z + 6))
        ),
        bd.Box(rail_w, PLATFORM_Y - 2 * rail_w, rail_h).moved(
            bd.Location((-half_x, 0, PLATFORM_Z + 6))
        ),
    ]
    frame = rails[0]
    for rail in rails[1:]:
        frame = frame + rail
    return _tag(frame, "guide_frame_inner_195", "#e7a73e")


def door_part(side):
    door_w = OUTER_X / 2 - WALL - 1
    door = bd.Box(
        door_w,
        OUTER_Y - 2 * WALL - 2,
        DOOR_T,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.CENTER),
    )
    return _tag(door, f"door_{side}", "#aebbc5")


def _placed_door(side, is_open):
    door = door_part(side)
    door_w = OUTER_X / 2 - WALL - 1
    hinge_x = -OUTER_X / 2 + WALL + 1 if side == "left" else OUTER_X / 2 - WALL - 1
    inward = 1 if side == "left" else -1
    center_offset = inward * door_w / 2
    z = OUTER_Z - DOOR_T / 2
    if not is_open:
        return door.moved(bd.Location((hinge_x + center_offset, 0, z)))
    angle = -DOOR_OPEN_DEG if side == "left" else DOOR_OPEN_DEG
    open_hinge_x = hinge_x + inward * -5
    open_hinge_z = OUTER_Z + 4
    return (
        bd.Pos(open_hinge_x, 0, open_hinge_z)
        * bd.Rot(0, angle, 0)
        * bd.Pos(center_offset, 0, 0)
        * door
    )


def hinge(side):
    hinge_x = -OUTER_X / 2 + WALL + 1 if side == "left" else OUTER_X / 2 - WALL - 1
    rod = bd.Cylinder(
        2.0,
        OUTER_Y - 2 * WALL - 12,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.CENTER),
    )
    rod = bd.Rot(90, 0, 0) * rod
    rod = rod.moved(bd.Location((hinge_x, 0, OUTER_Z - DOOR_T)))
    return _tag(rod, f"hinge_{side}", "#8e9aa3")


def servo_mount(side):
    x = -82 if side == "left" else 82
    base = bd.Box(54, 36, 5, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    left_post = bd.Box(6, 24, 42, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    right_post = bd.Box(6, 24, 42, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    left_post = left_post.moved(bd.Location((-24, 0, 5)))
    right_post = right_post.moved(bd.Location((24, 0, 5)))
    mount = (base + left_post + right_post).moved(bd.Location((x, 92, 4)))
    return _tag(mount, f"servo_mount_{side}", "#515d67")


def electronics_proxy():
    board = bd.Box(
        100,
        80,
        2,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ).moved(bd.Location((0, -70, 10)))
    return _tag(board, "pcb_envelope_100x80", "#1d7a4e", printable=False)


def drone_envelope():
    drone = bd.Box(
        DRONE_X,
        DRONE_Y,
        DRONE_Z,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ).moved(bd.Location((0, 0, PLATFORM_Z + 2)))
    drone.label = "drone_envelope_160x160x25"
    drone.color = "#bde7ff"
    return drone


def assembly(open_doors):
    shell_value = _shell()
    platform_value = platform()
    guide_value = guide_frame()
    parts = [
        shell_value,
        platform_value,
        guide_value,
        _placed_door("left", open_doors),
        _placed_door("right", open_doors),
        hinge("left"),
        hinge("right"),
        servo_mount("left"),
        servo_mount("right"),
        electronics_proxy(),
        drone_envelope(),
    ]
    assert PLATFORM_X - DRONE_X >= 40
    assert PLATFORM_Y - DRONE_Y >= 40
    assert OUTER_Z - PLATFORM_Z - DRONE_Z >= 30
    label = "mothership_enlarged_open" if open_doors else "mothership_enlarged_closed"
    return bd.Compound(children=parts, label=label)


@model
def mothership_closed():
    return assembly(False)


@model
def mothership_open():
    return assembly(True)


@model
def shell():
    return _shell()


@model
def landing_platform():
    return platform()


@model
def left_door():
    return door_part("left")


@model
def right_door():
    return door_part("right")


if __name__ == "__main__":
    mothership_closed()
    mothership_open()
    shell()
    landing_platform()
    left_door()
    right_door()
