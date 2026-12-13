"""插件市场 (codedoctor/market.py): the list is read from a static index.json, a plugin is installed only after its sha256
matches and only by install() (the user's 装上), it shows as from the market, a newer version is offered and never applied by
itself, removing it keeps the file, and the team is told which plugins the user has."""
from __future__ import annotations

import functools
import hashlib
import http.server
import json
from pathlib import Path
import threading

import pytest

from codedoctor import market, user_plugins

PLUGIN = '''from kit import Action, Field, Plugin, done

def go(a, out):
    return done('ok ' + a['text'])

PLUGIN = Plugin('shout', '大声说', '文件', '把字说出来', [Action('go', '说', [Field('text', '字')], go, sample={'text': 'hi'})])
'''


def publish(root: Path, code: str, version: str = '1.0.0', sha: str | None = None, extra: list | None = None) -> None:
    (root / 'plugins' / 'shout').mkdir(parents=True, exist_ok=True)
    (root / 'plugins' / 'shout' / 'plugin.py').write_bytes(code.encode())
    entry = {'id': 'shout', 'name': '大声说', 'description': '把字说出来', 'author': 'Ada', 'version': version, 'permissions': ['read-files'],
             'checks': {'passed': True, 'date': '2026-12-13'}, 'actions': ['说'], 'sample': [{'label': '说', 'lines': ['ok hi']}],
             'files': {'plugin.py': {'path': 'plugins/shout/plugin.py', 'size': len(code.encode()),
                                     'sha256': sha or hashlib.sha256(code.encode()).hexdigest()}}}
    (root / 'index.json').write_text(json.dumps({'format': 1, 'plugins': [entry, *(extra or [])]}, ensure_ascii=False), encoding='utf-8')


@pytest.fixture
def served(tmp_path, monkeypatch):
    site = tmp_path / 'site'
    site.mkdir()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    handler.log_message = lambda *a: None
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv('LUMEN_MARKET_URL', f'http://127.0.0.1:{server.server_address[1]}/')
    monkeypatch.setenv('CODETOOLS_USER_PLUGINS', str(tmp_path / 'plugins'))
    yield site
    server.shutdown()


def test_only_safe_addresses():
    assert market.safe_url('https://lumenagent.duckdns.org/market/')
    assert market.safe_url('http://127.0.0.1:8000/')
    assert not market.safe_url('http://example.com/market/')
    assert not market.safe_url('file:///C:/market/')
    with pytest.raises(market.MarketError):
        market.set_url('http://example.com/')


def test_the_list_skips_entries_that_are_not_safe(served):
    bad = {'id': 'escape', 'name': 'x', 'author': 'x', 'version': '1.0.0', 'permissions': [],
           'files': {'plugin.py': {'path': '../../secret.py', 'sha256': 'a' * 64}}}
    odd = {'id': 'odd', 'name': 'x', 'author': 'x', 'version': '1.0', 'permissions': ['everything'],
           'files': {'plugin.py': {'path': 'plugins/odd/plugin.py', 'sha256': 'a' * 64}}}
    publish(served, PLUGIN, extra=[bad, odd])
    listing = market.fetch()
    assert [p['id'] for p in listing['plugins']] == ['shout']
    p = listing['plugins'][0]
    assert p['author'] == 'Ada' and p['passed'] and not p['installed'] and not p['update']


def test_a_file_that_does_not_match_its_sha256_is_refused(served):
    publish(served, PLUGIN, sha='0' * 64)
    with pytest.raises(market.MarketError, match='sha256'):
        market.stage('shout')
    assert not list(user_plugins.folder().glob('*.py')) if user_plugins.folder().is_dir() else True


