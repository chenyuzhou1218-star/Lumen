import { useEffect, useRef, useState } from 'react';
import { Field, Modal, Segmented, Select, Switch } from './Controls.jsx';
import { Icon } from './icons.jsx';
import { t } from './i18n.js';

/* 设置 → 定时任务 (desktop/web_schedule.py, codedoctor/schedule.py). A task is the user's message with a time; it runs with
   the model, tier and approval chosen in the message box when it was made, as a new chat whose answer is the report. */

const BLANK = { name: '', text: '', when: { kind: 'daily', time: '09:00', days: [0, 1, 2, 3, 4], hours: 3, at: '' }, approval: 'ask', catch_up: true, notify: true };

function nextHour() {
  const d = new Date(Date.now() + 3600e3);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:00`;
}

function ScheduleForm({ sc, existing, act, close }) {
  const [f, setF] = useState(() => (existing
    ? { ...BLANK, ...existing, when: { ...BLANK.when, ...existing.when } }
    : { ...BLANK, when: { ...BLANK.when, at: nextHour() } }));
  const [why, setWhy] = useState('');
  const [usePick, setUsePick] = useState(false);
  const set = (patch) => setF({ ...f, ...patch });
  const when = (patch) => setF({ ...f, when: { ...f.when, ...patch } });
  const day = (d) => when({ days: f.when.days.includes(d) ? f.when.days.filter((x) => x !== d) : [...f.when.days, d].sort() });
  const ok = async () => {
    const data = { name: f.name, text: f.text, when: f.when, approval: f.approval, catch_up: f.catch_up, notify: f.notify };
    const r = existing ? await act('sched_update', { ...data, id: existing.id, use_current_pick: usePick }, true)
      : await act('sched_add', data, true);
    if (r && r.error) setWhy(r.error); else close();
  };
  return (
    <Modal title={existing ? t('编辑定时任务') : t('新建定时任务')} close={close} width={600} footer={<>
      <button type="button" className="btn" onClick={close}>{t('取消')}</button>
      <button type="button" className="btn primary" onClick={ok}>{existing ? t('确定') : t('建好')}</button>
    </>}>
      <div className="form">
        <Field label={t('要做的事')} note={t('和在输入框里写的一样，例如：跑一遍测试，有问题就修好，再给我一份报告')}>
          <textarea className="input" rows={4} value={f.text} onChange={(e) => set({ text: e.target.value })} />
        </Field>
        <Field label={t('名称')} note={t('列表和通知里显示；不写就用要做的事的第一行')}>
          <input className="input" value={f.name} onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label={t('什么时候')}>
          <Segmented value={f.when.kind} options={sc.kinds} onChange={(v) => when({ kind: v })} />
          <div className="when-row">
            {(f.when.kind === 'daily' || f.when.kind === 'weekly') && (
              <input className="input time" type="time" value={f.when.time} onChange={(e) => when({ time: e.target.value })} />
            )}
            {f.when.kind === 'weekly' && (
              <div className="days">
                {sc.weekdays.map((d) => (
                  <button key={d.value} type="button" className={`day${f.when.days.includes(d.value) ? ' on' : ''}`} onClick={() => day(d.value)}>{d.label}</button>
                ))}
              </div>
            )}
            {f.when.kind === 'hours' && (
              <label className="inline">{t('每隔')}<input className="input num" type="number" min={1} max={168} value={f.when.hours}
                onChange={(e) => when({ hours: Number(e.target.value) })} />{t('小时')}</label>
            )}
            {f.when.kind === 'once' && (
              <input className="input" type="datetime-local" value={f.when.at} onChange={(e) => when({ at: e.target.value })} />
            )}
          </div>
        </Field>
        <Field label={t('模型')} note={existing ? t('建的时候选的模型和档位') : t('用输入框里现在选的模型和档位')}>
          <p className="plain">{(existing && !usePick ? existing.model : sc.pick) || t('还没有选：先在输入框右下角选一个模型')}</p>
          {existing && sc.pick && existing.model !== sc.pick && (
            <Switch on={usePick} label={t('改成输入框里现在选的：{0}', sc.pick)} onChange={setUsePick} />
          )}
        </Field>
        <Field label={t('批准方式')} note={t('没人在电脑前时，“请求批准”的操作会等你同意（可以在手机上同意，见“通知与遥控”）')}>
          <Select value={f.approval} options={sc.approvals} onChange={(v) => set({ approval: v })} />
        </Field>
        <Switch on={f.catch_up} label={t('错过了就补跑')} note={t('Lumen 关着或电脑睡着时到了时间：下次打开 Lumen 时立刻补跑一次。关掉后只提示错过了。')}
          onChange={(v) => set({ catch_up: v })} />
        <Switch on={f.notify} label={t('做完后通知我的手机')} note={t('在“通知与遥控”里设置渠道')} onChange={(v) => set({ notify: v })} />
        {why && <p className="result bad"><Icon name="warn" size={14} /><span>{why}</span></p>}
      </div>
    </Modal>
  );
}

const TONE = { done: 'good', running: '', failed: 'bad', error: 'bad', stopped: 'warn', missed: 'warn', handed: '' };

function RunLine({ run, open }) {
  if (!run) return null;
  return (
    <p className="meta run-line">
      <span className={`tag ${TONE[run.status] || ''}`}>{run.label}</span>
      <span>{run.at}</span>
      {run.text && <span className="run-text" title={run.text}>{run.text}</span>}
      {run.task_id && <button type="button" className="link" onClick={open}>{t('打开报告')}</button>}
    </p>
  );
}

export function Schedules({ s, act, ask }) {
  const sc = s.schedules;
  const [editing, setEditing] = useState(null); // a task, or {} for a new one
  return (
    <>
      <div className="panel explain">
        <p><Icon name="clock" size={15} /><span>{t('Lumen 开着时，到时间自动交给团队，和你手动发消息一样：同一个项目、你选的模型或综合模式档位、你的批准方式。报告出现在一个新聊天里。')}</span></p>
        <p><Icon name="info" size={15} /><span>{t('Lumen 关着或电脑睡着时不会运行：下次打开 Lumen 时，错过的那一次立刻补跑（每个任务可以关掉补跑，只提示错过了）。别的项目的任务在后台单独运行，报告在那个项目的聊天里。')}</span></p>
      </div>
      <div className="section-bar">
        <b>{t('{0} 个定时任务', sc.items.length)}</b>
        <span className="grow" />
        <button className="btn primary" disabled={!sc.can_add} onClick={() => setEditing({})}><Icon name="plus" size={14} />{t('新建定时任务')}</button>
      </div>
      {sc.items.length === 0 && <p className="muted empty-note">{t('还没有定时任务。也可以直接在聊天里说“每天 9 点帮我……”，Lumen 会先问你要不要建。')}</p>}
      <div className="cards">
        {sc.items.map((x) => (
          <article key={x.id} className={`card${x.paused ? ' paused' : ''}`}>
            <header>
              <h4 title={x.text}>{x.name}</h4>
              <span className="tag">{x.describe}</span>
              {!x.here && <span className="tag">{t('项目：{0}', x.project)}</span>}
              {x.paused && <span className="tag warn">{t('已暂停')}</span>}
            </header>
            <p className="meta">{x.paused ? t('暂停中，不会运行') : x.next ? t('下次运行：{0}', x.next) : t('不会再运行')} · {x.model}</p>
            <RunLine run={x.last} open={() => act('sched_open', { id: x.id, task_id: x.last.task_id }, false)} />
            {x.missed && <RunLine run={x.missed} />}
            <footer>
              <button className="btn small" onClick={() => act('sched_run', { id: x.id })}><Icon name="play" size={12} />{t('立即运行一次')}</button>
              <button className="btn small" onClick={() => setEditing(x)}>{t('编辑')}</button>
              <button className="btn small" onClick={() => act('sched_pause', { id: x.id, paused: !x.paused })}>{x.paused ? t('继续') : t('暂停')}</button>
              <span className="grow" />
              <button className="btn small ghost danger" onClick={() => ask({ title: t('删除定时任务'), text: t('删除定时任务“{0}”？已经做完的报告还留在聊天里。', x.name),
                buttons: [{ label: t('取消') }, { label: t('删除'), danger: true, act: () => act('sched_delete', { id: x.id }) }] })}>{t('删除')}</button>
            </footer>
          </article>
        ))}
      </div>
      {editing && <ScheduleForm sc={sc} existing={editing.id ? editing : null} act={act} close={() => setEditing(null)} />}
    </>
  );
}

/* 设置 → 通知与遥控 (desktop/web_notify.py, codedoctor/notify.py). Secrets go to Windows Credential Manager and are never
   shown again; 发一条测试 sends one fixed line. Remote control answers only the one Telegram chat bound with the code. */

let probeToken = 0;
function useProbe(api, what) {
  const waiting = useRef({});
  useEffect(() => api.on('probed', (r) => {
    const done = waiting.current[r.token];
    if (done) { delete waiting.current[r.token]; done(r); }
  }), [api]);
  return (data) => new Promise((resolve) => {
    probeToken += 1;
    const id = `n${probeToken}`;
    waiting.current[id] = resolve;
    api.settingsProbe(what, data, id);
  });
}

function Outcome({ r }) {
  if (!r) return null;
  return <p className={`result ${r.busy ? 'busy' : r.ok ? 'good' : 'bad'}`}>{r.busy ? <span className="spin" /> : <Icon name={r.ok ? 'check' : 'warn'} size={14} />}<span>{r.text}</span></p>;
}

function Secret({ saved, placeholder, onSave, onDrop }) {
  const [v, setV] = useState('');
  return (
    <div className="secret-row">
      <input className="input mono" type="password" autoComplete="off" value={v} placeholder={saved ? t('已保存（留空表示不修改）') : placeholder}
        onChange={(e) => setV(e.target.value)} />
      <button type="button" className="btn small" disabled={!v.trim()} onClick={async () => { if (await onSave(v)) setV(''); }}>{t('保存')}</button>
      {saved && <button type="button" className="btn small ghost danger" onClick={onDrop}>{t('删除')}</button>}
    </div>
  );
}

function Text({ value, onDone, placeholder, mono, type }) {
  const [v, setV] = useState(value ?? '');
  useEffect(() => setV(value ?? ''), [value]);
  return <input className={`input${mono ? ' mono' : ''}`} type={type || 'text'} value={v} placeholder={placeholder}
    onChange={(e) => setV(e.target.value)} onBlur={() => { if (String(v) !== String(value ?? '')) onDone(v); }} />;
}

export function Notify({ api, s, act, ask }) {
  const n = s.notify;
  const test = useProbe(api, 'notify_test');
  const [res, setRes] = useState({});
  const set = (key, value) => act('notify_set', { key, value }, false);
  const secret = async (channel, value) => { const r = await act('notify_secret', { channel, value }); return r && !r.error; };
  const drop = (channel) => ask({ title: t('删除'), text: t('从 Windows 凭据管理器里删除这个渠道保存的密钥？'),
    buttons: [{ label: t('取消') }, { label: t('删除'), danger: true, act: () => act('notify_drop', { channel }) }] });
  const send = async (channel) => {
    setRes((x) => ({ ...x, [channel]: { busy: true, text: t('正在发送……') } }));
    const r = await test({ channel });
    setRes((x) => ({ ...x, [channel]: r }));
  };
  const tg = n.telegram;
  return (
    <>
      <div className="panel explain">
        <p><Icon name="bell" size={15} /><span>{t('长任务做完、没做完、需要你同意时，推送到手机。密钥只保存在 Windows 凭据管理器，不写进配置文件。改了立刻生效。')}</span></p>
      </div>

      <div className="section-bar"><b>Telegram</b><span className="grow" /><span className={`tag ${tg.bound ? 'good' : ''}`}>{tg.bound ? t('已绑定 {0}', tg.chat_name ? '@' + tg.chat_name : '') : t('还没绑定')}</span></div>
      <div className="panel">
        <Switch on={tg.on} label={t('用 Telegram 机器人通知我')} note={t('也可以用它遥控：发新任务、看进度、同意或拒绝、停止')} onChange={(v) => set('telegram.on', v)} />
        <Field label={t('机器人 token')} note={t('BotFather 给的那一串')}>
          <Secret saved={tg.saved} placeholder="123456789:AA…" onSave={(v) => secret('telegram', v)} onDrop={() => drop('telegram')} />
        </Field>
        <Field label={t('绑定你的聊天')} note={t('只有绑定的这一个聊天能收到通知和遥控 Lumen，别人发来的消息一律不理')}>
          {tg.bound ? (
            <div className="row-btns"><span className="plain">{t('已绑定 {0}', tg.chat_name ? '@' + tg.chat_name : '')}</span>
              <button type="button" className="btn small ghost" onClick={() => act('notify_unbind', {})}>{t('解除绑定')}</button></div>
          ) : tg.code ? (
            <p className="plain">{t('在 Telegram 里打开你的机器人，把这 6 位数发给它（10 分钟内有效）：')} <b className="mono big-code">{tg.code}</b>
              <button type="button" className="link" onClick={() => act('notify_code', {})}>{t('刷新状态')}</button></p>
          ) : (
            <button type="button" className="btn small" disabled={!tg.saved} onClick={() => act('notify_code', {})}>{t('生成绑定码')}</button>
          )}
        </Field>
        <Switch on={tg.remote} label={t('允许从手机遥控')} note={t('关掉后只收通知，不接受任何命令')} onChange={(v) => set('telegram.remote', v)} />
        {tg.error && <p className="result bad"><Icon name="warn" size={14} /><span>{tg.error}</span></p>}
        <Field label={t('测试')}><button type="button" className="btn small" disabled={!tg.saved || !tg.bound} onClick={() => send('telegram')}>{t('发一条测试')}</button><Outcome r={res.telegram} /></Field>
        <details className="howto">
          <summary>{t('怎么建 Telegram 机器人')}</summary>
          <ol className="steps-list">
            <li>{t('在 Telegram 里搜索 @BotFather，发 /newbot，按提示给机器人起名字。')}</li>
            <li>{t('BotFather 会回一串 token（像 123456789:AA…）。复制它，粘贴到上面的“机器人 token”，点“保存”。')}</li>
            <li>{t('点“生成绑定码”，在 Telegram 里打开你的机器人，把 6 位数发给它。看到“已绑定”就好了。')}</li>
            <li>{t('点“发一条测试”。以后直接给机器人发一句话就是新任务；发“帮助”看所有命令。')}</li>
          </ol>
        </details>
      </div>

      <div className="section-bar"><b>{t('邮件（SMTP）')}</b></div>
      <div className="panel">
        <Switch on={n.email.on} label={t('用邮件通知我')} onChange={(v) => set('email.on', v)} />
        <Field label={t('SMTP 服务器')} note={t('例如 smtp.qq.com、smtp.163.com、smtp.gmail.com')}><Text value={n.email.host} mono onDone={(v) => set('email.host', v)} /></Field>
        <Field label={t('端口和加密')}>
          <div className="row-btns"><Text value={n.email.port} type="number" onDone={(v) => set('email.port', Number(v) || 0)} />
            <Select value={n.email.security} options={n.security} onChange={(v) => set('email.security', v)} /></div>
        </Field>
        <Field label={t('登录名')}><Text value={n.email.user} mono placeholder="you@example.com" onDone={(v) => set('email.user', v)} /></Field>
        <Field label={t('密码或授权码')} note={t('QQ 邮箱、163 等要用邮箱设置里生成的授权码，不是登录密码')}>
          <Secret saved={n.email.saved} placeholder={t('粘贴密码或授权码')} onSave={(v) => secret('email', v)} onDrop={() => drop('email')} />
        </Field>
        <Field label={t('发件人')} note={t('不写就用登录名')}><Text value={n.email.sender} mono onDone={(v) => set('email.sender', v)} /></Field>
        <Field label={t('收件人')} note={t('几个地址用逗号隔开')}><Text value={n.email.to} mono onDone={(v) => set('email.to', v)} /></Field>
        <Field label={t('测试')}><button type="button" className="btn small" disabled={!n.email.host || !n.email.to} onClick={() => send('email')}>{t('发一条测试')}</button><Outcome r={res.email} /></Field>
      </div>

      <div className="section-bar"><b>{t('企业微信群机器人')}</b></div>
      <div className="panel">
        <Switch on={n.wecom.on} label={t('发到企业微信群')} note={t('在群设置里“添加群机器人”，复制它的 Webhook 地址')} onChange={(v) => set('wecom.on', v)} />
        <Field label={t('Webhook 地址')} note={t('地址里带着机器人的密钥，也只存在凭据管理器里')}>
          <Secret saved={n.wecom.saved} placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…" onSave={(v) => secret('wecom', v)} onDrop={() => drop('wecom')} />
        </Field>
        <Field label={t('测试')}><button type="button" className="btn small" disabled={!n.wecom.saved} onClick={() => send('wecom')}>{t('发一条测试')}</button><Outcome r={res.wecom} /></Field>
      </div>

      <div className="section-bar"><b>{t('推送哪些事')}</b></div>
      <div className="panel">
        {n.event_names.map((e) => (
          <Switch key={e.value} on={!!n.events[e.value]} label={e.label} onChange={(v) => set(`events.${e.value}`, v)} />
        ))}
        <Field label={t('做完和没做完')} note={t('只推送用时较长的任务，免得一问一答也响')}>
          <Select value={n.min_minutes} options={n.minutes} onChange={(v) => set('min_minutes', v)} />
        </Field>
      </div>
    </>
  );
}

/* 设置 → 更新 (desktop/web_update.py, codedoctor/update.py). Nothing is downloaded or replaced without the user's yes; the
   old version stays beside the new one, to go back to. Their data is in CODEDOCTOR_HOME and never touched. */

export function Updates({ api, s, act, ask }) {
  const u = s.updates;
  const test = useProbe(api, 'update_check');
  const [res, setRes] = useState(null);
  const busy = u.job.state === 'downloading' || u.job.state === 'checking';
  useEffect(() => { // while it downloads, the page asks again every second
    if (!busy) return undefined;
    const id = setInterval(() => act('update_poll', {}, true), 1000);
    return () => clearInterval(id);
  }, [busy]); // eslint-disable-line react-hooks/exhaustive-deps
  const check = async () => { setRes({ busy: true, text: t('正在检查……') }); const r = await test({}); setRes(r); act('update_poll', {}, true); };
  const info = u.info || {};
  const pct = u.job.total ? Math.round((u.job.got / u.job.total) * 100) : 0;
  const yes = () => ask({ title: t('下载新版本'), text: t('下载 Lumen {0}（{1} MB）？下载后会核对大小和 SHA256，解压到程序文件夹旁边；重启 Lumen 时换过去，旧版本留着可以退回。', info.latest, u.size_mb),
    buttons: [{ label: t('取消') }, { label: t('下载'), primary: true, act: () => act('update_download', {}) }] });
  const swap = () => ask({ title: t('重启并换到新版本'), text: t('Lumen 会关掉，换成 {0} 后自动重新打开。你的项目、聊天和设置都在 {1}，不受影响。', (u.staged || {}).version, s.updates.data_home),
    buttons: [{ label: t('稍后') }, { label: t('立即重启'), primary: true, act: () => act('update_switch', {}) }] });
  const back = () => ask({ title: t('退回上一个版本'), text: t('Lumen 会关掉，换回 {0} 后自动重新打开。现在这个版本会留着，可以再换回来。', (u.previous || {}).version),
    buttons: [{ label: t('取消') }, { label: t('退回'), danger: true, act: () => act('update_rollback', {}) }] });
  return (
    <>
      <div className="panel explain">
        <p><Icon name="refresh" size={15} /><span>{t('从 GitHub 上 Lumen 的正式发布检查新版本。只有你点了“下载”才会下载，下载后核对文件大小和 SHA256；新版本解压到程序文件夹旁边，重启时换过去，旧版本留一份可以退回。')}</span></p>
        <p><Icon name="lock" size={15} /><span>{t('你的项目、聊天、设置和记忆都在 {0}，不在程序文件夹里，更新不会动它们。', u.data_home)}</span></p>
      </div>
      <div className="section-bar"><b>{t('现在的版本：{0}', u.current)}</b><span className="grow" /><span className="tag">{u.portable ? t('便携版') : u.package ? t('安装包') : t('源码运行')}</span></div>
      <div className="panel">
        <Switch on={u.auto_check} label={t('启动时检查新版本')} note={t('一天最多查一次，只提示，不自动下载')} onChange={(v) => act('update_auto', { on: v })} disabled={!u.portable && !u.package} />
        <Field label={t('检查更新')} note={u.last_check ? t('上次检查：{0}', u.last_check) : ''}>
          <div className="row-btns"><button type="button" className="btn small" disabled={busy} onClick={check}>{t('现在检查')}</button></div>
          {res && <p className={`result ${res.busy ? 'busy' : res.ok ? 'good' : 'bad'}`}>{res.busy ? <span className="spin" /> : <Icon name={res.ok ? 'check' : 'warn'} size={14} />}<span>{res.text}</span></p>}
        </Field>
        {!u.portable && !u.package && <p className="muted pad">{t('这个 Lumen 是从源码运行的，不是便携版：用 git pull 更新。')}</p>}
        {u.package && (
          <Field label={info.newer ? t('新版本 {0}', info.latest) : t('更新')} note={t('这个 Lumen 是用安装包装的：下载新的安装包装上就更新了。')}>
            {info.newer && info.page && <div className="row-btns"><button type="button" className="btn small primary" onClick={() => api.openLink(info.page)}><Icon name="download" size={14} />{t('打开下载页')}</button></div>}
          </Field>
        )}
        {info.newer && u.portable && !u.staged && (
          <Field label={t('新版本 {0}', info.latest)} note={[info.published, t('{0} MB', u.size_mb), info.sha256 ? t('有 SHA256') : t('发布里没有 SHA256，只核对大小')].filter(Boolean).join(' · ')}>
            {u.job.state === 'downloading' ? (
              <div className="row-btns"><div className="bar"><i style={{ width: `${pct}%` }} /></div><span className="muted-inline">{pct}%</span>
                <button type="button" className="btn small ghost" onClick={() => act('update_cancel', {})}>{t('取消')}</button></div>
            ) : (
              <div className="row-btns"><button type="button" className="btn small primary" onClick={yes}><Icon name="download" size={14} />{t('下载')}</button>
                {info.page && <button type="button" className="link" onClick={() => api.openLink(info.page)}>{t('发布说明')}</button>}</div>
            )}
            {info.notes && <pre className="code-block notes">{info.notes}</pre>}
          </Field>
        )}
        {u.job.state === 'error' && <p className="result bad"><Icon name="warn" size={14} /><span>{u.job.error}</span></p>}
        {u.staged && (
          <Field label={t('已准备好 {0}', u.staged.version)} note={t('解压在 {0}', u.staged.folder)}>
            <div className="row-btns"><button type="button" className="btn small primary" onClick={swap}>{t('重启并换到新版本')}</button></div>
          </Field>
        )}
        {u.previous && (
          <Field label={t('上一个版本：{0}', u.previous.version)} note={u.previous.folder}>
            <div className="row-btns"><button type="button" className="btn small ghost" onClick={back}>{t('退回这个版本')}</button></div>
          </Field>
        )}
      </div>
    </>
  );
}

/* 设置 → MCP 服务 (desktop/web_mcp.py, codedoctor/mcp_server.py): the lines to add the Lumen team to other AI programs. */

function Copyable({ api, label, note, text }) {
  const [done, setDone] = useState(false);
  return (
    <Field label={label} note={note} wide>
      <pre className="code-block">{text}</pre>
      <div className="row-btns"><button type="button" className="btn small" onClick={() => { api.copy(text); setDone(true); setTimeout(() => setDone(false), 1400); }}>
        <Icon name={done ? 'check' : 'copy'} size={14} />{done ? t('已复制') : t('复制')}</button></div>
    </Field>
  );
}

export function Mcp({ api, s }) {
  const m = s.mcp;
  return (
    <>
      <div className="panel explain">
        <p><Icon name="plug" size={15} /><span>{t('Lumen 团队是一个标准的 MCP 服务（stdio）。加到 Claude Code、Codex 或 OpenClaw 里以后，它们可以列出项目、发起任务（可选模型、引擎或综合模式档位）、查进度、取结果（回答、改动、测试）和撤回。')}</span></p>
        <p><Icon name="info" size={15} /><span>{t('项目开在这个窗口里时，任务交给窗口运行，和你在输入框里发的一样：你看得到，需要批准的操作照你的批准方式问你。项目没开时，任务在 MCP 服务自己的进程里运行。')}</span></p>
      </div>
      <div className="panel">
        <Copyable api={api} label="Claude Code" note={t('在终端里运行一次；之后在 Claude Code 里输入 /mcp 能看到 lumen')} text={m.claude} />
        <Copyable api={api} label="Codex" note={t('加到 Codex 的 config.toml（在你的用户文件夹下的 .codex 文件夹里）')} text={m.codex} />
        <Copyable api={api} label={t('OpenClaw 和其他客户端')} note={t('大多数客户端认这种 mcpServers 写法')} text={m.json} />
        <Field label={t('工具')}><p className="plain mono small-text">{m.tools.join(' · ')}</p></Field>
      </div>
    </>
  );
}
