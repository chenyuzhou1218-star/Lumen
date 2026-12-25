"""CodeGame's window. It is app_window.py with what is particular to CodeGame: a game's own settings, and the game played beside them."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import right_python

right_python.use('PySide6')

from app_window import Action, Config, Project, file_url, launch  # noqa: E402
import codegame as core  # noqa: E402

HERE = Path(__file__).resolve().parent
OWN = ('title', 'about', 'lang', 'author')


class GameProject(Project):
    def api_settings(self, values: dict | None = None) -> dict:
        """What the opening page says. With values: those are kept in project.json."""
        if self.folder is None:
            return {}
        path = self.folder / 'project.json'
        try:
            now = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            now = {}
        if values:
            now.update({k: str(values.get(k) or '') for k in OWN if k in values})
            try:
                path.write_text(json.dumps(now, ensure_ascii=False, indent=2), encoding='utf-8')
            except OSError as e:
                self.say(f'没有保存：{e}', 'error')
        return {k: now.get(k) or '' for k in OWN}

    def api_preview(self, text: str | None = None) -> dict:
        """The game as the page has it now, saved or not, as a file the window can play."""
        if self.folder is None:
            return {'error': '还没有打开项目'}
        try:
            page = core.page_of(self.folder, self.text if text is None else text)[0]
            target = self.folder / 'out' / 'preview.html'
            target.parent.mkdir(exist_ok=True)
            target.write_text(page, encoding='utf-8')
        except (core.Stop, OSError) as e:
            return {'error': str(e)}
        return {'url': file_url(target)}


def describe(answer: dict) -> list:
    out = []
    for r in answer.get('played') or []:
        p = r.get('player') or {}
        seen = '，'.join(f'{k} {v}' for k, v in (r.get('watched') or {}).items())
        out.append(f"第 {r['step']} 步：" + (f"玩家走了 {p.get('moved')} 米，" if p else '') + (f'{seen}，' if seen else '') + f"{r.get('fps')} 帧" + (f"，结束：{r['ended']}" if r.get('ended') else ''))
    if answer.get('cover'):
        out.append(f"打包好了：{answer.get('output')}，{answer.get('size_mb')} MB，可以直接传到放网页游戏的网站。封面图是 {answer['cover']}")
    return out or [f"做好了：{answer.get('output', '')}，一个文件，发给别人双击就能玩，手机也能玩"]


CONFIG = Config('CodeGame', HERE / 'codegame.py', '能在电脑和手机上玩的 3D 小游戏，成品是一个网页文件。',
                ('game.js',), [Action('在浏览器里玩', ['build', '{folder}'], True, 'out/index.html'), Action('机器试玩', ['play', '{folder}']), Action('打包', ['pack', '{folder}'])],
                opens=[('打开文件夹', 'out')], new_kinds=[(k, ['--kind', k]) for k in core.KINDS], describe=describe, studio_files=('game.js',))
PROJECT = GameProject  # webkit/check.py opens the window with it


if __name__ == '__main__':
    sys.exit(launch(CONFIG, PROJECT))
