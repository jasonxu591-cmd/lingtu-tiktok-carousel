"""Run inside Blender after opening a low-poly scene. +Z up, front faces -Y."""
import json
from pathlib import Path
import bpy


def export_view(key, label, anchor="平放"):
    faces = []
    bpy.context.view_layer.update()
    for obj in bpy.context.visible_objects:
        if obj.type != 'MESH' or obj.hide_render:
            continue
        mesh = obj.data
        for poly in mesh.polygons:
            color = mesh.materials[poly.material_index].diffuse_color[:3] if mesh.materials else (.5, .5, .5)
            rgb = '#' + ''.join(f'{round(255*min(1,max(0,c))**(1/2.2)):02x}' for c in color)
            coords = [[round(v, 5) for v in obj.matrix_world @ mesh.vertices[i].co] for i in poly.vertices]
            faces.append([rgb, coords])
    if not 0 < len(faces) <= 256:
        raise ValueError("请将构图代理模型控制在 1 到 256 个面")
    return dict(id=key, label=label, anchor=anchor, faces=faces)


def save_view(directory, view):
    path = Path(directory) / 'views.json'
    views = json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
    if any(v["id"] == view["id"] for v in views):
        raise ValueError("请使用新的视图编号")
    views.append(view)
    path.write_text(json.dumps(views, ensure_ascii=False), encoding='utf-8')
