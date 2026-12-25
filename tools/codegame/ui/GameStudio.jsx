/* CodeGame's own body: what the game is called and how it plays on the left, the game itself on the right, played where it stands. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { call } from './kit/bridge.js';
import { Button, Card, Empty, Notes, Split } from './kit/controls.jsx';
import { Fields } from './kit/Form.jsx';
import { Params } from './kit/Params.jsx';

const LANGS = [['zh', '中文'], ['en', 'English'], ['es', 'Español'], ['fr', 'Français'], ['de', 'Deutsch'], ['it', 'Italiano'], ['pt', 'Português']];
const ABOUT = [
  { key: 'title', label: '名字' },
  { key: 'about', label: '一句话玩法', kind: 'area', placeholder: '写在开始页上，告诉玩家要做什么' },
  { key: 'lang', label: '按钮的语言', kind: 'choice', first: 'zh', options: LANGS.map(([value, label]) => ({ value, label })) },
  { key: 'author', label: '作者', placeholder: '可以不填' },
];

function Phone({ url, name }) {
  return <div className="game-phone"><iframe key={url} src={url} title={name} allow="autoplay; fullscreen; gamepad" /></div>;
}

export function GameStudio({ st, text, edit, size }) {
  const [set, setSet] = useState(null), [page, setPage] = useState({ url: '', error: '' }), [phone, setPhone] = useState(false), [busy, setBusy] = useState(false);
  const timer = useRef(0), turn = useRef(0);
  const show = useCallback(async (code) => {
    const mine = ++turn.current;
    setBusy(true);
    const r = await call('preview', code === undefined ? {} : { text: code });
    if (mine !== turn.current) return;
    setBusy(false);
    setPage({ url: r.url || '', error: r.error || '' });
  }, []);
  useEffect(() => { call('settings').then(setSet); show(); return () => clearTimeout(timer.current); }, [st.where, show]);
  const soon = (code) => { clearTimeout(timer.current); timer.current = setTimeout(() => show(code), 700); };
  const change = (t) => { if (t !== text) { edit(t); soon(t); } };
  const settle = (v) => { setSet(v); call('settings', { values: v }); soon(text); };
  const facts = st.notes || [];
  const left = (
    <Card title="游戏" icon="game">
      <div className="game-form">
        {set && <div className="game-about"><Fields fields={ABOUT} value={set} onChange={settle} /></div>}
        <Params text={text} onChange={change} />
        {facts.length > 0 && <div className="game-facts"><Notes items={facts} /></div>}
      </div>
    </Card>);
  const right = (
    <Card title="试玩" icon="play" chip={busy ? '正在更新' : ''} tools={<>
      <Button kind="icon" icon="refresh" tip="从头开始" onClick={() => show(text)} />
      <div className="seg small"><button className={phone ? '' : 'on'} onClick={() => setPhone(false)}>电脑</button><button className={phone ? 'on' : ''} onClick={() => setPhone(true)}>手机</button></div></>}>
      {page.error ? <Empty icon="game" title="这份代码现在跑不起来" hint={page.error} />
        : !page.url ? <Empty icon="game" title="正在准备" hint="" />
          : phone ? <Phone url={`${page.url}#phone`} name={st.project} /> : <iframe key={page.url} className="game-frame" src={page.url} title={st.project} allow="autoplay; fullscreen; gamepad" />}
    </Card>);
  return size.w < 760 ? <div className="game-slim">{right}{left}</div> : <Split name="CodeGame:studio" first={0.3} min={280} minSecond={360}>{left}{right}</Split>;
}
