"""墙上的挂钩，两个沉头螺丝孔。平躺着打印最结实。"""
import cad

WIDTH = 22       # 宽 [12..60]
HEIGHT = 70      # 底板高 [40..150]
REACH = 38       # 伸出来多长 [15..80]
LIP = 16         # 前面翘起多高 [6..40]
THICK = 6        # 厚 [3..12]
SCREW = 4.5      # 螺丝孔的直径 [3..8]

plate = cad.box(THICK, HEIGHT, WIDTH).at(THICK / 2, 0, 0)
arm = cad.box(REACH, THICK, WIDTH).at(REACH / 2, -HEIGHT / 2 + THICK / 2, 0)
lip = cad.box(THICK, LIP + THICK, WIDTH).at(REACH - THICK / 2, -HEIGHT / 2 + (LIP + THICK) / 2, 0)
rib = cad.prism([(THICK - .5, -HEIGHT / 2 + THICK - .5), (THICK + 14, -HEIGHT / 2 + THICK - .5), (THICK - .5, -HEIGHT / 2 + THICK + 14)], WIDTH * .3)
hook = plate + arm + lip + rib
for y in (HEIGHT / 2 - 9, 2):
    hook = hook - cad.cylinder(SCREW, 40).turn(y=90).at(0, y, 0) - cad.cone(SCREW, SCREW * 2, SCREW / 2).turn(y=90).at(THICK - SCREW / 4 + .01, y, 0)
cad.part('hook', hook.on_bed(), material='PETG', z=WIDTH)
