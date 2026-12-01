/* The picture editor: a generated picture opens here from the chat (the user, 2026-12-01: "生成的图片可以点开编辑，画笔、
   选颜色…一定要细节，要支持所有的东西"). Everything happens on a canvas of the picture's own size; strokes and shapes are drawn
   on a layer above it and merged when the pointer lets go, so opacity is even and a shape can be previewed. Saving never
   overwrites the original: the edit is a new file beside it, and shows in the chat under the same answer. */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { t } from './i18n.js';

/* ---- icons drawn for the editor, in the 16 grid of icons.jsx ---- */
const IP = {
  hand: 'M5.4 8.6V4a1 1 0 0 1 2 0v3.6M7.4 7V3a1 1 0 0 1 2 0v4M9.4 7.2V4a1 1 0 0 1 2 0v5.4c0 2.5-1.7 4.2-4 4.2-1.6 0-2.6-.8-3.4-2L2.6 9.3a1 1 0 0 1 1.5-1.3l1.3 1.2',
  brush: 'M13.2 2.8 7.4 8.6M7.4 8.6l-1.1-1.1M7.4 8.6c.6.6.6 1.6 0 2.2-.9.9-2.1 1.1-4.6 1.4.3-2.5.5-3.7 1.4-4.6.6-.6 1.6-.6 2.2 0',
  pencil: 'M10.6 2.9 13.1 5.4 5.6 12.9 2.6 13.4 3.1 10.4zM9.2 4.3l2.5 2.5',
  marker: 'M9.6 2.6 13.4 6.4 8.2 11.6 4.4 7.8zM4.4 7.8 2.6 12.6l1 .8 4.6-1.8M2.4 14h11.2',
  eraser: 'M6.2 13.4h7.2M2.9 9.6 8.8 3.7a1 1 0 0 1 1.4 0l3.1 3.1a1 1 0 0 1 0 1.4L8.4 13.1H6.2L2.9 9.8a.2.2 0 0 1 0-.2ZM5.6 6.9l4.5 4.5',
  line: 'M3 13 13 3',
  arrow: 'M3 13 13 3M7.2 3H13v5.8',
  rect: 'M2.8 4h10.4v8H2.8z',
  ellipse: 'M8 3.6c3 0 5.4 2 5.4 4.4S11 12.4 8 12.4 2.6 10.4 2.6 8 5 3.6 8 3.6Z',
  text: 'M3.4 4V2.8h9.2V4M8 2.8v10.4M6 13.2h4',
  fill: 'M7.2 2.6 12.6 8l-4.8 4.8a1 1 0 0 1-1.4 0L2.6 9a1 1 0 0 1 0-1.4zM2.8 8.2h9.6M13.6 10.6s1 1.3 1 2a1 1 0 0 1-2 0c0-.7 1-2 1-2Z',
  picker: 'M12.6 3.4a1.5 1.5 0 0 0-2.1 0L8.9 5 8 4.1 7 5.1l.9.9-5 5v2.1H5l5-5 .9.9 1-1-.9-.9 1.6-1.6a1.5 1.5 0 0 0 0-2.1Z',
  mosaic: 'M2.8 2.8h3.4v3.4H2.8zM9.8 2.8h3.4v3.4H9.8zM6.2 6.2h3.6v3.6H6.2zM2.8 9.8h3.4v3.4H2.8zM9.8 9.8h3.4v3.4H9.8z',
  blur: 'M8 2.6s4 4.2 4 7a4 4 0 0 1-8 0c0-2.8 4-7 4-7ZM6.2 10.4a1.8 1.8 0 0 0 1.8 1.8',
  crop: 'M4.4 1.8v9.8h9.8M1.8 4.4h9.8v9.8',
  undo: 'M5.6 3.6 2.8 6.4l2.8 2.8M2.8 6.4h6.6a3.6 3.6 0 0 1 0 7.2H7',
  redo: 'M10.4 3.6l2.8 2.8-2.8 2.8M13.2 6.4H6.6a3.6 3.6 0 0 0 0 7.2H9',
  rotL: 'M3 3.2v3.2h3.2M3.4 6.2A5 5 0 1 1 3.6 10',
  rotR: 'M13 3.2v3.2H9.8M12.6 6.2A5 5 0 1 0 12.4 10',
  flipH: 'M8 2v12M6 4.4 2.4 11.6H6zM10 4.4l3.6 7.2H10z',
  flipV: 'M2 8h12M4.4 6l7.2-3.6V6zM4.4 10l7.2 3.6V10z',
  sliders: 'M3 4.4h6M12 4.4h1M3 11.6h1M7 11.6h6M10.5 3v2.8M5.5 10.2V13',
  resize: 'M9.6 2.8h3.6v3.6M13.2 2.8 9 7M6.4 13.2H2.8V9.6M2.8 13.2 7 9',
  zoomIn: 'M7 2.8a4.2 4.2 0 1 0 0 8.4 4.2 4.2 0 0 0 0-8.4ZM10 10l3.4 3.4M7 5v4M5 7h4',
  zoomOut: 'M7 2.8a4.2 4.2 0 1 0 0 8.4 4.2 4.2 0 0 0 0-8.4ZM10 10l3.4 3.4M5 7h4',
  fit: 'M2.8 6V2.8H6M10 2.8h3.2V6M13.2 10v3.2H10M6 13.2H2.8V10',
  copy: 'M5.4 5.4h8v8h-8zM10.6 3.3a.8.8 0 0 0-.8-.7H3.4a.8.8 0 0 0-.8.8v6.4c0 .4.3.8.7.8',
  save: 'M3 2.8h8l2.2 2.2v8.2H2.8V3ZM5 2.8v3.4h5V2.8M5 13.2V9.4h6v3.8',
  close: 'm4.4 4.4 7.2 7.2M11.6 4.4l-7.2 7.2',
  check: 'm3.6 8.3 2.8 2.8 6-6.3',
  reset: 'M3 8a5 5 0 1 0 1.6-3.7M3 2.8v2.6h2.6',
};
function I({ n, s = 17 }) {
  return (
    <svg className="ic" width={s} height={s} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={IP[n]} /></svg>
  );
}

