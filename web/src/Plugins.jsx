import { useEffect, useMemo, useRef, useState } from 'react';
import { Icon } from './icons.jsx';
import { t } from './i18n.js';

/* 插件: every tool beside Lumen on one page, the big ones first, then CodeTools' small plugins by group. A click opens
   it; a word in the box finds it. The list and the drawings come from Python (web_chat.plugins_json), so a plugin added
   to CodeTools appears here without anything changing in this file.

   我的插件 (自制插件, codedoctor/user_plugins.py): the user's own plugins come first. 自制插件 asks the team for one in a
   sentence; what the team has tried waits here with its sample's result until the user presses 装上 (the only way one joins
   the list). Each of theirs can be changed (改一下) or removed (删掉: moved into .removed, not deleted); one written by hand
   goes into the plugin folder, and a file that does not load is said here in words. */

function Glyph({ svg, size = 16, stroke = 1.5 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={stroke} strokeLinecap="round"
      strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: svg || '' }} />
  );
}

function Card({ name, about, mark, big, glyphs, onOpen }) {
  return (
    <button className={`pcard${big ? ' big' : ''}`} onClick={onOpen} title={about}>
      <span className="pmark"><Glyph svg={glyphs[mark]} size={16} /></span>
      <span className="pname">{name}</span>
      <Icon name="chevRight" size={14} className="pgo" />
      <span className="pabout">{about}</span>
    </button>
  );
}

/* 自制插件 / 改一下: a sentence for the team. */
function MakeBox({ api, change, onClose }) {
  const [words, setWords] = useState('');
  const [why, setWhy] = useState('');
  const [busy, setBusy] = useState(false);
  const area = useRef(null);
  useEffect(() => { area.current && area.current.focus(); }, [change]);
  const go = async () => {
    if (!words.trim() || busy) return;
    setBusy(true);
    setWhy('');
    const res = change ? await api.pluginChange(change.file, words) : await api.pluginMake(words);
    setBusy(false);
    if (res && res.ok) onClose();
    else setWhy((res && res.why) || t('没有发出去。'));
  };
  return (
    <div className="pmake">
      <div className="pmake-head">
        <strong>{change ? t('改一下 {0}', change.name) : t('自制插件')}</strong>
        <button className="pmake-x" onClick={onClose} aria-label={t('取消')} title={t('取消')}><Icon name="close" size={13} /></button>
      </div>
      <textarea ref={area} value={words} rows={3} spellCheck={false} onChange={(e) => setWords(e.target.value)}
        placeholder={change ? t('要怎么改？') : t('用一句话说你要的小工具，比如：把文件夹里的图片按拍摄日期改名')}
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) go(); if (e.key === 'Escape') onClose(); }} />
      <p className="pmake-note">{t('团队会把它写成插件，先在样例上跑一遍，结果放在这里给你看。你点“装上”，它才会进列表。')}</p>
      {why && <p className="pmake-why">{why}</p>}
      <div className="pmake-row">
        {!change && <button className="btn small ghost" onClick={() => api.pluginFolder()}><Icon name="folder" size={14} />{t('自己写：打开插件文件夹')}</button>}
        <span className="grow" />
        <button className="btn small primary" disabled={!words.trim() || busy} onClick={go}>{busy ? t('正在交给团队……') : t('交给团队做')}</button>
      </div>
    </div>
  );
}

