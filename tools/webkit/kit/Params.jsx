/* The numbers and words at the top of a script (WIDTH = 70  # 宽度 [20..200]), as fields: changing one changes that line and nothing else.
   Python and JavaScript both: NAME = 5  # words, const NAME = 5  // words. [a..b] in the words gives a slider. */
import { Words } from './Form.jsx';

const LINE = /^((?:const |let |var )?)([A-Z][A-Z0-9_]*)(\s*=\s*)(-?\d+(?:\.\d+)?|'[^'\n]*'|"[^"\n]*"|True|False|true|false)(;?\s*)((?:#|\/\/).*)?$/;

export function params(text) {
  return text.split('\n').flatMap((raw, line) => {
    const m = raw.match(LINE);
    if (!m) return [];
    const v = m[4], note = (m[6] || '').replace(/^(#|\/\/)\s*/, '');
    const range = note.match(/\[\s*(-?[\d.]+)\s*(?:\.\.|:|到|-)\s*(-?[\d.]+)\s*\]/);
    const kind = /^(True|False|true|false)$/.test(v) ? 'check' : /^['"]#[0-9a-f]{6}['"]$/i.test(v) ? 'color' : /^['"]/.test(v) ? 'text' : 'number';
    return [{ name: m[2], line, kind, value: kind === 'check' ? /^t/i.test(v) : kind === 'text' || kind === 'color' ? v.slice(1, -1) : Number(v), raw: v, label: note.replace(/\s*\[[^\]]*\]\s*/, ' ').trim() || m[2], low: range ? Number(range[1]) : null, high: range ? Number(range[2]) : null }];
  });
}

export function setParam(text, p, value) {
  const lines = text.split('\n'), m = lines[p.line] && lines[p.line].match(LINE);
  if (!m || m[2] !== p.name) return text;
  let v;
  if (p.kind === 'check') v = value ? (/^[TF]/.test(p.raw) ? 'True' : 'true') : (/^[TF]/.test(p.raw) ? 'False' : 'false');
  else if (p.kind === 'text' || p.kind === 'color') v = p.raw[0] + String(value).split(p.raw[0]).join('').replace(/[\\\n]/g, '') + p.raw[0];
  else { if (value === '' || !Number.isFinite(Number(value))) return text; v = String(Number(value)); }
  lines[p.line] = m[1] + m[2] + m[3] + v + m[5] + (m[6] || '');
  return lines.join('\n');
}

function One({ p, text, onChange, unit }) {
  const send = (v) => onChange(setParam(text, p, v));
  return (
    <div className="param"><label className="lbl"><span data-raw>{p.label}</span>
      {p.kind === 'check' ? <span className="tick"><input type="checkbox" checked={p.value} onChange={(e) => send(e.target.checked)} /></span>
        : p.kind === 'color' ? <span className="color-field"><span className="dab" style={{ background: p.value }}><input type="color" value={p.value} aria-label={p.label} onChange={(e) => send(e.target.value)} /></span><Words value={p.value} onChange={(v) => /^#[0-9a-f]{6}$/i.test(v) && send(v)} /></span>
          : p.kind === 'text' ? <Words value={p.value} onChange={send} />
            : <span className="num-field">{p.low !== null && <input type="range" aria-label={p.label} min={p.low} max={p.high} step={(p.high - p.low) <= 5 ? 0.05 : (p.high - p.low) <= 30 ? 0.5 : 1} value={p.value} onChange={(e) => send(e.target.value)} />}
              <Words type="number" step="any" value={p.value} onChange={send} />{unit && <span>{unit}</span>}</span>}
    </label></div>);
}

/* groups: numbers, colours and words under their own headings, when a script has more than one sort */
export function Params({ text, onChange, unit = '' }) {
  const list = params(text);
  if (!list.length) return <p className="hint">这份代码的开头没有能直接调的数字。想在这里调，就在代码最上面写成“宽度 = 数字”那样的一行，名字用大写字母。</p>;
  const sorts = [['数值', list.filter((p) => p.kind === 'number' || p.kind === 'check')], ['颜色', list.filter((p) => p.kind === 'color')], ['文字', list.filter((p) => p.kind === 'text')]].filter(([, l]) => l.length);
  return <>{sorts.map(([name, l]) => <section key={name} className="params">{sorts.length > 1 && <h3 className="params-head">{name}</h3>}
    {l.map((p) => <One key={`${p.name}${p.line}`} p={{ ...p, label: p.label.replace(/^文字：/, '') }} text={text} onChange={onChange} unit={unit} />)}</section>)}</>;
}
