"""Render binary STL previews without the optional CAD renderer."""

import struct
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection


def read_stl(path: Path):
    data = path.read_bytes()
    count = struct.unpack_from("<I", data, 80)[0]
    records = np.frombuffer(
        data,
        dtype=np.dtype(
            [
                ("normal", "<f4", (3,)),
                ("vertices", "<f4", (3, 3)),
                ("attribute", "<u2"),
            ]
        ),
        count=count,
        offset=84,
    )
    return records["vertices"], records["normal"]


def render(source: str, output: str, elevation: float, azimuth: float):
    vertices, normals = read_stl(Path(source))
    shade = 0.32 + 0.58 * np.clip(normals[:, 2] * 0.65 + 0.35, 0, 1)
    colors = np.column_stack(
        [shade * 0.55, shade * 0.72, shade * 0.86, np.full_like(shade, 0.94)]
    )
    fig = plt.figure(figsize=(12, 9), facecolor="#07111c")
    ax = fig.add_subplot(111, projection="3d", facecolor="#07111c")
    collection = Poly3DCollection(
        vertices,
        facecolors=colors,
        edgecolors=(0.06, 0.12, 0.17, 0.22),
        linewidths=0.08,
    )
    ax.add_collection3d(collection)
    low = vertices.reshape(-1, 3).min(axis=0)
    high = vertices.reshape(-1, 3).max(axis=0)
    span = float((high - low).max())
    center = (low + high) / 2
    ax.set_xlim(center[0] - span * 0.55, center[0] + span * 0.55)
    ax.set_ylim(center[1] - span * 0.55, center[1] + span * 0.55)
    ax.set_zlim(center[2] - span * 0.35, center[2] + span * 0.65)
    ax.view_init(elev=elevation, azim=azimuth)
    ax.set_box_aspect((1, 1, 0.8))
    ax.set_axis_off()
    fig.tight_layout(pad=0)
    fig.savefig(output, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    print(output, high - low)


if __name__ == "__main__":
    render(sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]))
