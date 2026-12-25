"""What leaves CodeCAD, made from the finished mesh inside Blender: 3MF for slicers, STEP for other CAD programs and workshops, and the lines of a drawing.

STEP is a real solid. Flat faces are one face each, with their holes; round holes, bosses and countersinks that run between two flat faces become true
cylinders and cones. Round surfaces that are cut into by something else stay a ring of narrow flat faces, and the answer says so.
"""
from __future__ import annotations

import datetime
import math
from pathlib import Path
import zipfile
from xml.sax.saxutils import escape, quoteattr

import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def solid(mesh) -> bmesh.types.BMesh:
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.0008)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=.0004)
    bm.normal_update()
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    bm.verts.index_update()
    bm.edges.index_update()
    bm.faces.index_update()
    return bm


def write_3mf(path: Path, items: list) -> None:
    """items: [(name, triangles)], each triangle three points and a normal, as measured."""
    objects, build = '', ''
    for k, (name, tris) in enumerate(items, 1):
        at, verts, faces = {}, [], []
        for t in tris:
            ids = []
            for p in t[:3]:
                key = tuple(round(v, 5) for v in p)
                if key not in at:
                    at[key] = len(verts)
                    verts.append(key)
                ids.append(at[key])
            if len(set(ids)) == 3:
                faces.append(ids)
        objects += (f'<object id="{k}" type="model" name={quoteattr(name)}><mesh><vertices>' + ''.join(f'<vertex x="{x:g}" y="{y:g}" z="{z:g}"/>' for x, y, z in verts)
                    + '</vertices><triangles>' + ''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces) + '</triangles></mesh></object>')
        build += f'<item objectid="{k}"/>'
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="zh-CN" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<metadata name="Title">{escape(items[0][0])}</metadata><metadata name="Application">CodeCAD</metadata><resources>{objects}</resources><build>{build}</build></model>')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr('3D/3dmodel.model', model)


# ---- flat faces, loops, circles -------------------------------------------------------------------------------------------------

