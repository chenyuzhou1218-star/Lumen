"""带盖的盒子，盖子能扣上。改开头的尺寸就行。"""
import cad

LENGTH = 80      # 里面的长 [20..200]
WIDTH = 50       # 里面的宽 [20..200]
HEIGHT = 30      # 里面的高 [10..120]
WALL = 2         # 壁厚 [1.2..5]
FIT = 0.25       # 盖子的松紧，紧了就加大 [0.1..0.6]

x, y = LENGTH + 2 * WALL, WIDTH + 2 * WALL
body = cad.rounded_plate(x, y, HEIGHT + WALL, 5).at(0, 0, (HEIGHT + WALL) / 2) - cad.rounded_plate(LENGTH, WIDTH, HEIGHT + 1, 3.5).at(0, 0, WALL + (HEIGHT + 1) / 2)
lid = cad.rounded_plate(x, y, WALL, 5).at(0, 0, WALL / 2) + (cad.rounded_plate(LENGTH - 2 * FIT, WIDTH - 2 * FIT, 5, 3.2) - cad.rounded_plate(LENGTH - 2 * FIT - 4, WIDTH - 2 * FIT - 4, 9, 2)).at(0, 0, WALL + 2.4)
cad.part('box', body, x=x, y=y, z=HEIGHT + WALL)
cad.part('lid', lid, x=x, y=y)
