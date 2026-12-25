"""Materials here are worked out by the renderer from noise and ramps. A file for a website, a game or a phone knows only pictures: without them a red apple
arrives white. So before an export every worked-out material is painted into pictures (colour, roughness and metal, relief), one set for each mesh.

The scene in memory is changed for it and thrown away afterwards: scene.py builds it anew every time.
"""
from __future__ import annotations

import math
import re

import bpy

WORKED = ('Base Color', 'Roughness', 'Metallic', 'Normal')
PLACES = ('room', 'garden', 'street', 'city', 'ground', 'land', 'hills', 'mountains', 'treeline', 'meadow', 'lake', 'sea', 'beach', 'mist', 'snowfall', 'track', 'fallen leaves', 'curtains')


def plain_name(text: str) -> str:
    """Letters every program can read in a file's name."""
    return re.sub(r'[^A-Za-z0-9]+', '_', text).strip('_')[:28] or 'part'


def _root(o):
    while o.parent is not None:
        o = o.parent
    return o


def only_things(boxes: dict) -> list:
    """Takes the surroundings away (room, ground, landscape) and leaves the things. The names of what stayed."""
    keep = {name for name, (low, high, _) in boxes.items() if (high - low).length <= 8 and not name.lower().startswith(PLACES)}
    for o in list(bpy.context.scene.objects):
        if o.type in ('MESH', 'CURVE', 'FONT', 'SURFACE') and (o.get('c3d_ground') or _root(o).name not in keep):
            bpy.data.objects.remove(o, do_unlink=True)
    return sorted(keep)


def plain_meshes() -> list:
    """Curves, words and meshes with modifiers become the mesh that is seen. Meshes that were shared and alike stay shared."""
    dg = bpy.context.evaluated_depsgraph_get()
    done: dict = {}
    out = []
    for o in [o for o in bpy.context.scene.objects if o.type in ('MESH', 'CURVE', 'FONT', 'SURFACE') and not o.hide_render]:
        if o.type == 'MESH' and not o.modifiers:
            out.append(o)
            continue
        how = (o.type, o.data.name, tuple((m.type, tuple(str(getattr(m, p.identifier)) for p in m.bl_rna.properties if not p.is_readonly and p.type in ('INT', 'FLOAT', 'BOOLEAN', 'ENUM', 'POINTER'))) for m in o.modifiers))
        shares = not any(m.type in ('BOOLEAN', 'NODES') for m in o.modifiers)
        mesh = done.get(how) if shares else None
        if mesh is None:
            mesh = done[how] = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        if o.type == 'MESH':
            o.modifiers.clear()
            o.data = mesh
            out.append(o)
        else:
            fresh = bpy.data.objects.new(o.name + ' mesh', mesh)
            bpy.context.collection.objects.link(fresh)
            fresh.parent = o.parent
            fresh.matrix_world = o.matrix_world.copy()
            for child in list(o.children):
                child.parent = fresh
            bpy.data.objects.remove(o, do_unlink=True)
            out.append(fresh)
    return [o for o in out if o.data and len(o.data.polygons)]


def _shader(mat):
    return next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if mat and mat.node_tree else None


def _output(mat):
    return next((n for n in mat.node_tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)


def _worked(mat) -> list:
    """Which inputs of the material are worked out, and not a number or a picture."""
    p = _shader(mat)
    if p is None:
        return []
    return [k for k in WORKED if p.inputs[k].is_linked and p.inputs[k].links[0].from_node.type != 'TEX_IMAGE']


def _straight(mat) -> None:
    """The shader straight to the output: a mix that lets light through a pane is a trick for the renderer, and no file format knows it."""
    p, out = _shader(mat), _output(mat)
    if p and out and (not out.inputs['Surface'].is_linked or out.inputs['Surface'].links[0].from_node != p):
        mat.node_tree.links.new(p.outputs[0], out.inputs['Surface'])


def _average(mat) -> None:
    """For a mesh too heavy to paint: the middle of its colour ramp stands for the whole."""
    p = _shader(mat)
    ramp = next((n for n in mat.node_tree.nodes if n.type == 'VALTORGB'), None)
    if ramp is not None:
        colour = ramp.color_ramp.evaluate(.5)
        for link in list(p.inputs['Base Color'].links):
            mat.node_tree.links.remove(link)
        p.inputs['Base Color'].default_value = colour


def _uv(o) -> bool:
    """A map of the surface with no overlaps, beside any map the material itself uses."""
    mesh = o.data
    layer = mesh.uv_layers.new(name='c3d painted', do_init=False)
    if layer is None:
        return False
    mesh.uv_layers.active = layer
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=.012)
    bpy.ops.object.mode_set(mode='OBJECT')
    return True


