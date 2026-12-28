"""Generate generic synthetic equipment GLBs using Blender (optional fallback).

Run:
    blender --background --python scripts/generate_twin_models.py -- public/models/twin

Produces low-poly original schematic assets only (not CAD, not as-built models,
and makes no external network calls).
"""

import math
import os
import sys

import bpy  # type: ignore[import-not-found]

args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
OUT = os.path.abspath(args[0] if args else "public/models/twin")
os.makedirs(OUT, exist_ok=True)


def material(name: str, color: tuple[float, float, float], metallic: float = 0.3):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.0)
    mat.use_nodes = True
    node = mat.node_tree.nodes.get("Principled BSDF")
    if node:
        node.inputs["Base Color"].default_value = (*color, 1.0)
        node.inputs["Metallic"].default_value = metallic
        node.inputs["Roughness"].default_value = 0.6
    return mat


def part(
    kind: str,
    name: str,
    location: tuple[float, float, float],
    scale: tuple[float, float, float],
    mat,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
):
    if kind == "box":
        bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    elif kind == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=16, radius=1, depth=1, location=location
        )
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=12, ring_count=8, radius=1, location=location
        )
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    obj.rotation_euler = rotation
    obj.data.materials.append(mat)
    return obj


def export_model(kind: str) -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    body = material(f"{kind}_body", (0.27, 0.36, 0.43))
    base = material(f"{kind}_base", (0.08, 0.13, 0.17), 0.1)
    trim = material(f"{kind}_trim", (0.42, 0.54, 0.62))
    part("box", "base", (0, 0, 0.09), (1.8, 1.25, 0.18), base)
    if kind in {"pump", "compressor"}:
        part("cylinder", "motor", (-0.43, 0, 0.56), (0.36, 0.36, 0.78), body, (0, math.pi / 2, 0))
        part("sphere", "body", (0.46, 0, 0.58), (0.45, 0.38, 0.42), trim)
        part("cylinder", "coupling", (0.04, 0, 0.56), (0.14, 0.14, 0.24), base, (0, math.pi / 2, 0))
        part("cylinder", "nozzle", (0.46, 0, 1.02), (0.14, 0.14, 0.42), trim)
    elif kind == "vessel":
        part("cylinder", "body", (0, 0, 0.93), (0.55, 0.55, 1.22), body)
        part("sphere", "cap", (0, 0, 1.54), (0.55, 0.55, 0.22), trim)
        part("sphere", "bottom", (0, 0, 0.32), (0.55, 0.55, 0.16), body)
    elif kind == "exchanger":
        part("cylinder", "shell", (0, 0, 0.65), (0.4, 0.4, 1.38), body, (0, math.pi / 2, 0))
        for x in (-0.71, 0.71):
            part("cylinder", "flange", (x, 0, 0.65), (0.43, 0.43, 0.13), trim, (0, math.pi / 2, 0))
    elif kind == "valve":
        part("cylinder", "valve_body", (0, 0, 0.5), (0.22, 0.22, 1.35), body, (0, math.pi / 2, 0))
        part("sphere", "body", (0, 0, 0.5), (0.34, 0.34, 0.30), trim)
        part("cylinder", "stem", (0, 0, 0.87), (0.08, 0.08, 0.4), base)
        part("cylinder", "handwheel", (0, 0, 1.08), (0.25, 0.25, 0.07), trim)
    elif kind == "well":
        part("cylinder", "body", (0, 0, 0.67), (0.19, 0.19, 0.96), body)
        part("box", "head", (0, 0, 1.13), (0.6, 0.38, 0.22), trim)
    else:
        part("box", "equipment", (0, 0, 0.62), (1.05, 0.7, 0.88), body)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(
        filepath=os.path.join(OUT, f"{kind}.glb"),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
    )


for model_kind in ("pump", "compressor", "vessel", "exchanger", "valve", "well", "generic"):
    export_model(model_kind)
