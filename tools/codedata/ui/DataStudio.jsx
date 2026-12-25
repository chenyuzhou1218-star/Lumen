/* CodeData's own body: pick a file, pick what to look at, get the report. The script it writes stays one click away (代码). */
import { useEffect, useState } from 'react';
import { call } from './kit/bridge.js';
import { Button, Card, Empty, Notes, Select, Split } from './kit/controls.jsx';
import { Icon } from './kit/icons.jsx';

const KIND = { number: '数字', date: '日期', text: '文字' };

export function DataStudio({ cfg, st, size }) {
  const [files, setFiles] = useState([]);
  const [report, setReport] = useState('');
  const [file, setFile] = useState('');
  const [info, setInfo] = useState(null);
  const [pick, setPick] = useState({ value: '', date: '', by: [] });
  const [wait, setWait] = useState(false);

  const list = () => call('files').then((r) => { if (!r) return; setFiles(r.files || []); setReport(r.report || ''); setFile((f) => (r.files || []).includes(f) ? f : (r.files || [])[0] || ''); });
  useEffect(() => { list(); }, [st.where, st.running, st.pictures_key, st.status && st.status.text]);
  useEffect(() => {
    setInfo(null);
    if (!file) return;
    setWait(true);
    call('columns', { file }).then((r) => { setWait(false); setInfo(r); if (r && r.likely) setPick({ value: r.likely.value, date: r.likely.date, by: r.likely.groups }); });
  }, [file, st.where]);

  const cols = (info && info.columns) || [];
  const of = (k) => cols.filter((c) => c.kind === k);
  const flip = (n) => setPick((p) => ({ ...p, by: p.by.includes(n) ? p.by.filter((x) => x !== n) : [...p.by, n].slice(-5) }));
  const left = (
    <Card title="数据" icon="chart" chip={info && info.rows ? `${info.rows.toLocaleString()} 行` : ''} tools={<Button kind="ghost" small icon="plus" onClick={() => call('add_file').then(list)}>加入文件</Button>}>
      {!files.length ? <Empty icon="file" title="还没有数据" hint="把 Excel 或 CSV 加进来，选好看哪几列，就能出一份报告。原文件不会被改动。"><Button kind="primary" icon="plus" onClick={() => call('add_file').then(list)}>加入文件</Button></Empty>
        : <div className="data-form">
          {files.length > 1 && <label className="lbl"><span>哪一份</span><Select value={file} options={files.map((f) => ({ value: f, label: f }))} onChange={setFile} /></label>}
          {wait && <p className="hint"><span className="spin" /> 正在看 {file}…</p>}
          {info && info.error && <div className="data-warn bad"><Icon name="warn" size={14} /><span>{info.error}</span></div>}
          {cols.length > 0 && <>
            <label className="lbl"><span>看哪个数</span><Select value={pick.value} options={[...of('number').map((c) => ({ value: c.name, label: c.name, hint: c.about })), { value: '', label: '不看数，只数有多少条' }]} onChange={(v) => setPick({ ...pick, value: v })} /></label>
            <label className="lbl"><span>按哪一列看走势</span><Select value={pick.date} options={[...of('date').map((c) => ({ value: c.name, label: c.name, hint: c.about })), { value: '', label: '不看时间' }]} onChange={(v) => setPick({ ...pick, date: v })} /></label>
            <div className="lbl"><span>按什么分开看（最多 5 个）</span><div className="chips-pick">{cols.filter((c) => c.kind === 'text' && c.unique > 1 && c.unique < info.rows * 0.5).map((c) => <button key={c.name} type="button" className={pick.by.includes(c.name) ? 'on' : ''} title={c.about} onClick={() => flip(c.name)}><b data-raw>{c.name}</b><small>{`${c.unique} 种`}</small></button>)}</div></div>
            <Button kind="primary" icon="play" disabled={!!st.running} onClick={() => call('auto', { file, ...pick })}>{st.running ? '正在做…' : '做报告'}</Button>
            {(info.warnings || []).length > 0 && <div className="lbl"><span>这份数据要留意的地方</span>{info.warnings.slice(0, 6).map((w, i) => <div key={i} className="data-warn"><Icon name="warn" size={14} /><span>{w}</span></div>)}</div>}
            <details className="data-cols"><summary>每一列是什么</summary><table><tbody>{cols.map((c) => <tr key={c.name}><td data-raw>{c.name}</td><td>{KIND[c.kind] || c.kind}</td><td data-raw>{c.about}</td><td>{c.missing ? `缺 ${c.missing}` : ''}</td></tr>)}</tbody></table></details>
          </>}
        </div>}
    </Card>);
  const right = (
    <Card title="报告" icon="page" tools={(st.opens || []).filter((o) => o.ok).map((o) => <Button key={o.rel} kind="ghost" small icon="open" onClick={() => call('open_rel', { rel: o.rel })}>{o.label}</Button>)}>
      {report ? <iframe key={report} className="data-report" title="报告" src={report} /> : <Empty icon="chart" title="还没有报告" hint="左边选好以后点“做报告”。做好会显示在这里，也有 PDF 和每组的 Excel。" />}
      {(st.notes || []).length > 0 && st.notes.some((n) => n.kind === 'error') && size.h > 560 && <div className="data-notes"><Notes items={st.notes.filter((n) => n.kind === 'error')} /></div>}
    </Card>);
  return size.w < 760 ? <div className="data-slim">{left}{right}</div> : <Split name="CodeData:studio" first={0.36} min={300} minSecond={340}>{left}{right}</Split>;
}