/* What the team tried, waiting for the user's 装上: the plugin, and what it did with its sample. */
function Waiting({ w, api, onDone }) {
  const [busy, setBusy] = useState(false);
  const [why, setWhy] = useState('');
  const act = async (install) => {
    setBusy(true);
    const res = install ? await api.pluginInstall(w.id) : await api.pluginDiscard(w.id);
    setBusy(false);
    if (res && res.ok === false && res.why) setWhy(res.why);
    else onDone();
  };
  return (
    <div className="pwait">
      <div className="pwait-head">
        <span className="pmark"><Icon name="plug" size={16} /></span>
        <div className="pwait-name">
          <strong>{w.name}</strong>
          <span>{w.about}</span>
        </div>
        <span className="pwait-chip">{w.replaces ? t('等你确认 · 替换已装的') : t('等你确认')}</span>
      </div>
      {w.changes && <p className="pwait-note"><Icon name="warn" size={13} />{t('它会改动文件：每次运行前都会先问你。')}</p>}
      <div className="pwait-result">
        <h4>{t('在样例上跑出来的结果')}</h4>
        {(w.results || []).map((r, i) => (
          <div key={i} className="pwait-run">
            <b>{r.action}</b>
            {(r.lines || []).map((l, j) => <p key={j}>{l}</p>)}
            {(r.warnings || []).map((l, j) => <p key={`w${j}`} className="warn">{l}</p>)}
            {r.table && r.table.length > 0 && (
              <table><tbody>{r.table.map((row, j) => <tr key={j}>{row.map((c, k) => (j === 0 ? <th key={k}>{String(c)}</th> : <td key={k}>{String(c)}</td>))}</tr>)}</tbody></table>
            )}
            {r.files && r.files.length > 0 && <p className="files">{t('做出的文件：')}{r.files.join(' · ')}</p>}
            {r.pictures && r.pictures.length > 0 && <div className="pics">{r.pictures.map((src, j) => <img key={j} src={src} alt="" />)}</div>}
          </div>
        ))}
      </div>
      {why && <p className="pmake-why">{why}</p>}
      <div className="pmake-row">
        <span className="grow" />
        <button className="btn small ghost" disabled={busy} onClick={() => act(false)}>{t('不要')}</button>
        <button className="btn small primary" disabled={busy} onClick={() => act(true)}><Icon name="check" size={14} />{t('装上')}</button>
      </div>
    </div>
  );
}

