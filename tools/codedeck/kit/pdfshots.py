"""Pages of a PDF as pictures, with whatever this computer already has: Qt's PDF module, Windows' own PDF reader, or poppler on Linux."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

WINRT = r'''
param([string]$pdf, [string]$out, [int]$width, [int]$most)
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
for ($i = 0; $i -lt [Math]::Min($most, $doc.PageCount); $i++) {
  $page = $doc.GetPage($i)
  $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
  $opt = New-Object Windows.Data.Pdf.PdfPageRenderOptions
  $opt.DestinationWidth = $width
  $null = $act.Invoke($null, @($page.RenderToStreamAsync($stream, $opt))).Wait(-1)
  $fs = [System.IO.File]::Create((Join-Path $out ('{0:000}.png' -f ($i + 1))))
  [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream.GetInputStreamAt(0)).CopyTo($fs)
  $fs.Close(); $page.Dispose()
}
Write-Output $doc.PageCount
'''


def shots(pdf: Path, out: Path, stem: str, width: int = 1240, most: int = 40) -> tuple:
    """(pictures as paths, pages in the PDF). An empty list when nothing here can draw a PDF."""
    out.mkdir(parents=True, exist_ok=True)
    try:
        return _qt(pdf, out, stem, width, most)
    except Exception:  # noqa: BLE001 (this Python's Qt has no PDF module: the next way)
        pass
    with tempfile.TemporaryDirectory() as tmp:
        try:
            if sys.platform == 'win32':
                script = Path(tmp) / 'pdf.ps1'
                script.write_text(WINRT, encoding='utf-8-sig')
                done = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(script), str(pdf.resolve()), tmp, str(width), str(most)],
                                      capture_output=True, text=True, timeout=120, creationflags=0x08000000)
                pages = int(done.stdout.split()[-1]) if done.returncode == 0 and done.stdout.split() else 0
            elif shutil.which('pdftoppm'):
                subprocess.run(['pdftoppm', '-png', '-scale-to-x', str(width), '-scale-to-y', '-1', '-l', str(most), str(pdf), str(Path(tmp) / 'p')], capture_output=True, timeout=120)
                pages = len(list(Path(tmp).glob('*.png')))
            else:
                return [], 0
        except (OSError, ValueError, subprocess.SubprocessError):
            return [], 0
        made = []
        for i, f in enumerate(sorted(Path(tmp).glob('*.png')), 1):
            made.append(out / f'{stem}{i:02d}.png')
            shutil.move(str(f), made[-1])
        return made, pages


def _qt(pdf: Path, out: Path, stem: str, width: int, most: int) -> tuple:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
    from PySide6.QtPdf import QPdfDocument

    app = QGuiApplication.instance() or QGuiApplication([])
    doc = QPdfDocument(app)
    if doc.load(str(pdf)) != QPdfDocument.Error.None_:
        raise OSError(str(pdf))
    made = []
    for i in range(min(most, doc.pageCount())):
        size = doc.pagePointSize(i)
        at = QSize(width, round(width * size.height() / max(1, size.width())))
        page = doc.render(i, at)
        paper = QImage(at, QImage.Format.Format_RGB32)
        paper.fill(QColor('white'))
        painter = QPainter(paper)
        painter.drawImage(0, 0, page)
        painter.end()
        made.append(out / f'{stem}{i + 1:02d}.png')
        paper.save(str(made[-1]))
    return made, doc.pageCount()
