"""CodeCAD's window. It is app_window.py with what is particular to CodeCAD."""
from __future__ import annotations

from pathlib import Path
import sys

import right_python

right_python.use('PySide6')

from app_window import Action, Config, Project, launch  # noqa: E402

HERE = Path(__file__).resolve().parent


class PartProject(Project):
    def api_model(self) -> dict:
        """The parts as they were cut, for the view that turns."""
        import base64

        if self.folder is None:
            return {'parts': []}
        out = self.folder / 'out'
        files = [out / f"{p.get('name')}.stl" for p in self.last.get('parts') or []]
        if not files:                                        # opened again later: what was made together last time
            made = sorted(out.glob('*.stl'), key=lambda f: -f.stat().st_mtime)
            files = [f for f in made if made[0].stat().st_mtime - f.stat().st_mtime < 20][::-1]
        return {'parts': [{'name': f.stem, 'stl': base64.b64encode(f.read_bytes()).decode('ascii')} for f in files if f.is_file() and f.stat().st_size < 30_000_000]}


def describe(answer: dict) -> list:
    out = []
    for p in answer.get('parts') or []:
        s = p.get('size_mm', ['?', '?', '?'])
        out.append(f"{p['name']}：{s[0]} × {s[1]} × {s[2]} mm，约 {p.get('weight_g')} 克（{p.get('material')}），估计打印 {p.get('print_minutes')} 分钟、用料 {p.get('plastic_g')} 克")
        out.append(f"文件：{'、'.join(p.get('files') or [])}")
        step = p.get('step')
        if step:
            out.append(f"STEP 是实体：{step['faces']} 个面，其中 {step['round']} 个是真正的圆柱或圆锥面")
    return out


CONFIG = Config('CodeCAD', HERE / 'codecad.py', '能 3D 打印、能送工厂的零件，单位是毫米。左边写零件，“生成零件”用 Blender 切出来并实际测量，STL、3MF、STEP 和图纸都在 out 文件夹。',
                ('part.py',), [Action('生成零件', ['build', '{folder}'], True)], opens=[('打开文件夹', 'out')], describe=describe, studio_files=('part.py',))
PROJECT = PartProject  # webkit/check.py opens the window with it


if __name__ == '__main__':
    sys.exit(launch(CONFIG, PROJECT))
