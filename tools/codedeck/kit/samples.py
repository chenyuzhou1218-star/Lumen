"""What the window asks for on each kind of slide, and a sample of each kind to start from (in 中文, or in English when the window is not in 中文)."""
from __future__ import annotations

import json
from pathlib import Path

import deckpage
import layout

POINT = [{'key': 'text', 'label': '一条要点', 'also': 'title'}, {'key': 'note', 'label': '小字说明（可以不写）'}]


def rows(key, label, cols, **more):
    return {'key': key, 'label': label, 'kind': 'rows', 'cols': cols, **more}


def _f(key, label, kind='text', **more):
    return {'key': key, 'label': label, 'kind': kind, **more}


TITLE = _f('title', '标题（写结论）', 'area')
TAKE, SOURCE = _f('takeaway', '页底的一句结论'), _f('source', '数据来源')
CHARTS = (('bar', '柱状图'), ('hbar', '横向条形图'), ('line', '折线图'), ('area', '面积图'), ('stack', '堆叠柱状图'), ('percent', '百分比堆叠'), ('donut', '环形图'), ('pie', '饼图'), ('waterfall', '瀑布图'))
KINDS = {
    'title': ('封面', [_f('title', '标题', 'area'), _f('subtitle', '副标题', 'area'), _f('note', '最下面一行', placeholder='不写就用作者和日期'), _f('image', '右边放图片', 'picture')]),
    'section': ('章节', [_f('title', '这一部分叫什么', 'area'), _f('subtitle', '一句说明', 'area')]),
    'agenda': ('目录', [_f('title', '标题'), rows('items', '条目', POINT, plain=True, max=9)]),
    'points': ('要点', [TITLE, rows('points', '要点', POINT, plain=True, max=8), TAKE, SOURCE, _f('as', '样子', 'choice', options=[{'value': '', 'label': '自动'}, {'value': 'list', 'label': '列表'}])]),
    'cards': ('卡片', [TITLE, rows('cards', '卡片', [{'key': 'title', 'label': '标题'}, {'key': 'text', 'label': '说明'}, {'key': 'image', 'label': '图片', 'kind': 'picture'}], max=8), _f('numbered', '带编号', 'check'), TAKE]),
    'two': ('左右对比', [TITLE, _f('left.title', '左边标题'), rows('left.points', '左边要点', POINT, plain=True, max=6), _f('right.title', '右边标题'), rows('right.points', '右边要点', POINT, plain=True, max=6),
                     _f('emphasis', '突出哪一边', 'choice', options=[{'value': '', 'label': '都一样'}, {'value': 'left', 'label': '左边'}, {'value': 'right', 'label': '右边'}]), TAKE]),
    'image': ('图文', [TITLE, _f('image', '图片', 'picture'), _f('side', '图片在', 'choice', first='right', options=[{'value': 'right', 'label': '右边'}, {'value': 'left', 'label': '左边'}]), rows('points', '要点', POINT, plain=True, max=6), SOURCE]),
    'hero': ('整页大图', [_f('image', '图片', 'picture'), _f('title', '大字', 'area'), _f('subtitle', '小字', 'area')]),
    'numbers': ('大数字', [TITLE, rows('numbers', '数字', [{'key': 'value', 'label': '数字，比如 +41%'}, {'key': 'label', 'label': '是什么'}, {'key': 'note', 'label': '小字说明'}], max=4), rows('points', '下面的要点', POINT, plain=True, max=4), SOURCE]),
    'chart': ('图表', [TITLE, _f('chart', '图表', 'chart', types=[{'value': v, 'label': n, 'one': v in ('donut', 'pie', 'waterfall')} for v, n in CHARTS]), rows('points', '旁边的说明', POINT, plain=True, max=5), TAKE, SOURCE]),
    'table': ('表格', [TITLE, _f('rows', '表格', 'grid'), TAKE, SOURCE]),
    'steps': ('步骤', [TITLE, rows('steps', '步骤', [{'key': 'title', 'label': '这一步叫什么'}, {'key': 'text', 'label': '做什么'}], max=6), TAKE]),
    'timeline': ('时间线', [TITLE, rows('items', '时间点', [{'key': 'when', 'label': '什么时候'}, {'key': 'what', 'label': '发生了什么'}], max=8), TAKE]),
    'matrix': ('四象限', [TITLE, rows('cells', '四格（左上、右上、左下、右下）', [{'key': 'title', 'label': '标题'}, {'key': 'points', 'label': '要点，用；隔开', 'kind': 'list'}], max=4), _f('x', '横轴', half=True), _f('y', '竖轴', half=True)]),
    'funnel': ('漏斗', [TITLE, rows('items', '从上到下', [{'key': 'value', 'label': '数字'}, {'key': 'label', 'label': '是什么'}, {'key': 'note', 'label': '小字说明'}], max=6), SOURCE]),
    'team': ('团队', [TITLE, rows('people', '成员', [{'key': 'name', 'label': '名字'}, {'key': 'role', 'label': '职务'}, {'key': 'text', 'label': '一句介绍'}, {'key': 'image', 'label': '照片', 'kind': 'picture'}], max=8)]),
    'quote': ('引用', [_f('text', '原话', 'area'), _f('who', '谁说的'), _f('role', '身份'), _f('image', '头像', 'picture')]),
    'big': ('一句话', [_f('text', '这一句', 'area'), _f('note', '小字', 'area')]),
    'pictures': ('图片墙', [TITLE, rows('images', '图片', [{'key': 'path', 'label': '图片', 'kind': 'picture'}, {'key': 'caption', 'label': '图片说明'}], max=6, blank='', add='加一张')]),
    'end': ('结束页', [_f('title', '标题', 'area'), _f('subtitle', '副标题或联系方式', 'area')]),
}
ZH = {
    'title': {'title': '演示标题', 'subtitle': '一句话说明这次要讲什么'}, 'section': {'title': '第一部分', 'subtitle': '这一部分讲什么'}, 'agenda': {'title': '今天讲三件事', 'items': ['第一件', '第二件', '第三件']},
    'points': {'title': '这一页的结论写在标题里', 'points': [{'text': '第一点', 'note': '一句说明'}, {'text': '第二点', 'note': '一句说明'}, {'text': '第三点', 'note': '一句说明'}]},
    'cards': {'title': '三个理由', 'cards': [{'title': '理由一', 'text': '一句说明'}, {'title': '理由二', 'text': '一句说明'}, {'title': '理由三', 'text': '一句说明'}], 'numbered': True},
    'two': {'title': '两种做法怎么选', 'left': {'title': '做法甲', 'points': ['好处', '代价']}, 'right': {'title': '做法乙', 'points': ['好处', '代价']}}, 'image': {'title': '用一张图说明', 'image': '', 'points': ['第一点', '第二点']},
    'hero': {'title': '一张大图，一句话', 'subtitle': '小字说明', 'image': ''}, 'numbers': {'title': '数字说明了什么', 'numbers': [{'value': '87%', 'label': '是什么'}, {'value': '+12', 'label': '是什么'}, {'value': '3 倍', 'label': '是什么'}]},
    'chart': {'title': '图说明了什么', 'chart': {'type': 'bar', 'labels': ['一月', '二月', '三月', '四月'], 'values': [12, 19, 15, 27]}}, 'table': {'title': '表格说明了什么', 'rows': [['项目', '去年', '今年'], ['甲', '120', '156'], ['乙', '80', '92'], ['合计', '200', '248']]},
    'steps': {'title': '分三步做', 'steps': [{'title': '第一步', 'text': '做什么'}, {'title': '第二步', 'text': '做什么'}, {'title': '第三步', 'text': '做什么'}]}, 'timeline': {'title': '时间安排', 'items': [{'when': '一月', 'what': '开始'}, {'when': '三月', 'what': '试用'}, {'when': '六月', 'what': '上线'}]},
    'matrix': {'title': '先做哪一件', 'x': '投入 →', 'y': '收益', 'cells': [{'title': '马上做', 'points': ['收益大，花得少']}, {'title': '排期做', 'points': ['收益大，花得多']}, {'title': '顺手做', 'points': ['收益小，花得少']}, {'title': '不做', 'points': ['收益小，花得多']}]},
    'funnel': {'title': '一步步剩下多少', 'items': [{'value': '100', 'label': '看到'}, {'value': '40', 'label': '点进来'}, {'value': '12', 'label': '留下'}]}, 'team': {'title': '谁来负责', 'people': [{'name': '甲', 'role': '职务'}, {'name': '乙', 'role': '职务'}, {'name': '丙', 'role': '职务'}]},
    'quote': {'text': '一句别人说过的原话。', 'who': '谁说的', 'role': '身份'}, 'big': {'text': '一句最想让人记住的话', 'note': '小字补充'}, 'pictures': {'title': '几张图放在一起', 'images': [{'caption': '说明'}, {'caption': '说明'}, {'caption': '说明'}]}, 'end': {'title': '谢谢', 'subtitle': '联系方式'},
}
EN = {
    'title': {'title': 'Presentation title', 'subtitle': 'One sentence on what this talk is about'}, 'section': {'title': 'Part one', 'subtitle': 'What this part covers'}, 'agenda': {'title': 'Three things today', 'items': ['First', 'Second', 'Third']},
    'points': {'title': "This page's conclusion goes in its title", 'points': [{'text': 'First point', 'note': 'One line of explanation'}, {'text': 'Second point', 'note': 'One line of explanation'}, {'text': 'Third point', 'note': 'One line of explanation'}]},
    'cards': {'title': 'Three reasons', 'cards': [{'title': 'Reason one', 'text': 'One line'}, {'title': 'Reason two', 'text': 'One line'}, {'title': 'Reason three', 'text': 'One line'}], 'numbered': True},
    'two': {'title': 'Two ways to do it', 'left': {'title': 'Option A', 'points': ['Gain', 'Cost']}, 'right': {'title': 'Option B', 'points': ['Gain', 'Cost']}}, 'image': {'title': 'Say it with a picture', 'image': '', 'points': ['First point', 'Second point']},
    'hero': {'title': 'One picture, one sentence', 'subtitle': 'A smaller line', 'image': ''}, 'numbers': {'title': 'What the numbers say', 'numbers': [{'value': '87%', 'label': 'What it is'}, {'value': '+12', 'label': 'What it is'}, {'value': '3x', 'label': 'What it is'}]},
    'chart': {'title': 'What the chart says', 'chart': {'type': 'bar', 'labels': ['Jan', 'Feb', 'Mar', 'Apr'], 'values': [12, 19, 15, 27]}}, 'table': {'title': 'What the table says', 'rows': [['Item', 'Last year', 'This year'], ['A', '120', '156'], ['B', '80', '92'], ['Total', '200', '248']]},
    'steps': {'title': 'Three steps', 'steps': [{'title': 'Step one', 'text': 'What happens'}, {'title': 'Step two', 'text': 'What happens'}, {'title': 'Step three', 'text': 'What happens'}]}, 'timeline': {'title': 'The schedule', 'items': [{'when': 'January', 'what': 'Start'}, {'when': 'March', 'what': 'Trial'}, {'when': 'June', 'what': 'Launch'}]},
    'matrix': {'title': 'What to do first', 'x': 'Effort →', 'y': 'Gain', 'cells': [{'title': 'Do now', 'points': ['High gain, low effort']}, {'title': 'Plan it', 'points': ['High gain, high effort']}, {'title': 'Along the way', 'points': ['Low gain, low effort']}, {'title': 'Skip', 'points': ['Low gain, high effort']}]},
    'funnel': {'title': 'How many remain at each step', 'items': [{'value': '100', 'label': 'See it'}, {'value': '40', 'label': 'Click'}, {'value': '12', 'label': 'Stay'}]}, 'team': {'title': 'Who does it', 'people': [{'name': 'Ana', 'role': 'Role'}, {'name': 'Ben', 'role': 'Role'}, {'name': 'Cleo', 'role': 'Role'}]},
    'quote': {'text': 'Something a person really said.', 'who': 'Who said it', 'role': 'Their role'}, 'big': {'text': 'The one sentence to remember', 'note': 'A smaller line'}, 'pictures': {'title': 'A few pictures together', 'images': [{'caption': 'Caption'}, {'caption': 'Caption'}, {'caption': 'Caption'}]}, 'end': {'title': 'Thank you', 'subtitle': 'How to reach us'},
}


