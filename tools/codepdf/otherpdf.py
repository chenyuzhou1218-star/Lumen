"""Reading and drawing a PDF where Qt has no PDF module (Lumen's own Qt has it only on a Mac): Windows' own PDF reader draws the pages, poppler does on Linux, and pypdf reads the words.

Reader(path) answers what codepdf.py asks of QPdfDocument: pageCount, pagePointSize, render, getAllText.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

LIBS = Path(__file__).resolve().parent / 'libs'

WINRT = r'''
param([string]$pdf, [string]$out, [int]$width)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
$all = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$op = ($all | Where-Object { $_.IsGenericMethod -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$act = ($all | Where-Object { -not $_.IsGenericMethod })[0]
function Wait-Op($o, $t) { $k = $op.MakeGenericMethod($t).Invoke($null, @($o)); $null = $k.Wait(-1); $k.Result }
$file = Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($pdf)) ([Windows.Storage.StorageFile])
$doc = Wait-Op ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
for ($i = 0; $i -lt $doc.PageCount; $i++) {
  $page = $doc.GetPage($i)
  $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
  $opt = New-Object Windows.Data.Pdf.PdfPageRenderOptions
  $opt.DestinationWidth = $width
  $null = $act.Invoke($null, @($page.RenderToStreamAsync($stream, $opt))).Wait(-1)
  $fs = [System.IO.File]::Create((Join-Path $out ('{0:0000}.png' -f ($i + 1))))
  [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream.GetInputStreamAt(0)).CopyTo($fs)
  $fs.Close(); $page.Dispose()
}
'''


class _Words:
    def __init__(self, text: str):
        self._text = text

    def text(self) -> str:
        return self._text


class Reader:
    def __init__(self, path: Path):
        if str(LIBS) not in sys.path:
            sys.path.insert(0, str(LIBS))
        import pypdf

        self.path = Path(path).resolve()
        self.drawn: dict = {}  # width -> folder with every page at that width
        self.room = tempfile.TemporaryDirectory(prefix='codepdf-')
        try:
            self.pdf = pypdf.PdfReader(str(self.path))
            if self.pdf.is_encrypted and not self.pdf.decrypt(''):
                self.pdf = None
        except Exception:  # noqa: BLE001 (damaged in any of many ways: there are no pages to read)
            self.pdf = None

    def pageCount(self) -> int:  # noqa: N802 (QPdfDocument's names)
        return len(self.pdf.pages) if self.pdf is not None else 0

    def pagePointSize(self, i: int):  # noqa: N802
        from PySide6.QtCore import QSizeF

        page = self.pdf.pages[i]
        w, h = float(page.cropbox.width), float(page.cropbox.height)
        return QSizeF(h, w) if (page.rotation or 0) % 180 else QSizeF(w, h)

    def getAllText(self, i: int) -> _Words:  # noqa: N802
        try:
            return _Words(self.pdf.pages[i].extract_text() or '')
        except Exception:  # noqa: BLE001 (one page it cannot make out does not stop the others)
            return _Words('')

    def render(self, i: int, size, *_options):
        """The page as a QImage of this size."""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage

        image = QImage(str(self._pages(size.width()) / f'{i + 1:04d}.png'))
        return image if image.isNull() or image.size() == size else image.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def _pages(self, width: int) -> Path:
        """Every page at once: starting the reader is most of the time one page takes."""
        if width in self.drawn:
            return self.drawn[width]
        out = Path(self.room.name) / str(width)
        out.mkdir()
        if os.name == 'nt':
            script = Path(self.room.name) / 'pdf.ps1'
            script.write_text(WINRT, encoding='utf-8-sig')
            subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(script), str(self.path), str(out), str(width)],
                           capture_output=True, timeout=900, creationflags=0x08000000)
        elif shutil.which('pdftoppm'):
            subprocess.run(['pdftoppm', '-png', '-scale-to-x', str(width), '-scale-to-y', '-1', str(self.path), str(out / 'p')], capture_output=True, timeout=900)
            for n, f in enumerate(sorted(out.glob('p*.png')), 1):
                f.rename(out / f'{n:04d}.png')
        self.drawn[width] = out
        return out
