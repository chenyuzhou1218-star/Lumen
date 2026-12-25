"""CodeDeck's window. It is app_window.py with what is particular to CodeDeck: slides are edited as slides (ui/DeckStudio.jsx), drawn while one types."""
from __future__ import annotations

from pathlib import Path
import sys

import right_python

right_python.use('PySide6')

from app_window import Action, Config, Project, launch  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'kit'))

import deckpage  # noqa: E402
import layout  # noqa: E402
import measure  # noqa: E402
import samples  # noqa: E402


class DeckProject(Project):
    def api_preview(self, text: str) -> dict:
        return deckpage.preview(self.folder, text) if self.folder else {'slides': []}

    def api_kinds(self, text: str = '') -> dict:
        """Each kind of slide with sample words, drawn in the deck's own theme."""
        return samples.shown(self.folder or HERE, text)


def describe(answer: dict) -> list:
    return [f"做好了：{'、'.join(answer.get('files') or [])}"]


CONFIG = Config('CodeDeck', HERE / 'codedeck.py', '用 Markdown 写文档，点“生成”出 Word、PDF 和网页，并给每一页出图。',
                ('deck.json', 'doc.md'), [Action('生成', ['build', '{folder}'], True)],
                opens=[('打开 PPT', 'out/deck.pptx', 'deck.json'), ('打开 PDF', 'out/deck.pdf', 'deck.json'), ('放映', 'out/deck.html', 'deck.json'), ('打开 Word', 'out/doc.docx', 'doc.md'), ('打开 PDF', 'out/doc.pdf', 'doc.md')], new_kinds=[('幻灯片', []), ('文档', ['--doc'])], describe=describe,
                form=samples.form(layout.THEMES, measure.FONTS), studio_files=('deck.json',))
PROJECT = DeckProject  # webkit/check.py opens the window with it


if __name__ == '__main__':
    sys.exit(launch(CONFIG, PROJECT))
