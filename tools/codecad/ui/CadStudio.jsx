/* CodeCAD's own body: the sizes of the part on the left, the part itself on the right (turn it with the mouse), its drawing one click away. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { call } from './kit/bridge.js';
import { Button, Card, Empty, Notes, Split } from './kit/controls.jsx';
import { Params } from './kit/Params.jsx';

const VS = 'attribute vec3 p,n;uniform mat4 m;uniform mat3 r;varying vec3 v;void main(){v=r*n;gl_Position=m*vec4(p,1.);}';
const FS = 'precision mediump float;varying vec3 v;uniform vec3 c;void main(){vec3 n=normalize(v);if(!gl_FrontFacing)n=-n;float a=max(dot(n,normalize(vec3(.35,.75,.65))),0.),b=max(dot(n,normalize(vec3(-.7,.1,.4))),0.);float e=pow(1.-abs(n.z),3.);gl_FragColor=vec4(c*(.36+.62*a+.18*b)-e*.10,1.);}';

/* Binary STL files, shown solid. Returns null from `make` where there is no WebGL: the picture is shown instead. */
function make(canvas) {
  const gl = canvas.getContext('webgl', { antialias: true, alpha: true });
  if (!gl) return null;
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); return o; };
  const pr = gl.createProgram();
  gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(pr); gl.useProgram(pr);
  gl.enable(gl.DEPTH_TEST);
  const buf = gl.createBuffer(), at = (n) => gl.getAttribLocation(pr, n), un = (n) => gl.getUniformLocation(pr, n);
  let count = 0, size = 1, mid = [0, 0, 0];
  const view = { a: -0.7, b: 0.95, zoom: 1, x: 0, y: 0 };
  const draw = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight, k = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(w * k) || canvas.height !== Math.round(h * k)) { canvas.width = Math.round(w * k); canvas.height = Math.round(h * k); }
    gl.viewport(0, 0, canvas.width, canvas.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (!count || !w || !h) return;
    const ca = Math.cos(view.a), sa = Math.sin(view.a), cb = Math.cos(view.b), sb = Math.sin(view.b);
    const r = [ca, sa * cb, sa * sb, -sa, ca * cb, ca * sb, 0, sb, -cb].map((v, i) => (i === 8 ? cb : i === 7 ? sb : v));   // columns: x, y, z of the part as the eye has them
    const R = [ca, -sa, 0, sa * cb, ca * cb, sb, -sa * sb, -ca * sb, cb];  // rows
    const s = 1.75 * view.zoom / size, sx = s * Math.min(1, h / w), sy = s * Math.min(1, w / h);
    const row = (i, f) => [R[i * 3] * f, R[i * 3 + 1] * f, R[i * 3 + 2] * f];
    const X = row(0, sx), Y = row(1, sy), Z = row(2, -s * 0.2), dot = (q) => -(q[0] * mid[0] + q[1] * mid[1] + q[2] * mid[2]);
    gl.uniformMatrix4fv(un('m'), false, [X[0], Y[0], Z[0], 0, X[1], Y[1], Z[1], 0, X[2], Y[2], Z[2], 0, dot(X) + view.x, dot(Y) + view.y, dot(Z), 1]);
    gl.uniformMatrix3fv(un('r'), false, [R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8]]);
    const dark = document.documentElement.dataset.mode === 'dark';
    gl.uniform3fv(un('c'), dark ? [0.78, 0.81, 0.88] : [0.80, 0.83, 0.89]);
    gl.drawArrays(gl.TRIANGLES, 0, count);
    void r;
  };
  const load = (parts) => {
    const out = []; let shift = 0; const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
    for (const p of parts) {
      const bin = atob(p.stl), b = new Uint8Array(bin.length);
      for (let i = 0; i < b.length; i++) b[i] = bin.charCodeAt(i);
      const d = new DataView(b.buffer), n = d.getUint32(80, true);
      let l = 1e9, h = -1e9;
      for (let i = 0; i < n; i++) for (let k = 0; k < 3; k++) { const x = d.getFloat32(96 + i * 50 + k * 12, true); l = Math.min(l, x); h = Math.max(h, x); }
      for (let i = 0; i < n; i++) for (let k = 0; k < 3; k++) {
        const o = 96 + i * 50 + k * 12, q = [d.getFloat32(o, true) - l + shift, d.getFloat32(o + 4, true), d.getFloat32(o + 8, true)];
        out.push(q[0], q[1], q[2], d.getFloat32(84 + i * 50, true), d.getFloat32(88 + i * 50, true), d.getFloat32(92 + i * 50, true));
        for (let j = 0; j < 3; j++) { lo[j] = Math.min(lo[j], q[j]); hi[j] = Math.max(hi[j], q[j]); }
      }
      shift += (h - l) * 1.2 + 4;
    }
    count = out.length / 6; mid = lo.map((v, j) => (v + hi[j]) / 2); size = Math.max(1, Math.hypot(...lo.map((v, j) => hi[j] - v)));
    gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(out), gl.STATIC_DRAW);
    for (const [n, o] of [['p', 0], ['n', 12]]) { gl.enableVertexAttribArray(at(n)); gl.vertexAttribPointer(at(n), 3, gl.FLOAT, false, 24, o); }
    draw();
  };
  return { draw, load, view };
}

