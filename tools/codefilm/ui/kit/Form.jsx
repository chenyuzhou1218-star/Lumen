/* Fields for editing what a project file says without seeing the file: words, choices, pictures, lists of things, small tables, a chart's numbers.
   `fields` comes from Python (the tool's editor.py): {key: 'left.title', label, kind, ...}; `value` is the object the keys look into. */
import { useEffect, useRef, useState } from 'react';
import { call } from './bridge.js';
import { Button, Select } from './controls.jsx';
import { Icon } from './icons.jsx';

export const get = (o, path) => path.split('.').reduce((a, k) => (a == null ? undefined : a[k]), o);

const nothing = (v) => v === '' || v === undefined || v === null || v === false || (Array.isArray(v) && !v.length) || (typeof v === 'object' && v && !Array.isArray(v) && !Object.keys(v).length);

/* A copy with the value in its place; an empty value is taken out, so the file stays short. */
export function put(o, path, v) {
  const [k, ...rest] = path.split('.');
  const next = { ...(o && typeof o === 'object' ? o : {}) };
  const inner = rest.length ? put(next[k], rest.join('.'), v) : v;
  if (nothing(inner)) delete next[k]; else next[k] = inner;
  return next;
}

/* Words: kept here while they are typed (a Chinese input method must not be interrupted), handed on a moment later. */
export function Words({ value, onChange, area, placeholder, className = '', rows, onKeyDown, onPaste, innerRef, list, type = 'text', ...rest }) {
  const [v, setV] = useState(value ?? '');
  const own = useRef(null), box = innerRef || own, busy = useRef(false), timer = useRef(0), last = useRef(value ?? '');
  useEffect(() => { if (!busy.current && value !== last.current) { last.current = value ?? ''; setV(value ?? ''); } }, [value]);
  const tell = (x) => { clearTimeout(timer.current); if (x !== last.current) { last.current = x; onChange(x); } };
  const change = (x) => { setV(x); clearTimeout(timer.current); if (!busy.current) timer.current = setTimeout(() => tell(x), 220); };
  useEffect(() => { if (area && box.current) { box.current.style.height = '0'; box.current.style.height = `${Math.min(260, box.current.scrollHeight + 2)}px`; } });
  const Tag = area ? 'textarea' : 'input';
  return <Tag ref={box} className={`${area ? 'area' : 'input'} ${className}`} value={v} placeholder={placeholder} rows={rows} {...(area ? {} : { type })} data-raw
    onChange={(e) => change(e.target.value)} onBlur={() => tell(v)} onKeyDown={(e) => { if (e.key === 'Enter' && !area) tell(v); onKeyDown && onKeyDown(e); }} onPaste={onPaste}
    onCompositionStart={() => { busy.current = true; }} onCompositionEnd={(e) => { busy.current = false; change(e.target.value); }} {...rest} />;
}

export function Picture({ value, onChange, base, small }) {
  const src = value ? (/^(https?:|file:|data:)/.test(value) ? value : `${base}/${String(value).split('\\').join('/').split('/').map(encodeURIComponent).join('/')}`) : '';
  const pick = () => call('pick', { what: 'image' }).then((r) => r && r.path && onChange(r.path));
  return (
    <div className={`pic-field${small ? ' small' : ''}`}>
      <button type="button" className="pic-box" onClick={pick} title={value ? '换一张' : '选一张图片'}>{src ? <img src={src} alt="" draggable={false} /> : <Icon name="image" size={small ? 15 : 18} />}</button>
      {!small && <div className="pic-say">{value ? <span data-raw>{String(value).split(/[\\/]/).pop()}</span> : <span className="faint">还没有图片</span>}
        <div className="row"><Button small onClick={pick}>{value ? '换一张' : '选图片'}</Button>{value && <Button small kind="ghost" onClick={() => onChange('')}>去掉</Button>}</div></div>}
      {small && value && <button type="button" className="x" title="去掉" onClick={() => onChange('')}><Icon name="close" size={11} /></button>}
    </div>
  );
}