const tools = () => [
  { k: 'hand', key: 'h', name: t('移动画面'), tip: t('拖动画面；任何工具下按住空格也可以拖') },
  { k: 'brush', key: 'b', name: t('画笔'), tip: t('柔和、圆润的笔触；用数位板时跟着压力变粗细') },
  { k: 'pencil', key: 'p', name: t('铅笔'), tip: t('边缘锐利的细线，适合勾边') },
  { k: 'marker', key: 'm', name: t('荧光笔'), tip: t('半透明叠加，像荧光笔划重点') },
  { k: 'eraser', key: 'e', name: t('橡皮擦'), tip: t('擦成透明（保存成 PNG 时保留透明）') },
  { sep: true },
  { k: 'line', key: 'l', name: t('直线'), tip: t('按住 Shift 锁定 45° 角') },
  { k: 'arrow', key: 'a', name: t('箭头'), tip: t('按住 Shift 锁定 45° 角') },
  { k: 'rect', key: 'r', name: t('矩形'), tip: t('按住 Shift 画正方形；勾选“填充”画实心') },
  { k: 'ellipse', key: 'o', name: t('椭圆'), tip: t('按住 Shift 画正圆；勾选“填充”画实心') },
  { k: 'text', key: 't', name: t('文字'), tip: t('点一下放文字；Ctrl+Enter 或点别处完成，Esc 取消') },
  { sep: true },
  { k: 'fill', key: 'g', name: t('油漆桶'), tip: t('把相近的颜色整片填满；“容差”越大填得越多') },
  { k: 'picker', key: 'i', name: t('吸管'), tip: t('从图上取颜色；按住 Alt 时任何画笔都能临时取色') },
  { k: 'mosaic', key: 'x', name: t('马赛克'), tip: t('涂到哪里，哪里打上马赛克') },
  { k: 'blur', key: 'u', name: t('模糊'), tip: t('涂到哪里，哪里变模糊') },
  { k: 'crop', key: 'c', name: t('裁剪'), tip: t('框出要留下的部分，回车确认') },
];
const STROKE = new Set(['brush', 'pencil', 'marker', 'eraser', 'mosaic', 'blur']);
const SHAPE = new Set(['line', 'arrow', 'rect', 'ellipse']);
const SIZED = new Set([...STROKE, ...SHAPE]);

const PALETTE = ['#000000', '#3f3f46', '#71717a', '#a1a1aa', '#d4d4d8', '#ffffff',
  '#7f1d1d', '#dc2626', '#f97316', '#f59e0b', '#facc15', '#a3e635',
  '#16a34a', '#14b8a6', '#06b6d4', '#2563eb', '#4f46e5', '#7c3aed',
  '#c026d3', '#db2777', '#f9a8d4', '#fde68a', '#bfdbfe', '#78350f'];
const ratios = () => [['free', t('自由')], ['1', '1:1'], ['1.3333', '4:3'], ['0.75', '3:4'], ['1.7778', '16:9'], ['0.5625', '9:16']];
const looks = () => [
  ['', t('原图')], ['grayscale(1)', t('黑白')], ['sepia(.85) contrast(1.05)', t('复古')], ['saturate(1.6) contrast(1.08)', t('鲜艳')],
  ['saturate(.85) hue-rotate(-12deg) brightness(1.03)', t('冷调')], ['sepia(.25) saturate(1.25) hue-rotate(-8deg)', t('暖调')],
  ['contrast(1.35) saturate(.9)', t('高对比')], ['brightness(1.12) saturate(.7) contrast(.9)', t('淡雅')], ['invert(1)', t('反色')],
];
const adjust = () => [
  ['brightness', t('亮度'), 0, 200, 100, '%'], ['contrast', t('对比度'), 0, 200, 100, '%'], ['saturate', t('饱和度'), 0, 300, 100, '%'],
  ['hue', t('色相'), -180, 180, 0, '°'], ['warmth', t('色温'), -100, 100, 0, ''], ['blur', t('模糊'), 0, 20, 0, 'px'],
];
const ADJ0 = Object.fromEntries(adjust().map((a) => [a[0], a[4]]));

function adjFilter(a, look) {
  const parts = [];
  if (a.brightness !== 100) parts.push(`brightness(${a.brightness}%)`);
  if (a.contrast !== 100) parts.push(`contrast(${a.contrast}%)`);
  if (a.saturate !== 100) parts.push(`saturate(${a.saturate}%)`);
  if (a.hue) parts.push(`hue-rotate(${a.hue}deg)`);
  if (a.warmth > 0) parts.push(`sepia(${a.warmth / 250}) saturate(${1 + a.warmth / 400})`);
  if (a.warmth < 0) parts.push(`hue-rotate(${a.warmth / 6}deg) saturate(${1 + a.warmth / 500})`);
  if (a.blur) parts.push(`blur(${a.blur}px)`);
  if (look) parts.push(look);
  return parts.join(' ');
}

function store(key, value) {
  try {
    if (value === undefined) return JSON.parse(localStorage.getItem(key) || 'null');
    localStorage.setItem(key, JSON.stringify(value));
  } catch { /* private window or blocked storage: the editor works without it */ }
  return null;
}

function canvasOf(w, h) {
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(w));
  c.height = Math.max(1, Math.round(h));
  return c;
}

function copyCanvas(src) {
  const c = canvasOf(src.width, src.height);
  c.getContext('2d').drawImage(src, 0, 0);
  return c;
}

function hexToRgb(hex) {
  const h = hex.replace('#', '');
  const n = parseInt(h.length === 3 ? h.split('').map((x) => x + x).join('') : h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function rgbToHex(r, g, b) {
  return `#${[r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('')}`;
}

/* scanline flood fill: pixels like the one clicked (within tolerance) take the colour, blended by opacity */
function floodFill(ctx, x0, y0, hex, tolerance, alpha) {
  const { width: w, height: h } = ctx.canvas;
  if (x0 < 0 || y0 < 0 || x0 >= w || y0 >= h) return false;
  const img = ctx.getImageData(0, 0, w, h);
  const d = img.data;
  const at = (y0 * w + x0) * 4;
  const [sr, sg, sb, sa] = [d[at], d[at + 1], d[at + 2], d[at + 3]];
  const [fr, fg, fb] = hexToRgb(hex);
  const tol = tolerance * tolerance * 4;
  const like = (i) => {
    const dr = d[i] - sr; const dg = d[i + 1] - sg; const db = d[i + 2] - sb; const da = d[i + 3] - sa;
    return dr * dr + dg * dg + db * db + da * da <= tol;
  };
  const seen = new Uint8Array(w * h);
  const stack = [[x0, y0]];
  while (stack.length) {
    const [sx, y] = stack.pop();
    let x = sx;
    while (x >= 0 && !seen[y * w + x] && like((y * w + x) * 4)) x -= 1;
    x += 1;
    let up = false; let down = false;
    while (x < w && !seen[y * w + x] && like((y * w + x) * 4)) {
      const p = y * w + x; const i = p * 4;
      seen[p] = 1;
      d[i] = Math.round(d[i] + (fr - d[i]) * alpha);
      d[i + 1] = Math.round(d[i + 1] + (fg - d[i + 1]) * alpha);
      d[i + 2] = Math.round(d[i + 2] + (fb - d[i + 2]) * alpha);
      d[i + 3] = Math.round(d[i + 3] + (255 - d[i + 3]) * alpha);
      if (y > 0) {
        const q = p - w;
        if (!seen[q] && like(q * 4)) { if (!up) { stack.push([x, y - 1]); up = true; } } else up = false;
      }
      if (y < h - 1) {
        const q = p + w;
        if (!seen[q] && like(q * 4)) { if (!down) { stack.push([x, y + 1]); down = true; } } else down = false;
      }
      x += 1;
    }
  }
  ctx.putImageData(img, 0, 0);
  return true;
}

function drawArrow(ctx, x1, y1, x2, y2, width) {
  const head = Math.max(10, width * 3.2);
  const ang = Math.atan2(y2 - y1, x2 - x1);
  const bx = x2 - Math.cos(ang) * head * 0.8; const by = y2 - Math.sin(ang) * head * 0.8;
  ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(bx, by); ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - head * Math.cos(ang - 0.42), y2 - head * Math.sin(ang - 0.42));
  ctx.lineTo(x2 - head * Math.cos(ang + 0.42), y2 - head * Math.sin(ang + 0.42));
  ctx.closePath(); ctx.fill();
}

function Slider({ label, value, min, max, step = 1, unit = '', onChange, onDone }) {
  return (
    <label className="ie-slider">
      <span className="ie-slider-head"><span>{label}</span><b>{value}{unit}</b></span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))}
        onPointerUp={onDone} onKeyUp={onDone} />
    </label>
  );
}

