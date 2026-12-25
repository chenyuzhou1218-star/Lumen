"""CodeFilm: one sentence to a finished short film. It puts the other tools to work:

    Code3D     renders each shot from a scene (a ready one, or scene code the AI writes)
    CodeSound  writes and renders the music, as long as the film
    a voice    reads the narration (the computer's own voices: offline, free)
    FFmpeg     moves the camera over each picture, cuts between shots, lays the subtitles and mixes the sound (the copy CodeCut has)

    codefilm init <folder>                               a new film
    codefilm plan <folder> --idea "一句话" [--seconds 60]  a storyboard by rule: style, shots, music; narration only from what was given
    codefilm schema                                      the guide, the ready scenes, the styles
    codefilm check <folder>                              is film.json right
    codefilm build <folder> [--quality draft|final]      out/film.mp4, out/film.srt, a sheet of the shots

Every command prints one JSON object as its last line. Rendered shots, voices and music are kept in work/ and reused while they are unchanged.
"""
from __future__ import annotations

import right_python

right_python.use('PIL')

import argparse  # noqa: E402
import array  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import wave  # noqa: E402

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT.parent
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
LOW = 0x00004000 if os.name == 'nt' else 0
FPS = 25
FADE = .8
MOVES = ('推近', '拉远', '左移', '右移', '静止')
SHAPES = {'16:9': (16, 9), '9:16': (9, 16), '1:1': (1, 1)}
QUALITY = {'draft': {'width': 1280, 'height': 720, 'samples': 16}, 'final': {'width': 1920, 'height': 1080, 'samples': 64}}
STYLES = {  # words that suggest a style -> (ready scenes in order, music style)
    '古风': (('古风', '古代', '武侠', '江湖', '王朝', '列国', '战国', '三国', '古镇', '仙侠', '侠', '宫廷', '水墨'), ['山水晨雾', '古镇集市', '军营战旗', '营地星空', '秋林', '雪中小屋'], '古风'),
    '战争': (('战争', '战斗', '出征', '军队', '将军', '征战', '战场', '史诗', '帝国'), ['军营战旗', '山水晨雾', '营地星空', '古镇集市', '雪中小屋'], '史诗'),
    '城市': (('城市', '科技', '产品', '公司', '咖啡', '都市', '办公', '创业', '软件', 'app', 'App'), ['夜晚街道', '雨夜咖啡馆', '午后客厅', '书桌', '静物'], '轻音乐'),
    '自然': (('旅行', '海', '自然', '风景', '山', '森林', '季节', '秋天', '冬天', '夏天', '假期'), ['海边黄昏', '热带海滩', '山水晨雾', '秋林', '雪中小屋', '营地星空'], '田园'),
}
EXAMPLES = {'山水晨雾': 'meadow', '营地星空': 'camp', '秋林': 'autumn', '雪中小屋': 'winter', '夜晚街道': 'city', '雨夜咖啡馆': 'cafe-window', '午后客厅': 'living-room', '书桌': 'desk', '静物': 'still-life',
            '海边黄昏': 'seaside', '热带海滩': 'tropic'}


class Stop(Exception):
    """An answer with ok:false."""


def say(obj: dict) -> None:
    try:  # in Lumen's language when LUMEN_LANG is not 中文 (i18n.py + en.json)
        import i18n
        obj = i18n.localize(obj)
    except ImportError:
        pass
    print(json.dumps(obj, ensure_ascii=False, default=str), flush=True)


def ready_scenes() -> dict:
    """Name -> scene file: CodeFilm's own, then Code3D's examples."""
    out = {p.stem: p for p in sorted((ROOT / 'scenes').glob('*.py'))}
    for name, folder in EXAMPLES.items():
        p = TOOLS / 'code3d' / 'examples' / folder / 'scene.py'
        if p.is_file():
            out[name] = p
    return out


