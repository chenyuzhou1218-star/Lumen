"""Laying out boxes and arrows the way a person would (2026-12-10).

flowchart(): a layered (Sugiyama) layout. Loops are found and drawn as returns along the side; the rest goes in layers,
the order inside each layer is swept until the crossings stop dropping, long edges get waypoints so that they never cut
through a box, and every edge is drawn with right angles and rounded corners.

mindmap(): a balanced two-sided tree: the branches are shared between the right and the left by how much they hold, each
subtree takes the height it needs, and nothing overlaps.
"""
from __future__ import annotations

import re

import draw
from draw import INK, INK2, SURFACE, Svg, width

# --- reading the text ----------------------------------------------------------------------------------------------------

EDGE = re.compile(r'\s*(?:-\s*[(（]([^)）]*)[)）]\s*->|--\s*([^-<>]+?)\s*-->|->|→|⟶)\s*')


def _node(raw: str) -> tuple:
    """(name, shape) from 开始, (开始), [步骤], {判断}, 判断？"""
    t = raw.strip()
    for a, b, shape in (('(', ')', 'round'), ('（', '）', 'round'), ('[', ']', 'box'), ('{', '}', 'diamond'), ('<', '>', 'diamond')):
        if len(t) > 2 and t.startswith(a) and t.endswith(b):
            return t[1:-1].strip(), shape
    if t.endswith(('?', '？')):
        return t, 'diamond'
    return t, ''


def parse_flow(text: str) -> tuple:
    """Lines like 甲 -> 乙 -> 丙, 甲 -(是)-> 乙, 甲 --是--> 乙. Returns (nodes in order, {name: shape}, [(a, b, label)])."""
    nodes, shapes, edges = [], {}, []
    for line in str(text).splitlines():
        line = line.strip()
        if not line or line.startswith(('#', '//')):
            continue
        bits = EDGE.split(line)
        # split gives: node, label1, label2, node, label1, label2, node ...
        names, labels = [], []
        for i in range(0, len(bits), 3):
            name, shape = _node(bits[i])
            if not name:
                continue
            names.append(name)
            if shape:
                shapes[name] = shape
            if i + 2 < len(bits):
                labels.append((bits[i + 1] or bits[i + 2] or '').strip())
        for n in names:
            if n not in nodes:
                nodes.append(n)
        for k in range(len(names) - 1):
            edges.append((names[k], names[k + 1], labels[k] if k < len(labels) else ''))
    return nodes, shapes, edges


# --- the layered layout ------------------------------------------------------------------------------------------------------

def _back_edges(nodes: list, edges: list) -> set:
    """Edges that close a loop, found by a depth-first walk in the order the person wrote things."""
    out = {n: [] for n in nodes}
    for i, (a, b, _) in enumerate(edges):
        out[a].append((b, i))
    state, back = {}, set()
    has_in = {b for _, b, _ in edges}
    for root in [n for n in nodes if n not in has_in] + nodes:
        if root in state:
            continue
        stack = [(root, iter(out[root]))]
        state[root] = 1
        while stack:
            n, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[n] = 2
                stack.pop()
                continue
            m, i = nxt
            if state.get(m) == 1:
                back.add(i)
            elif m not in state:
                state[m] = 1
                stack.append((m, iter(out[m])))
    return back


def _crossings(layers: list, links: list, pos: dict) -> int:
    count = 0
    for i in range(len(layers) - 1):
        here = [(pos[a], pos[b]) for a, b in links if a in set(layers[i]) and b in set(layers[i + 1])]
        for k in range(len(here)):
            for j in range(k + 1, len(here)):
                if (here[k][0] - here[j][0]) * (here[k][1] - here[j][1]) < 0:
                    count += 1
    return count


