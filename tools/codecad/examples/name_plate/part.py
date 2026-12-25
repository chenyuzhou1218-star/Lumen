"""桌牌：凸起的字，斜着放。字可以是中文。"""
import cad

TEXT = '山野咖啡'   # 上面的字
SIZE = 20        # 字的大小 [8..60]
RAISE = 1.6      # 字凸起多高 [0.6..5]
WIDTH = 110      # 长 [40..250]
DEPTH = 40       # 宽 [20..120]
THICK = 4        # 厚 [2..10]

plate = cad.rounded_plate(WIDTH, DEPTH, THICK, 5).at(0, 0, THICK / 2)
cad.part('name_plate', plate + cad.label(TEXT, SIZE, RAISE + .2).at(0, 0, THICK - .2), x=WIDTH, y=DEPTH)
