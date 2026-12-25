/* CodeDeck's own body: the slides as pictures on the left, the one being worked on in the middle, its words on the right.
   What is shown is drawn by the same Python that makes the PowerPoint file (api_preview), a moment after each change. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { call } from './kit/bridge.js';
import { Button, Modal, Notes } from './kit/controls.jsx';
import { Icon } from './kit/icons.jsx';
import { Fields } from './kit/Form.jsx';

/* One slide, drawn at 1280 x 720 in its own shadow (its css cannot leak) and scaled to the room it has. */
export function Slide({ html, css, width }) {
  const host = useRef(null);
  useEffect(() => {
    const root = host.current.shadowRoot || host.current.attachShadow({ mode: 'open' });
    root.innerHTML = `<style>${css}</style>${html}`;
  }, [html, css]);
  return <div className="slide-view" style={{ width, height: width * 9 / 16 }}><div ref={host} className="slide-host" style={{ transform: `scale(${width / 1280})` }} /></div>;
}

function useWidth(ref) {
  const [box, setBox] = useState([0, 0]);
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setBox([e.contentRect.width, e.contentRect.height]));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, [ref]);
  return box;
}

export function DeckStudio({ cfg, st, text, edit, size, toCode }) {
  const deck = useMemo(() => { try { const d = JSON.parse(text); return d && typeof d === 'object' && !Array.isArray(d) ? d : null; } catch { return null; } }, [text]);
  const slides = deck && Array.isArray(deck.slides) ? deck.slides : [];
  const [at, setAt] = useState(0);
  const [tab, setTab] = useState('slide');           // the panel: this slide, or the whole deck
  const [view, setView] = useState({ css: '', slides: [], warnings: [] });
  const [adding, setAdding] = useState(null);
  const [drag, setDrag] = useState(-1);
  const past = useRef([]), future = useRef([]), lastText = useRef(text);
  const stage = useRef(null), strip = useRef(null);
  const [sw, sh] = useWidth(stage);
  const now = Math.min(at, Math.max(0, slides.length - 1));
  const slide = slides[now];

  useEffect(() => { // a moment after the last change, draw again
    const t = setTimeout(() => call('preview', { text }).then((r) => r && r.slides && setView(r)), view.slides.length ? 160 : 0);
    return () => clearTimeout(t);
  }, [text, st.where]);
  useEffect(() => { strip.current?.querySelector('.now')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }, [now]);

  const write = useCallback((next) => {
    past.current.push(text); if (past.current.length > 200) past.current.shift();
    future.current = [];
    const t = JSON.stringify(next, null, 1);
    lastText.current = t;
    edit(t);
  }, [text, edit]);
  const undo = () => { const t = past.current.pop(); if (t !== undefined) { future.current.push(text); edit(t); } };
  const redo = () => { const t = future.current.pop(); if (t !== undefined) { past.current.push(text); edit(t); } };
  const order = (next, go) => { write({ ...deck, slides: next }); if (go !== undefined) setAt(Math.max(0, Math.min(next.length - 1, go))); };
  const move = (a, b) => { if (a < 0 || b < 0 || b >= slides.length || a === b) return; const n = [...slides]; n.splice(b, 0, n.splice(a, 1)[0]); order(n, b); };
  const add = async () => { const r = await call('kinds', { text }); setAdding(r || { css: '', kinds: [] }); };
  const insert = (k) => { const n = [...slides]; n.splice(now + 1, 0, JSON.parse(JSON.stringify(k.slide))); order(n, now + 1); setAdding(null); setTab('slide'); };

  useEffect(() => {
    const key = (e) => {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !typing) { e.preventDefault(); e.shiftKey ? redo() : undo(); }
      if (typing || adding) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); setAt(Math.min(slides.length - 1, now + 1)); }
      if (e.key === 'ArrowUp' || e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); setAt(Math.max(0, now - 1)); }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  });

  if (!deck) return <div className="deck-bad"><Icon name="warn" size={20} /><b>这份文件现在读不出来</b><p>代码里有写错的地方（多半是少了或多了逗号、引号）。改好以后，这里会自己回来。</p><Button onClick={toCode}>去看代码</Button></div>;

  const kinds = cfg.form.kinds, spec = slide && kinds[slide.kind || 'points'];
  const pages = view.slides.filter((p) => p.from === now);
  const low = size.h < 560, wide = size.w >= 1000;
  const room = Math.max(200, Math.min(sw - 8, (sh - 8) * 16 / 9));
  const base = st.base || '';
  const panel = (
    <aside className="deck-panel">
      <div className="seg small"><button className={tab === 'slide' ? 'on' : ''} onClick={() => setTab('slide')}>这一页</button><button className={tab === 'deck' ? 'on' : ''} onClick={() => setTab('deck')}>整份</button></div>
      <div className="deck-fields">
        {tab === 'deck' ? <Fields fields={cfg.form.deck} value={deck} base={base} onChange={write} />
          : spec ? <Fields key={now} fields={spec.fields} value={slide} base={base} onChange={(v) => order(slides.map((x, i) => (i === now ? { ...v, kind: slide.kind || 'points' } : x)))} />
            : <p className="hint">还没有页面，点“加一页”。</p>}
      </div>
    </aside>
  );
  return (
    <div className={`deck${wide ? '' : ' slim'}${low ? ' low' : ''}`}>
      <nav className="deck-strip" ref={strip}>
        {slides.map((s, i) => {
          const p = view.slides.find((x) => x.from === i);
          return (
            <div key={i} className={`thumb${i === now ? ' now' : ''}${drag === i ? ' drag' : ''}`} draggable onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', ''); setDrag(i); }}
              onDragEnd={() => setDrag(-1)} onDragOver={(e) => { if (drag >= 0) e.preventDefault(); }} onDrop={(e) => { e.preventDefault(); move(drag, i); setDrag(-1); }} onClick={() => { setAt(i); setTab('slide'); }}>
              <span className="no">{i + 1}</span>
              <div className="frame">{p ? <Slide html={p.html} css={view.css} width={148} /> : <div style={{ width: 148, height: 83 }} />}
                <span className="acts">
                  <button title="再来一页一样的" onClick={(e) => { e.stopPropagation(); const n = [...slides]; n.splice(i + 1, 0, JSON.parse(JSON.stringify(s))); order(n, i + 1); }}><Icon name="copy" size={13} /></button>
                  <button title="删掉这一页（可以撤销）" onClick={(e) => { e.stopPropagation(); order(slides.filter((_x, n) => n !== i), Math.max(0, i <= now ? now - 1 : now)); }}><Icon name="trash" size={13} /></button>
                </span></div>
            </div>);
        })}
        <button className="thumb-add" onClick={add}><Icon name="plus" size={15} />加一页</button>
      </nav>
      <section className="deck-stage">
        <div className="deck-top">
          <Button kind="icon" icon="undo" tip="撤销 · Ctrl+Z" disabled={!past.current.length} onClick={undo} /><Button kind="icon" icon="redo" tip="重做 · Ctrl+Shift+Z" disabled={!future.current.length} onClick={redo} />
          <span className="faint">{slides.length ? `第 ${now + 1} 页，共 ${slides.length} 页` : ''}{pages.length > 1 ? ` · 表格太长，会排成 ${pages.length} 页` : ''}</span>
          {spec && <span className="chip">{spec.label}</span>}
        </div>
        <div className="deck-view" ref={stage}>{pages[0] ? <div className="sheet"><Slide html={pages[0].html} css={view.css} width={room} /></div> : slides.length ? null : <Button kind="primary" icon="plus" onClick={add}>加一页</Button>}</div>
        {(pages[0]?.warnings || []).length > 0 && <div className="deck-warn"><Icon name="warn" size={14} /><span>{pages[0].warnings.join('；')}</span></div>}
        {(st.notes || []).length > 0 && !low && <div className="deck-notes"><Notes items={st.notes} /></div>}
      </section>
      {panel}
      {adding && <Modal title="加一页" sub="选一种版式，加在当前这一页后面。" width={860} onClose={() => setAdding(null)}>
        <div className="kinds">{adding.kinds.map((k) => <button key={k.kind} onClick={() => insert(k)}><Slide html={k.html} css={adding.css} width={182} /><b>{k.label}</b></button>)}</div>
      </Modal>}
    </div>
  );
}