def load(folder: Path) -> dict:
    try:
        return json.loads((folder / 'film.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as e:
        raise Stop(f'读不了 film.json：{e}') from e


def problems(film: dict, folder: Path) -> list:
    out = []
    scenes = ready_scenes()
    shots = film.get('shots')
    if not isinstance(shots, list) or not shots:
        return ['shots 是空的：至少要一个镜头']
    for i, s in enumerate(shots, 1):
        scene, own = s.get('scene'), s.get('picture') or s.get('video')
        if s.get('audio') and not (folder / str(s['audio'])).is_file():
            out.append(f'第 {i} 个镜头的录音不见了：{s["audio"]}')
        if own:
            if not (folder / str(own)).is_file():
                out.append(f'第 {i} 个镜头的{"图片" if s.get("picture") else "视频"}不见了：{own}')
        elif not scene:
            out.append(f'第 {i} 个镜头是空的：选一个现成场景（scene），或者放自己的图片（picture）、视频（video）')
        elif scene not in scenes and not (folder / str(scene)).is_file():
            out.append(f'第 {i} 个镜头的 scene “{scene}” 既不是现成场景，也不是项目里的文件。现成的有：{"、".join(scenes)}')
        if s.get('move', '推近') not in MOVES:
            out.append(f'第 {i} 个镜头的 move 只能是：{"、".join(MOVES)}')
        if not isinstance(s.get('seconds', 5), (int, float)) or not 1.5 <= s.get('seconds', 5) <= 60:
            out.append(f'第 {i} 个镜头的 seconds 要在 1.5 到 60 之间')
    if film.get('shape', '16:9') not in SHAPES:
        out.append(f'shape 只能是：{"、".join(SHAPES)}')
    music = film.get('music') or {}
    if music.get('file') and not (folder / music['file']).is_file():
        out.append(f'没有音乐文件 {music["file"]}')
    return out


# --- plan --------------------------------------------------------------------------------------------------------------

def style_of(idea: str) -> str:
    scores = {k: sum(w in idea for w in words) for k, (words, _, _) in STYLES.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else '自然'


def title_of(idea: str) -> str:
    quoted = re.search(r'[《“"「]([^》”"」]{1,24})[》”"」]', idea)
    if quoted:
        return quoted.group(1)
    text = re.sub(r'^(请|帮我|给我)?(做|拍|剪|生成|制作)(一个|一部|一支|个|部|支)?', '', idea.strip())
    text = re.sub(r'(的)?(宣传片|短片|视频|片子|影片|预告片|动画)$', '', text)
    text = re.sub(r'^[\d一二三四五六七八九十两]+(分钟|秒)(的)?', '', text).strip(' ，,。的')
    return text[:18] or '短片'


def _chinese_number(text: str) -> int:
    """一 .. 九十九, also 两 and the short forms: 十 = 10, 十五 = 15, 二十 = 20, 二十五 = 25."""
    digit = {c: i for i, c in enumerate('零一二三四五六七八九')} | {'两': 2}
    if '十' in text:
        left, _, right = text.partition('十')
        return (digit.get(left[-1:], 1) if left else 1) * 10 + (digit.get(right[:1], 0) if right else 0)
    return digit.get(text[-1:], 1) if text else 1


def cmd_plan(a) -> dict:
    """A storyboard from one sentence, by rule. It writes no narration of its own: words for a voice come from the person (or from the
    AI when it is asked through Lumen), never invented here."""
    folder = Path(a.folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    idea = a.idea.strip()
    if not idea:
        raise Stop('要写一句话：想做一个什么样的片子')
    m = re.search(r'(\d+|[一二两三四五六七八九十]+)\s*分钟', idea)
    seconds = a.seconds
    if m and not a.seconds_given:
        n = m.group(1)
        seconds = 60 * (int(n) if n.isdigit() else _chinese_number(n))
    m = re.search(r'(\d+)\s*秒', idea)
    if m and not a.seconds_given:
        seconds = int(m.group(1))
    seconds = max(12, min(600, seconds or 60))
    style = style_of(idea)
    _, scenes, music = STYLES[style]
    have = ready_scenes()
    scenes = [s for s in scenes if s in have]
    night = ('夜晚街道', '雨夜咖啡馆', '营地星空', '军营战旗')
    if any(w in idea for w in ('夜', '晚上', '星空', '深夜')):  # a night film opens on the night scenes
        scenes = [s for s in scenes if s in night] + [s for s in scenes if s not in night]
    lines =[x.strip() for x in (a.lines or '').splitlines() if x.strip()]
    count = max(len(lines), min(12, max(3, round((seconds - 8) / 6))))
    rnd = random.Random(idea)
    moves = ['推近', '左移', '拉远', '右移']
    shots = []
    for i in range(count):
        each = (seconds - 6.5 + FADE * (count + 1)) / count  # the title, the end card and the cross-fades are inside the length asked for
        shots.append({'scene': scenes[i % len(scenes)], 'seconds': round(each, 1), 'move': moves[(i + rnd.randrange(4)) % 4], 'say': lines[i] if i < len(lines) else ''})
    film = {'title': title_of(idea), 'subtitle': '', 'idea': idea, 'style': style, 'music': {'style': music, 'seed': rnd.randrange(1, 999)}, 'voice': {'on': bool(lines), 'name': '', 'rate': 0},
            'shots': shots, 'end': '谢谢观看'}
    (folder / 'film.json').write_text(json.dumps(film, ensure_ascii=False, indent=1), encoding='utf-8')
    notes = [] if lines else ['没有旁白：分镜是按规则排的，不会自己编台词。要配音，就在 say 里写每个镜头的话，或者让 Lumen 的 AI 来写。']
    return {'ok': True, 'project': str(folder), 'style': style, 'shots': count, 'seconds': seconds, 'warnings': notes}


# --- building ------------------------------------------------------------------------------------------------------------

def _digest(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode('utf-8'))
    return h.hexdigest()[:16]


def _json_of(raw: bytes) -> dict:
    for line in reversed(raw.decode('utf-8', 'replace').splitlines()):
        try:
            v = json.loads(line)
        except ValueError:
            continue
        if isinstance(v, dict) and 'event' not in v:
            return v
    return {}


def _tool(name: str, *args, timeout=1800) -> dict:
    exe = TOOLS / name / f'{name}.py'
    if not exe.is_file():
        raise Stop(f'没有找到 {name}')
    res = subprocess.run([sys.executable, str(exe), *map(str, args)], capture_output=True, timeout=timeout, creationflags=NO_WINDOW | LOW, env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
    answer = _json_of(res.stdout)
    if not answer:
        raise Stop(f'{name} 没有结果：' + res.stderr.decode('utf-8', 'replace')[-400:])
    return answer


def render_shot(scene_file: Path, work: Path, quality: str, log) -> Path:
    q = QUALITY[quality]
    source = scene_file.read_bytes()
    key = _digest(source, quality)
    folder = work / 'shots' / f'{scene_file.stem}_{key}'
    picture = folder / 'out' / 'final.png'
    if picture.is_file():
        return picture
    if not (folder / 'project.json').is_file():
        res = _tool('code3d', 'init', folder)
        if not res.get('ok'):
            raise Stop(f'Code3D 建不了项目：{res.get("error")}')
    settings = json.loads((folder / 'project.json').read_text(encoding='utf-8'))
    settings.update(width=q['width'], height=q['height'], samples=q['samples'], max_seconds=1200)
    (folder / 'project.json').write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
    (folder / 'scene.py').write_bytes(source)
    log(f'渲染 {scene_file.stem}')
    res = _tool('code3d', 'render', folder, '--quality', 'final', '--force', timeout=1500)
    if not res.get('ok') or not picture.is_file():
        raise Stop(f'{scene_file.stem} 渲染失败：{res.get("error")}' + (f'（第 {res["line"]} 行）' if res.get('line') else ''))
    return picture


def _speak_linux(text: str, target: Path, name: str, rate: int, volume: int = 100) -> None:
    """Linux: espeak-ng, the reader every distribution has in its packages; written straight to a wav."""
    exe = shutil.which('espeak-ng') or shutil.which('espeak')
    if not exe:
        raise Stop('这台 Linux 没有朗读程序。装上 espeak-ng 再试（Ubuntu、Debian：sudo apt install espeak-ng）。')
    source = target.with_suffix('.txt')
    source.write_text(text, encoding='utf-8')
    cmd = [exe, '-v', name or ('cmn' if re.search(r'[一-鿿]', text) else 'en'), '-s', str(max(80, 175 + int(rate) * 15)), '-a', str(int(volume)),
           '-w', str(target), '-f', str(source)]
    res = subprocess.run(cmd, capture_output=True, timeout=300)
    source.unlink(missing_ok=True)
    if res.returncode or not target.is_file():
        raise Stop('配音失败：' + res.stderr.decode('utf-8', 'replace')[-300:])


SCRIPTS = (('[぀-ヿ]', 'ja'), ('[가-힣]', 'ko'), ('[一-鿿]', 'zh'))  # letters the Mac's own English voice passes over
SMALL = ('Eddy', 'Flo', 'Grandma', 'Grandpa', 'Reed', 'Rocko', 'Sandy', 'Shelley')  # the voices that sound like a machine


def _mac_voice(text: str) -> str:
    """The voice for a text nobody chose one for, '' the system's own. That one speaks the system's language: an English voice makes no sound at
    all of 中文 (a silent narration, 2026-12-24)."""
    for letters, language in SCRIPTS:
        if re.search(letters, text):
            able = [v['name'] for v in voices() if v['language'].startswith(language)]
            # 普通话 before 台湾 and 粤语, a voice the person has fetched (Enhanced, Premium) before the small one that came with the Mac
            home = [v['name'] for v in voices() if v['language'].replace('-', '_') == 'zh_CN'] if language == 'zh' else []
            good = [n for n in home or able if n.split(' ')[0] not in SMALL]
            return max(good, key=lambda n: '(' in n or '（' in n) if good else (home or able or [''])[0]
    return ''


def _speak_mac(text: str, target: Path, name: str, rate: int, volume: int = 100) -> None:
    """macOS' own `say`, written straight to a wav."""
    source = target.with_suffix('.txt')
    source.write_text(text, encoding='utf-8')
    name = name or _mac_voice(text)
    cmd = ['/usr/bin/say', *(['-v', name] if name else []), '-r', str(max(80, 175 + int(rate) * 15)), '--file-format=WAVE', '--data-format=LEI16@22050', '-o', str(target), '-f', str(source)]
    res = subprocess.run(cmd, capture_output=True, timeout=600)
    source.unlink(missing_ok=True)
    if res.returncode or not target.is_file():
        raise Stop('配音失败：' + res.stderr.decode('utf-8', 'replace')[-300:].strip())
    if volume < 100:  # `say` has no word for it
        with wave.open(str(target), 'rb') as f:
            how, samples = f.getparams(), array.array('h', f.readframes(f.getnframes()))
        with wave.open(str(target), 'wb') as f:
            f.setparams(how)
            f.writeframes(array.array('h', (v * volume // 100 for v in samples)).tobytes())


def voice(text: str, name: str, rate: int, work: Path) -> Path:
    key = _digest(text, name, rate)
    target = work / 'voice' / f'{key}.wav'
    if target.is_file():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith('linux'):
        _speak_linux(text, target, name, rate)
        return target
    if sys.platform == 'darwin':
        _speak_mac(text, target, name, rate)
        return target
    source = target.with_suffix('.txt')
    source.write_text(text, encoding='utf-8-sig')
    # the paths and the voice go in through the environment: a quote or a $ in a folder name must not become part of the script
    pick = "if($env:LUMEN_VOICE){$s.SelectVoice($env:LUMEN_VOICE)};"
    script = (f"Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;{pick}$s.Rate={int(rate)};"
              "$s.SetOutputToWaveFile($env:LUMEN_OUT);$s.Speak([IO.File]::ReadAllText($env:LUMEN_IN));$s.Dispose()")
    res = subprocess.run(['powershell', '-NoProfile', '-Command', script], capture_output=True, timeout=300, creationflags=NO_WINDOW,
                         env={**os.environ, 'LUMEN_VOICE': name or '', 'LUMEN_OUT': str(target), 'LUMEN_IN': str(source)})
    if res.returncode or not target.is_file():
        raise Stop('配音失败：' + res.stderr.decode('gbk', 'replace')[-300:])
    return target


def voices() -> list:
    """The voices this computer can read with: [{'name', 'language', 'gender'}] (Windows' own speech; macOS: `say -v ?`; Linux: espeak-ng)."""
    if sys.platform.startswith('linux'):
        exe = shutil.which('espeak-ng') or shutil.which('espeak')
        rows = subprocess.run([exe, '--voices'], capture_output=True).stdout.decode('utf-8', 'replace').splitlines()[1:] if exe else []
        return [{'name': r[3], 'language': r[1], 'gender': {'M': 'Male', 'F': 'Female'}.get(r[2][-1:], '')} for r in map(str.split, rows) if len(r) > 3]
    if sys.platform == 'darwin':
        res = subprocess.run(['say', '-v', '?'], capture_output=True)
        found = []
        for row in res.stdout.decode('utf-8', 'replace').splitlines():
            m = re.match(r'(.+?)\s+([a-z]{2,3}[_-]\S+)\s+#', row)  # a long name leaves one space, not two
            if m:
                found.append({'name': m.group(1).strip(), 'language': m.group(2), 'gender': ''})
        return found
    script = ("Add-Type -AssemblyName System.Speech;(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices()|"
              "%{$_.VoiceInfo.Name+'|'+$_.VoiceInfo.Culture.Name+'|'+$_.VoiceInfo.Gender}")
    res = subprocess.run(['powershell', '-NoProfile', '-Command', script], capture_output=True, creationflags=NO_WINDOW)
    rows = [x.strip().split('|') for x in res.stdout.decode('gbk', 'replace').splitlines() if x.strip()]
    return [{'name': r[0], 'language': r[1] if len(r) > 1 else '', 'gender': r[2] if len(r) > 2 else ''} for r in rows]


def speak_all(texts: list, folder: Path, name: str, rate: int, volume: int) -> list:
    """Each text to its own WAV, all in one PowerShell (Windows' own speech, offline). Paths and words go in by file and environment,
    never into the script."""
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith('linux'):
        files = [folder / f'{i:04d}.wav' for i in range(len(texts))]
        for text, target in zip(texts, files):
            _speak_linux(text.replace('\n', ' '), target, name, rate, volume)
        return files
    if sys.platform == 'darwin':
        files = [folder / f'{i:04d}.wav' for i in range(len(texts))]
        with ThreadPoolExecutor(4) as four:
            list(four.map(lambda one: _speak_mac(one[0].replace('\n', ' '), one[1], name, rate, volume), zip(texts, files)))
        return files
    job = folder / 'job.txt'
    job.write_text('\n'.join(t.replace('\n', ' ') for t in texts), encoding='utf-8-sig')
    script = ("Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;if($env:LUMEN_VOICE){$s.SelectVoice($env:LUMEN_VOICE)};"
              f"$s.Rate={int(rate)};$s.Volume={int(volume)};$i=0;foreach($t in [IO.File]::ReadAllLines($env:LUMEN_IN)){{$s.SetOutputToWaveFile((Join-Path $env:LUMEN_OUT ('{{0:D4}}.wav' -f $i)));$s.Speak($t);$i++}};$s.Dispose()")
    res = subprocess.run(['powershell', '-NoProfile', '-Command', script], capture_output=True, creationflags=NO_WINDOW, timeout=1800,
                         env={**os.environ, 'LUMEN_VOICE': name or '', 'LUMEN_OUT': str(folder), 'LUMEN_IN': str(job)})
    files = [folder / f'{i:04d}.wav' for i in range(len(texts))]
    if res.returncode or not all(f.is_file() and f.stat().st_size > 100 for f in files):
        err = res.stderr.decode('gbk', 'replace')[-300:]
        if name and ('SelectVoice' in err or 'voice' in err.lower()):
            raise Stop(f'没有这个语音：{name}')
        raise Stop(f'没有读成：{err.strip()}')
    job.unlink(missing_ok=True)
    return files


def _srt_time(t: float, sep: str = ',') -> str:
    ms = round(max(0, t) * 1000)
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}'


def _wrap(t: str) -> str:
    """A subtitle line too long to read at once (about 16 Chinese or 42 Latin characters) broken in two near the middle."""
    room = 16 if re.search(r'[一-鿿]', t) else 42
    if len(t) <= room:
        return t
    mid = len(t) // 2
    spots = [i for i, ch in enumerate(t) if ch in ' ，、,；;：:'] or [mid]
    cut = min(spots, key=lambda i: abs(i - mid))
    return t[:cut + 1].rstrip() + '\n' + t[cut + 1:].lstrip(' ，、,')


def _free(path: Path) -> Path:
    """The path, or the first free name beside it: an earlier recording is never overwritten."""
    n, cand = 2, path
    while any(cand.with_suffix(x).exists() for x in ('.wav', '.mp3', '.srt', '.vtt')):
        cand = path.with_name(f'{path.stem}-{n}{path.suffix}')
        n += 1
    return cand


def cmd_voice(a) -> dict:
    """Any text read aloud with a voice of this computer, offline and free: one WAV (and an MP3 when ffmpeg is there), or sentence by
    sentence, each a take of its own, with .srt/.vtt subtitles timed to the real recording. Came from CodeTools' 配音 (2026-12-20); the
    film's own narration is the same speech (voice())."""
    if a.list:
        found = voices()
        return {'ok': True, 'lines': [f'这台电脑有 {len(found)} 个语音'], 'voices': found}
    text = (Path(a.text_file).read_text(encoding='utf-8-sig') if a.text_file else a.text or '').strip()
    if not text:
        raise Stop('先写要读的文字')
    if not -10 <= a.rate <= 10 or not 0 <= a.volume <= 100:
        raise Stop('语速在 -10 到 10 之间，音量在 0 到 100 之间')
    folder = Path(a.folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r'[\\/:*?"<>|]', ' ', a.name or '').strip() or 'voice'
    path = _free(folder / f'{stem}.wav')
    if a.voice and a.voice.lower() not in {v['name'].lower() for v in voices()}:  # SelectVoice would quietly fall back to the default
        raise Stop(f'没有这个语音：{a.voice}')
    parts = [x.strip() for x in re.findall(r'[^。！？!?；;\n]+[。！？!?；;]*', text) if x.strip()] if a.sentences else [text]
    takes_dir = folder / f'.{path.stem}_takes'
    takes = speak_all(parts, takes_dir, a.voice, a.rate, a.volume)
    gap = .35 if a.sentences else 0
    subs, t = [], 0.0
    with wave.open(str(path), 'wb') as dst:
        for i, (take, words) in enumerate(zip(takes, parts)):
            with wave.open(str(take), 'rb') as src:
                if i == 0:
                    dst.setparams(src.getparams())
                frames = src.readframes(src.getnframes())
                hz, width, ch = src.getframerate(), src.getsampwidth(), src.getnchannels()
            dst.writeframes(frames)
            length = len(frames) / (hz * width * ch)
            subs.append((t, t + length, _wrap(words)))
            t += length
            if gap and i < len(takes) - 1:
                dst.writeframes(b'\x00' * int(gap * hz) * width * ch)
                t += gap
    shutil.rmtree(takes_dir, ignore_errors=True)
    files = [path]
    if a.sentences:
        srt, vtt = path.with_suffix('.srt'), path.with_suffix('.vtt')
        srt.write_text('\n'.join(f'{i}\n{_srt_time(s)} --> {_srt_time(e)}\n{w}\n' for i, (s, e, w) in enumerate(subs, 1)), encoding='utf-8')
        vtt.write_text('WEBVTT\n\n' + '\n'.join(f'{_srt_time(s, ".")} --> {_srt_time(e, ".")}\n{w}\n' for s, e, w in subs), encoding='utf-8')
        files += [srt, vtt]
    if a.mp3:
        mp3 = path.with_suffix('.mp3')
        try:
            _run_ffmpeg(['-i', str(path), '-codec:a', 'libmp3lame', '-q:a', '3', str(mp3)], folder)
            files.append(mp3)
        except Stop:
            pass  # the WAV is the result; an MP3 only when this computer's ffmpeg can make one
    lines = [f'读好了，{t:.1f} 秒'] + ([f'{len(parts)} 句，字幕时间和声音对得上'] if a.sentences else [])
    return {'ok': True, 'lines': lines, 'seconds': round(t, 2), 'files': [str(f) for f in files]}


def level(wav: Path, how: str, work: Path) -> Path:
    """An evened-out copy, made once: speech brought up to a clear level, music to a steady bed under it."""
    chain = {'voice': 'highpass=f=80,acompressor=threshold=0.1:ratio=3:makeup=2,loudnorm=I=-15:TP=-2:LRA=7,aresample=48000',
             'music': 'dynaudnorm=f=400:g=31:m=8,loudnorm=I=-19:TP=-2:LRA=9,aresample=48000'}[how]
    target = work / 'level' / f'{_digest(str(wav), how)}.wav'
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or target.stat().st_mtime < wav.stat().st_mtime:
        _run_ffmpeg(['-i', str(wav), '-af', chain, '-c:a', 'pcm_s16le', str(target)], target.parent)
    return target


def seconds_of(wav: Path) -> float:
    with wave.open(str(wav), 'rb') as f:
        return f.getnframes() / f.getframerate()


def music(film: dict, seconds: float, work: Path, folder: Path, log) -> Path | None:
    m = film.get('music') or {}
    if m.get('file'):
        return (folder / m['file']).resolve()
    if not m.get('style'):
        return None
    key = _digest(m['style'], m.get('seed', 1), round(seconds))
    project = work / 'music' / key
    target = project / 'out' / 'final.wav'
    if target.is_file():
        return target
    if not (project / 'project.json').is_file():
        res = _tool('codesound', 'init', project)
        if not res.get('ok'):
            raise Stop(f'CodeSound 建不了项目：{res.get("error")}')
    asked, before = min(900.0, max(8.0, seconds)), None  # CodeSound writes pieces of 8 to 900 seconds; a shorter film gets the beginning of one
    (project / 'song.py').write_text(f"import cs\n\ncs.compose({m['style']!r}, seconds={asked:.0f}, seed={int(m.get('seed', 1))})\ncs.fade(out=3)\n", encoding='utf-8')
    log('作曲和合成音乐')
    for _ in range(3):  # the tune is written in whole phrases; if it came out longer than the film, write it again shorter so the ending is heard
        res = _tool('codesound', 'render', project, '--quality', 'final', timeout=3600)
        if not res.get('ok'):
            raise Stop(f'音乐没有做成：{res.get("error")}')
        made = seconds_of(target)
        if made <= seconds + 4 or made == before:  # the shortest tune is three sections; then the film keeps its start
            break
        before = made
        asked = max(8.0, asked * seconds / made)
        (project / 'song.py').write_text(f"import cs\n\ncs.compose({m['style']!r}, seconds={asked:.1f}, seed={int(m.get('seed', 1))})\ncs.fade(out=3)\n", encoding='utf-8')
    return target


def _cut():
    """CodeCut's own module: titles and subtitles are drawn there, so that both tools' films look the same."""
    if str(TOOLS / 'codecut') not in sys.path:
        sys.path.insert(0, str(TOOLS / 'codecut'))
    import codecut
    return codecut


def _font(size: int, bold=True):
    """思源黑体 (Noto Sans SC, SIL OFL: it may be in a film that is sold), which Windows 11 and Linux have; else what is there."""
    font = _cut().title_font(size)
    if not bold:
        try:
            font.set_variation_by_axes([400])
        except (OSError, ValueError, AttributeError):
            pass
    return font


def card(text: str, sub: str, size: tuple, path: Path, palette=('#101420', '#2a3448')) -> Path:
    """A title or an end card: big words on a quiet dark ground, in as many lines as they need."""
    w, h = size
    im = Image.new('RGB', (w, h))
    top, low = [int(palette[0][i:i + 2], 16) for i in (1, 3, 5)], [int(palette[1][i:i + 2], 16) for i in (1, 3, 5)]
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / h
        d.line((0, y, w, y), fill=tuple(int(top[k] + (low[k] - top[k]) * t) for k in range(3)))
    big, room = int(min(w * .078, h * .12)), w * .84
    while True:
        f = _font(big)
        lines = _cut().title_lines(text, f, room)
        if len(lines) <= 3 or big < 20:
            break
        big = int(big * .92)
    small = _font(max(14, int(big * .4)), False)
    under = _cut().title_lines(sub, small, room) if sub else []
    tall = len(lines) * big * 1.32 + (big * .45 + len(under) * big * .58 if under else 0)
    y = (h - tall) / 2
    for line in lines:
        d.text((w / 2, y + big * .66), line, font=f, fill='#f5f2ea', anchor='mm')
        y += big * 1.32
    y += big * .45
    for line in under:
        d.text((w / 2, y + big * .2), line, font=small, fill='#c9c5ba', anchor='mm')
        y += big * .58
    im.save(path)
    return path


def framed(picture: Path, size: tuple, target: Path) -> Path:
    """A photo made to fill the film's frame, the right way up. One that is much taller or wider than the frame is shown whole over a blurred copy of itself."""
    from PIL import ImageFilter, ImageOps
    w, h = size[0] * 2, size[1] * 2                                  # twice as large: the camera moves over it
    try:
        with Image.open(picture) as im:
            im = ImageOps.exif_transpose(im).convert('RGB')
    except (OSError, ValueError) as e:
        raise Stop(f'这张图片打不开：{picture.name}') from e
    cover = ImageOps.fit(im, (w, h), Image.LANCZOS)
    if not .72 < (im.width / im.height) / (w / h) < 1.4:
        cover = cover.resize((w // 16, h // 16)).filter(ImageFilter.GaussianBlur(6)).resize((w, h), Image.BICUBIC).point(lambda v: int(v * .72))
        whole = ImageOps.contain(im, (int(w * .94), int(h * .94)), Image.LANCZOS)
        cover.paste(whole, ((w - whole.width) // 2, (h - whole.height) // 2))
    cover.save(target, quality=93)
    return target


def ffmpeg() -> str:
    found = sorted((TOOLS / 'codecut' / 'tools').glob('ffmpeg*.exe' if os.name == 'nt' else 'ffmpeg'))
    exe = str(found[0]) if found else shutil.which('ffmpeg')
    if not exe:
        raise Stop('没有找到 FFmpeg（CodeCut 带的那个）')
    return exe


def _run_ffmpeg(args: list, cwd: Path) -> None:
    res = subprocess.run([ffmpeg(), '-hide_banner', '-loglevel', 'error', '-y', *args], cwd=str(cwd), capture_output=True, creationflags=NO_WINDOW | LOW, timeout=3600)
    if res.returncode:
        raise Stop('FFmpeg 失败：' + res.stderr.decode('utf-8', 'replace')[-700:])


def clip(picture: Path, seconds: float, move: str, size: tuple, target: Path) -> None:
    """The camera moves slowly over a still: in, out, or across. 'Ken Burns', by FFmpeg's zoompan."""
    w, h = size
    frames = max(2, int(seconds * FPS))
    zoom = {'推近': f"1+0.12*on/{frames}", '拉远': f"1.12-0.12*on/{frames}", '左移': '1.1', '右移': '1.1', '静止': '1'}[move]
    x = {'左移': f"(iw-iw/zoom)*(1-on/{frames})", '右移': f"(iw-iw/zoom)*on/{frames}"}.get(move, "iw/2-(iw/zoom/2)")
    y = "ih/2-(ih/zoom/2)"
    vf = f"scale={w * 2}:{h * 2},zoompan=z='{zoom}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={FPS},format=yuv420p"
    _run_ffmpeg(['-loop', '1', '-i', str(picture), '-vf', vf, '-t', f'{seconds:.3f}', '-r', str(FPS), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', str(target)], target.parent)


def footage(video: Path, trim: float, seconds: float, size: tuple, target: Path) -> float:
    """The person's own clip, cut and fitted to the frame. Returns how long it really is."""
    cut = _cut()
    try:
        info = cut.media_info(video)
    except cut.CutError as e:
        raise Stop(cut.in_chinese(str(e))) from e
    if not info['video']:
        raise Stop(f'这个文件里没有画面：{video.name}')
    if info['duration'] is not None:
        if info['duration'] < .2:
            raise Stop(f'这个文件打不开，可能坏了或者不是视频：{video.name}')
        if trim >= info['duration'] - .5:
            raise Stop(f'{video.name} 只有 {info["duration"]:.1f} 秒，从第 {trim:.1f} 秒开始就没有画面了')
        seconds = min(seconds, info['duration'] - trim)
    item = {'id': 'x', 'kind': 'video', 'source': str(video), 'duration': seconds, 'trim': trim, 'volume': 0, 'fit': 'blur'}
    project = {'width': size[0], 'height': size[1], 'fps': FPS}
    with tempfile.TemporaryDirectory() as tmp:
        try:
            cut.encode_visual(item, project, video, target, Path(tmp))
        except cut.CutError as e:
            raise Stop(cut.in_chinese(str(e))) from e
    return seconds


def _stamp(t: float) -> str:
    ms = round(max(0.0, t) * 1000)
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'


def cmd_build(a) -> dict:
    folder = Path(a.folder).resolve()
    film = load(folder)
    found = problems(film, folder)
    if found:
        raise Stop('；'.join(found[:8]))
    quality = a.quality
    q = QUALITY[quality]
    short = 720 if quality == 'draft' else 1080
    a_, b_ = SHAPES[film.get('shape', '16:9')]
    size = (short * a_ // min(a_, b_), short * b_ // min(a_, b_))
    size = (size[0] // 2 * 2, size[1] // 2 * 2)
    work, out = folder / 'work', folder / 'out'
    for p in (work, out, work / 'clips'):
        p.mkdir(parents=True, exist_ok=True)

    def log(text: str) -> None:
        print(json.dumps({'event': 'progress', 'at': text}, ensure_ascii=False), flush=True)

    scenes = ready_scenes()
    v = film.get('voice') or {}
    plan = []  # (picture, seconds, move, words to show, voice file or None)
    machine, notes = False, []
    if film.get('title'):
        plan.append((card(film['title'], film.get('subtitle', ''), size, work / 'title.png'), 3.5, '推近', '', None))
    for i, s in enumerate(film['shots'], 1):
        log(f'镜头 {i} / {len(film["shots"])}')
        if s.get('picture'):
            picture = framed(folder / s['picture'], size, work / f'photo_{i:03d}.jpg')
        elif s.get('video'):
            picture = folder / s['video']
        else:
            picture = render_shot(scenes.get(s['scene']) or (folder / s['scene']), work, quality, log)
            if size[0] <= size[1]:
                picture = framed(picture, size, work / f'photo_{i:03d}.jpg')
        words = (s.get('say') or '').strip()
        if s.get('audio'):                                       # the person's own recording
            spoken = level(folder / s['audio'], 'voice', work)
        else:
            spoken = level(voice(words, v.get('name', ''), v.get('rate', 0), work), 'voice', work) if words and v.get('on', True) else None
            machine = machine or bool(spoken)
        seconds = float(s.get('seconds', 5))
        if spoken:
            seconds = max(seconds, seconds_of(spoken) + 1.2)
        if s.get('video'):
            target = work / 'clips' / f'own_{_digest(picture.stat().st_size, picture.stat().st_mtime_ns, s.get("trim", 0), seconds, size)}.mp4'
            if not target.is_file():
                real = footage(picture, float(s.get('trim', 0)), seconds, size, target)
                target.with_suffix('.txt').write_text(str(real))
            real = float(target.with_suffix('.txt').read_text())
            if spoken and real < seconds - .05:
                notes.append(f'第 {i} 个镜头的视频只有 {real:.1f} 秒，比旁白短：旁白会接到下一个镜头上')
            seconds, picture = real, target
        plan.append((picture, seconds, s.get('move', '推近'), s.get('text', words), spoken))
    if film.get('end'):
        plan.append((card(film['end'], '', size, work / 'end.png'), 3.0, '静止', '', None))
    total = sum(p[1] for p in plan) - FADE * (len(plan) - 1)

    log('镜头运动')
    clips = []
    for i, (picture, seconds, move, _, _) in enumerate(plan):
        if picture.suffix == '.mp4' and picture.name.startswith('own_'):
            clips.append(picture)
            continue
        target = work / 'clips' / f'{i:03d}_{_digest(picture.read_bytes(), seconds, move, size)}.mp4'
        if not target.is_file():
            clip(picture, seconds, move, size, target)
        clips.append(target)

    srt, starts, at = [], [], 0.0
    for i, (_, seconds, _, words, _) in enumerate(plan):
        starts.append(at)
        if words:
            srt.append(f'{len(srt) + 1}\n{_stamp(at + .3)} --> {_stamp(at + seconds - FADE - .1)}\n{words}\n')
        at += seconds - FADE
    (out / 'film.srt').write_text('\n'.join(srt), encoding='utf-8')
    (work / 'film.srt').write_text('\n'.join(srt), encoding='utf-8')

    song = music(film, total + 2, work, folder, log)
    song = level(song, 'music', work) if song else None
    log('剪辑和混音')
    inputs, graph = [], []
    for c in clips:
        inputs += ['-i', str(c)]
    for i in range(len(clips)):                                # the same clock and shape for all: the person's clips come with their own
        graph.append(f'[{i}:v]setpts=PTS-STARTPTS,fps={FPS},settb=1/{FPS},format=yuv420p,setsar=1[c{i}]')
    last, offset = 'c0', 0.0
    for i in range(1, len(clips)):
        offset += plan[i - 1][1] - FADE
        name = f'v{i}'
        graph.append(f'[{last}][c{i}]xfade=transition=fade:duration={FADE}:offset={offset:.3f}[{name}]')
        last = name
    titles = []
    for i, (_, seconds, _, words, _) in enumerate(plan):       # the words as pictures, drawn like CodeCut's: they wrap, and stay inside the frame
        if words:
            png = work / f'title_{i:03d}.png'
            _cut().make_title({'text': words, 'font_size': round(short * (.052 if size[0] > size[1] else .06)), 'box': False, 'x': size[0] / 2, 'y': size[1] * (.88 if size[0] >= size[1] else .8)}, *size, png)
            titles.append((starts[i] + .3, starts[i] + seconds - FADE - .1, png))
    audio = []
    n = len(clips)
    for k, (t0, t1, png) in enumerate(titles):
        inputs += ['-loop', '1', '-framerate', str(FPS), '-t', f'{total:.3f}', '-i', str(png)]
        graph.append(f"[{last}][{n + k}:v]overlay=enable='between(t,{t0:.3f},{t1:.3f})':shortest=1[s{k}]")
        last = f's{k}'
    n += len(titles)
    voices = [(starts[i] + .4, p[4]) for i, p in enumerate(plan) if p[4]]
    for k, (when, path) in enumerate(voices):
        inputs += ['-i', str(path)]
        ms = int(when * 1000)
        graph.append(f'[{n + k}:a]adelay={ms}|{ms},apad[va{k}]')
        audio.append(f'[va{k}]')
    voice_mix = None
    if audio:
        graph.append(f"{''.join(audio)}amix=inputs={len(audio)}:normalize=0,atrim=0:{total:.3f}[voice]")
        voice_mix = 'voice'
    if song:
        inputs += ['-i', str(song)]
        m = n + len(voices)
        graph.append(f'[{m}:a]atrim=0:{total:.3f},afade=t=in:d=1.5,afade=t=out:st={max(0, total - 3):.3f}:d=3,apad[music]')
        if voice_mix:
            graph.append('[voice]asplit=2[side][speak]')
            graph.append('[music][side]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked]')
            graph.append('[ducked][speak]amix=inputs=2:normalize=0,alimiter=limit=0.9[aout]')
        else:
            graph.append('[music]anull[aout]')
    elif voice_mix:
        graph.append('[voice]anull[aout]')
    if graph:
        graph.append(f'[{last}]{_cut().SAID}[vend]')
        last = 'vend'
    target = out / 'film.mp4'
    args = [*inputs, '-filter_complex', ';'.join(graph) if graph else 'null', '-map', f'[{last}]' if graph and last != '0:v' else '0:v']
    if song or voice_mix:
        args += ['-map', '[aout]', '-c:a', 'aac', '-b:a', '192k']
    args += ['-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-t', f'{total:.3f}', str(target)]
    if not graph:
        args = [*inputs, '-c', 'copy', str(target)]
    _run_ffmpeg(args, work)

    sheet = out / 'shots.png'
    pictures = [p[0] for p in plan]
    cell = (384, 216)
    cols = 4
    board = Image.new('RGB', (cols * cell[0], ((len(pictures) + cols - 1) // cols) * cell[1]), '#111')
    for i, p in enumerate(pictures):
        if p.suffix == '.mp4':
            shot = work / f'frame_{i:03d}.png'
            _run_ffmpeg(['-ss', '0.5', '-i', str(p), '-frames:v', '1', str(shot)], work)
            pictures[i] = p = shot
        im = Image.open(p).convert('RGB')
        im.thumbnail(cell)
        board.paste(im, ((i % cols) * cell[0] + (cell[0] - im.width) // 2, (i // cols) * cell[1] + (cell[1] - im.height) // 2))
    board.save(sheet)
    still = out / 'poster.png'
    Image.open(pictures[min(1, len(pictures) - 1)]).convert('RGB').save(still)
    return {'ok': True, 'output': 'out/film.mp4', 'seconds': round(total, 1), 'shots': len(film['shots']), 'size': f'{size[0]}x{size[1]}', 'narration_lines': len(voices),
            'music': bool(song), 'files': ['out/film.mp4', 'out/film.srt', 'out/shots.png'], 'pictures': ['out/shots.png'],
            'warnings': notes + ([] if voices else ['没有旁白：片子里只有画面、字幕标题和音乐。']) + (['旁白用的是系统自带的声音。微软没有写明它读出来的录音能不能商用：要投广告或卖给客户，请换成自己录的（镜头里写 audio），或者关掉旁白。'] if machine and sys.platform == 'win32' else [])}


def cmd_init(a) -> dict:
    folder = Path(a.folder).resolve()
    if (folder / 'film.json').exists():
        raise Stop(f'{folder} 已经有 film.json 了')
    a.idea = a.idea or '一部关于山水和古镇的古风短片'
    a.seconds, a.seconds_given, a.lines = 45, False, ''
    return cmd_plan(a)


def cmd_schema(_a) -> dict:
    return {'ok': True, 'guide': (ROOT / 'AI_GUIDE.md').read_text(encoding='utf-8'), 'ready_scenes': list(ready_scenes()), 'moves': list(MOVES), 'music_styles': _music_styles()}


def _music_styles() -> list:
    sys.path.insert(0, str(TOOLS / 'codesound' / 'kit'))
    try:
        import compose

        return list(compose.STYLES)
    except ImportError:
        return []


def cmd_check(a) -> dict:
    folder = Path(a.folder).resolve()
    film = load(folder)
    found = problems(film, folder)
    return {'ok': not found, 'shots': len(film.get('shots') or []), **({'error': '；'.join(found)} if found else {})}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='codefilm')
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('schema').set_defaults(fn=cmd_schema)
    q = sub.add_parser('init')
    q.add_argument('folder')
    q.add_argument('--idea', default='')
    q.set_defaults(fn=cmd_init)
    q = sub.add_parser('plan')
    q.add_argument('folder')
    q.add_argument('--idea', required=True)
    q.add_argument('--seconds', type=float, default=0)
    q.add_argument('--lines', default='', help='narration, one line per shot')
    q.set_defaults(fn=cmd_plan)
    q = sub.add_parser('check')
    q.add_argument('folder')
    q.set_defaults(fn=cmd_check)
    q = sub.add_parser('build')
    q.add_argument('folder')
    q.add_argument('--quality', choices=tuple(QUALITY), default='draft')
    q.set_defaults(fn=cmd_build)
    q = sub.add_parser('voice', help='any text read aloud with a voice of this computer, offline: WAV, MP3, subtitles')
    q.add_argument('folder', help='where the files go')
    q.add_argument('--text')
    q.add_argument('--text-file')
    q.add_argument('--voice', default='', help='a name from --list; empty is the system default')
    q.add_argument('--rate', type=int, default=0, help='-10 slowest to 10 fastest')
    q.add_argument('--volume', type=int, default=100, help='0 to 100')
    q.add_argument('--sentences', action='store_true', help='one take a sentence, with .srt/.vtt timed to the recording')
    q.add_argument('--no-mp3', dest='mp3', action='store_false')
    q.add_argument('--name', default='', help='file name without extension (default voice)')
    q.add_argument('--list', action='store_true', help='only list the voices of this computer')
    q.set_defaults(fn=cmd_voice)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    args = parser().parse_args(argv)
    if args.cmd == 'plan':
        args.seconds_given = bool(args.seconds)
    try:
        answer = args.fn(args)
    except Stop as e:
        answer = {'ok': False, 'error': str(e)}
    except Exception as e:  # noqa: BLE001 (whatever else goes wrong still answers in JSON, so the window can say it)
        answer = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
    say(answer)
    return 0 if answer.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