def flowchart(text: str, direction: str = 'TB'):
    """The flowchart as an Svg, plus (nodes, edges) counts. direction: TB (top to bottom) or LR (left to right)."""
    nodes, shapes, edges = parse_flow(text)
    if not nodes:
        return None
    selfloops = [(a, b, l) for a, b, l in edges if a == b]
    edges = [(a, b, l) for a, b, l in edges if a != b]
    back = _back_edges(nodes, edges)
    dag = [((b, a) if i in back else (a, b)) for i, (a, b, _) in enumerate(edges)]
    # layers: the longest path from a start
    rank = {n: 0 for n in nodes}
    for _ in range(len(nodes)):
        changed = False
        for a, b in dag:
            if rank[b] < rank[a] + 1:
                rank[b] = rank[a] + 1
                changed = True
        if not changed:
            break
    # pull a start down next to what it feeds (a node with no input sits one layer above its first child)
    for n in nodes:
        kids = [rank[b] for a, b in dag if a == n]
        if kids and not any(b == n for _, b in dag):
            rank[n] = max(rank[n], min(kids) - 1)
    has_in = {b for _, b, _ in edges}
    has_out = {a for a, _, _ in edges}
    shape = {}
    for n in nodes:
        shape[n] = shapes.get(n) or ('round' if len(nodes) > 2 and (n not in has_in or n not in has_out) else 'box')
    # sizes: text wrapped to a comfortable width
    lr = direction.upper() == 'LR'
    size_of, lines_of = {}, {}
    for n in nodes:
        room = 150 if shape[n] != 'diamond' else 120
        lines = draw.wrap(n, 14, room)
        lines_of[n] = lines
        tw = max(width(x, 14) for x in lines)
        th = len(lines) * 20
        if shape[n] == 'diamond':
            w_, h_ = max(120, tw * 1.7 + 30), max(64, th * 1.9 + 22)
        else:
            w_, h_ = max(112, tw + 40), th + 26
        size_of[n] = (w_, h_)
    # long edges get waypoints, one per layer they pass
    chains = []
    links = []
    dummy_size = 14
    for i, (a, b) in enumerate(dag):
        chain = [a]
        for r in range(rank[a] + 1, rank[b]):
            d = ('·', i, r)
            rank[d] = r
            size_of[d] = (dummy_size, dummy_size)
            chain.append(d)
        chain.append(b)
        chains.append(chain)
        links += list(zip(chain, chain[1:]))
    depth = max(rank.values()) + 1
    layers = [[] for _ in range(depth)]
    for n in [*nodes, *[d for c in chains for d in c[1:-1]]]:
        layers[rank[n]].append(n)
    up = {n: [] for L in layers for n in L}
    down = {n: [] for L in layers for n in L}
    for a, b in links:
        down[a].append(b)
        up[b].append(a)
    # order inside layers: barycentre sweeps, keeping the best
    pos = {n: i for L in layers for i, n in enumerate(L)}
    best, best_cross = [L[:] for L in layers], _crossings(layers, links, pos)
    for sweep in range(12):
        rng = range(1, depth) if sweep % 2 == 0 else range(depth - 2, -1, -1)
        for r in rng:
            near = up if sweep % 2 == 0 else down
            def key(n):
                ns = near[n]
                return sum(pos[m] for m in ns) / len(ns) if ns else pos[n]
            layers[r].sort(key=key)
            for i, n in enumerate(layers[r]):
                pos[n] = i
        c = _crossings(layers, links, pos)
        if c < best_cross:
            best, best_cross = [L[:] for L in layers], c
    layers = best
    pos = {n: i for L in layers for i, n in enumerate(L)}
    # coordinates: u runs along a layer, v across layers
    su = {n: (size_of[n][1] if lr else size_of[n][0]) for n in size_of}
    sv = {n: (size_of[n][0] if lr else size_of[n][1]) for n in size_of}
    gap_u = 36 if not lr else 26
    gap_v = 64 if not lr else 80
    layer_v = []
    v = 0.0
    for L in layers:
        thick = max(sv[n] for n in L)
        layer_v.append((v, thick))
        v += thick + gap_v
    u = {}
    for L in layers:
        x = 0.0
        for n in L:
            u[n] = x + su[n] / 2
            x += su[n] + gap_u
    def settle(L):
        # keep order and spacing, moving as little as possible from what each wants (pairs pushed apart from the left)
        for i in range(1, len(L)):
            lo = u[L[i - 1]] + su[L[i - 1]] / 2 + gap_u + su[L[i]] / 2
            if u[L[i]] < lo:
                u[L[i]] = lo
        for i in range(len(L) - 2, -1, -1):
            hi = u[L[i + 1]] - su[L[i + 1]] / 2 - gap_u - su[L[i]] / 2
            if u[L[i]] > hi:
                u[L[i]] = hi
    for it in range(24):
        order = layers if it % 2 == 0 else layers[::-1]
        for L in order:
            for n in L:
                ns = up[n] + down[n]
                if ns:
                    want = sorted(u[m] for m in ns)
                    mid = (want[(len(want) - 1) // 2] + want[len(want) // 2]) / 2
                    u[n] += (mid - u[n]) * .6
            settle(L)
    # straighten: a node fed by one node that feeds only it sits right under it (and a start right over its only child)
    def room(n, want):
        L = layers[rank[n]]
        i = L.index(n)
        lo = u[L[i - 1]] + su[L[i - 1]] / 2 + gap_u + su[n] / 2 if i else -1e9
        hi = u[L[i + 1]] - su[L[i + 1]] / 2 - gap_u - su[n] / 2 if i + 1 < len(L) else 1e9
        return lo <= want <= hi
    for _ in range(2):
        for L in layers[::-1]:
            for n in L:
                if not up[n] and len(down[n]) == 1 and room(n, u[down[n][0]]):
                    u[n] = u[down[n][0]]
        for L in layers:
            for n in L:
                if len(up[n]) == 1 and (len(down[up[n][0]]) == 1 or abs(u[n] - u[up[n][0]]) < 30) and room(n, u[up[n][0]]):
                    u[n] = u[up[n][0]]
                elif len(down[n]) == 1 and len(up[down[n][0]]) == 1 and len(up[n]) != 1 and room(n, u[down[n][0]]):
                    u[n] = u[down[n][0]]
    lo_u = min(u[n] - su[n] / 2 for n in u)
    for n in u:
        u[n] -= lo_u
    span_u = max(u[n] + su[n] / 2 for n in u)
    vc = {n: layer_v[rank[n]][0] + layer_v[rank[n]][1] / 2 for n in u}
    # returns along the far side: each gets its own lane
    lanes = []
    for i, (a, b, l) in enumerate(edges):
        if i in back:
            lanes.append(i)
    pad = 40
    lane_room = 26 * len(lanes) + (20 if lanes else 0)
    label_room = max([width(l, 12) for i, (_, _, l) in enumerate(edges) if i in back] + [0])
    W = span_u + 2 * pad + lane_room + (label_room + 8 if lanes else 0)
    H = v - gap_v + 2 * pad
    if lr:
        W, H = H, W

    def P(uu, vv):  # abstract to picture
        return (vv + pad, uu + pad) if lr else (uu + pad, vv + pad)

    s = Svg(W, H)
    edge_c = '#8f99a6'
    # node edges in abstract coordinates
    def ends(n):
        return u[n] - su[n] / 2, u[n] + su[n] / 2, vc[n] - sv[n] / 2, vc[n] + sv[n] / 2
    out_ports, in_ports = {}, {}
    for i, chain in enumerate(chains):
        if i in back:
            continue
        a, nxt = chain[0], chain[1]
        out_ports.setdefault(a, []).append((u[nxt], i))
        b, prv = chain[-1], chain[-2]
        in_ports.setdefault(b, []).append((u[prv], i))

    def spread(n, items):
        """Where along a side each edge leaves or arrives."""
        return {i: u[n] for _, i in items}  # one port in the middle: several edges share it and fan out like a tree

    out_at = {n: spread(n, it) for n, it in out_ports.items()}
    in_at = {n: spread(n, it) for n, it in in_ports.items()}
    labels = []
    # first where each edge leaves, and which gaps it crosses sideways
    plans = {}
    for i, chain in enumerate(chains):
        if i in back:
            continue
        a = chain[0]
        side = 0  # a decision sends its side branches out of its left and right corners
        if shape.get(a) == 'diamond' and len(out_ports[a]) > 1:
            far = u[chain[1]]
            side = -1 if far < u[a] - 8 else 1 if far > u[a] + 8 else 0
        start = u[chain[1]] if side else out_at[a][i]
        steps, at = [], start
        for k in range(1, len(chain)):
            nu = in_at[chain[k]][i] if k == len(chain) - 1 else u[chain[k]]
            steps.append((rank[chain[k - 1]], at, nu))
            at = nu
        plans[i] = (side, start, steps)
    # each sideways run in a gap gets its own track, unless it shares an end with the runs already there (a fan stays one line)
    tracks: dict = {}
    for i, (side, start, steps) in plans.items():
        for r, x1, x2 in steps:
            if abs(x1 - x2) <= .5:
                continue
            lo, hi = min(x1, x2), max(x1, x2)
            lanes_r = tracks.setdefault(r, [])
            for k, lane in enumerate(lanes_r):
                if all(hi < l0 - 6 or lo > l1 + 6 or s0 == x1 or e0 == x2 for l0, l1, s0, e0, _ in lane):
                    lane.append((lo, hi, x1, x2, i))
                    break
            else:
                lanes_r.append([(lo, hi, x1, x2, i)])
    track_of = {}
    for r, lanes_r in tracks.items():
        n_l = len(lanes_r)
        for k, lane in enumerate(lanes_r):
            off = (k - (n_l - 1) / 2) * min(12, (gap_v - 24) / max(1, n_l))
            for lo, hi, x1, x2, i in lane:
                track_of[(i, r)] = off
    for i, chain in enumerate(chains):
        if i in back:
            continue
        a0, b0, label = edges[i]
        a, b = chain[0], chain[-1]
        side, start, steps = plans[i]
        if side:
            pts = [(u[a] + side * su[a] / 2, vc[a]), (start, vc[a])]
        else:
            pts = [(start, vc[a] + sv[a] / 2)]
        for k, (r, x1, x2) in enumerate(steps):
            n = chain[k + 1]
            mid = layer_v[r][0] + layer_v[r][1] + gap_v / 2 + track_of.get((i, r), 0)
            if abs(x2 - x1) > .5:
                pts.append((x1, mid))
                pts.append((x2, mid))
            pts.append((x2, vc[n] - sv[n] / 2) if n == b else (x2, vc[n] + sv[n] / 2))
        real = [P(*p) for p in _dedupe(pts)]
        s.path(_rounded(real, 9), edge_c, 1.5)
        _arrow(s, real[-2], real[-1], edge_c)
        if label:
            if side:  # beside the corner it leaves from
                lx, ly = P(u[a] + side * (su[a] / 2 + 12), vc[a] - 9) if not lr else P(u[a] + side * (su[a] / 2 + 16), vc[a] + 8)
                labels.append((lx, ly, label, 'end' if side < 0 and not lr else 'start'))
            else:  # beside the last stretch, just before the arrow: every edge has its own
                end_u = steps[-1][2]
                top = vc[b] - sv[b] / 2
                lx, ly = P(end_u + 7, top - 12) if not lr else P(end_u - 9, top - 8)
                labels.append((lx, ly, label, 'start' if not lr else 'end'))
    # the returns
    for k, i in enumerate(lanes):
        a, b, label = edges[i]
        lane = span_u + 22 + 26 * k
        _, ua1, _, _ = ends(a)
        _, ub1, _, _ = ends(b)
        pts = [(ua1, vc[a]), (lane, vc[a]), (lane, vc[b]), (ub1, vc[b])]
        real = [P(*p) for p in pts]
        s.path(_rounded(real, 10), edge_c, 1.5, dash='5 4')
        _arrow(s, real[-2], real[-1], edge_c)
        if label:
            lx, ly = P(lane + 6, (vc[a] + vc[b]) / 2)
            labels.append((lx, ly + 4, label, 'start'))
    for a, _, label in selfloops:
        x, y = P(u[a] + su[a] / 2, vc[a])
        s.path(f'M{x:.1f} {y - 8:.1f}C{x + 34:.1f} {y - 30:.1f} {x + 34:.1f} {y + 30:.1f} {x + 2:.1f} {y + 9:.1f}', edge_c, 1.5)
        _arrow(s, (x + 20, y + 20), (x + 2, y + 9), edge_c)
        if label:
            labels.append((x + 36, y + 4, label, 'start'))
    # the boxes
    for n in nodes:
        w_, h_ = size_of[n]
        cx, cy = P(u[n], vc[n])
        x, y = cx - w_ / 2, cy - h_ / 2
        kind = shape[n]
        if kind == 'diamond':
            pts = [(cx, y), (x + w_, cy), (cx, y + h_), (x, cy)]
            s.polygon([(px_, py_ + 2) for px_, py_ in pts], '#000000', opacity=.05)
            s.polygon(pts, '#fff8ea', stroke='#e3a72f', sw=1.4)
            fill_t = '#6b4a00'
        elif kind == 'round':
            s.rect(x, y + 2, w_, h_, '#000000', r=h_ / 2, opacity=.05)
            s.rect(x, y, w_, h_, '#eaf2fd', '#257de0', 1.4, r=h_ / 2)
            fill_t = '#0f4a96'
        else:
            s.rect(x, y + 2, w_, h_, '#000000', r=8, opacity=.05)
            s.rect(x, y, w_, h_, SURFACE, '#c9d0d9', 1.3, r=8)
            fill_t = INK
        lines = lines_of[n]
        y0 = cy - (len(lines) - 1) * 10
        for j, t in enumerate(lines):
            s.text(cx, y0 + j * 20, t, 14, fill_t, anchor='middle', middle=True, bold=kind == 'round')
    for lx, ly, label, anchor in labels:
        s.text(lx, ly, label, 12, INK2, anchor=anchor, halo=SURFACE)
    return s, len(nodes), len(edges) + len(selfloops), len(lanes)


def _dedupe(pts: list) -> list:
    out = []
    for p in pts:
        if not out or abs(out[-1][0] - p[0]) > .01 or abs(out[-1][1] - p[1]) > .01:
            out.append(p)
    # drop middle points of straight runs
    clean = out[:1]
    for k in range(1, len(out) - 1):
        a, b, c = clean[-1], out[k], out[k + 1]
        if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) > .01:
            clean.append(b)
    if len(out) > 1:
        clean.append(out[-1])
    return clean


def _rounded(pts: list, r: float) -> str:
    """A polyline whose corners are rounded."""
    if len(pts) < 3:
        return 'M' + ' L'.join(f'{x:.1f} {y:.1f}' for x, y in pts)
    d = f'M{pts[0][0]:.1f} {pts[0][1]:.1f}'
    for k in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[k - 1], pts[k], pts[k + 1]
        l1 = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** .5 or 1
        l2 = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5 or 1
        rr = min(r, l1 / 2, l2 / 2)
        ax, ay = x1 - (x1 - x0) / l1 * rr, y1 - (y1 - y0) / l1 * rr
        bx, by = x1 + (x2 - x1) / l2 * rr, y1 + (y2 - y1) / l2 * rr
        d += f' L{ax:.1f} {ay:.1f} Q{x1:.1f} {y1:.1f} {bx:.1f} {by:.1f}'
    return d + f' L{pts[-1][0]:.1f} {pts[-1][1]:.1f}'


def _arrow(s: Svg, a, b, colour, size: float = 8):
    """A filled arrowhead at b, pointing away from a. The line is pulled back so that its end hides under the head."""
    import math

    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    tip = b
    left = (tip[0] - size * math.cos(ang) + size * .5 * math.sin(ang), tip[1] - size * math.sin(ang) - size * .5 * math.cos(ang))
    right = (tip[0] - size * math.cos(ang) - size * .5 * math.sin(ang), tip[1] - size * math.sin(ang) + size * .5 * math.cos(ang))
    s.polygon([tip, left, right], colour)


# --- the mind map -------------------------------------------------------------------------------------------------------------

def parse_outline(text: str):
    """An indented outline (spaces, tabs, - or * bullets, or Markdown #) as {'t': text, 'k': [children]}."""
    tree, stack = None, []
    for line in str(text).splitlines():
        if not line.strip():
            continue
        raw = line.replace('\t', '    ')
        m = re.match(r'^(#+)\s+(.*)$', raw.strip())
        if m:
            depth = (len(m.group(1)) - 1) * 100
            body = m.group(2)
        else:
            stripped = raw.lstrip(' ')
            depth = len(raw) - len(stripped)
            body = re.sub(r'^([-*+•]|\d+[.)、])\s*', '', stripped)
        node = {'t': body.strip(), 'k': []}
        if tree is None:
            tree = node
            stack = [(-1, tree)]
            continue
        while len(stack) > 1 and stack[-1][0] >= depth:
            stack.pop()
        stack[-1][1]['k'].append(node)
        stack.append((depth, node))
    return tree


def _leaves(n) -> int:
    return max(1, sum(_leaves(k) for k in n['k']))


def mindmap(tree) -> Svg:
    sizes = {0: 26, 1: 16, 2: 14}
    gap_x = 56

    def font_of(d):
        return sizes.get(d, 13)

    def label_w(n, d):
        f = font_of(d)
        return width(n['t'], f, bold=d <= 1)

    def height(n, d):
        own = 52 if d == 1 else 30
        if not n['k']:
            n['_h'] = own
        else:
            n['_h'] = max(own, sum(height(k, d + 1) for k in n['k']) + (6 if d == 1 else 0) * (len(n['k']) - 1))
        return n['_h']

    kids = tree['k']
    for k in kids:
        height(k, 1)
    # share the branches: the right takes them in order until it holds half, the left the rest (as XMind does)
    total = sum(k['_h'] for k in kids)
    right, left, acc = [], [], 0.0
    for k in kids:
        if acc + k['_h'] / 2 <= total / 2 or not right:
            right.append(k)
            acc += k['_h']
        else:
            left.append(k)
    gap_branch = 18
    placed = []  # (node, depth, x_anchor, y, side, colour, parent_point)

    def lay(n, d, x, top, side, colour, parent):
        f = font_of(d)
        w_ = label_w(n, d) + (36 if d == 1 else 6)
        y = top + n['_h'] / 2
        if n['k']:
            inner = sum(k['_h'] for k in n['k']) + (6 if d == 1 else 0) * (len(n['k']) - 1)
            t = y - inner / 2
            kx = x + side * (w_ + gap_x)
            for k in n['k']:
                lay(k, d + 1, kx, t, side, colour, (x + side * w_, y + (0 if d == 1 else 6)))
                t += k['_h'] + (6 if d == 1 else 0)
        placed.append((n, d, x, y, side, colour, parent, w_))
        return y

    root_w = width(tree['t'], 26, True) + 56
    for group, side in ((right, 1), (left, -1)):
        h_ = sum(k['_h'] for k in group) + gap_branch * (len(group) - 1)
        t = -h_ / 2
        for k in group:
            colour = draw.SERIES[kids.index(k) % len(draw.SERIES)]
            lay(k, 1, side * (root_w / 2 + 70), t, side, colour, (side * root_w / 2, 0))
            t += k['_h'] + gap_branch
    xs = [p[2] + p[4] * p[7] for p in placed] + [p[2] for p in placed] + [-root_w / 2, root_w / 2]
    ys = [p[3] for p in placed] + [0]
    pad = 48
    x_lo, x_hi = min(xs) - pad, max(xs) + pad
    y_lo, y_hi = min(ys) - pad - 20, max(ys) + pad + 20
    W, H = x_hi - x_lo, y_hi - y_lo
    s = Svg(W, H)
    X = lambda v: v - x_lo  # noqa: E731
    Y = lambda v: v - y_lo  # noqa: E731
    for n, d, x, y, side, colour, (px, py), w_ in placed:
        # the branch: a smooth S from the parent to where this node's line starts
        sx, sy = X(px), Y(py)
        ex, ey = X(x), Y(y + (0 if d == 1 else 6))
        mx = (sx + ex) / 2
        sw = 3.2 if d == 1 else 1.8 if d == 2 else 1.3
        s.path(f'M{sx:.1f} {sy:.1f}C{mx:.1f} {sy:.1f} {mx:.1f} {ey:.1f} {ex:.1f} {ey:.1f}', colour, sw, opacity=1)
    for n, d, x, y, side, colour, _, w_ in placed:
        f = font_of(d)
        if d == 1:
            bx = X(x) if side > 0 else X(x) - w_
            s.rect(bx, Y(y) - 19, w_, 38, draw.tint(colour, .12), colour, 1.6, r=19)
            s.text(bx + w_ / 2, Y(y), n['t'], f, INK, anchor='middle', middle=True, bold=True)
        else:
            # the words sit on a line of the branch colour, like a hand-drawn map
            x1 = X(x) + side * w_
            s.line(X(x), Y(y) + 6, x1, Y(y) + 6, colour, 1.8 if d == 2 else 1.3, cap='round')
            tx = X(x) + side * 3
            s.text(tx, Y(y) + 1, n['t'], f, INK if d == 2 else INK2, anchor='start' if side > 0 else 'end')
    cx, cy = X(0), Y(0)
    s.rect(cx - root_w / 2, cy - 30 + 3, root_w, 60, '#000000', r=16, opacity=.06)
    s.rect(cx - root_w / 2, cy - 30, root_w, 60, '#1f2430', r=16)
    s.text(cx, cy, tree['t'], 26, '#ffffff', anchor='middle', middle=True, bold=True)
    return s
