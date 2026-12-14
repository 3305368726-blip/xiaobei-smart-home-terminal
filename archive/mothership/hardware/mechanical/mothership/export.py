"""Build and export the enlarged Xiaobei mothership CAD files."""

from pathlib import Path

import build123d as bd

import mothership as m

HERE = Path(__file__).resolve().parent
STEP = HERE / "STEP"
STL = HERE / "STL"
GLB = HERE / "GLB"


def _prepare():
    for directory in (STEP, STL, GLB):
        directory.mkdir(parents=True, exist_ok=True)


def _check_inside(child, parent, label):
    cb = child.bounding_box()
    pb = parent.bounding_box()
    eps = 0.01
    assert cb.min.X >= pb.min.X - eps and cb.max.X <= pb.max.X + eps, label + " X"
    assert cb.min.Y >= pb.min.Y - eps and cb.max.Y <= pb.max.Y + eps, label + " Y"
    assert cb.min.Z >= pb.min.Z - eps and cb.max.Z <= pb.max.Z + eps, label + " Z"


def _export_stl(shape, path):
    mesher = bd.Mesher()
    mesher.add_shape(shape, linear_deflection=0.05, angular_deflection=0.2)
    mesher.write(path)
    assert path.exists() and path.stat().st_size > 100, f"STL missing: {path}"
    print("wrote", path.name, path.stat().st_size)


def main():
    _prepare()
    closed = m.assembly(False)
    opened = m.assembly(True)
    shell = m._shell()
    deck = m.platform()
    guide = m.guide_frame()
    left = m.door_part("left")
    right = m.door_part("right")
    servo_left = m.servo_mount("left")
    servo_right = m.servo_mount("right")

    closed_bounds = closed.bounding_box()
    opened_bounds = opened.bounding_box()
    assert abs(closed_bounds.size.X - m.OUTER_X) < 0.01
    assert abs(closed_bounds.size.Y - m.OUTER_Y) < 0.01
    assert abs(closed_bounds.size.Z - m.OUTER_Z) < 0.01
    assert opened_bounds.size.Z > m.OUTER_Z + 40
    assert m.PLATFORM_X - m.DRONE_X == 45
    assert m.PLATFORM_Y - m.DRONE_Y == 45

    for shape, label in (
        (shell, "shell_250x250x115"),
        (deck, "landing_platform_205"),
        (guide, "guide_frame"),
        (left, "left_door"),
        (right, "right_door"),
        (servo_left, "servo_mount_left"),
        (servo_right, "servo_mount_right"),
    ):
        shape.label = label
        assert shape.is_valid, label + " is invalid"

    _check_inside(deck, shell, "platform")
    _check_inside(guide, shell, "guide")
    _check_inside(servo_left, shell, "servo_left")
    _check_inside(servo_right, shell, "servo_right")

    bd.export_step(closed, STEP / "mothership_enlarged_closed.step")
    bd.export_step(opened, STEP / "mothership_enlarged_open.step")
    _export_stl(closed, STL / "mothership_enlarged_closed.stl")
    _export_stl(opened, STL / "mothership_enlarged_open.stl")
    bd.export_gltf(closed, GLB / "mothership_enlarged_closed.glb", binary=True)
    bd.export_gltf(opened, GLB / "mothership_enlarged_open.glb", binary=True)

    _export_stl(shell, STL / "shell_250x250x115.stl")
    _export_stl(deck, STL / "landing_platform_205.stl")
    _export_stl(guide, STL / "guide_frame.stl")
    _export_stl(left, STL / "left_door.stl")
    _export_stl(right, STL / "right_door.stl")
    _export_stl(servo_left, STL / "servo_mount_left.stl")
    _export_stl(servo_right, STL / "servo_mount_right.stl")

    print(
        "closed:",
        tuple(round(v, 3) for v in closed_bounds.size),
        "open:",
        tuple(round(v, 3) for v in opened_bounds.size),
    )


if __name__ == "__main__":
    main()