export function ImageEditor({ m, api, close }) {
  const doc = useRef(null);        // the picture being edited, at its own size
  const layer = useRef(null);      // strokes and shapes while they are drawn
  const stage = useRef(null);
  const textBox = useRef(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState({ z: 1, x: 0, y: 0 });
  const [tool, setTool] = useState(() => store('lumen.ie.tool') || 'brush');
  const [color, setColor] = useState(() => store('lumen.ie.color') || '#dc2626');
  const [recent, setRecent] = useState(() => store('lumen.ie.recent') || []);
  const [width, setWidth] = useState(() => store('lumen.ie.width') || 8);
  const [opacity, setOpacity] = useState(100);
  const [hardness, setHardness] = useState(80);
  const [filled, setFilled] = useState(false);
  const [tolerance, setTolerance] = useState(32);
  const [font, setFont] = useState({ size: 36, bold: false, italic: false, family: 'sans-serif', bg: false });
  const [ratio, setRatio] = useState('free');
  const [crop, setCrop] = useState(null);           // {x, y, w, h} in picture pixels
  const [text, setText] = useState(null);           // {x, y, value}
  const [panel, setPanel] = useState(null);         // 'adjust' | 'resize' | null
  const [adj, setAdj] = useState(ADJ0);
  const [look, setLook] = useState('');
  const [thumb, setThumb] = useState('');  // the picture, small, for the filter swatches
  const [resize, setResize] = useState({ w: 0, h: 0, lock: true });
  const [hist, setHist] = useState({ at: 0, n: 1 });
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState('');
  const [note, setNote] = useState('');
  const [failed, setFailed] = useState('');
  const [asking, setAsking] = useState(false);
  const [cursor, setCursor] = useState(null);       // where the brush circle is, in stage pixels
  const [spaceDown, setSpaceDown] = useState(false);
  const history = useRef([]);
  const place = useRef(0);  // where in the history the picture is now
  const drag = useRef(null);
  const hand = tool === 'hand' || spaceDown;

  const say = useCallback((words) => {
    setNote(words);
    window.clearTimeout(say.timer);
    say.timer = window.setTimeout(() => setNote(''), 2600);
  }, []);

  /* ---- history: whole snapshots, as many as fit in about 300 MB ---- */
  const remember = useCallback(() => {
    const c = doc.current;
    const keep = Math.max(8, Math.min(60, Math.floor(3e8 / (c.width * c.height * 4))));
    const list = history.current.slice(0, place.current + 1);
    list.push(copyCanvas(c));
    while (list.length > keep) list.shift();
    history.current = list;
    place.current = list.length - 1;
    setHist({ at: list.length - 1, n: list.length });
    setDirty(true);
  }, []);

  const restore = useCallback((at) => {
    const snap = history.current[at];
    if (!snap) return;
    const c = doc.current;
    c.width = snap.width; c.height = snap.height;
    c.getContext('2d').drawImage(snap, 0, 0);
    layer.current.width = snap.width; layer.current.height = snap.height;
    setSize({ w: snap.width, h: snap.height });
    place.current = at;
    setHist({ at, n: history.current.length });
    setDirty(at !== 0);
  }, []);
  const undo = useCallback(() => { if (hist.at > 0) restore(hist.at - 1); }, [hist.at, restore]);
  const redo = useCallback(() => { if (hist.at < hist.n - 1) restore(hist.at + 1); }, [hist, restore]);

  const fit = useCallback((w = size.w, h = size.h) => {
    const box = stage.current?.getBoundingClientRect();
    if (!box || !w || !h) return;
    const z = Math.min(1, (box.width - 48) / w, (box.height - 48) / h);
    setView({ z, x: (box.width - w * z) / 2, y: (box.height - h * z) / 2 });
  }, [size]);

  /* ---- load the picture (as data from Python, so the canvas can be read and saved) ---- */
  useEffect(() => {
    let alive = true;
    (async () => {
      const r = await api.imageData(m.path);
      if (!alive) return;
      if (!r || !r.ok) { setFailed(r?.why || t('打不开这张图片。')); return; }
      const img = new Image();
      img.onload = () => {
        if (!alive) return;
        const c = doc.current;
        c.width = img.naturalWidth; c.height = img.naturalHeight;
        c.getContext('2d').drawImage(img, 0, 0);
        layer.current.width = c.width; layer.current.height = c.height;
        history.current = [copyCanvas(c)];
        place.current = 0;
        setHist({ at: 0, n: 1 });
        setSize({ w: c.width, h: c.height });
        setResize({ w: c.width, h: c.height, lock: true });
        fit(c.width, c.height);
      };
      img.onerror = () => alive && setFailed(t('这张图片的格式在窗口里打不开。'));
      img.src = r.data;
    })();
    return () => { alive = false; };
  }, [api, m.path]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { store('lumen.ie.tool', tool); }, [tool]);
  useEffect(() => { store('lumen.ie.color', color); }, [color]);
  useEffect(() => { store('lumen.ie.width', width); }, [width]);
  useLayoutEffect(() => {
    const r = () => fit();
    window.addEventListener('resize', r);
    return () => window.removeEventListener('resize', r);
  }, [fit]);

  const chooseColor = (c) => {
    setColor(c);
    const next = [c, ...recent.filter((x) => x !== c)].slice(0, 10);
    setRecent(next);
    store('lumen.ie.recent', next);
  };

  /* ---- pointer to picture pixels ---- */
  const toDoc = (e) => {
    const r = doc.current.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * doc.current.width, y: ((e.clientY - r.top) / r.height) * doc.current.height };
  };

  const pickAt = (p) => {
    const x = Math.floor(p.x); const y = Math.floor(p.y);
    if (x < 0 || y < 0 || x >= size.w || y >= size.h) return;
    const d = doc.current.getContext('2d').getImageData(x, y, 1, 1).data;
    chooseColor(rgbToHex(d[0], d[1], d[2]));
    say(t('已取色 {0}', rgbToHex(d[0], d[1], d[2])));
  };

  const strokeStyle = (ctx, kind, w) => {
    ctx.lineCap = kind === 'marker' ? 'square' : 'round';
    ctx.lineJoin = 'round';
    ctx.lineWidth = w;
    ctx.strokeStyle = ctx.fillStyle = kind === 'eraser' || kind === 'mosaic' || kind === 'blur' ? '#ff3b6b' : color;
    ctx.shadowBlur = kind === 'brush' ? width * (1 - hardness / 100) * 0.9 : 0;
    ctx.shadowColor = ctx.strokeStyle;
  };

  /* a stroke goes on the layer at full strength; on release it is merged once, with its opacity, so overlaps stay even */
  const strokeTo = (p, pressure) => {
    const s = drag.current;
    const ctx = layer.current.getContext('2d');
    const w = s.kind === 'pencil' ? Math.max(1, width / 3) : width * (s.pen ? 0.25 + pressure * 1.1 : 1);
    strokeStyle(ctx, s.kind, w);
    const [a, b] = [s.pts[s.pts.length - 2], s.pts[s.pts.length - 1]];
    s.pts.push(p);
    const m1 = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
    const m2 = { x: (b.x + p.x) / 2, y: (b.y + p.y) / 2 };
    ctx.beginPath();
    ctx.moveTo(m1.x, m1.y);
    ctx.quadraticCurveTo(b.x, b.y, m2.x, m2.y);
    ctx.stroke();
  };

  const mergeStroke = (kind) => {
    const ctx = doc.current.getContext('2d');
    const lay = layer.current;
    ctx.save();
    if (kind === 'eraser') {
      ctx.globalCompositeOperation = 'destination-out';
      ctx.globalAlpha = opacity / 100;
      ctx.drawImage(lay, 0, 0);
    } else if (kind === 'mosaic' || kind === 'blur') {
      // the changed picture, kept only where the stroke went
      const fx = canvasOf(size.w, size.h);
      const f = fx.getContext('2d');
      if (kind === 'mosaic') {
        const cell = Math.max(4, Math.round(width / 2.5));
        const small = canvasOf(size.w / cell, size.h / cell);
        small.getContext('2d').drawImage(doc.current, 0, 0, small.width, small.height);
        f.imageSmoothingEnabled = false;
        f.drawImage(small, 0, 0, size.w, size.h);
      } else {
        f.filter = `blur(${Math.max(2, width / 4)}px)`;
        f.drawImage(doc.current, 0, 0);
        f.filter = 'none';
      }
      f.globalCompositeOperation = 'destination-in';
      f.drawImage(lay, 0, 0);
      ctx.globalAlpha = opacity / 100;
      ctx.drawImage(fx, 0, 0);
    } else {
      ctx.globalAlpha = (kind === 'marker' ? 0.45 : 1) * (opacity / 100);
      if (kind === 'marker') ctx.globalCompositeOperation = 'multiply';
      ctx.drawImage(lay, 0, 0);
    }
    ctx.restore();
    lay.getContext('2d').clearRect(0, 0, lay.width, lay.height);
    remember();
  };

  const shapePreview = (s, p, shift) => {
    const lay = layer.current;
    const ctx = lay.getContext('2d');
    ctx.clearRect(0, 0, lay.width, lay.height);
    let { x, y } = p;
    const { x: x0, y: y0 } = s.from;
    if (shift && (s.kind === 'line' || s.kind === 'arrow')) {
      const ang = Math.round(Math.atan2(y - y0, x - x0) / (Math.PI / 4)) * (Math.PI / 4);
      const len = Math.hypot(x - x0, y - y0);
      x = x0 + Math.cos(ang) * len; y = y0 + Math.sin(ang) * len;
    }
    if (shift && (s.kind === 'rect' || s.kind === 'ellipse')) {
      const d = Math.max(Math.abs(x - x0), Math.abs(y - y0));
      x = x0 + Math.sign(x - x0 || 1) * d; y = y0 + Math.sign(y - y0 || 1) * d;
    }
    ctx.save();
    strokeStyle(ctx, s.kind, width);
    ctx.shadowBlur = 0;
    if (s.kind === 'line') { ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x, y); ctx.stroke(); }
    if (s.kind === 'arrow') drawArrow(ctx, x0, y0, x, y, width);
    if (s.kind === 'rect') {
      if (filled) ctx.fillRect(Math.min(x0, x), Math.min(y0, y), Math.abs(x - x0), Math.abs(y - y0));
      else ctx.strokeRect(Math.min(x0, x), Math.min(y0, y), Math.abs(x - x0), Math.abs(y - y0));
    }
    if (s.kind === 'ellipse') {
      ctx.beginPath();
      ctx.ellipse((x0 + x) / 2, (y0 + y) / 2, Math.abs(x - x0) / 2, Math.abs(y - y0) / 2, 0, 0, Math.PI * 2);
      if (filled) ctx.fill(); else ctx.stroke();
    }
    ctx.restore();
    s.moved = Math.hypot(x - x0, y - y0) > 1;
  };

  const cropAt = (s, p, shift) => {
    let x = Math.max(0, Math.min(size.w, p.x)); let y = Math.max(0, Math.min(size.h, p.y));
    let w = x - s.from.x; let h = y - s.from.y;
    const r = ratio === 'free' ? (shift ? 1 : 0) : Number(ratio);
    if (r) {
      if (Math.abs(w) / r > Math.abs(h)) h = Math.sign(h || 1) * Math.abs(w) / r;
      else w = Math.sign(w || 1) * Math.abs(h) * r;
    }
    x = Math.min(s.from.x, s.from.x + w); y = Math.min(s.from.y, s.from.y + h);
    const cw = Math.min(Math.abs(w), size.w - x); const ch = Math.min(Math.abs(h), size.h - y);
    setCrop({ x: Math.max(0, x), y: Math.max(0, y), w: cw, h: ch });
  };

  const commitText = useCallback(() => {
    if (!text) return;
    if (text.value.trim()) {
      const ctx = doc.current.getContext('2d');
      ctx.save();
      ctx.globalAlpha = opacity / 100;
      ctx.font = `${font.italic ? 'italic ' : ''}${font.bold ? '700 ' : '400 '}${font.size}px ${font.family === 'serif' ? 'Georgia, "Songti SC", SimSun, serif' : font.family === 'mono' ? 'Consolas, monospace' : '"Segoe UI", "Microsoft YaHei UI", sans-serif'}`;
      ctx.textBaseline = 'top';
      const lines = text.value.split('\n');
      const lh = font.size * 1.25;
      if (font.bg) {
        const wMax = Math.max(...lines.map((l) => ctx.measureText(l).width));
        const pad = font.size * 0.25;
        ctx.fillStyle = (hexToRgb(color).reduce((a, b) => a + b, 0) > 384) ? '#111111' : '#ffffff';
        ctx.fillRect(text.x - pad, text.y - pad, wMax + pad * 2, lh * lines.length + pad * 1.4);
      }
      ctx.fillStyle = color;
      lines.forEach((l, i) => ctx.fillText(l, text.x, text.y + i * lh));
      ctx.restore();
      remember();
    }
    setText(null);
  }, [text, font, color, opacity, remember]);

  /* ---- pointer ---- */
  const down = (e) => {
    if (!size.w || busy) return;
    if (text && e.target !== textBox.current) { commitText(); return; }
    const p = toDoc(e);
    if (hand || e.button === 1) {
      drag.current = { kind: 'pan', sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y };
      e.currentTarget.setPointerCapture(e.pointerId);
      return;
    }
    if (e.button !== 0) return;
    if (tool === 'picker' || (e.altKey && (STROKE.has(tool) || SHAPE.has(tool) || tool === 'fill' || tool === 'text'))) { pickAt(p); return; }
    if (tool === 'fill') {
      const ok = floodFill(doc.current.getContext('2d'), Math.floor(p.x), Math.floor(p.y), color, tolerance, opacity / 100);
      if (ok) remember();
      return;
    }
    if (tool === 'text') {
      setText({ x: p.x, y: p.y, value: '' });
      window.setTimeout(() => textBox.current?.focus(), 0);
      return;
    }
    e.currentTarget.setPointerCapture(e.pointerId);
    if (tool === 'crop') { drag.current = { kind: 'crop', from: p }; setCrop({ x: p.x, y: p.y, w: 0, h: 0 }); return; }
    if (SHAPE.has(tool)) { drag.current = { kind: tool, from: p }; return; }
    if (STROKE.has(tool)) {
      drag.current = { kind: tool, pts: [p, p], pen: e.pointerType === 'pen' };
      strokeTo({ x: p.x + 0.01, y: p.y + 0.01 }, e.pressure || 0.5);
    }
  };

  const move = (e) => {
    const box = stage.current.getBoundingClientRect();
    setCursor({ x: e.clientX - box.left, y: e.clientY - box.top });
    const s = drag.current;
    if (!s) return;
    if (s.kind === 'pan') { setView((v) => ({ ...v, x: s.vx + e.clientX - s.sx, y: s.vy + e.clientY - s.sy })); return; }
    const p = toDoc(e);
    if (s.kind === 'crop') { cropAt(s, p, e.shiftKey); return; }
    if (SHAPE.has(s.kind)) { shapePreview(s, p, e.shiftKey); return; }
    const events = e.nativeEvent.getCoalescedEvents ? e.nativeEvent.getCoalescedEvents() : [e.nativeEvent];
    for (const ev of events.length ? events : [e.nativeEvent]) strokeTo(toDoc(ev), ev.pressure || 0.5);
  };

  const up = () => {
    const s = drag.current;
    drag.current = null;
    if (!s || s.kind === 'pan' || s.kind === 'crop') return;
    if (SHAPE.has(s.kind)) {
      if (s.moved) mergeStroke(s.kind);
      else layer.current.getContext('2d').clearRect(0, 0, size.w, size.h);
      return;
    }
    mergeStroke(s.kind);
  };

  const wheel = (e) => {
    const box = stage.current.getBoundingClientRect();
    if (e.ctrlKey || e.metaKey || !e.shiftKey) {
      // zoom around the pointer
      const px = e.clientX - box.left; const py = e.clientY - box.top;
      setView((v) => {
        const z = Math.min(32, Math.max(0.05, v.z * (e.deltaY < 0 ? 1.12 : 1 / 1.12)));
        return { z, x: px - ((px - v.x) / v.z) * z, y: py - ((py - v.y) / v.z) * z };
      });
    } else {
      setView((v) => ({ ...v, x: v.x - e.deltaY }));
    }
  };

  const zoomBy = (f) => {
    const box = stage.current.getBoundingClientRect();
    const px = box.width / 2; const py = box.height / 2;
    setView((v) => {
      const z = Math.min(32, Math.max(0.05, v.z * f));
      return { z, x: px - ((px - v.x) / v.z) * z, y: py - ((py - v.y) / v.z) * z };
    });
  };
  const actual = () => {
    const box = stage.current.getBoundingClientRect();
    setView({ z: 1, x: (box.width - size.w) / 2, y: (box.height - size.h) / 2 });
  };

  /* ---- whole-picture changes ---- */
  const replace = (w, h, paint) => {
    const old = copyCanvas(doc.current);
    const c = doc.current;
    c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h));
    const ctx = c.getContext('2d');
    ctx.save(); paint(ctx, old); ctx.restore();
    layer.current.width = c.width; layer.current.height = c.height;
    setSize({ w: c.width, h: c.height });
    setResize((r) => ({ ...r, w: c.width, h: c.height }));
    remember();
    fit(c.width, c.height);
  };
  const rotate = (dir) => replace(size.h, size.w, (ctx, old) => {
    ctx.translate(dir > 0 ? old.height : 0, dir > 0 ? 0 : old.width);
    ctx.rotate((dir * Math.PI) / 2);
    ctx.drawImage(old, 0, 0);
  });
  const flip = (horizontal) => replace(size.w, size.h, (ctx, old) => {
    ctx.translate(horizontal ? old.width : 0, horizontal ? 0 : old.height);
    ctx.scale(horizontal ? -1 : 1, horizontal ? 1 : -1);
    ctx.drawImage(old, 0, 0);
  });
  const applyCrop = () => {
    if (!crop || crop.w < 2 || crop.h < 2) { setCrop(null); return; }
    const c = { ...crop };
    replace(c.w, c.h, (ctx, old) => ctx.drawImage(old, c.x, c.y, c.w, c.h, 0, 0, c.w, c.h));
    setCrop(null);
    say(t('已裁剪为 {0} × {1}', Math.round(c.w), Math.round(c.h)));
  };
  const applyResize = () => {
    const w = Math.round(resize.w); const h = Math.round(resize.h);
    if (!(w >= 1 && h >= 1 && w <= 12000 && h <= 12000)) { say(t('尺寸要在 1 到 12000 像素之间')); return; }
    replace(w, h, (ctx, old) => { ctx.imageSmoothingQuality = 'high'; ctx.drawImage(old, 0, 0, w, h); });
    setPanel(null);
  };
  const preview = adjFilter(adj, look);
  const applyAdjust = () => {
    if (!preview) { setPanel(null); return; }
    replace(size.w, size.h, (ctx, old) => { ctx.filter = preview; ctx.drawImage(old, 0, 0); });
    setAdj(ADJ0); setLook(''); setPanel(null);
  };

  /* ---- save, copy, close ---- */
  const exportData = (kind) => {
    const c = doc.current;
    if (kind === 'jpg') {
      const flat = canvasOf(c.width, c.height);
      const f = flat.getContext('2d');
      f.fillStyle = '#ffffff'; f.fillRect(0, 0, c.width, c.height); f.drawImage(c, 0, 0);
      return flat.toDataURL('image/jpeg', 0.92);
    }
    return c.toDataURL('image/png');
  };
  const save = async (kind = 'png', then = false) => {
    if (text) commitText();
    setBusy(t('正在保存…'));
    const r = await api.saveImage(m.task || '', m.path, exportData(kind));
    setBusy('');
    if (r && r.ok) {
      setDirty(false);
      say(t('已另存为 {0}，原图没有动。它也显示在聊天里了。', r.name));
      if (then) close();
    } else say((r && r.why) || t('没能保存。'));
  };
  const copyOut = async () => {
    const r = await api.copyImage(exportData('png'));
    say(r ? t('已复制到剪贴板，可以直接粘贴') : t('没能复制。'));
  };
  const leave = useCallback(() => { if (dirty) setAsking(true); else close(); }, [dirty, close]);

  /* ---- keys ---- */
  useEffect(() => {
    const key = (e) => {
      if (e.target instanceof HTMLTextAreaElement || (e.target instanceof HTMLInputElement && e.target.type !== 'range')) {
        if (e.key === 'Escape' && text) { setText(null); e.preventDefault(); }
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && text) { commitText(); e.preventDefault(); }
        return;
      }
      const ctrl = e.ctrlKey || e.metaKey;
      if (e.key === ' ' && !e.repeat) { setSpaceDown(true); e.preventDefault(); return; }
      if (ctrl && e.key.toLowerCase() === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
      if (ctrl && e.key.toLowerCase() === 'y') { e.preventDefault(); redo(); return; }
      if (ctrl && e.key.toLowerCase() === 's') { e.preventDefault(); save(); return; }
      if (ctrl && e.key.toLowerCase() === 'c' && !window.getSelection()?.toString()) { e.preventDefault(); copyOut(); return; }
      if (ctrl && (e.key === '0')) { e.preventDefault(); fit(); return; }
      if (ctrl && (e.key === '1')) { e.preventDefault(); actual(); return; }
      if (ctrl && (e.key === '=' || e.key === '+')) { e.preventDefault(); zoomBy(1.25); return; }
      if (ctrl && e.key === '-') { e.preventDefault(); zoomBy(0.8); return; }
      if (e.key === 'Escape') {
        if (asking) setAsking(false);
        else if (crop) setCrop(null);
        else if (panel) { setPanel(null); setAdj(ADJ0); setLook(''); }
        else leave();
        return;
      }
      if (e.key === 'Enter' && crop) { applyCrop(); return; }
      if (e.key === '[') { setWidth((w) => Math.max(1, Math.round(w / 1.2))); return; }
      if (e.key === ']') { setWidth((w) => Math.min(400, Math.round(w * 1.2) + 1)); return; }
      if (ctrl || e.altKey) return;
      const found = tools().find((x) => x.key === e.key.toLowerCase());
      if (found) { setTool(found.k); setCrop(null); }
      if (/^[0-9]$/.test(e.key)) setOpacity(e.key === '0' ? 100 : Number(e.key) * 10);
    };
    const keyUp = (e) => { if (e.key === ' ') setSpaceDown(false); };
    window.addEventListener('keydown', key);
    window.addEventListener('keyup', keyUp);
    return () => { window.removeEventListener('keydown', key); window.removeEventListener('keyup', keyUp); };
  });

  const z = view.z;
  const docStyle = { width: size.w * z, height: size.h * z, left: view.x, top: view.y };
  const circle = cursor && SIZED.has(tool) && !hand && !drag.current?.kind?.startsWith('pan');
  const stageCursor = hand ? (drag.current?.kind === 'pan' ? 'grabbing' : 'grab')
    : tool === 'text' ? 'text' : tool === 'picker' || tool === 'fill' || tool === 'crop' || SHAPE.has(tool) ? 'crosshair' : circle ? 'none' : 'default';
  const current = tools().find((x) => x.k === tool) || {};

  return createPortal(
    <div className="ie" role="dialog" aria-label={t('编辑图片')}>
      <header className="ie-top">
        <div className="ie-title"><b>{t('编辑图片')}</b><span title={m.file}>{m.name}</span>{size.w > 0 && <span className="ie-dim">{size.w} × {size.h}</span>}</div>
        <div className="ie-group">
          <button className="ie-b" onClick={undo} disabled={hist.at === 0} title={t('撤销 (Ctrl+Z)')}><I n="undo" /></button>
          <button className="ie-b" onClick={redo} disabled={hist.at >= hist.n - 1} title={t('重做 (Ctrl+Y)')}><I n="redo" /></button>
        </div>
        <div className="ie-group">
          <button className="ie-b" onClick={() => rotate(-1)} title={t('向左旋转 90°')}><I n="rotL" /></button>
          <button className="ie-b" onClick={() => rotate(1)} title={t('向右旋转 90°')}><I n="rotR" /></button>
          <button className="ie-b" onClick={() => flip(true)} title={t('水平翻转')}><I n="flipH" /></button>
          <button className="ie-b" onClick={() => flip(false)} title={t('垂直翻转')}><I n="flipV" /></button>
          <button className={`ie-b${panel === 'adjust' ? ' on' : ''}`} onClick={() => { if (panel !== 'adjust' && doc.current) { const c = doc.current; const k = Math.min(1, 132 / c.width, 96 / c.height); const s2 = canvasOf(c.width * k, c.height * k); s2.getContext('2d').drawImage(c, 0, 0, s2.width, s2.height); setThumb(s2.toDataURL('image/jpeg', 0.8)); } setPanel(panel === 'adjust' ? null : 'adjust'); }} title={t('调色和滤镜')}><I n="sliders" /></button>
          <button className={`ie-b${panel === 'resize' ? ' on' : ''}`} onClick={() => { setResize({ w: size.w, h: size.h, lock: true }); setPanel(panel === 'resize' ? null : 'resize'); }} title={t('改尺寸')}><I n="resize" /></button>
        </div>
        <div className="ie-group">
          <button className="ie-b" onClick={() => zoomBy(0.8)} title={t('缩小 (Ctrl+-)')}><I n="zoomOut" /></button>
          <button className="ie-zoom" onClick={actual} title={t('原始大小 (Ctrl+1)')}>{Math.round(z * 100)}%</button>
          <button className="ie-b" onClick={() => zoomBy(1.25)} title={t('放大 (Ctrl+=)')}><I n="zoomIn" /></button>
          <button className="ie-b" onClick={() => fit()} title={t('适合窗口 (Ctrl+0)')}><I n="fit" /></button>
        </div>
        <span className="grow" />
        <button className="ie-b" onClick={copyOut} title={t('复制到剪贴板 (Ctrl+C)')}><I n="copy" /></button>
        <div className="ie-save">
          <button className="ie-primary" onClick={() => save('png')} disabled={!!busy} title={t('另存为新的 PNG，原图不动 (Ctrl+S)')}><I n="save" s={15} />{t('保存')}</button>
          <button className="ie-ghost" onClick={() => save('jpg')} disabled={!!busy} title={t('另存为 JPG：文件更小，透明的地方变白')}>JPG</button>
        </div>
        <button className="ie-b" onClick={leave} title={t('关闭 (Esc)')}><I n="close" /></button>
      </header>

      <div className="ie-body">
        <nav className="ie-tools" aria-label={t('工具')}>
          {tools().map((x, i) => (x.sep ? <span key={`s${i}`} className="ie-sep" /> : (
            <button key={x.k} className={`ie-tool${tool === x.k ? ' on' : ''}`} onClick={() => { setTool(x.k); if (x.k !== 'crop') setCrop(null); }}
              title={`${x.name} (${x.key.toUpperCase()}) — ${x.tip}`} aria-label={x.name} aria-pressed={tool === x.k}><I n={x.k} s={18} /></button>
          )))}
        </nav>

        <div className="ie-stage" ref={stage} style={{ cursor: stageCursor }} onPointerDown={down} onPointerMove={move} onPointerUp={up}
          onPointerCancel={up} onPointerLeave={() => setCursor(null)} onWheel={wheel} onContextMenu={(e) => e.preventDefault()}>
          {failed ? <div className="ie-failed">{failed}</div> : !size.w && <div className="page-wait"><span className="spin" /></div>}
          <div className="ie-doc" style={docStyle}>
            <canvas ref={doc} className="ie-canvas" style={{ filter: panel === 'adjust' ? preview || 'none' : 'none' }} />
            <canvas ref={layer} className="ie-canvas ie-layer" style={{ opacity: tool === 'marker' ? 0.45 * (opacity / 100) : (tool === 'eraser' || tool === 'mosaic' || tool === 'blur') ? 0.35 : opacity / 100 }} />
            {crop && (
              <div className="ie-crop" style={{ left: crop.x * z, top: crop.y * z, width: crop.w * z, height: crop.h * z }}>
                <span className="ie-crop-size">{Math.round(crop.w)} × {Math.round(crop.h)}</span>
              </div>
            )}
            {text && (
              <textarea ref={textBox} className="ie-text" value={text.value} spellCheck={false} placeholder={t('输入文字')}
                onChange={(e) => setText({ ...text, value: e.target.value })} onPointerDown={(e) => e.stopPropagation()}
                style={{ left: text.x * z, top: text.y * z, color, fontSize: font.size * z, fontWeight: font.bold ? 700 : 400,
                  fontStyle: font.italic ? 'italic' : 'normal', lineHeight: 1.25, opacity: opacity / 100,
                  fontFamily: font.family === 'serif' ? 'Georgia, "Songti SC", SimSun, serif' : font.family === 'mono' ? 'Consolas, monospace' : '"Segoe UI", "Microsoft YaHei UI", sans-serif' }}
                rows={Math.max(1, text.value.split('\n').length)} />
            )}
          </div>
          {circle && (
            <span className="ie-cursor" style={{ left: cursor.x, top: cursor.y, width: Math.max(4, (tool === 'pencil' ? Math.max(1, width / 3) : width) * z), height: Math.max(4, (tool === 'pencil' ? Math.max(1, width / 3) : width) * z) }} />
          )}
          {crop && !drag.current && crop.w > 1 && (
            <div className="ie-float" style={{ left: view.x + (crop.x + crop.w) * z, top: view.y + (crop.y + crop.h) * z }}>
              <button className="ie-ghost" onClick={() => setCrop(null)}>{t('取消')}</button>
              <button className="ie-primary" onClick={applyCrop}><I n="check" s={14} />{t('裁剪')}</button>
            </div>
          )}
          {(note || busy) && <div className="ie-note" role="status">{busy || note}</div>}
        </div>

        <aside className="ie-side">
          {!panel && (
            <section>
              <div className="ie-h">{current.name || ''}<span>{current.tip || ''}</span></div>
            </section>
          )}
          {!panel && tool !== 'hand' && tool !== 'crop' && tool !== 'eraser' && tool !== 'mosaic' && tool !== 'blur' && (
            <section>
              <div className="ie-h">{t('颜色')}</div>
              <div className="ie-now">
                <label className="ie-swatch big" style={{ background: color }} title={t('自定义颜色')}>
                  <input type="color" value={color} onChange={(e) => setColor(e.target.value)} onBlur={(e) => chooseColor(e.target.value)} />
                </label>
                <input className="ie-hex" value={color} spellCheck={false} maxLength={7}
                  onChange={(e) => { const v = e.target.value.startsWith('#') ? e.target.value : `#${e.target.value}`; if (/^#[0-9a-fA-F]{0,6}$/.test(v)) setColor(v); }}
                  onBlur={() => { if (/^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(color)) chooseColor(color); else setColor('#000000'); }} aria-label={t('颜色代码')} />
                <button className="ie-ghost small" onClick={() => setTool('picker')} title={t('从图上取色 (I)')}><I n="picker" s={14} /></button>
              </div>
              <div className="ie-palette">
                {PALETTE.map((c) => <button key={c} className={`ie-swatch${c === color ? ' on' : ''}`} style={{ background: c }} onClick={() => chooseColor(c)} title={c} aria-label={c} />)}
              </div>
              {recent.length > 0 && (
                <>
                  <div className="ie-sub">{t('最近用过')}</div>
                  <div className="ie-palette">
                    {recent.map((c) => <button key={c} className={`ie-swatch${c === color ? ' on' : ''}`} style={{ background: c }} onClick={() => setColor(c)} title={c} aria-label={c} />)}
                  </div>
                </>
              )}
            </section>
          )}
          {!panel && (SIZED.has(tool) || tool === 'fill' || tool === 'text') && (
            <section>
              <div className="ie-h">{t('笔触')}</div>
              {SIZED.has(tool) && <Slider label={t('粗细')} value={width} min={1} max={200} unit="px" onChange={setWidth} />}
              <Slider label={t('不透明度')} value={opacity} min={5} max={100} unit="%" onChange={setOpacity} />
              {tool === 'brush' && <Slider label={t('硬度')} value={hardness} min={0} max={100} unit="%" onChange={setHardness} />}
              {tool === 'fill' && <Slider label={t('容差')} value={tolerance} min={0} max={160} onChange={setTolerance} />}
              {(tool === 'rect' || tool === 'ellipse') && (
                <label className="ie-check"><input type="checkbox" checked={filled} onChange={(e) => setFilled(e.target.checked)} />{t('填充')}</label>
              )}
              {SIZED.has(tool) && <p className="ie-hint">{t('[ 和 ] 调粗细，数字键 1–9 调不透明度')}</p>}
            </section>
          )}
          {!panel && tool === 'text' && (
            <section>
              <div className="ie-h">{t('文字')}</div>
              <Slider label={t('字号')} value={font.size} min={8} max={300} unit="px" onChange={(v) => setFont({ ...font, size: v })} />
              <div className="ie-seg">
                {[['sans', t('黑体')], ['serif', t('宋体')], ['mono', t('等宽')]].map(([k, n]) => (
                  <button key={k} className={font.family === k || (k === 'sans' && font.family === 'sans-serif') ? 'on' : ''} onClick={() => setFont({ ...font, family: k })}>{n}</button>
                ))}
              </div>
              <div className="ie-seg">
                <button className={font.bold ? 'on' : ''} onClick={() => setFont({ ...font, bold: !font.bold })}><b>{t('粗体')}</b></button>
                <button className={font.italic ? 'on' : ''} onClick={() => setFont({ ...font, italic: !font.italic })}><i>{t('斜体')}</i></button>
                <button className={font.bg ? 'on' : ''} onClick={() => setFont({ ...font, bg: !font.bg })}>{t('衬底')}</button>
              </div>
            </section>
          )}
          {!panel && tool === 'crop' && (
            <section>
              <div className="ie-h">{t('比例')}</div>
              <div className="ie-seg wrap">
                {ratios().map(([k, n]) => <button key={k} className={ratio === k ? 'on' : ''} onClick={() => setRatio(k)}>{n}</button>)}
              </div>
              <button className="ie-ghost wide" onClick={() => setCrop({ x: 0, y: 0, w: size.w, h: size.h })}>{t('全选')}</button>
              {crop && crop.w > 1 && <button className="ie-primary wide" onClick={applyCrop}><I n="check" s={14} />{t('裁剪为 {0} × {1}', Math.round(crop.w), Math.round(crop.h))}</button>}
            </section>
          )}
          {panel === 'adjust' && (
            <section className="ie-panel">
              <div className="ie-h">{t('滤镜')}</div>
              <div className="ie-looks">
                {looks().map(([f, n]) => (
                  <button key={n} className={look === f ? 'on' : ''} onClick={() => setLook(f)}>
                    <span className="ie-look" style={{ filter: f || 'none', ...(thumb ? { backgroundImage: `url(${thumb})`, backgroundSize: 'cover', backgroundPosition: 'center' } : {}) }} />{n}
                  </button>
                ))}
              </div>
              <div className="ie-h">{t('调色')}</div>
              {adjust().map(([k, n, lo, hi, , unit]) => (
                <Slider key={k} label={n} value={adj[k]} min={lo} max={hi} unit={unit} onChange={(v) => setAdj({ ...adj, [k]: v })} />
              ))}
              <div className="ie-row">
                <button className="ie-ghost" onClick={() => { setAdj(ADJ0); setLook(''); }}><I n="reset" s={14} />{t('还原')}</button>
                <button className="ie-primary" onClick={applyAdjust}><I n="check" s={14} />{t('应用')}</button>
              </div>
            </section>
          )}
          {panel === 'resize' && (
            <section className="ie-panel">
              <div className="ie-h">{t('改尺寸')}</div>
              <div className="ie-dims">
                <label>{t('宽')}<input type="number" min={1} max={12000} value={resize.w}
                  onChange={(e) => { const w = Number(e.target.value); setResize({ ...resize, w, h: resize.lock ? Math.round((w * size.h) / size.w) : resize.h }); }} /></label>
                <label>{t('高')}<input type="number" min={1} max={12000} value={resize.h}
                  onChange={(e) => { const h = Number(e.target.value); setResize({ ...resize, h, w: resize.lock ? Math.round((h * size.w) / size.h) : resize.w }); }} /></label>
              </div>
              <label className="ie-check"><input type="checkbox" checked={resize.lock} onChange={(e) => setResize({ ...resize, lock: e.target.checked })} />{t('保持比例')}</label>
              <div className="ie-seg wrap">
                {[25, 50, 75, 150, 200].map((p) => (
                  <button key={p} onClick={() => setResize({ ...resize, w: Math.round((size.w * p) / 100), h: Math.round((size.h * p) / 100) })}>{p}%</button>
                ))}
              </div>
              <div className="ie-row">
                <button className="ie-ghost" onClick={() => setPanel(null)}>{t('取消')}</button>
                <button className="ie-primary" onClick={applyResize}><I n="check" s={14} />{t('应用')}</button>
              </div>
            </section>
          )}
          <section className="ie-keys">
            <div className="ie-sub">{t('快捷键')}</div>
            <p>{t('空格拖动画面 · 滚轮缩放 · Ctrl+Z 撤销 · Ctrl+S 保存 · Esc 关闭')}</p>
          </section>
        </aside>
      </div>

      {asking && (
        <div className="ie-ask" role="alertdialog">
          <div className="ie-ask-card">
            <b>{t('改动还没保存')}</b>
            <p>{t('关掉的话，这次的修改就没了。原图一直没有动。')}</p>
            <div className="ie-row">
              <button className="ie-ghost" onClick={() => setAsking(false)}>{t('继续编辑')}</button>
              <button className="ie-ghost danger" onClick={close}>{t('不保存，关闭')}</button>
              <button className="ie-primary" onClick={() => save('png', true)}>{t('保存后关闭')}</button>
            </div>
          </div>
        </div>
      )}
    </div>,
    document.body,
  );
}