def form(themes: dict, fonts: dict) -> dict:
    notes = _f('notes', '讲稿（放进 PPT 的备注，不显示在页面上）', 'area')
    return {'deck': [_f('title', '演示名称', 'area'), _f('theme', '主题', 'swatch', first='清爽', options=[{'value': n, 'label': n, 'colors': [t['bg'], t['accent'], t['series'][1], t['dark']]} for n, t in themes.items()]),
                     _f('company', '公司或团队', half=True), _f('author', '作者', half=True), _f('date', '日期', half=True), _f('footer', '页脚', placeholder='不写就用演示名称', half=True), _f('logo', '标志（放在封面）', 'picture'),
                     _f('accent', '换主色', 'color', hint='填自己品牌的颜色，图表和标题会一起变。'), _f('font', '字体', 'choice', first='微软雅黑', options=[{'value': n, 'label': n} for n in fonts], hint='对方电脑上也要有这种字体。微软雅黑最稳；思源黑体是开源字体。'), _f('numbers', '显示页码', 'check', invert=True)],
            'kinds': {k: {'label': label, 'fields': [*fields, notes]} for k, (label, fields) in KINDS.items()}}


def shown(folder: Path, text: str) -> dict:
    try:
        data = json.loads(text)
        deckpage.look_of(data)
    except (ValueError, deckpage.Stop, AttributeError):
        data = {}
    words = EN if deckpage.english() else ZH
    slides = [{'kind': k, **words[k]} for k in layout.KINDS]
    keep = {k: v for k, v in data.items() if k in ('theme', 'font', 'accent', 'colors', 'company', 'logo')}
    made = deckpage.preview(folder, json.dumps({**keep, 'title': words['title']['title'], 'numbers': False, 'footer': '', 'slides': slides}, ensure_ascii=False))
    return {'css': made.get('css', ''), 'kinds': [{'kind': s['kind'], 'label': KINDS[s['kind']][0], 'slide': s, 'html': p['html']} for s, p in zip(slides, made['slides'])]}
