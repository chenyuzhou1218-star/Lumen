"""CodeTools: many small tools in one place. Each is one file in plugins/.

    codetools list                       every plugin
    codetools schema [id]                what a plugin asks for
    codetools run <id> <action> --args '{"text": "hi"}' [--out folder]
    codetools check [id]                 runs every action on its own sample, for real
    codetools try <file.py> [--out dir]  a plugin file not installed yet: loads it and runs every action on its sample

Every command prints one JSON object as its last line.

The person's own plugins (made by Lumen's team, or written by hand) live outside this folder, in their Lumen data
(user_folder(): CODEDOCTOR_HOME/plugins), so an update of CodeTools never touches them. They are listed with `mine`, under
我的插件, and one that does not load is reported in words (`broken`), never taking the list or the built-in plugins down.
USER_PLUGINS.md says how to write one.
"""
from __future__ import annotations

import right_python

right_python.use('PIL', 'PySide6')

import argparse  # noqa: E402
import dataclasses  # noqa: E402
import importlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import traceback  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import kit  # noqa: E402

RESULTS = Path(os.environ.get('LUMEN_PROJECTS') or Path.home() / 'Documents') / 'Lumen' / 'CodeTools' if sys.platform == 'darwin' else Path.home() / 'CodeTools'


def say(obj: dict) -> None:
    try:  # in Lumen's language when LUMEN_LANG is not 中文 (i18n.py + en.json)
        import i18n
        obj = i18n.localize(obj)
    except ImportError:
        pass
    print(json.dumps(obj, ensure_ascii=False, default=str), flush=True)


BROKEN: dict = {}   # plugin file -> why it did not load: one bad plugin must not take the others down with it
BROKEN_MINE: dict = {}   # the same for the person's own plugins (file name -> why)
MINE = '我的插件'   # the group every user plugin is listed under, whatever its file says
LOAD_LIMIT = float(os.environ.get('CODETOOLS_LOAD_LIMIT') or 10)   # seconds a user plugin may take to load before it is reported, not waited for
ID_RE = re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')


def _plugins_of(module) -> list:
    return list(getattr(module, 'PLUGINS', [module.PLUGIN] if hasattr(module, 'PLUGIN') else []))


def user_folder() -> Path:
    """Where the person's own plugins are: CODETOOLS_USER_PLUGINS, else <Lumen's data>/plugins."""
    given = os.environ.get('CODETOOLS_USER_PLUGINS')
    if given:
        return Path(given)
    return Path(os.environ.get('CODEDOCTOR_HOME') or Path.home() / '.codedoctor') / 'plugins'


def user_files() -> list:
    folder = user_folder()
    if not folder.is_dir():
        return []
    return [p for p in sorted(folder.glob('*.py')) if not p.name.startswith(('_', '.'))]   # _模板.py and the like are not plugins


def _import_file(path: Path):
    """One plugin file that is not CodeTools' own, loaded in a thread with a time limit: a file that hangs, exits or raises while
    loading is said in words (kit.Stop), with the line when there is one."""
    name = 'codetools_mine_' + re.sub(r'\W', '_', path.stem)
    box: dict = {}

    def load() -> None:
        try:
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            box['module'] = module
        except BaseException as e:  # noqa: BLE001 (SystemExit and KeyboardInterrupt from a plugin file are its errors too)
            box['error'] = e

    worker = threading.Thread(target=load, daemon=True)
    worker.start()
    worker.join(LOAD_LIMIT)
    if worker.is_alive():
        raise kit.Stop(f'载入超过 {LOAD_LIMIT:g} 秒，没有等它')
    if 'error' in box:
        raise kit.Stop(said(box['error'], path))
    return box['module']


def said(e: BaseException, path: Path | None = None) -> str:
    """An error in words, with the line of the plugin file it happened on."""
    if isinstance(e, kit.Stop):
        return str(e)
    if isinstance(e, SyntaxError) and e.lineno:
        return f'第 {e.lineno} 行：{type(e).__name__}: {e.msg}'
    line = None
    if path is not None:
        for frame in traceback.extract_tb(e.__traceback__):
            if Path(frame.filename).resolve() == path.resolve():
                line = frame.lineno
    return (f'第 {line} 行：' if line else '') + f'{type(e).__name__}: {e}'