function Solid({ stamp, fallback }) {
  const ref = useRef(null), gl = useRef(null), [flat, setFlat] = useState(false);
  useEffect(() => {
    gl.current = make(ref.current);
    if (!gl.current) { setFlat(true); return undefined; }
    const ro = new ResizeObserver(() => gl.current.draw());
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  useEffect(() => { if (!flat) call('model').then((r) => r && r.parts && gl.current && gl.current.load(r.parts)); }, [stamp, flat]);
  const drag = (e) => {
    const v = gl.current.view, x0 = e.clientX, y0 = e.clientY, a = v.a, b = v.b, px = v.x, py = v.y, pan = e.button === 2 || e.shiftKey, box = ref.current.getBoundingClientRect();
    const move = (q) => {
      if (pan) { v.x = px + (q.clientX - x0) * 2 / box.width; v.y = py - (q.clientY - y0) * 2 / box.height; } else { v.a = a + (q.clientX - x0) * 0.01; v.b = Math.max(0, Math.min(Math.PI, b - (q.clientY - y0) * 0.01)); }
      gl.current.draw();
    };
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  };
  if (flat) return fallback;
  return <canvas ref={ref} className="cad-view" title="拖动转着看，滚轮放大，按住 Shift 拖动是平移，双击还原" onPointerDown={drag} onContextMenu={(e) => e.preventDefault()}
    onWheel={(e) => { const v = gl.current.view; v.zoom = Math.max(0.3, Math.min(12, v.zoom * (e.deltaY > 0 ? 0.9 : 1.1))); gl.current.draw(); }}
    onDoubleClick={() => { Object.assign(gl.current.view, { a: -0.7, b: 0.95, zoom: 1, x: 0, y: 0 }); gl.current.draw(); }} />;
}

export function CadStudio({ cfg, st, text, edit, size }) {
  const [auto, setAuto] = useState(true), [tab, setTab] = useState('solid'), first = useRef(text), timer = useRef(0);
  const pictures = st.pictures || [], sheets = pictures.filter((p) => /-drawing$/.test(p.name)), photo = pictures.find((p) => p.name === 'latest');
  const [sheet, setSheet] = useState(0);
  const build = useCallback(() => call('run', { index: 0, values: {} }), []);
  const change = (t) => { if (t === text) return; first.current = t; edit(t); clearTimeout(timer.current); if (auto) timer.current = setTimeout(build, 900); };
  useEffect(() => () => clearTimeout(timer.current), []);
  const facts = (st.notes || []);
  const left = (
    <Card title="尺寸" icon="cube" tools={<label className="tick small"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /><span>改了就重新生成</span></label>}>
      <div className="cad-form"><Params text={text} onChange={change} unit="mm" />
        <Button kind="primary" icon="play" disabled={!!st.running} onClick={build}>{st.running ? '正在生成…' : '生成零件'}</Button>
        {facts.length > 0 && <div className="cad-facts"><Notes items={facts} /></div>}</div>
    </Card>);
  const none = <Empty icon="cube" title="还没有零件" hint="点“生成零件”。做好以后可以在这里转着看。" />;
  const shot = photo ? <div className="picture"><img src={photo.url} alt="" draggable={false} /></div> : none;
  const right = (
    <Card title="零件" icon="eye" tools={<>
      {tab === 'sheet' && sheets.length > 1 && <Button kind="ghost" small onClick={() => setSheet((sheet + 1) % sheets.length)}>下一张</Button>}
      <div className="seg small"><button className={tab === 'solid' ? 'on' : ''} onClick={() => setTab('solid')}>模型</button><button className={tab === 'sheet' ? 'on' : ''} onClick={() => setTab('sheet')}>图纸</button></div></>}>
      {!pictures.length ? none : tab === 'solid' ? <Solid stamp={st.pictures_key + (photo ? photo.url : '')} fallback={shot} />
        : sheets.length ? <div className="picture"><img src={sheets[Math.min(sheet, sheets.length - 1)].url} alt="" draggable={false} /></div> : <Empty icon="file" title="还没有图纸" hint="重新生成一次就有了。" />}
    </Card>);
  return size.w < 760 ? <div className="cad-slim">{right}{left}</div> : <Split name="CodeCAD:studio" first={0.32} min={270} minSecond={340}>{left}{right}</Split>;
}