/* A film or a recording: its name, and a button. */
export function File({ value, onChange, what }) {
  const pick = () => call('pick', { what }).then((r) => r && r.path && onChange(r.path));
  return <div className="row file-field">{value && <span className="file-name" data-raw title={value}>{String(value).split(/[\\/]/).pop()}</span>}
    <Button small icon="folder" onClick={pick}>{value ? '换一个' : '选文件'}</Button>{value && <Button small kind="ghost" onClick={() => onChange('')}>去掉</Button>}</div>;
}

const cellsOf = (item, cols) => cols.map((c, i) => {
  const v = item && typeof item === 'object' ? item[c.key] ?? (c.also ? item[c.also] : undefined) : i === 0 ? item : '';
  return Array.isArray(v) ? v.map((x) => (typeof x === 'object' ? x.text : x)).join('；') : v ?? '';
});
const itemOf = (cells, cols, plain) => {
  if (plain && cells.slice(1).every((c) => !c)) return cells[0];
  const o = {};
  cols.forEach((c, i) => { if (cells[i]) o[c.key] = c.kind === 'list' ? cells[i].split(/[；;\n]/).map((x) => x.trim()).filter(Boolean) : cells[i]; });
  return o;
};

/* A list of like things (points, steps, people): each a small card of lines. Enter adds one, pasting several lines fills several. */
export function Rows({ value, onChange, field, base }) {
  const { cols, plain, max = 99, add = '加一条' } = field;
  const rows = (Array.isArray(value) ? value : value ? [value] : []).map((x) => cellsOf(x, cols));
  const [drag, setDrag] = useState(-1);
  const box = useRef(null);
  const send = (next) => onChange(next.map((c) => itemOf(c, cols, plain)));
  const focus = (i, k = 0) => setTimeout(() => box.current?.querySelector(`[data-cell="${i}-${k}"]`)?.focus(), 30);
  const edit = (i, k, v) => { const next = rows.map((r) => [...r]); while (next.length <= i) next.push(cols.map(() => '')); next[i][k] = v; send(next); };
  const insert = (i) => { if (rows.length >= max) return; const next = rows.map((r) => [...r]); next.splice(i, 0, cols.map((_c, k) => (k ? '' : field.blank || '…'))); send(next); focus(i); };
  const move = (a, b) => { if (b < 0 || b >= rows.length || a === b) return; const next = [...rows]; next.splice(b, 0, next.splice(a, 1)[0]); send(next); };
  const paste = (e, i, k) => {
    const t = e.clipboardData.getData('text');
    if (!/[\n\t]/.test(t.trim())) return;
    e.preventDefault();
    const next = rows.map((r) => [...r]);
    t.trim().split(/\r?\n/).filter((x) => x.trim()).slice(0, max - i).forEach((line, n) => { while (next.length <= i + n) next.push(cols.map(() => '')); line.split('\t').forEach((v, m) => { if (k + m < cols.length) next[i + n][k + m] = v.trim().replace(/^[-•*·]\s+|^\d+[.、)]\s*/, ''); }); });
    send(next);
  };
  return (
    <div className="rows" ref={box}>
      {rows.map((r, i) => (
        <div key={i} className={`one${drag === i ? ' drag' : ''}`} onDragOver={(e) => { if (drag >= 0) e.preventDefault(); }} onDrop={(e) => { e.preventDefault(); move(drag, i); setDrag(-1); }}>
          <span className="hold" draggable title="拖动换顺序" onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', ''); setDrag(i); }} onDragEnd={() => setDrag(-1)}>{i + 1}</span>
          <div className="lines">
            {cols.map((c, k) => c.kind === 'picture' ? <Picture key={c.key} small base={base} value={r[k]} onChange={(v) => edit(i, k, v)} />
              : <Words key={c.key} area={!c.short} rows={1} className={k ? 'sub' : 'main'} value={r[k]} placeholder={c.label} data-cell={`${i}-${k}`} onChange={(v) => edit(i, k, v)} onPaste={(e) => paste(e, i, k)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.blur(); setTimeout(() => insert(i + 1), 10); }
                  if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) { e.preventDefault(); const to = i + (e.key === 'ArrowUp' ? -1 : 1); move(i, to); focus(to, k); }
                }} />)}
          </div>
          <button type="button" className="x" title="删掉这一条" onClick={() => send(rows.filter((_r, n) => n !== i))}><Icon name="close" size={12} /></button>
        </div>
      ))}
      {rows.length < max && <button type="button" className="addrow" onClick={() => insert(rows.length)}><Icon name="plus" size={13} />{add}</button>}
    </div>
  );
}

