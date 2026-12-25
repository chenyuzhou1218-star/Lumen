"""Reads a STEP file back without any CAD program and checks what a CAD kernel would trip over: every edge is used by exactly two faces, in opposite
directions; every loop closes; and the volume the faces enclose, worked out from the surfaces alone, is a number to compare with the mesh (one face turned
inside out and it is wrong)."""
import math, re, sys
def check(path):
    t = __import__("pathlib").Path(path).read_text(encoding="ascii"); E = {int(a): (b, c) for a, b, c in re.findall(r"^#(\d+)=\(?([A-Z_0-9]+)\((.*)\)\)?;$", t, re.M)}
    refs = lambda s: [int(x) for x in re.findall(r"#(\d+)", s)]; nums = lambda s: [float(x) for x in re.findall(r"-?\d+\.\d*(?:E-?\d+)?", s)]
    P = lambda i: nums(E[i][1]); D = P; V = lambda i: P(refs(E[i][1])[0])
    dot = lambda a, b: sum(x * y for x, y in zip(a, b)); cross = lambda a, b: (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]); sub = lambda a, b: [x - y for x, y in zip(a, b)]
    use, vol, bad, kinds = {}, 0.0, [], {}
    for i, (k, v) in E.items():
        if k != "ADVANCED_FACE": continue
        r = refs(v); surf, same = r[-1], v.strip().endswith(".T."); sk = E[surf][0]; kinds[sk] = kinds.get(sk, 0) + 1
        o, z, x = refs(E[refs(E[surf][1])[0]][1]); o, z = P(o), D(z); area = 0.0
        for b in r[:-1]:
            loop = refs(E[b][1])[0]; ends = []
            for oe in refs(E[loop][1]):
                e = refs(E[oe][1])[0]; fwd = E[oe][1].endswith(".T."); use.setdefault(e, []).append(fwd); a, c, g = refs(E[e][1])[:3]; ends.append((a, c) if fwd else (c, a))
                if sk == "PLANE":
                    if E[g][0] == "CIRCLE":
                        ax, rad = refs(E[g][1])[0], nums(E[g][1])[-1]; cn = D(refs(E[ax][1])[1]); area += math.pi * rad * rad * (1 if dot(cn, z) > 0 else -1) * (1 if fwd else -1)
                        if abs(dot(sub(P(refs(E[ax][1])[0]), o), z)) > .01: bad.append(f"circle off its plane #{i}")
                    else:
                        p, q = V(ends[-1][0]), V(ends[-1][1]); area += dot(cross(sub(p, o), sub(q, o)), z) / 2
                        if abs(dot(sub(p, o), z)) > .02: bad.append(f"corner off its plane {abs(dot(sub(p,o),z)):.3f} #{i}")
            if any(ends[n][0] != ends[n - 1][1] for n in range(len(ends))): bad.append(f"loop not closed #{loop}")
        if sk == "PLANE":
            if area <= 0: bad.append(f"face inside out #{i} {area:.4f}")
            vol += dot(o, z) * area / 3
        else:
            cs = [refs(E[g][1]) for oe in refs(E[refs(E[r[0]][1])[0]][1]) for g in [refs(E[refs(E[oe][1])[0]][1])[2]] if E[g][0] == "CIRCLE"]; rs = [nums(E[g][1])[-1] for oe in refs(E[refs(E[r[0]][1])[0]][1]) for g in [refs(E[refs(E[oe][1])[0]][1])[2]] if E[g][0] == "CIRCLE"]; ps = [P(refs(E[c[0]][1])[0]) for c in cs]
            h = math.dist(ps[0], ps[1]); lo, hi = sorted(zip(rs, ps), key=lambda q: dot(sub(q[1], o), z)); s = 1 if same else -1
            # ∫ x·n dA over a frustum: solid between the circles minus its two flat ends
            v3 = math.pi * h * (lo[0]**2 + lo[0]*hi[0] + hi[0]**2); vol += s * (v3 - dot(hi[1], z) * math.pi * hi[0]**2 + dot(lo[1], z) * math.pi * lo[0]**2) / 3
            if sk == "CYLINDRICAL_SURFACE" and abs(nums(E[surf][1])[-1] - rs[0]) > 1e-3: bad.append("wrong radius")
    wrong = [e for e, u in use.items() if sorted(u) != [False, True]]
    if wrong: bad.append(f"{len(wrong)} edges not shared by two faces the opposite way, e.g. {wrong[0]} {use[wrong[0]]}")
    return vol / 1000, kinds, bad