/* One of the user's own plugins: a card like the others, and a menu for 改一下 / 删掉. */
function MineCard({ p, api, onChange, onGone }) {
  const [menu, setMenu] = useState(false);
  const [sure, setSure] = useState(false);
  const [why, setWhy] = useState('');
  useEffect(() => {
    if (!menu) return undefined;
    const close = () => { setMenu(false); setSure(false); };
    const later = setTimeout(() => document.addEventListener('click', close), 0);
    return () => { clearTimeout(later); document.removeEventListener('click', close); };
  }, [menu]);
  const remove = async (e) => {
    e.stopPropagation();
    const res = await api.pluginRemove(p.file);
    if (res && res.ok) onGone();
    else setWhy((res && res.why) || '');
  };
  return (
    <div className="pmine">
      <button className="pcard" onClick={() => api.openPlugin('codetools', p.id)} title={p.file}>
        <span className="pmark mine"><Icon name="plug" size={16} /></span>
        <span className="pname">{p.name}</span>
        <Icon name="chevRight" size={14} className="pgo" />
        <span className="pabout">{p.about}</span>
      </button>
      <button className="pmine-more" aria-label={t('更多')} title={t('更多')} onClick={(e) => { e.stopPropagation(); setMenu(!menu); setSure(false); }}><Icon name="more" size={15} /></button>
      {menu && (
        <div className="pmine-menu" onClick={(e) => e.stopPropagation()}>
          {!sure ? (
            <>
              <button onClick={() => { setMenu(false); onChange(p); }}><Icon name="edit" size={14} />{t('改一下')}</button>
              <button onClick={() => { setMenu(false); api.pluginFolder(); }}><Icon name="folder" size={14} />{t('打开插件文件夹')}</button>
              <button className="danger" onClick={() => setSure(true)}><Icon name="archive" size={14} />{t('删掉')}</button>
            </>
          ) : (
            <div className="pmine-sure">
              <p>{t('删掉 {0}？文件会移到插件文件夹的 .removed 里，想要时可以拿回来。', p.name)}</p>
              {why && <p className="pmake-why">{why}</p>}
              <div className="pmake-row">
                <span className="grow" />
                <button className="btn small ghost" onClick={() => setSure(false)}>{t('取消')}</button>
                <button className="btn small primary danger" onClick={remove}>{t('删掉')}</button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function Plugins({ api }) {
  const [data, setData] = useState(null);
  const [needle, setNeedle] = useState('');
  const [making, setMaking] = useState(null); // null: closed; {}: 自制插件; a plugin: 改一下
  const box = useRef(null);
  const again = () => api.plugins().then((d) => d && setData(d));
  useEffect(() => {
    let alive = true;
    api.plugins().then((d) => alive && setData(d));
    const off = api.on('plugins_ready', (d) => alive && setData(d));
    return () => { alive = false; off(); };
  }, [api]);
  useEffect(() => {
    const key = (e) => {
      if (e.key === '/' && document.activeElement !== box.current) { e.preventDefault(); box.current && box.current.focus(); }
    };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, []);
  const q = needle.trim().toLowerCase();
  const has = (...words) => !q || words.join(' ').toLowerCase().includes(q);
  const sections = useMemo(() => {
    if (!data) return [];
    const out = [];
    const big = data.big.filter((b) => has(b.key, b.name, b.about));
    if (big.length) out.push({ title: t('大工具'), glyph: 'codepage', big: true, items: big.map((b) => ({ id: b.key, name: b.name, about: b.about, mark: b.key, open: () => api.openPlugin(b.key, '') })) });
    for (const g of data.groups) {
      const items = g.items.filter((p) => has(p.id, p.name, p.about));
      if (items.length) out.push({ title: g.name, glyph: g.glyph, big: false, items: items.map((p) => ({ ...p, mark: g.glyph, open: () => api.openPlugin('codetools', p.id) })) });
    }
    return out;
  }, [data, q]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return <div className="page"><div className="page-inner"><h1 className="page-title">{t('插件')}</h1></div></div>;
  const mine = (data.mine || []).filter((p) => has(p.id, p.name, p.about));
  const waiting = data.waiting || [];
  const broken = data.broken || [];
  const total = data.big.length + (data.mine || []).length + data.groups.reduce((n, g) => n + g.items.length, 0);
  const shown = mine.length + sections.reduce((n, s) => n + s.items.length, 0);
  return (
    <div className="page">
      <div className="page-inner wide">
        <header className="page-head">
          <h1 className="page-title">{t('插件')}</h1>
          <span className="count-chip">{q ? `${shown} / ${total}` : total}</span>
          <span className="grow" />
          <button className="btn small" onClick={() => setMaking({})}><Icon name="plus" size={14} />{t('自制插件')}</button>
        </header>
        <p className="page-sub">{t('Lumen 旁边的每一个工具。点开就能用，聊天里也可以用 @ 叫它们来。')}</p>
        <label className="searchbox">
          <Icon name="search" size={15} />
          <input ref={box} value={needle} onChange={(e) => setNeedle(e.target.value)} placeholder={t('找一个插件')} spellCheck={false}
            onKeyDown={(e) => { if (e.key === 'Escape') setNeedle(''); }} />
          {needle && <button onClick={() => setNeedle('')} aria-label={t('清空')} title={t('清空')}><Icon name="close" size={13} /></button>}
        </label>
        {(making || waiting.length > 0 || mine.length > 0 || broken.length > 0 || (!q && data.done)) && (
          <section className="psection">
            <h3 className="mine-head"><Icon name="plug" size={14} /><span>{t('我的插件')}</span><em>{(data.mine || []).length}</em>
              <span className="plink-group">
                <button className="plink" onClick={() => { api.pluginsReload(); setData({ ...data, done: false }); }} title={t('放进文件夹的插件，点这里重新读一遍')}><Icon name="refresh" size={13} />{t('再读一遍')}</button>
                <button className="plink" onClick={() => api.pluginFolder()}><Icon name="folder" size={13} />{t('插件文件夹')}</button>
              </span>
            </h3>
            {making && <MakeBox api={api} change={making.file ? making : null} onClose={() => setMaking(null)} />}
            {waiting.map((w) => <Waiting key={w.id} w={w} api={api} onDone={again} />)}
            {broken.map((b) => <p key={b.file} className="pbroken"><Icon name="warn" size={13} /><span>{t('{0} 没有载入：{1}', b.file, b.why)}</span></p>)}
            {mine.length > 0 && (
              <div className="pgrid">
                {mine.map((p) => <MineCard key={p.id} p={p} api={api} onChange={(x) => setMaking(x)} onGone={again} />)}
              </div>
            )}
            {!making && !waiting.length && !mine.length && !broken.length && (
              <p className="pmine-empty">{t('还没有你自己的插件。点“自制插件”，用一句话说你要什么，团队来写；会写代码的话，也可以照着插件文件夹里的 _template.py 自己写一个。')}</p>
            )}
          </section>
        )}
        {sections.map((s) => (
          <section key={s.title} className="psection">
            <h3><Glyph svg={data.glyphs[s.glyph]} size={14} stroke={1.4} /><span>{s.title}</span><em>{s.items.length}</em></h3>
            <div className="pgrid">
              {s.items.map((p) => <Card key={p.id} name={p.name} about={p.about} mark={p.mark} big={s.big} glyphs={data.glyphs} onOpen={p.open} />)}
            </div>
          </section>
        ))}
        {!data.done && <p className="loading-line"><span className="spin" />{t('正在列出小插件……')}</p>}
        {data.done && shown === 0 && <p className="empty-page">{q ? t('没有找到。换个词试试。') : t('还没有装插件。')}</p>}
      </div>
    </div>
  );
}