/* A small table; cells copied in Excel or WPS paste straight in. */
export function Grid({ value, onChange, corner = '', fixedHead }) {
  const cols = Math.max(2, ...(value || []).map((r) => r.length));
  const rows = (value && value.length ? value : [['', ''], ['', '']]).map((r) => [...r, ...Array(cols - r.length).fill('')].map((c) => (c ?? '') + ''));
  const send = (r) => onChange(r);
  const set = (i, k, v) => send(rows.map((r, n) => (n === i ? r.map((c, m) => (m === k ? v : c)) : r)));
  const paste = (e, i, k) => {
    const t = e.clipboardData.getData('text').replace(/\r/g, '').replace(/\n$/, '');
    if (!/[\n\t]/.test(t)) return;
    e.preventDefault();
    const next = rows.map((r) => [...r]);
    t.split('\n').forEach((line, n) => line.split('\t').forEach((v, m) => { while (next.length <= i + n) next.push(Array(next[0].length).fill('')); while (next[0].length <= k + m) next.forEach((r) => r.push('')); next[i + n][k + m] = v.trim(); }));
    send(next);
  };
  return (
    <div className="grid-field">
      <div className="grid-scroll"><table><tbody>
        {rows.map((r, i) => <tr key={i}>
          {r.map((c, k) => <td key={k} className={i === 0 ? 'head' : ''}>
            {i === 0 && k === 0 && corner ? <span className="corner">{corner}</span> : <Words value={c} onChange={(v) => set(i, k, v)} onPaste={(e) => paste(e, i, k)} />}
            {i === 0 && k > 0 && cols > 2 && <button type="button" className="x" title="删掉这一列" onClick={() => send(rows.map((q) => q.filter((_c, m) => m !== k)))}><Icon name="close" size={10} /></button>}
          </td>)}
          <td className="end">{i > 0 && rows.length > 2 && <button type="button" className="x" title="删掉这一行" onClick={() => send(rows.filter((_r, n) => n !== i))}><Icon name="close" size={10} /></button>}</td>
        </tr>)}
      </tbody></table></div>
      <div className="row"><button type="button" className="addrow" onClick={() => send([...rows, Array(cols).fill('')])}><Icon name="plus" size={13} />加一行</button>
        {!fixedHead && <button type="button" className="addrow" onClick={() => send(rows.map((r) => [...r, '']))}><Icon name="plus" size={13} />加一列</button>}</div>
      <p className="hint">从 Excel 或 WPS 复制一块，点进格子粘贴就行。</p>
    </div>
  );
}

const num = (s) => { const t = String(s).replace(/[,，\s¥￥$%％]/g, ''); return t === '' ? null : Number.isFinite(Number(t)) ? Number(t) : s; };

function Chart({ value, onChange, field }) {
  const c = value || {};
  const many = c.values && !Array.isArray(c.values);
  const names = many ? Object.keys(c.values) : ['数值'];
  const one = field.types.find((t) => t.value === (c.type || 'bar'))?.one;
  const cells = [['', ...names], ...(c.labels || []).map((l, i) => [l, ...names.map((n) => (many ? c.values[n] : c.values || [])[i] ?? '')])];
  const back = (g) => {
    const rows = g.slice(1), heads = g[0].slice(1);
    const values = heads.length === 1 && (!heads[0] || heads[0] === '数值') ? rows.map((r) => num(r[1])) : Object.fromEntries(heads.map((h, k) => [h || `第 ${k + 1} 组`, rows.map((r) => num(r[k + 1]))]));
    onChange({ ...c, type: c.type || 'bar', labels: rows.map((r) => r[0]), values });
  };
  return (
    <div className="stack">
      <Select value={c.type || 'bar'} options={field.types} onChange={(t) => onChange({ ...c, type: t })} />
      <Grid value={cells} onChange={back} corner="名称" fixedHead={one} />
      <div className="pair"><label className="lbl">单位<Words value={c.unit || ''} placeholder="万元、%、人…" onChange={(v) => onChange(put(c, 'unit', v))} /></label>
        <label className="lbl">突出哪一个<Words value={Array.isArray(c.highlight) ? c.highlight.join('；') : c.highlight || ''} placeholder="写它的名称" onChange={(v) => onChange(put(c, 'highlight', /[；;]/.test(v) ? v.split(/[；;]/).map((x) => x.trim()).filter(Boolean) : v))} /></label></div>
    </div>
  );
}