def test_installed_only_by_install_then_updates_are_offered_not_applied(served):
    publish(served, PLUGIN)
    staged = market.stage('shout')
    assert 'PLUGIN' in staged['code'] and not staged['replaces']
    assert user_plugins.installed_file('shout') is None            # seen, not installed
    path = market.install('shout')
    assert path.read_bytes() == PLUGIN.encode()
    assert market.installed()['shout']['version'] == '1.0.0' and market.record_of(path)['author'] == 'Ada'
    newer = PLUGIN.replace('把字说出来', '把字大声说出来')
    publish(served, newer, version='1.1.0')
    listing = market.fetch()
    assert listing['plugins'][0]['update'] and listing['plugins'][0]['installed'] == '1.0.0'
    assert path.read_bytes() == PLUGIN.encode()                      # offered, never applied by itself
    assert market.stage('shout')['replaces']
    market.install('shout')
    assert path.read_bytes() == newer.encode() and market.installed()['shout']['version'] == '1.1.0'
    removed = user_plugins.removed_folder()
    assert len(list(removed.glob('*shout.py'))) == 1 and len(list(removed.glob('*shout.json'))) == 1   # the old one, kept
    user_plugins.remove(str(path))
    assert not path.exists() and 'shout' not in market.installed()


def test_a_plugin_of_the_users_own_with_that_id_is_never_replaced(served):
    publish(served, PLUGIN)
    folder = user_plugins.ensure()
    (folder / 'mine.py').write_text(PLUGIN.replace('大声说', '我自己的'), encoding='utf-8')
    with pytest.raises(market.MarketError, match='id'):
        market.stage('shout')
    assert '我自己的' in (folder / 'mine.py').read_text(encoding='utf-8')


def test_the_team_is_told_which_plugins_the_user_has(served):
    from codedoctor.agents.daemon import own_plugins

    publish(served, PLUGIN)
    market.stage('shout')
    market.install('shout')
    (user_plugins.folder() / 'counter.py').write_text("from kit import Plugin\nPLUGIN = Plugin('counter', '计数', '文件', '数一数', [])\n", encoding='utf-8')
    said = own_plugins()
    assert '- shout: 大声说 - 把字说出来 (from the plugin market, by Ada, v1.0.0)' in said
    assert "- counter: 计数 - 数一数 (the user's own)" in said
    assert 'maker_run tool=codetools action=plugin plugin=<id>' in said


def test_the_page_shows_a_market_plugin_as_such(served):
    from codedoctor.desktop.plugins_view import Listed
    from codedoctor.desktop.web_chat import plugins_json

    publish(served, PLUGIN)
    market.stage('shout')
    path = market.install('shout')
    page = plugins_json(Listed([{'id': 'shout', 'name': '大声说', 'group': '我的插件', 'blurb': 'b', 'mine': True, 'file': str(path)}]), True)
    assert page['mine'][0]['market'] == {'author': 'Ada', 'version': '1.0.0', 'changed': False}
    path.write_text(PLUGIN + '# changed here\n', encoding='utf-8')
    page = plugins_json(Listed([{'id': 'shout', 'name': '大声说', 'group': '我的插件', 'blurb': 'b', 'mine': True, 'file': str(path)}]), True)
    assert page['mine'][0]['market']['changed']


def test_a_screenshot_is_shown_only_when_its_sha256_matches(served):
    png = b'\x89PNG\r\n\x1a\n' + b'0' * 64
    publish(served, PLUGIN)
    (served / 'plugins' / 'shout' / 'screenshot.png').write_bytes(png)
    index = json.loads((served / 'index.json').read_text(encoding='utf-8'))
    index['plugins'][0]['screenshot'] = {'path': 'plugins/shout/screenshot.png', 'sha256': hashlib.sha256(png).hexdigest()}
    (served / 'index.json').write_text(json.dumps(index), encoding='utf-8')
    assert market.fetch()['plugins'][0]['screenshot'].startswith('data:image/png;base64,')
    index['plugins'][0]['screenshot']['sha256'] = '0' * 64
    (served / 'index.json').write_text(json.dumps(index), encoding='utf-8')
    assert market.fetch()['plugins'][0]['screenshot'] == ''