def _shape(p, path: Path) -> None:
    """What a plugin must be for the window, the command line and Lumen to use it: said in words when it is not."""
    if not isinstance(p, kit.Plugin):
        raise kit.Stop('PLUGIN 要是 kit.Plugin(...)')
    if not isinstance(p.id, str) or not ID_RE.fullmatch(p.id):
        raise kit.Stop(f'插件 id 只能用小写英文字母、数字、- 和 _（最多 40 个）：{p.id!r}')
    if not p.actions:
        raise kit.Stop(f'{p.id} 没有动作（Action）')
    keys = set()
    for a in p.actions:
        if not isinstance(a, kit.Action) or not callable(a.run):
            raise kit.Stop(f'{p.id} 的动作要是 kit.Action(...)，并且带一个函数')
        if a.key in keys:
            raise kit.Stop(f'{p.id} 有两个动作都叫 {a.key}')
        keys.add(a.key)
        for f in a.fields:
            if not isinstance(f, kit.Field):
                raise kit.Stop(f'{p.id}.{a.key} 的输入项要是 kit.Field(...)')
    p.group = MINE
    p.mine = True
    p.file = str(path)


def builtin_ids() -> set:
    """The ids of CodeTools' own plugins, read from their files without importing them."""
    ids = set()
    for path in (ROOT / 'plugins').glob('*.py'):
        ids.update(re.findall(r"Plugin\(\s*['\"]([^'\"]+)['\"]", path.read_text(encoding='utf-8')))
    return ids


def load_file(path: Path, taken: set) -> list:
    """A user plugin file's plugins, checked; kit.Stop says what is wrong with it."""
    plugins = _plugins_of(_import_file(path))
    if not plugins:
        raise kit.Stop('文件里没有 PLUGIN = Plugin(...)')
    for p in plugins:
        _shape(p, path)
        if p.id in taken:
            raise kit.Stop(f'和已有的插件 {p.id} 重名，换一个 id')
    return plugins


def load_mine(found: dict) -> None:
    BROKEN_MINE.clear()
    for path in user_files():
        try:
            plugins = load_file(path, set(found))
        except kit.Stop as e:
            BROKEN_MINE[path.name] = str(e)
            continue
        for p in plugins:
            found[p.id] = p


def load_all(mine: bool = True) -> dict:
    found = {}
    BROKEN.clear()
    for path in sorted((ROOT / 'plugins').glob('*.py')):
        if path.name.startswith('_'):
            continue
        try:
            module = importlib.import_module(f'plugins.{path.stem}')
            plugins = _plugins_of(module)
        except Exception as e:  # noqa: BLE001 (a missing library, a typo: say which file and why)
            BROKEN[path.name] = f'{type(e).__name__}: {e}'
            continue
        for plugin in plugins:
            found[plugin.id] = plugin
    if mine:
        load_mine(found)
    return found


def load_one(pid: str) -> dict:
    """Just the file a plugin lives in. `run` used to import all of them (38 plugins, PIL, sqlite...) to run one action, which is what made 运行 slow."""
    marker = re.compile(r"Plugin\(\s*['\"]" + re.escape(pid) + r"['\"]")
    for path in sorted((ROOT / 'plugins').glob('*.py')):
        if path.name.startswith('_'):
            continue
        if marker.search(path.read_text(encoding='utf-8')):
            try:
                module = importlib.import_module(f'plugins.{path.stem}')
            except Exception as e:  # noqa: BLE001
                raise kit.Stop(f'{path.name} 没有载入：{type(e).__name__}: {e}') from e
            found = {p.id: p for p in _plugins_of(module)}
            if pid in found:
                return found
    for path in user_files():
        if marker.search(path.read_text(encoding='utf-8', errors='replace')):
            try:
                plugins = load_file(path, builtin_ids())
            except kit.Stop as e:
                raise kit.Stop(f'{path.name} 没有载入：{e}') from e
            found = {p.id: p for p in plugins}
            if pid in found:
                return found
    return {}


def plain(p) -> dict:
    return {'id': p.id, 'name': p.name, 'group': p.group, 'blurb': p.blurb, 'use': getattr(p, 'use', ''), 'mine': bool(getattr(p, 'mine', False)), 'file': getattr(p, 'file', ''),
            'actions': [{'key': a.key, 'label': a.label, 'changes': a.changes, 'help': getattr(a, 'help', ''), 'example': getattr(a, 'example', None),
                         'output': getattr(a, 'output', ''), 'fields': [dataclasses.asdict(f) for f in a.fields]} for a in p.actions]}


