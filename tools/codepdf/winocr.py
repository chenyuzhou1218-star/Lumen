"""Words out of scanned pages with the reader the computer already has: offline, free, nothing to install. Windows 10 and 11:
Windows.Media.Ocr; a Mac: Vision, through Lumen's own small library (tools/mac/lumenmac.m). The pages are drawn by the system's own
PDF reader. Linux has neither: available() is False and the caller says so."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SCRIPT = r'''
param([string]$pdf, [string]$out, [string]$pages, [string]$lang)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$all = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$op = ($all | Where-Object { $_.IsGenericMethod -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$act = ($all | Where-Object { -not $_.IsGenericMethod })[0]
function Wait-Op($o, $t) { $k = $op.MakeGenericMethod($t).Invoke($null, @($o)); $null = $k.Wait(-1); $k.Result }
$have = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag })
if ($pdf -eq '') { [System.IO.File]::WriteAllText($out, (ConvertTo-Json @{ languages = $have } -Compress)); exit 0 }
$pick = $have | Where-Object { $_ -like "$lang*" } | Select-Object -First 1
$engine = if ($pick) { [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language $pick)) } else { [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if ($null -eq $engine) { [System.IO.File]::WriteAllText($out, '{"error":"nolang"}'); exit 0 }
$file = Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($pdf)) ([Windows.Storage.StorageFile])
$doc = Wait-Op ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
$res = New-Object System.Collections.ArrayList
$most = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
foreach ($i in ($pages -split ',')) {
  $page = $doc.GetPage([int]$i)
  $k = [Math]::Min(300 / 96, $most / [Math]::Max($page.Size.Width, $page.Size.Height))
  $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
  $opt = New-Object Windows.Data.Pdf.PdfPageRenderOptions
  $opt.DestinationWidth = [uint32]($page.Size.Width * $k); $opt.DestinationHeight = [uint32]($page.Size.Height * $k)
  $null = $act.Invoke($null, @($page.RenderToStreamAsync($stream, $opt))).Wait(-1)
  $dec = Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bmp = Wait-Op ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $got = Wait-Op ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
  $w = $opt.DestinationWidth; $h = $opt.DestinationHeight
  $lines = @(foreach ($l in $got.Lines) {
    $x0 = 1e9; $y0 = 1e9; $x1 = 0; $y1 = 0
    foreach ($q in $l.Words) { $r = $q.BoundingRect; $x0 = [Math]::Min($x0, $r.X); $y0 = [Math]::Min($y0, $r.Y); $x1 = [Math]::Max($x1, $r.X + $r.Width); $y1 = [Math]::Max($y1, $r.Y + $r.Height) }
    , @($l.Text, [Math]::Round($x0 / $w, 5), [Math]::Round($y0 / $h, 5), [Math]::Round($x1 / $w, 5), [Math]::Round($y1 / $h, 5)) })
  $null = $res.Add(@{ page = [int]$i; lines = $lines })
  $page.Dispose()
}
[System.IO.File]::WriteAllText($out, (ConvertTo-Json @{ language = $engine.RecognizerLanguage.LanguageTag; pages = $res } -Depth 6 -Compress))
'''


_library = None


def _mac():
    """Lumen's library with the Mac's reader in it, or None (a git checkout where nobody built it)."""
    global _library
    if _library is None:
        import ctypes

        _library = False
        try:
            lib = ctypes.CDLL(os.environ.get('LUMEN_NATIVE') or str(Path(__file__).resolve().parents[2] / 'daemon' / 'codedoctor' / 'mac' / 'liblumenmac.dylib'))
            lib.lumen_read_languages.restype = lib.lumen_read_page.restype = ctypes.c_void_p
            lib.lumen_read_languages.argtypes, lib.lumen_read_page.argtypes, lib.lumen_free.argtypes = [], [ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p], [ctypes.c_void_p]
            _library = lib
        except (OSError, AttributeError):
            pass
    return _library or None


def _said(pointer):
    """What the library answered, as lists; None when it could not."""
    import ctypes

    if not pointer:
        return None
    try:
        return json.loads(ctypes.string_at(pointer).decode('utf-8', 'replace'))
    finally:
        _mac().lumen_free(pointer)


def available() -> bool:
    return sys.platform == 'win32' or sys.platform == 'darwin' and _mac() is not None


def _call(pdf: str, pages: str, lang: str, wait: float) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        script, out = Path(tmp) / 'ocr.ps1', Path(tmp) / 'ocr.json'
        script.write_text(SCRIPT, encoding='utf-8-sig')
        p = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(script), pdf, str(out), pages, lang], capture_output=True, timeout=wait, creationflags=0x08000000)
        if not out.is_file():
            raise OSError(p.stderr.decode('mbcs', 'replace')[-300:])
        return json.loads(out.read_text(encoding='utf-8'))


def languages() -> list:
    """The languages this computer can read; [] when it can read none."""
    if sys.platform == 'darwin':
        return _said(_mac().lumen_read_languages()) or [] if available() else []
    if sys.platform != 'win32':
        return []
    try:
        got = _call('', '0', '', 40).get('languages') or []
        return got if isinstance(got, list) else [got]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def read(pdf: Path, pages: list, lang: str = 'zh') -> list:
    """[(page, [(text, left, top, right, bottom)])], places as parts of the page. Four pages at a time, four at once."""
    from concurrent.futures import ThreadPoolExecutor

    if sys.platform == 'darwin':
        have = languages()  # the asked one first, and English words in between: a page in Chinese is full of them
        order = ','.join(dict.fromkeys([x for x in have if x.lower().startswith(lang[:2].lower())][:2] + [x for x in have if x == 'en-US']))
        with ThreadPoolExecutor(3) as ex:
            lines = list(ex.map(lambda i: _said(_mac().lumen_read_page(os.fsencode(pdf.resolve()), i, order.encode())), pages))
        if None in lines:
            raise OSError(f'page {pages[lines.index(None)] + 1}')
        return [(i, [tuple(x) for x in found]) for i, found in zip(pages, lines)]
    groups = [pages[i:i + 6] for i in range(0, len(pages), 6)]
    with ThreadPoolExecutor(3) as ex:
        found = list(ex.map(lambda g: _call(str(pdf.resolve()), ','.join(map(str, g)), lang, 60 + 30 * len(g)), groups))
    out = []
    for f in found:
        if f.get('error'):
            raise OSError(f['error'])
        for p in f['pages']:
            lines = p['lines'] if p['lines'] and isinstance(p['lines'][0], list) else [p['lines']] if p['lines'] else []
            out.append((p['page'], [tuple(x) for x in lines]))
    return out
