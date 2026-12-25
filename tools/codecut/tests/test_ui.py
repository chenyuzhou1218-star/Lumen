"""What the window shows, as a person would see it: the stage while a project has no picture, the menu behind one button."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')


class OwnProcess(unittest.TestCase):
    def test_the_window_tests_in_a_process_of_their_own(self):
        """A window's threads and player stay there: in one process with the decoder tests Qt ends the whole run."""
        if os.environ.get('CODECUT_WINDOW_TEST'):
            return
        out=subprocess.run([sys.executable,'-m','unittest','tests.test_ui'],cwd=ROOT,capture_output=True,timeout=120,
                           env={**os.environ,'CODECUT_WINDOW_TEST':'1','QT_QPA_PLATFORM':'offscreen'})
        self.assertEqual(out.returncode,0,out.stderr.decode('utf-8','replace')[-2000:])


WORDS_FIT="""
import re,sys
sys.path.insert(0,'.')
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QAbstractButton,QApplication,QToolButton
QCoreApplication.setOrganizationName('CodeCut-test')
app=QApplication([])
import editor,editor_design,i18n,look
win=editor.EditorWindow()
i18n.apply(win)
win.show()
wrong=[]
for width in (420,562,1000):
    win.resize(width,760)
    for _ in range(10):app.processEvents()
    for b in win.findChildren(QAbstractButton):
        if b.isVisible() and b.text() and not isinstance(b,QToolButton) and not b.visibleRegion().isEmpty():
            need=b.fontMetrics().horizontalAdvance(b.text())+(0 if b.icon().isNull() else b.iconSize().width()+4)
            if need+8>b.width():wrong.append(f'{width}: {b.text()} needs {need}, has {b.width()}')
names=QFontMetricsF(look.font('Microsoft YaHei UI',9))
for _,name,_ in editor_design.TRACKS:
    if 37+names.horizontalAdvance(i18n.localize(name))>win.timeline.left-3:wrong.append('track: '+i18n.localize(name))
said=win.statusBar().currentMessage()
if re.search('[\u4e00-\u9fff]',said) or not said:wrong.append('status line: '+said)
print(chr(10).join(wrong))
sys.stdout.flush()
import os
os._exit(1 if wrong else 0)
"""


class WordsTests(unittest.TestCase):
    def test_the_words_of_every_language_fit(self):
        """Buttons, the tracks' names and the first status line: whole in the longest languages, at the widths Lumen gives the window."""
        with tempfile.TemporaryDirectory() as home:
            env={**os.environ,'QT_QPA_PLATFORM':'offscreen','PYTHONIOENCODING':'utf-8','LUMEN_PROJECTS':home}
            runs={lang:subprocess.Popen([sys.executable,'-c',WORDS_FIT],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**env,'LUMEN_LANG':lang})
                  for lang in ('de','es','it')}
            for lang,run in runs.items():
                out,err=run.communicate(timeout=90)
                self.assertEqual(run.returncode,0,f"{lang}: {out.decode('utf-8','replace')}{err.decode('utf-8','replace')[-1500:]}")


@unittest.skipUnless(os.environ.get('CODECUT_WINDOW_TEST'),'runs in its own process')
class StageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtWidgets import QApplication
        QCoreApplication.setOrganizationName('CodeCut-test')
        cls.app=QApplication.instance() or QApplication([])

    def window(self):
        import editor
        win=editor.EditorWindow()
        self.addCleanup(win.close)
        return win

    def test_an_empty_project_says_where_to_start(self):
        win=self.window()
        self.assertEqual(win.preview.currentIndex(),0)

    def test_clips_without_a_picture_never_show_the_start_page(self):
        win=self.window()
        win.model.data['scenes'].append({'source':'a.mp4','name':'a.mp4','duration':1})
        win.update_stage()
        self.assertEqual(win.preview.currentIndex(),2)
        self.assertIn('更新预览',win.pendingLabel.text())
        win.job=dict(preview=True)
        win.update_stage()
        self.assertIn('正在生成',win.pendingLabel.text())
        win.job=None
        win.model.data['scenes'].clear()
        win.update_stage()
        self.assertEqual(win.preview.currentIndex(),0)

    def test_the_menu_is_one_button_and_its_shortcuts_stay(self):
        win=self.window()
        self.assertTrue(win.menuBar().isHidden())
        titles=[a.text() for a in win.mainMenu.actions()]
        self.assertEqual(len(titles),3)
        keys=[a.shortcut().toString() for a in win.actions()]
        self.assertIn('Ctrl+S',keys)
        self.assertIn('Ctrl+Z',keys)


if __name__=='__main__':
    unittest.main()