def action_of(all_plugins: dict, pid: str, key: str):
    if pid not in all_plugins:
        raise kit.Stop(f'没有 {pid} 这个插件')
    for a in all_plugins[pid].actions:
        if a.key == key:
            return a
    raise kit.Stop(f'{pid} 没有 {key}：有 {", ".join(a.key for a in all_plugins[pid].actions)}')


def run_one(action, args: dict, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    values = {f.key: f.value for f in action.fields}
    values.update(args)
    return action.run(values, out)


def broken() -> list:
    return [{'file': k, 'why': v, 'mine': False} for k, v in BROKEN.items()] + [{'file': k, 'why': v, 'mine': True} for k, v in BROKEN_MINE.items()]


def cmd_list(_a) -> dict:
    found = load_all()
    return {'ok': True, 'plugins': [{k: v for k, v in plain(p).items() if k != 'actions'} | {'actions': [x.label for x in p.actions]} for p in found.values()],
            'broken': broken(), 'mine_folder': str(user_folder())}


def cmd_schema(a) -> dict:
    found = load_all()
    if a.id:
        if a.id not in found:
            raise kit.Stop(f'没有 {a.id} 这个插件')
        return {'ok': True, 'plugin': plain(found[a.id])}
    return {'ok': True, 'guide': (ROOT / 'AI_GUIDE.md').read_text(encoding='utf-8'), 'template': (ROOT / 'plugin_template.py').read_text(encoding='utf-8'),
            'plugins': [f'{p.id}: {p.name} ({p.group}) {getattr(p, "use", "") or p.blurb}. actions: {", ".join(x.key for x in p.actions)}' for p in found.values()]}


def cmd_run(a) -> dict:
    try:
        args = json.loads(a.args or '{}')
    except ValueError as e:
        raise kit.Stop(f'--args 不是 JSON：{e}') from e
    found = load_one(a.id)
    action = action_of(found, a.id, a.action)
    try:
        return run_one(action, args, Path(a.out) if a.out else RESULTS / a.id)
    except kit.Stop:
        raise
    except Exception as e:  # noqa: BLE001 (a user plugin's error says the line of its own file)
        file = getattr(found[a.id], 'file', '')
        raise kit.Stop(said(e, Path(file)) if file else f'{type(e).__name__}: {e}') from e


def cmd_check(a) -> dict:
    found = load_all()
    ids = [a.id] if a.id else list(found)
    results, bad = [], []
    base = Path(tempfile.mkdtemp(prefix='codetools-check-'))
    for pid in ids:
        for action in found[pid].actions:
            try:
                sample = dict(action.sample)
                setup = sample.pop('_setup', None)
                out = base / pid / action.key
                out.mkdir(parents=True, exist_ok=True)
                if setup:
                    sample.update(setup(out))
                res = run_one(action, sample, out)
                missing = [f for f in [*res.get('files', []), *res.get('pictures', [])] if not Path(f).exists()]
                ok = res.get('ok') and not missing
                results.append({'plugin': pid, 'action': action.key, 'ok': bool(ok), 'said': (res.get('lines') or [''])[0][:90]})
                if not ok:
                    bad.append(f'{pid}.{action.key}: {res.get("error")} {missing}')
            except Exception as e:  # noqa: BLE001 (a check reports everything that goes wrong)
                results.append({'plugin': pid, 'action': action.key, 'ok': False, 'said': repr(e)[:160]})
                bad.append(f'{pid}.{action.key}: {traceback.format_exc()[-500:]}')
    if not a.keep:
        shutil.rmtree(base, ignore_errors=True)
    return {'ok': not bad, 'plugins': len(ids), 'actions': len(results), 'results': results, 'folder': str(base) if a.keep else '', **({'error': '\n'.join(bad)} if bad else {})}


def _inside(path: str, folder: Path) -> bool:
    try:
        Path(path).resolve().relative_to(folder.resolve())
        return True
    except (ValueError, OSError):
        return False


def _inputs(action, values: dict) -> dict:
    """The files an action is given (its file and folder fields), by content: one that says it changes nothing must leave them as
    they were (2026-12-13: a Markdown plugin wrote its result over its source when its out folder was the source's folder)."""
    import hashlib

    seen = {}
    for f in action.fields:
        value = values.get(f.key, f.value)
        if f.kind not in ('file', 'folder') or value in (None, ''):
            continue
        root = Path(str(value))
        for p in ([root] if root.is_file() else sorted(root.rglob('*')) if root.is_dir() else []):
            if p.is_file():
                seen[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return seen


def cmd_try(a) -> dict:
    """A plugin file before it is installed: it loads, its shape is right, and every action runs on its own sample. The sample's
    files must be made by its _setup inside the sample's own folder, so that trying a plugin never touches the person's files."""
    path = Path(a.file).resolve()
    if path.suffix.lower() != '.py' or not path.is_file():
        raise kit.Stop(f'没有这个插件文件：{path}')
    plugins = load_file(path, builtin_ids())
    base = Path(a.out).resolve() if a.out else Path(tempfile.mkdtemp(prefix='codetools-try-'))
    results, bad = [], []
    for p in plugins:
        for action in p.actions:
            out = base / p.id / action.key
            out.mkdir(parents=True, exist_ok=True)
            entry = {'plugin': p.id, 'action': action.key, 'label': action.label, 'changes': action.changes}
            try:
                sample = dict(action.sample)
                setup = sample.pop('_setup', None)
                if setup:
                    sample.update(setup(out))
                for f in action.fields:
                    value = sample.get(f.key, f.value)
                    if f.kind in ('file', 'folder') and value not in (None, '') and not _inside(str(value), out):
                        raise kit.Stop(f'样例的 {f.key} 是 {value}：样例要用 _setup 在它自己的文件夹里做文件，试的时候不碰你的真文件')
                if action.changes and not setup:
                    raise kit.Stop(f'{action.key} 会改文件（changes=True），它的样例要用 _setup 先做出自己的文件')
                before = _inputs(action, sample)
                res = run_one(action, sample, out)
                if not action.changes and _inputs(action, sample) != before:
                    raise kit.Stop(f'{action.key} 改动了它读的文件，却没有写 changes=True：新结果要用新名字写，不能盖掉原来的')
                missing = [f for f in [*res.get('files', []), *res.get('pictures', [])] if not Path(f).exists()]
                ok = bool(res.get('ok')) and not missing
                entry.update({'ok': ok, **{k: res.get(k) for k in ('lines', 'warnings', 'table', 'files', 'pictures') if res.get(k)}})
                if not ok:
                    entry['error'] = res.get('error') or f'说做了却没有的文件：{", ".join(missing)}'
            except Exception as e:  # noqa: BLE001 (every failure is said, with the line of the plugin file)
                entry.update({'ok': False, 'error': said(e, path)})
            if not entry['ok']:
                bad.append(f"{p.id}.{action.key}: {entry['error']}")
            results.append(entry)
    answer = {'ok': not bad, 'file': str(path), 'plugins': [plain(p) for p in plugins], 'results': results, 'folder': str(base)}
    if bad:
        answer['error'] = '\n'.join(bad)
    return answer


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='codetools')
    p.add_argument('--lang', help='the language of names and notes: zh, or anything else for English (LUMEN_LANG does the same)')
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list').set_defaults(fn=cmd_list)
    q = sub.add_parser('schema')
    q.add_argument('id', nargs='?')
    q.set_defaults(fn=cmd_schema)
    q = sub.add_parser('run')
    q.add_argument('id')
    q.add_argument('action')
    q.add_argument('--args', default='{}')
    q.add_argument('--args-file')
    q.add_argument('--out')
    q.set_defaults(fn=cmd_run)
    q = sub.add_parser('check')
    q.add_argument('id', nargs='?')
    q.add_argument('--keep', action='store_true')
    q.set_defaults(fn=cmd_check)
    q = sub.add_parser('try')
    q.add_argument('file')
    q.add_argument('--out')
    q.set_defaults(fn=cmd_try)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    args = parser().parse_args(argv)
    if getattr(args, 'args_file', None):
        args.args = Path(args.args_file).read_text(encoding='utf-8')
    try:
        answer = args.fn(args)
    except kit.Stop as e:
        answer = {'ok': False, 'error': str(e)}
    except Exception as e:  # noqa: BLE001 (whatever else goes wrong still answers in JSON, so the window can say it)
        answer = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
    say(answer)
    return 0 if answer.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
