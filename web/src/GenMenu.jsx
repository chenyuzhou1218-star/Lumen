import { useState } from 'react';
import { Icon } from './icons.jsx';
import { t } from './i18n.js';

export const GEN_ICON = { video: 'film', image: 'image', audio: 'wave' };

/* 生成模型, a button of its own beside the chat model: for video, picture and audio, which of the generation services set up in
   设置 → 生成服务 (and which of its models) makes the file when the chat model asks for one. Each kind is one line that opens
   its list: 不用, then every service with its models. A service that does not list its models (the user types them) has a
   box for a model name, kept in that service, and a link to where the service names them. */
export function GenMenu({ gen, where, api, setBox, setWhy }) {
  const [open, setOpen] = useState(null);
  const [typed, setTyped] = useState({});
  if (!gen || !gen.kinds || !gen.kinds.length) return null;
  const choose = async (kind, pick) => { setWhy(''); setBox(await api.setGen(where, kind, pick)); };
  const save = async (kind, svc) => {
    const name = (typed[svc.id] || '').trim();
    if (!name) return;
    const r = await api.setGenModel(where, kind, svc.id, name);
    setBox(r);
    if (r && r.gen_error) { setWhy(r.gen_error); return; }
    setWhy('');
    setTyped((now) => ({ ...now, [svc.id]: '' }));
  };
  const shown = (k) => {
    if (k.off) return t('不用');
    const at = k.pick.indexOf('/');
    if (at < 0) return t('还没选');
    const svc = k.services.find((s) => s.id === k.pick.slice(0, at));
    return `${svc ? svc.name : k.pick.slice(0, at)} · ${k.pick.slice(at + 1)}`;
  };
  return (
    <div className="gen">
      <div className="pop-head">{t('生成模型')}</div>
      {gen.kinds.map((k) => (
        <div key={k.kind} className={`gen-kind${open === k.kind ? ' open' : ''}`}>
          <button type="button" className="gen-row" aria-expanded={open === k.kind} onClick={() => setOpen(open === k.kind ? null : k.kind)}>
            <span className="gen-ic"><Icon name={GEN_ICON[k.kind]} size={15} /></span>
            <span className="gen-name">{k.label}</span>
            <span className={`gen-val${k.pick && !k.off ? '' : ' none'}`} title={shown(k)}>{shown(k)}</span>
            <Icon name="chev" size={13} />
          </button>
          {open === k.kind && (
            <div className="gen-list">
              <button type="button" className={`item${k.off ? ' current' : ''}`} onClick={() => choose(k.kind, 'none')}>
                <span>{t('不用')}</span>{k.off && <Icon name="check" className="ok" />}
              </button>
              {k.services.map((svc) => (
                <div key={svc.id} className="gen-svc">
                  <div className="gen-svc-name">{svc.name}</div>
                  {svc.models.map((m) => {
                    const on = k.pick === `${svc.id}/${m}`;
                    return (
                      <button type="button" key={m} className={`item${on ? ' current' : ''}`} onClick={() => choose(k.kind, `${svc.id}/${m}`)}>
                        <span className="gen-model">{m}</span>{on && <Icon name="check" className="ok" />}
                      </button>
                    );
                  })}
                  {svc.models.length === 0 && <div className="gen-empty">{t('这个服务没有列出模型，填一个模型名：')}</div>}
                  {(!svc.lists || svc.models.length === 0) && (
                    <div className="gen-type">
                      <input value={typed[svc.id] || ''} placeholder={t('填写模型名')} spellCheck={false} maxLength={200}
                        onChange={(e) => setTyped((now) => ({ ...now, [svc.id]: e.target.value }))}
                        onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); save(k.kind, svc); } }} />
                      <button type="button" className="gen-save" disabled={!(typed[svc.id] || '').trim()} onClick={() => save(k.kind, svc)}>{t('保存')}</button>
                      {svc.docs && (
                        <button type="button" className="gen-docs" onClick={() => api.openLink(svc.docs)} title={svc.docs}>
                          {t('查看文档')}<Icon name="external" size={12} />
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

/* The button beside the model in the box: 生成, then what makes the files now (a picture for each kind, its name when there
   is only one), or 不用 when nothing does. */
export function GenTag({ gen, onClick, open }) {
  const tags = (gen && gen.tags) || [];
  const one = tags.length === 1;
  const title = tags.length ? tags.map((x) => `${x.service} · ${x.model}`).join('\n') : t('不用');
  return (
    <button type="button" className={`pill gen${open ? ' on' : ''}${tags.length ? '' : ' unused'}`} onClick={onClick}
      title={`${t('生成模型')}\n${title}`} aria-label={t('生成模型')}>
      <span className="g">{t('生成')}</span>
      {tags.map((x) => <Icon key={x.kind} name={GEN_ICON[x.kind]} size={14} />)}
      {one && <span>{tags[0].model}</span>}
      {!tags.length && <span className="lv">{t('不用')}</span>}
      <Icon name="chev" size={13} />
    </button>
  );
}