def paint(objects: list, most: int, say) -> dict:
    """Pictures for every mesh whose materials are worked out. most: the largest picture, in pixels."""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.bake.margin = 6
    scene.render.bake.use_selected_to_active = False
    meshes: dict = {}
    for o in objects:
        for slot in o.material_slots:
            if slot.material and slot.material.node_tree:
                _straight(slot.material)
        meshes.setdefault(o.data.name, []).append(o)
    jobs = [users for users in meshes.values() if any(_worked(m) for m in users[0].data.materials if m)]
    shown = {o: o.hide_render for o in scene.objects}
    for o in scene.objects:
        o.select_set(False)
        o.hide_render = True
    pictures = plain = 0
    for n, users in enumerate(jobs):
        say(event='progress', done=n, total=len(jobs), what='bake')
        o = users[0]
        mesh = o.data
        size = max(o.dimensions) if max(o.dimensions) > 0 else 1
        side = min(most, 1024 if size > .5 else 512 if size > .06 else 256)
        for i, m in enumerate(list(mesh.materials)):
            if m is not None:
                mesh.materials[i] = m.copy()  # the pictures belong to this mesh alone
        mats = [m for m in mesh.materials if m is not None and _shader(m)]
        needs = {k for m in mats for k in _worked(m)}
        if len(mesh.polygons) > 150_000 or not _uv(o):
            for m in mats:
                if 'Base Color' in _worked(m):
                    _average(m)
            plain += 1
            continue
        o.hide_render = False
        painted = {}
        passes = [('colour', 'EMIT')] + ([('surface', 'EMIT')] if needs & {'Roughness', 'Metallic'} else []) + ([('relief', 'NORMAL')] if 'Normal' in needs else [])
        for kind, how in passes:
            image = bpy.data.images.new(f'{n + 1:02d}_{plain_name(mesh.name)}_{kind}', side, side, alpha=False)
            if kind != 'colour':
                image.colorspace_settings.name = 'Non-Color'
            undo = []
            for m in mats:
                nt, p, out = m.node_tree, _shader(m), _output(m)
                node = nt.nodes.new('ShaderNodeTexImage')
                node.image = image
                nt.nodes.active = node
                extra = [node]
                if how == 'EMIT':
                    glow = nt.nodes.new('ShaderNodeEmission')
                    extra.append(glow)
                    if kind == 'colour':
                        _through(nt, p.inputs['Base Color'], glow.inputs['Color'])
                    else:  # glTF keeps roughness in green and metal in blue
                        both = nt.nodes.new('ShaderNodeCombineColor')
                        extra.append(both)
                        _through(nt, p.inputs['Roughness'], both.inputs[1])
                        _through(nt, p.inputs['Metallic'], both.inputs[2])
                        nt.links.new(both.outputs[0], glow.inputs['Color'])
                    nt.links.new(glow.outputs[0], out.inputs['Surface'])
                undo.append((nt, p, out, extra))
            scene.cycles.samples = 4 if how == 'EMIT' else 8
            bpy.ops.object.bake(type=how, use_clear=True, margin=6)
            for nt, p, out, extra in undo:
                for node in extra:
                    nt.nodes.remove(node)
                nt.links.new(p.outputs[0], out.inputs['Surface'])
            image.pack()
            painted[kind] = image
            pictures += 1
        for m in mats:
            _use(m, painted, mesh.uv_layers.active.name)
        for layer in [x.name for x in mesh.uv_layers if x.name != mesh.uv_layers.active.name]:
            mesh.uv_layers.remove(mesh.uv_layers[layer])
        o.hide_render = True
        o.select_set(False)
    for o, hidden in shown.items():
        o.hide_render = hidden
    return {'painted': len(jobs) - plain, 'textures': pictures, 'plain': plain}


def _through(nt, source, target) -> None:
    """What feeds one input feeds another: its link, or its value."""
    if source.is_linked:
        nt.links.new(source.links[0].from_socket, target)
    else:
        target.default_value = source.default_value


def _use(mat, painted: dict, uv: str) -> None:
    nt, p = mat.node_tree, _shader(mat)
    where = nt.nodes.new('ShaderNodeUVMap')
    where.uv_map = uv

    def picture(kind):
        node = nt.nodes.new('ShaderNodeTexImage')
        node.image = painted[kind]
        nt.links.new(where.outputs[0], node.inputs['Vector'])
        return node.outputs['Color']

    nt.links.new(picture('colour'), p.inputs['Base Color'])
    if 'surface' in painted:
        split = nt.nodes.new('ShaderNodeSeparateColor')
        nt.links.new(picture('surface'), split.inputs[0])
        nt.links.new(split.outputs[1], p.inputs['Roughness'])
        nt.links.new(split.outputs[2], p.inputs['Metallic'])
    if 'relief' in painted:
        relief = nt.nodes.new('ShaderNodeNormalMap')
        relief.uv_map = uv
        nt.links.new(picture('relief'), relief.inputs['Color'])
        nt.links.new(relief.outputs[0], p.inputs['Normal'])