function Swatches({ value, options, onChange }) {
  return <div className="swatches">{options.map((o) => (
    <button type="button" key={o.value} className={value === o.value ? 'on' : ''} onClick={() => onChange(o.value)} title={o.label}>
      <span className="chips" style={{ background: o.colors[0] }}>{o.colors.slice(1).map((c, i) => <i key={i} style={{ background: c }} />)}</span><small>{o.label}</small>
    </button>))}</div>;
}

export function Field({ field: f, value, onChange, base }) {
  const v = get(value, f.key);
  const send = (x) => onChange(put(value, f.key, x));
  const kind = f.kind || 'text';
  if (kind === 'check' && f.invert_in) { // voice.on: on unless the file says false
    const inner = get(value, f.invert_in) || {}, k = f.key.split('.').pop();
    return <label className="tick"><input type="checkbox" checked={inner[k] !== false} onChange={(e) => onChange({ ...value, [f.invert_in]: { ...inner, [k]: e.target.checked } })} /><span>{f.label}</span></label>;
  }
  if (kind === 'check') return <label className="tick"><input type="checkbox" checked={f.invert ? v !== false : !!v} onChange={(e) => onChange(f.invert ? (e.target.checked ? put(value, f.key, '') : { ...value, [f.key]: false }) : put(value, f.key, e.target.checked))} /><span>{f.label}</span></label>;
  let body;
  if (kind === 'area') body = <Words area rows={2} value={v ?? ''} placeholder={f.placeholder} onChange={send} />;
  else if (kind === 'choice') body = f.options.length <= 4 && f.options.every((o) => o.label.length <= 5)
    ? <div className="seg small">{f.options.map((o) => <button type="button" key={o.value} className={(v ?? f.first ?? '') === o.value ? 'on' : ''} onClick={() => send(o.value)}>{o.label}</button>)}</div>
    : <Select value={v ?? f.first ?? ''} options={f.options} onChange={send} />;
  else if (kind === 'swatch') body = <Swatches value={v ?? f.first} options={f.options} onChange={send} />;
  else if (kind === 'color') body = <div className="color-field"><label className="dab" style={{ background: v || f.first }}><input type="color" value={v || f.first || '#000000'} onChange={(e) => send(e.target.value)} /></label>
    <Words value={v || ''} placeholder={f.placeholder || '跟着主题'} onChange={send} />{v && <Button small kind="ghost" onClick={() => send('')}>还原</Button>}</div>;
  else if (kind === 'picture') body = <Picture value={v} base={base} onChange={send} />;
  else if (kind === 'file') body = <File value={v} what={f.what} onChange={send} />;
  else if (kind === 'rows') body = <Rows value={v} field={f} base={base} onChange={send} />;
  else if (kind === 'grid') body = <Grid value={v} onChange={(g) => send(g)} />;
  else if (kind === 'chart') body = <Chart value={v} field={f} onChange={send} />;
  else if (kind === 'number') body = <div className="num-field"><Words type="number" step={f.step || 'any'} min={f.low} max={f.high} value={v ?? ''} placeholder={f.placeholder} onChange={(x) => send(x === '' ? '' : Number(x))} />{f.unit && <span>{f.unit}</span>}</div>;
  else body = <Words value={v ?? ''} placeholder={f.placeholder} onChange={send} />;
  const Tag = ['rows', 'grid', 'chart', 'picture', 'file', 'swatch', 'color', 'choice'].includes(kind) ? 'div' : 'label';
  return <Tag className={`lbl${f.half ? ' half' : ''}`}><span>{f.label}</span>{body}{f.hint && <p className="hint">{f.hint}</p>}</Tag>;
}

export function Fields({ fields, value, onChange, base }) {
  return <div className="fields">{fields.map((f) => <Field key={f.key} field={f} value={value} onChange={onChange} base={base} />)}</div>;
}