def flats(bm) -> list:
    """Which flat face each mesh face belongs to: neighbours in the same plane are one."""
    group = list(range(len(bm.faces)))

    def top(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i
    big = {i: f.calc_area() for i, f in enumerate(bm.faces)}
    for e in sorted(bm.edges, key=lambda e: -min(big[f.index] for f in e.link_faces) if e.link_faces else 0):
        if len(e.link_faces) == 2:
            a, b = e.link_faces
            if a.normal.dot(b.normal) > .9999985 or (min(big[a.index], big[b.index]) < 1e-4 and a.normal.dot(b.normal) > .9):
                x, y = top(a.index), top(b.index)
                if x != y:
                    group[y] = x
    return [top(i) for i in range(len(group))]


def loops_of(bm, group: list) -> dict:
    """{flat face: [loop]}, each loop its corners in order with the face on the left. Straight runs are one edge."""
    after: dict = {}
    for f in bm.faces:
        g = group[f.index]
        for l in f.loops:
            other = [x for x in l.edge.link_faces if x is not f]
            if not other or group[other[0].index] != g:
                after.setdefault(g, {}).setdefault(l.vert.index, []).append(l.link_loop_next.vert.index)
    links: dict = {}
    for g, nxt in after.items():
        for a, bs in nxt.items():
            for b in bs:
                links.setdefault(a, set()).add(b)
                links.setdefault(b, set()).add(a)
    co = [v.co.copy() for v in bm.verts]
    straight = set()
    for v, near in links.items():
        if len(near) == 2:
            a, b = near
            u, w = (co[v] - co[a]), (co[b] - co[v])
            if u.length > 1e-6 and w.length > 1e-6 and u.normalized().dot(w.normalized()) > .9999999:
                straight.add(v)
    out: dict = {}
    for g, nxt in after.items():
        nxt = {a: list(bs) for a, bs in nxt.items()}
        while any(nxt.values()):
            start = next(a for a, bs in nxt.items() if bs)
            loop, at, back = [], start, None
            while nxt.get(at):
                choices = nxt[at]
                if len(choices) > 1 and back is not None:           # two loops touch at a corner: turn as sharply as possible, so that they stay two
                    n = bm.faces[g].normal
                    came = (co[at] - co[back]).normalized()
                    turn = lambda b: math.atan2(n.dot(came.cross((co[b] - co[at]).normalized())), came.dot((co[b] - co[at]).normalized()))  # noqa: E731
                    pick = max(choices, key=turn)
                else:
                    pick = choices[0]
                choices.remove(pick)
                loop.append(at)
                back, at = at, pick
                if at == start:
                    break
            keep = [v for v in loop if v not in straight]
            if len(keep) >= 3:
                out.setdefault(g, []).append(keep)
    return out


def circle_of(points: list) -> tuple | None:
    """(centre, radius, normal the way the points go round) when they lie evenly on a circle of 16 or more corners."""
    n = len(points)
    if n < 16:
        return None
    c = sum(points, Vector()) / n
    r = sum((p - c).length for p in points) / n
    if r < .2 or any(abs((p - c).length - r) > max(.004, r * .0012) for p in points):
        return None
    step = 2 * r * math.sin(math.pi / n)
    if any(abs((points[i] - points[i - 1]).length - step) > step * .04 for i in range(n)):
        return None
    normal = sum(((points[i - 1] - c).cross(points[i] - c) for i in range(n)), Vector()).normalized()
    return c, r, normal


def round_faces(bm, group: list, loops: dict) -> list:
    """Rings of narrow flat faces between two circles, each to become one cylinder or cone: (strips, loop low, loop high, circle low, circle high)."""
    beyond: dict = {}
    for g, ls in loops.items():
        for l in ls:
            for i, a in enumerate(l):
                beyond[(a, l[(i + 1) % len(l)])] = g
    co, rings, used = [v.co for v in bm.verts], [], set()
    todo = [(g, l) for g, ls in loops.items() for l in ls if len(l) >= 16]
    while todo:
        g, l = todo.pop()
        one = circle_of([co[i] for i in l])
        if one is None:
            continue
        strips, far = [], {}
        for i, a in enumerate(l):
            b = l[(i + 1) % len(l)]
            s = beyond.get((b, a))
            if s is None or s in used or len(loops.get(s, [])) != 1 or len(loops[s][0]) != 4:
                break
            q = loops[s][0]
            k = q.index(b) if b in q else -1
            if k < 0 or q[(k + 1) % 4] != a:
                break
            c, d = q[(k + 2) % 4], q[(k + 3) % 4]            # b -> a -> c -> d -> b: the far edge runs c -> d
            strips.append(s)
            far[c] = d
        if len(strips) != len(l) or len(far) != len(l):
            continue
        other, at = [], next(iter(far))
        while at in far and len(other) < len(l):             # the far circle, going round as the strips see it
            other.append(at)
            at = far[at]
        two = circle_of([co[i] for i in other]) if at == other[0] and len(other) == len(l) else None
        if two is None:
            continue
        axis = two[0] - one[0]
        if axis.length < .01 or abs(axis.normalized().dot(one[2])) < .99999:
            continue
        rings.append((strips, l, other, one, two))
        used.update(strips)
        todo.append((-1, [x for x in other]))                # what lies beyond the far circle may be round as well (a counterbore, a countersink)
    return rings


# ---- STEP -----------------------------------------------------------------------------------------------------------------------

class Step:
    def __init__(self):
        self.lines, self.same = [], {}

    def add(self, text: str) -> str:
        self.lines.append(text)
        return f'#{len(self.lines)}'

    def once(self, key, make) -> str:
        if key not in self.same:
            self.same[key] = make()
        return self.same[key]

    def point(self, p) -> str:
        key = ('p', *(round(v, 6) + 0.0 for v in p))
        return self.once(key, lambda: self.add(f"CARTESIAN_POINT('',({key[1]:.6f},{key[2]:.6f},{key[3]:.6f}))"))

    def way(self, d) -> str:
        key = ('d', *(round(v, 9) + 0.0 for v in d))
        return self.once(key, lambda: self.add(f"DIRECTION('',({key[1]:.9f},{key[2]:.9f},{key[3]:.9f}))"))

    def frame(self, p, z, x) -> str:
        a, b, c = self.point(p), self.way(z), self.way(x)
        return self.add(f"AXIS2_PLACEMENT_3D('',{a},{b},{c})")

    def corner(self, key, p) -> str:
        return self.once(('v', key), lambda: self.add(f"VERTEX_POINT('',{self.point(p)})"))


def _across(n: Vector) -> Vector:
    x = Vector((1, 0, 0)) if abs(n.x) < .9 else Vector((0, 1, 0))
    return (x - n * n.dot(x)).normalized()


def write_step(path: Path, name: str, mesh) -> dict:
    """Returns {'faces', 'round'}: how many faces, and how many of them are true cylinders and cones."""
    bm = solid(mesh)
    group = flats(bm)
    loops = loops_of(bm, group)
    rings = round_faces(bm, group, loops)
    co = [v.co.copy() for v in bm.verts]
    s = Step()
    strip = {g for r in rings for g in r[0]}
    # which circle a loop is: by its corners, whichever way it goes round
    circles: dict = {}
    for _strips, l, other, one, two in rings:                # both circles of a ring start in the same direction: the seam between the starts is straight
        axis = (two[0] - one[0]).normalized()
        start = None
        for ids, (c, r, _n) in ((l, one), (other, two)):
            q = circles.get(min(ids))
            if q is None:
                if start is None:
                    p = co[min(ids)]
                    start = (p - c - axis * axis.dot(p - c)).normalized()
                q = circles[min(ids)] = {'c': c, 'r': r, 'n': axis, 'x': start, 'ids': set(ids), 'at': c + start * r}
            start = q['x']

    def circle_edge(key: int) -> str:
        q = circles[key]

        def make():
            v = s.corner(('o', key), q['at'])
            curve = s.add(f"CIRCLE('',{s.frame(q['c'], q['n'], q['x'])},{q['r']:.6f})")
            return s.add(f"EDGE_CURVE('',{v},{v},{curve},.T.)")
        return s.once(('ce', key), make)

    def line_edge(a: int, b: int) -> tuple:
        lo, hi = min(a, b), max(a, b)

        def make():
            d = co[hi] - co[lo]
            u, v = s.corner(lo, co[lo]), s.corner(hi, co[hi])
            line = s.add(f"LINE('',{s.point(co[lo])},{s.add(f'VECTOR({chr(39)}{chr(39)},{s.way(d.normalized())},{d.length:.6f})')})")
            return s.add(f"EDGE_CURVE('',{u},{v},{line},.T.)")
        return s.once(('le', lo, hi), make), a == lo

    def oriented(edge: str, forward: bool) -> str:
        return s.add(f"ORIENTED_EDGE('',*,*,{edge},{'.T.' if forward else '.F.'})")

    def turning(ids: list, q: dict) -> bool:
        """Whether these corners go round the circle the way the circle's own axis turns."""
        return sum(((co[ids[i - 1]] - q['c']).cross(co[ids[i]] - q['c']) for i in range(len(ids))), Vector()).dot(q['n']) > 0

    body: dict = {}           # the pieces: which faces hang together
    piece = _pieces(bm)
    for g, ls in loops.items():
        if g in strip:
            continue
        n = Vector()
        for l in ls:
            for i in range(len(l)):
                n += co[l[i - 1]].cross(co[l[i]])
        n = n.normalized() if n.length > 1e-9 else bm.faces[g].normal.copy()
        if n.dot(bm.faces[g].normal) < 0:
            n = bm.faces[g].normal.copy()
        x = _across(n)
        y = n.cross(x)
        size = lambda l: abs(sum(co[l[i - 1]].dot(x) * co[l[i]].dot(y) - co[l[i]].dot(x) * co[l[i - 1]].dot(y) for i in range(len(l))))  # noqa: E731
        bounds = []
        for k, l in enumerate(sorted(ls, key=size, reverse=True)):
            q = circles.get(min(l))
            if q and q['ids'] == set(l):
                edges = [oriented(circle_edge(min(l)), turning(l, q))]
            else:
                edges = [oriented(*line_edge(a, l[(i + 1) % len(l)])) for i, a in enumerate(l)]
            loop = s.add(f"EDGE_LOOP('',({','.join(edges)}))")
            bounds.append(s.add(f"{'FACE_OUTER_BOUND' if k == 0 else 'FACE_BOUND'}('',{loop},.T.)"))
        plane = s.add(f"PLANE('',{s.frame(co[ls[0][0]], n, x)})")
        body.setdefault(piece[g], []).append(s.add(f"ADVANCED_FACE('',({','.join(bounds)}),{plane},.T.)"))
    for strips, l, other, _one, _two in rings:
        a, b = circles[min(l)], circles[min(other)]
        # each circle is used by this face the other way round from its neighbour: `l` is how the neighbour sees it, `other` how the strips do
        use_a, use_b = not turning(l, a), turning(other, b)
        axis = (b['c'] - a['c']).normalized()
        low, high, use_low, use_high, kl, kh = (a, b, use_a, use_b, min(l), min(other))
        h = (high['c'] - low['c']).length
        if low['r'] > high['r'] + .0005:                     # a cone opens along its axis
            low, high, use_low, use_high, kl, kh, axis = high, low, use_high, use_low, kh, kl, -axis
        # the seam runs from the start of the low circle to the start of the high one; both circles start in the same direction
        mine = bm.faces[strips[0]]
        out = (mine.calc_center_median() - low['c'])
        out -= axis * axis.dot(out)
        outward = mine.normal.dot(out) > 0
        x = low['x']
        up = high['at']
        far = s.corner(('o', kh), up)
        if (high['x'] - low['x']).length > 1e-5:             # two rings met whose circles already start elsewhere
            x = None
        if x is None:                                        # keep the ring as flat strips after all
            for g in strips:
                loop = s.add(f"EDGE_LOOP('',({','.join(oriented(*line_edge(p, loops[g][0][(i + 1) % 4])) for i, p in enumerate(loops[g][0]))}))")
                nn = bm.faces[g].normal
                body.setdefault(piece[g], []).append(s.add(f"ADVANCED_FACE('',({s.add(f'FACE_OUTER_BOUND({chr(39)}{chr(39)},{loop},.T.)')}),{s.add(f'PLANE({chr(39)}{chr(39)},{s.frame(co[loops[g][0][0]], nn, _across(nn))})')},.T.)"))
            continue
        d = up - low['at']
        near = s.corner(('o', kl), low['at'])
        seam = s.add(f"EDGE_CURVE('',{near},{far},{s.add(f'LINE({chr(39)}{chr(39)},{s.point(low[chr(97) + chr(116)])},{s.add(f_vector(s, d))})')},.T.)")
        el, eh = circle_edge(kl), circle_edge(kh)
        # the circle's own turning axis may point against this face's axis; `use` already speaks of the circle's own direction
        order = [oriented(el, use_low), oriented(seam, True), oriented(eh, use_high), oriented(seam, False)]
        ccw = use_low == (low['n'].dot(axis) > 0)            # the low circle is walked the way the axis turns: the face is seen from outside
        if not ccw:
            order = [order[1], order[2], order[3], order[0]]
        loop = s.add(f"EDGE_LOOP('',({','.join(order)}))")
        bound = s.add(f"FACE_OUTER_BOUND('',{loop},.T.)")
        place = s.frame(low['c'], axis, x)
        if abs(low['r'] - high['r']) <= .0005:
            surface = s.add(f"CYLINDRICAL_SURFACE('',{place},{low['r']:.6f})")
        else:
            surface = s.add(f"CONICAL_SURFACE('',{place},{low['r']:.6f},{math.atan2(high['r'] - low['r'], h):.9f})")
        body.setdefault(piece[strips[0]], []).append(s.add(f"ADVANCED_FACE('',({bound}),{surface},{'.T.' if outward else '.F.'})"))
    volumes = _volumes(bm, piece)
    outside = [k for k in body if volumes.get(k, 1) > 0]
    inside = [k for k in body if volumes.get(k, 1) <= 0]     # a closed hollow is a shell turned inside out
    solids = []
    for n, k in enumerate(outside):
        shell = s.add(f"CLOSED_SHELL('',({','.join(body[k])}))")
        voids = [s.add(f"ORIENTED_CLOSED_SHELL('',*,{s.add(f'CLOSED_SHELL({chr(39)}{chr(39)},({chr(44).join(body[v])}))')},.T.)") for v in inside] if n == 0 else []
        solids.append(s.add(f"BREP_WITH_VOIDS('{_plain(name)}',{shell},({','.join(voids)}))") if voids else s.add(f"MANIFOLD_SOLID_BREP('{_plain(name)}',{shell})"))
    faces = sum(map(len, body.values()))
    _wrap(path, name, s, solids)
    bm.free()
    return {'faces': faces, 'round': sum(1 for x in s.lines if x.startswith(('CYLINDRICAL', 'CONICAL')))}


def f_vector(s: Step, d: Vector) -> str:
    return f"VECTOR('',{s.way(d.normalized())},{d.length:.6f})"


def _plain(text: str) -> str:
    """STEP keeps to ASCII; other letters go in as the standard's own \\X2\\ code."""
    out = ''
    for c in str(text):
        out += c if 32 <= ord(c) < 127 and c not in "'\\" else "''" if c == "'" else f'\\X2\\{ord(c):04X}\\X0\\' if ord(c) < 65536 else '?'
    return out


def _pieces(bm) -> dict:
    """{face number: piece}: faces that hang together share a number (the flat face's first mesh face stands for it)."""
    out, n = {}, 0
    for f in bm.faces:
        if f.index in out:
            continue
        stack = [f]
        out[f.index] = n
        while stack:
            g = stack.pop()
            for e in g.edges:
                for o in e.link_faces:
                    if o.index not in out:
                        out[o.index] = n
                        stack.append(o)
        n += 1
    return out


def _volumes(bm, piece: dict) -> dict:
    v: dict = {}
    for f in bm.faces:
        p = [x.co for x in f.verts]
        for i in range(1, len(p) - 1):
            v[piece[f.index]] = v.get(piece[f.index], 0) + p[0].dot(p[i].cross(p[i + 1])) / 6
    return v


def _wrap(path: Path, name: str, s: Step, solids: list) -> None:
    n = _plain(name)
    world = s.frame((0, 0, 0), (0, 0, 1), (1, 0, 0))
    mm = s.add('(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))')
    rad = s.add('(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))')
    ster = s.add('(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())')
    near = s.add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(5.E-03),{mm},'distance_accuracy_value','confusion accuracy')")
    ctx = s.add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({near}))GLOBAL_UNIT_ASSIGNED_CONTEXT(({mm},{rad},{ster}))REPRESENTATION_CONTEXT('Context #1','3D Context with UNIT and UNCERTAINTY'))")
    app = s.add("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
    s.add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{app})")
    product = s.add(f"PRODUCT('{n}','{n}','',({s.add(f'PRODUCT_CONTEXT({chr(39)}{chr(39)},{app},{chr(39)}mechanical{chr(39)})')}))")
    s.add(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,({product}))")
    form = s.add(f"PRODUCT_DEFINITION_FORMATION('','',{product})")
    design = s.add(f"PRODUCT_DEFINITION('design','',{form},{s.add(f'PRODUCT_DEFINITION_CONTEXT({chr(39)}part definition{chr(39)},{app},{chr(39)}design{chr(39)})')})")
    shape = s.add(f"PRODUCT_DEFINITION_SHAPE('','',{design})")
    rep = s.add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('{n}',({','.join([world, *solids])}),{ctx})")
    s.add(f'SHAPE_DEFINITION_REPRESENTATION({shape},{rep})')
    now = datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
    with open(path, 'w', encoding='ascii', newline='\n') as f:
        f.write(f"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('CodeCAD solid'),'2;1');\nFILE_NAME('{n}.step','{now}',(''),(''),'CodeCAD','CodeCAD','');\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN {{ 1 0 10303 214 1 1 1 1 }}'));\nENDSEC;\nDATA;\n")
        f.writelines(f'#{i}={line};\n' for i, line in enumerate(s.lines, 1))
        f.write('ENDSEC;\nEND-ISO-10303-21;\n')


