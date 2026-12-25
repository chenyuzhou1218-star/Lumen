"""CodeFilm's window: one sentence in, a film out. It is app_window.py with a box for the sentence."""
from __future__ import annotations

from pathlib import Path
import sys

import right_python

right_python.use('PySide6', 'PIL')

from app_window import Action, Config, Project, launch  # noqa: E402
import look  # noqa: E402

HERE = Path(__file__).resolve().parent


def describe(answer: dict) -> list:
    if answer.get('output', '').endswith('.mp4'):
        return [f"片子做好了：{answer['output']}，{answer.get('seconds')} 秒，{answer.get('shots')} 个镜头，{answer.get('size')}，旁白 {answer.get('narration_lines', 0)} 句"]
    if answer.get('style'):
        return [f"分镜排好了：{answer['style']}风格，{answer['shots']} 个镜头，约 {answer['seconds']} 秒。左边可以改，改完点“做成片子”"]
    return []


IDEA = '一句话写分镜'
MAC_VOICES = '苹果只允许把 Mac 的声音用在个人、非商业的片子里，公开发布也不行。要发布就用自己的录音，或者只留字幕。'
# the page asks these before "一句话写分镜" runs (they were two dialogs of their own before)
ASKS = [{'key': 'idea', 'label': '想做一个什么样的片子？', 'placeholder': '例如：做一个一分钟的古风宣传片《山河》', 'required': True},
        {'key': 'lines', 'label': '旁白（可以不写；一行一句，一个镜头念一句）', 'multiline': True}]
def form() -> dict:
    """The fields of a film and of each kind of shot (ui/FilmStudio.jsx)."""
    import codefilm as core

    f = lambda key, label, kind='text', **more: {'key': key, 'label': label, 'kind': kind, **more}  # noqa: E731
    pick = lambda values: [{'value': v, 'label': v} for v in values]  # noqa: E731
    try:
        styles = core._music_styles()
    except Exception:  # noqa: BLE001 (without CodeSound there is still the person's own music)
        styles = []
    return {'scenes': list(core.ready_scenes()),
            'film': [f('title', '片名（写在开头，不写就没有片头）', 'area'), f('subtitle', '片名下面的小字', 'area'), f('end', '结尾的字，比如 谢谢观看'), f('shape', '画面形状', 'choice', first='16:9', options=[{'value': '16:9', 'label': '横'}, {'value': '9:16', 'label': '竖'}, {'value': '1:1', 'label': '方'}]),
                     f('music.style', '配乐风格（自动作曲）', 'choice', options=[{'value': '', 'label': '不要自动配乐'}, *pick(styles)]), f('music.file', '或者用自己的音乐', 'file', what='audio'),
                     f('voice.on', '用系统的声音读旁白', 'check', invert_in='voice'), f('voice.rate', '读得快慢（-10 到 10）', 'number', low=-10, high=10, placeholder='0', **({'hint': MAC_VOICES} if sys.platform == 'darwin' else {}))],
            'picture': [f('picture', '图片', 'picture')], 'video': [f('video', '视频', 'file', what='video'), f('trim', '从第几秒开始', 'number', low=0, placeholder='0', unit='秒')], 'scene': [f('scene', '场景', 'choice', options=pick(core.ready_scenes()))],
            'shot': [f('seconds', '放多久', 'number', low=1.5, high=60, placeholder='5', unit='秒', half=True), f('move', '镜头怎么动', 'choice', first='推近', half=True, options=pick(core.MOVES)), f('say', '旁白（会读出来，也当字幕）', 'area'),
                     f('text', '字幕（和旁白不一样时才写）', 'area'), f('audio', '自己录的旁白', 'file', what='audio', hint='放了录音就用录音，不用系统的声音。要投广告或卖给客户，建议自己录。')]}


CONFIG = Config('CodeFilm', HERE / 'codefilm.py', '一句话出成片：写一句想要的片子，它排好分镜，用你的照片、视频或者 3D 场景做画面，CodeSound 作曲，配上旁白和字幕。草稿几分钟，高清要久一些。',
                ('film.json',), [Action(IDEA, ['plan', '{folder}'], asks=ASKS), Action('出片', ['build', '{folder}', '--quality', 'draft'], True, 'out/film.mp4'),
                                 Action('做成高清', ['build', '{folder}', '--quality', 'final'], False, 'out/film.mp4')],
                opens=[('打开片子', 'out/film.mp4'), ('打开字幕', 'out/film.srt')], describe=describe, form=form(), studio_files=('film.json',))


class FilmProject(Project):
    def run(self, action: Action, values: dict | None = None) -> None:
        if action.label != IDEA:
            super().run(action, values)
            return
        idea = str((values or {}).get('idea') or '').strip()
        lines = str((values or {}).get('lines') or '').strip()
        if not idea:
            return
        if self.folder is None:
            base = look.projects('CodeFilm') if sys.platform == 'darwin' else Path.home() / 'CodeFilm'
            n = 1
            while (base / f'片子{n}').exists():
                n += 1
            self.folder = base / f'片子{n}'
            self.folder.mkdir(parents=True)
        super().run(Action(IDEA, ['plan', '{folder}', '--idea', idea, '--lines', lines]))

    def done(self, *a) -> None:
        super().done(*a)
        if self.folder is not None and (self.folder / 'film.json').is_file():
            self.load_code()
            self.push()


def window_for_check(argv: list, mode: str | None):
    import app_window
    import webshell

    folder, watch, _ = app_window.args_of(argv)
    return webshell.window(FilmProject(CONFIG, folder, watch), CONFIG.name, HERE / 'ui_dist', mode=mode, minimum=(380, 300))


PROJECT = FilmProject  # what webkit/shot.py makes


if __name__ == '__main__':
    sys.exit(launch(CONFIG, FilmProject))
