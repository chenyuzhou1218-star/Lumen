/* CodeFilm's own body: the shots one under another, the chosen one's fields beside them, the film's settings and what came out. */
import { useEffect, useMemo, useState } from 'react';
import { call } from './kit/bridge.js';
import { Button, Card, Empty, Notes, Split } from './kit/controls.jsx';
import { Icon } from './kit/icons.jsx';
import { Fields } from './kit/Form.jsx';

const url = (base, p) => `${base}/${String(p).split('\\').join('/').split('/').map(encodeURIComponent).join('/')}`;

export function FilmStudio({ cfg, st, text, edit, size, toCode }) {
  const film = useMemo(() => { try { const d = JSON.parse(text); return d && typeof d === 'object' && !Array.isArray(d) ? d : null; } catch { return null; } }, [text]);
  const shots = film && Array.isArray(film.shots) ? film.shots : [];
  const [at, setAt] = useState(0), [tab, setTab] = useState('shot'), [drag, setDrag] = useState(-1);
  const now = Math.min(at, Math.max(0, shots.length - 1)), shot = shots[now];
  useEffect(() => { setAt(0); }, [st.where]);
  if (!film) return <Empty icon="warn" title="这份文件现在读不出来" hint="代码里有写错的地方，改好以后这里会自己回来。"><Button onClick={toCode}>去看代码</Button></Empty>;
  const write = (f) => edit(JSON.stringify(f, null, 1));
  const order = (next, go) => { write({ ...film, shots: next }); if (go !== undefined) setAt(Math.max(0, Math.min(next.length - 1, go))); };
  const move = (a, b) => { if (a < 0 || a === b) return; const n = [...shots]; n.splice(b, 0, n.splice(a, 1)[0]); order(n, b); };
  const what = shot ? (shot.picture !== undefined ? 'picture' : shot.video !== undefined ? 'video' : 'scene') : 'scene';
  const swap = (to) => { const { picture, video, scene, trim, ...rest } = shot; void picture; void video; void scene; void trim; order(shots.map((x, i) => (i === now ? { [to]: to === 'scene' ? cfg.form.scenes[0] : '', ...rest } : x))); };
  const add = async (kind) => { const s = kind === 'scene' ? { scene: cfg.form.scenes[0], seconds: 5, move: '推近' } : { [kind]: ((await call('pick', { what: kind === 'picture' ? 'image' : 'video' })) || {}).path || '', seconds: 5, move: '推近' }; if (kind !== 'scene' && !s[kind]) return; const n = [...shots]; n.splice(now + 1, 0, s); order(n, shots.length ? now + 1 : 0); setTab('shot'); };
  const long = shots.reduce((t, s) => t + (Number(s.seconds) || 5) - 0.8, 0) + (film.title ? 2.7 : 0) + (film.end ? 3 : 0.8);
  const board = (st.pictures || []).find((p) => p.name === 'shots');
  const list = (
    <Card title="镜头" icon="film" chip={`${shots.length} 个，约 ${Math.max(0, Math.round(long))} 秒`}>
      <div className="film-list">{shots.map((s, i) => (
        <div key={i} className={`film-shot${i === now && tab === 'shot' ? ' now' : ''}`} draggable onClick={() => { setAt(i); setTab('shot'); }} onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', ''); setDrag(i); }}
          onDragEnd={() => setDrag(-1)} onDragOver={(e) => { if (drag >= 0) e.preventDefault(); }} onDrop={(e) => { e.preventDefault(); move(drag, i); setDrag(-1); }}>
          <span className="film-thumb">{s.picture ? <img src={url(st.base, s.picture)} alt="" draggable={false} /> : <Icon name={s.video !== undefined ? 'play' : s.picture !== undefined ? 'image' : 'cube'} size={16} />}</span>
          <span className="film-words"><b data-raw>{s.say || s.text || (s.scene ? s.scene : String(s.picture || s.video || '').split('/').pop()) || '空镜头'}</b><small>{`${Number(s.seconds) || 5} 秒`}</small></span>
          <button className="x" title="删掉这个镜头" onClick={(e) => { e.stopPropagation(); order(shots.filter((_x, n) => n !== i), i <= now ? now - 1 : now); }}><Icon name="close" size={12} /></button>
        </div>))}
        <div className="film-add"><Button small icon="image" onClick={() => add('picture')}>加图片</Button><Button small icon="play" onClick={() => add('video')}>加视频</Button><Button small icon="cube" onClick={() => add('scene')}>加 3D 场景</Button></div></div>
    </Card>);
  const panel = (
    <Card title={tab === 'film' ? '整部片子' : shot ? `第 ${now + 1} 个镜头` : '镜头'} icon="list" tools={<div className="seg small"><button className={tab === 'shot' ? 'on' : ''} onClick={() => setTab('shot')}>镜头</button><button className={tab === 'film' ? 'on' : ''} onClick={() => setTab('film')}>整部片子</button></div>}>
      <div className="film-form">
        {tab === 'film' ? <Fields fields={cfg.form.film} value={film} base={st.base} onChange={write} />
          : shot ? <><div className="lbl"><span>画面</span><div className="seg small">{[['picture', '我的图片'], ['video', '我的视频'], ['scene', '3D 场景']].map(([k, l]) => <button key={k} className={what === k ? 'on' : ''} onClick={() => k !== what && swap(k)}>{l}</button>)}</div></div>
            <Fields key={`${now}${what}`} fields={[...cfg.form[what], ...cfg.form.shot]} value={shot} base={st.base} onChange={(v) => order(shots.map((x, i) => (i === now ? (v[what] === undefined ? { [what]: '', ...v } : v) : x)))} /></>
            : <Empty icon="film" title="还没有镜头" hint="加几张照片或几段视频，写上字，点“出片”。" />}
      </div>
    </Card>);
  const out = (
    <Card title="成片" icon="eye" tools={(st.opens || []).filter((o) => o.ok).map((o) => <Button key={o.rel} kind="ghost" small icon="open" onClick={() => call('open_rel', { rel: o.rel })}>{o.label}</Button>)}>
      {board ? <div className="picture"><img src={board.url} alt="" draggable={false} /></div> : <Empty icon="film" title="还没有成片" hint="点“出片”，做好以后每个镜头的画面会显示在这里。" />}
      {(st.notes || []).length > 0 && <div className="film-notes"><Notes items={st.notes} /></div>}
    </Card>);
  if (size.w < 860) return <div className="film-slim">{list}{panel}{out}</div>;
  return <Split name="CodeFilm:a" first={0.27} min={220} minSecond={520}>{list}<Split name="CodeFilm:b" first={0.5} min={270} minSecond={240}>{panel}{out}</Split></Split>;
}