# ---- the lines of a drawing -------------------------------------------------------------------------------------------------------

VIEWS = {'front': ((0, 1, 0), (1, 0, 0), (0, 0, 1)), 'top': ((0, 0, -1), (1, 0, 0), (0, 1, 0)), 'left': ((1, 0, 0), (0, -1, 0), (0, 0, 1)),
         'iso': ((-.62, .62, -.48), None, None)}


def views(mesh) -> dict:
    """For each view, what is seen and what is hidden, as lines in millimetres, and the full circles that face it."""
    bm = solid(mesh)
    tree = BVHTree.FromBMesh(bm)
    group = flats(bm)
    loops = loops_of(bm, group)
    rounds = []
    seen_round = set()
    for g, ls in loops.items():
        for l in ls:
            c = circle_of([bm.verts[i].co for i in l])
            key = tuple(sorted(l))[:4] if c else None
            if c and key not in seen_round:
                seen_round.add(key)
                rounds.append((c[0].copy(), c[1], c[2].copy()))
    out = {}
    for name, (look, right, up) in VIEWS.items():
        d = Vector(look).normalized()
        if right is None:
            r = d.cross(Vector((0, 0, 1))).normalized()
            u = r.cross(d).normalized()
        else:
            r, u = Vector(right), Vector(up)
        seen, hidden = [], []
        for e in bm.edges:
            if len(e.link_faces) != 2:
                continue
            a, b = e.link_faces
            if group[a.index] == group[b.index]:
                continue
            bend = a.normal.angle(b.normal, 0)
            fa, fb = a.normal.dot(d), b.normal.dot(d)
            if bend < math.radians(24) and (fa < -1e-6) == (fb < -1e-6):      # a facet of something round shows only where the surface turns away
                continue
            p, q = e.verts[0].co, e.verts[1].co
            flat = ((p.dot(r), p.dot(u)), (q.dot(r), q.dot(u)))
            if math.dist(*flat) < .02:
                continue
            nudge = (a.normal + b.normal)
            nudge = nudge.normalized() * .03 if nudge.length > 1e-6 else Vector()
            steps = max(2, min(24, int((q - p).length / 1.5)))
            marks = []
            for k in range(steps):
                m = p.lerp(q, (k + .5) / steps) + nudge - d * .02
                hit = tree.ray_cast(m, -d)
                marks.append(hit[0] is None)
            k = 0
            while k < steps:
                j = k
                while j < steps and marks[j] == marks[k]:
                    j += 1
                s0, s1 = p.lerp(q, k / steps), p.lerp(q, j / steps)
                (seen if marks[k] else hidden).append([round(s0.dot(r), 3), round(s0.dot(u), 3), round(s1.dot(r), 3), round(s1.dot(u), 3)])
                k = j
        full, had = [], set()
        for c, rad, n in rounds:
            if abs(n.dot(d)) > .9999:
                key = (round(c.dot(r), 1), round(c.dot(u), 1), round(rad, 2))
                if key not in had:
                    had.add(key)
                    full.append([round(c.dot(r), 3), round(c.dot(u), 3), round(rad * 2, 2)])
        key_of = lambda s: tuple(sorted(((round(s[0], 1), round(s[1], 1)), (round(s[2], 1), round(s[3], 1)))))  # noqa: E731
        front = {key_of(s) for s in seen}
        clean, had = [], set()
        for s in seen:
            if key_of(s) not in had:
                had.add(key_of(s))
                clean.append(s)
        behind = []
        for s in hidden:
            if key_of(s) not in front and key_of(s) not in had:
                had.add(key_of(s))
                behind.append(s)
        out[name] = {'seen': clean, 'hidden': behind if name != 'iso' else [], 'circles': full if name != 'iso' else []}
    bm.free()
    return out
