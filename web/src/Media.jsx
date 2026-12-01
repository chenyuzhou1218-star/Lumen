/* What a generation service made, in the chat itself (the user, 2026-11-28: it plays right in the window, no tool, and
   refined). A video plays from the WebM preview the view can play (generation/preview.py); our own controls, a big play
   button, a scrubber that thickens under the pointer, and an enlarged view over the whole window (Esc or a click outside
   closes it). A picture opens large on a click; audio gets a slim player of its own. Under each: the file, its size and
   service, and two buttons: show it in its folder, open it in the computer's own program. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Icon } from './icons.jsx';
import { t } from './i18n.js';
import { ImageEditor } from './ImageEditor.jsx';

const KIND_ICON = { video: 'film', image: 'image', audio: 'wave' };

function bytes(n) {
  if (!n) return '';
  const unit = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  while (n >= 1024 && i < unit.length - 1) { n /= 1024; i += 1; }
  return `${n.toFixed(i && n < 10 ? 1 : 0)} ${unit[i]}`;
}

function clock(s) {
  if (!Number.isFinite(s) || s < 0) return '0:00';
  const whole = Math.floor(s);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

function useEscape(on, close) {
  useEffect(() => {
    if (!on) return undefined;
    const key = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [on, close]);
}

// the play head: click or drag anywhere on the track
function Scrub({ value, max, onSeek }) {
  const ref = useRef(null);
  const at = (e) => {
    const r = ref.current.getBoundingClientRect();
    return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * (max || 0);
  };
  const down = (e) => {
    e.preventDefault();
    e.stopPropagation();
    onSeek(at(e));
    const move = (m) => onSeek(at(m));
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };
  const p = max ? Math.min(1, value / max) * 100 : 0;
  return (
    <div className="m-scrub" ref={ref} onPointerDown={down} role="slider" aria-valuemin={0} aria-valuemax={Math.round(max || 0)} aria-valuenow={Math.round(value)}>
      <div className="m-fill" style={{ width: `${p}%` }} />
      <div className="m-knob" style={{ left: `${p}%` }} />
    </div>
  );
}

function usePlayback() {
  const el = useRef(null);
  const [playing, setPlaying] = useState(false);
  const [now, setNow] = useState(0);
  const [dur, setDur] = useState(0);
  const [muted, setMuted] = useState(false);
  const toggle = () => { const v = el.current; if (v) { if (v.paused) v.play().catch(() => {}); else v.pause(); } };
  const seek = (s) => { const v = el.current; if (v) { v.currentTime = s; setNow(s); } };
  const mute = () => { const v = el.current; if (v) { v.muted = !v.muted; setMuted(v.muted); } };
  const events = {
    onPlay: () => setPlaying(true), onPause: () => setPlaying(false), onEnded: () => setPlaying(false),
    onTimeUpdate: (e) => setNow(e.currentTarget.currentTime), onDurationChange: (e) => setDur(e.currentTarget.duration),
  };
  return { el, playing, now, dur, muted, toggle, seek, mute, events };
}

function Video({ m }) {
  const p = usePlayback();
  const [ratio, setRatio] = useState(16 / 9);
  const [failed, setFailed] = useState(!m.src);
  const [big, setBig] = useState(false);
  const close = useCallback(() => setBig(false), []);
  useEscape(big, close);
  // enlarged, the frame fits the window and keeps the video's shape; in the chat it fills the card
  const frame = big ? { width: `min(100%, calc((100vh - 112px) * ${ratio}))`, aspectRatio: String(ratio) } : { width: '100%', height: '100%' };
  return (
    <div className="m-holder" style={{ aspectRatio: String(ratio) }}>
      <div className={`m-stage${big ? ' big' : ''}${p.playing ? ' playing' : ''}`} onClick={big ? (e) => { if (e.target === e.currentTarget) close(); } : undefined}>
        <div className="m-frame" style={frame}>
          {failed ? (
            <>
              {m.poster && <img src={m.poster} alt="" />}
              <div className="m-failed">{t('这个格式在窗口里放不了，点“打开”用电脑上的播放器看。')}</div>
            </>
          ) : (
            <video ref={p.el} src={m.src} poster={m.poster || undefined} preload="metadata" playsInline onClick={p.toggle} {...p.events}
              onLoadedMetadata={(e) => { const v = e.currentTarget; setRatio(v.videoWidth && v.videoHeight ? v.videoWidth / v.videoHeight : 16 / 9); }}
              onError={() => setFailed(true)} />
          )}
          {!failed && !p.playing && (
            <button className="m-big-play" onClick={p.toggle} aria-label={t('播放')}><Icon name="play" size={22} /></button>
          )}
          {!failed && (
            <div className="m-bar" onClick={(e) => e.stopPropagation()}>
              <button className="m-icon" onClick={p.toggle} title={p.playing ? t('暂停') : t('播放')}><Icon name={p.playing ? 'pause' : 'play'} size={15} /></button>
              <span className="m-time">{clock(p.now)}</span>
              <Scrub value={p.now} max={p.dur} onSeek={p.seek} />
              <span className="m-time end">{clock(p.dur)}</span>
              <button className="m-icon" onClick={p.mute} title={p.muted ? t('取消静音') : t('静音')}><Icon name={p.muted ? 'mute' : 'volume'} size={16} /></button>
              <button className="m-icon" onClick={() => setBig(!big)} title={big ? t('缩小') : t('放大')}><Icon name={big ? 'shrink' : 'expand'} size={15} /></button>
            </div>
          )}
          {big && <button className="m-close" onClick={close} title={t('缩小')}><Icon name="close" size={18} /></button>}
        </div>
      </div>
    </div>
  );
}

function Picture({ m, edit }) {
  const [ratio, setRatio] = useState(4 / 3);
  const [big, setBig] = useState(false);
  const close = useCallback(() => setBig(false), []);
  useEscape(big, close);
  if (!m.src) return <div className="m-holder short"><div className="m-failed">{t('这个格式在窗口里放不了，点“打开”用电脑上的播放器看。')}</div></div>;
  const frame = big ? { width: `min(100%, calc((100vh - 112px) * ${ratio}))`, aspectRatio: String(ratio) } : { width: '100%', height: '100%' };
  return (
    <div className="m-holder light" style={{ aspectRatio: String(Math.max(ratio, 0.75)) }}>
      <div className={`m-stage${big ? ' big' : ''}`} onClick={big ? (e) => { if (e.target === e.currentTarget) close(); } : undefined}>
        <div className="m-frame" style={frame}>
          <img src={m.src} alt={m.name} onClick={() => setBig(!big)} title={big ? t('缩小') : t('放大')}
            onLoad={(e) => { const i = e.currentTarget; if (i.naturalWidth && i.naturalHeight) setRatio(i.naturalWidth / i.naturalHeight); }} />
          {big && <button className="m-close" onClick={close} title={t('缩小')}><Icon name="close" size={18} /></button>}
          <button className="m-edit" onClick={(e) => { e.stopPropagation(); close(); edit(); }} title={t('用画笔、颜色、文字、裁剪等修改这张图，另存为新文件')}>
            <Icon name="edit" size={14} />{t('编辑')}</button>
        </div>
      </div>
    </div>
  );
}

function Audio({ m }) {
  const p = usePlayback();
  const [failed, setFailed] = useState(!m.src);
  if (failed) return <div className="m-audio"><div className="m-failed inline">{t('这个格式在窗口里放不了，点“打开”用电脑上的播放器看。')}</div></div>;
  return (
    <div className="m-audio">
      <audio ref={p.el} src={m.src} preload="metadata" {...p.events} onError={() => setFailed(true)} />
      <button className="m-play" onClick={p.toggle} aria-label={p.playing ? t('暂停') : t('播放')}><Icon name={p.playing ? 'pause' : 'play'} size={16} /></button>
      <div className="m-audio-mid">
        <Scrub value={p.now} max={p.dur} onSeek={p.seek} />
        <div className="m-times"><span>{clock(p.now)}</span><span>{clock(p.dur)}</span></div>
      </div>
      <button className="m-icon" onClick={p.mute} title={p.muted ? t('取消静音') : t('静音')}><Icon name={p.muted ? 'mute' : 'volume'} size={16} /></button>
    </div>
  );
}

function MediaCard({ m, api }) {
  const [editing, setEditing] = useState(false);
  const Body = m.kind === 'image' ? Picture : m.kind === 'audio' ? Audio : Video;
  const kind = { video: t('视频'), image: t('图片'), audio: t('音频') }[m.kind] || '';
  return (
    <figure className={`mcard ${m.kind}`}>
      <Body m={m} edit={() => setEditing(true)} />
      <figcaption>
        <span className="m-kind"><Icon name={KIND_ICON[m.kind] || 'file'} size={14} /></span>
        <span className="m-name" title={m.file}>{m.name}</span>
        <span className="m-meta">{[kind, bytes(m.size), m.service].filter(Boolean).join(' · ')}</span>
        <span className="grow" />
        {m.kind === 'image' && m.src && <button className="m-act" onClick={() => setEditing(true)} title={t('用画笔、颜色、文字、裁剪等修改这张图，另存为新文件')}><Icon name="edit" size={14} />{t('编辑')}</button>}
        <button className="m-act" onClick={() => api.revealFile(m.path)} title={m.file}><Icon name="folder" size={14} />{t('在文件夹中显示')}</button>
        <button className="m-act" onClick={() => api.openFile(m.path)} title={t('用电脑上的程序打开')}><Icon name="external" size={14} />{t('打开')}</button>
      </figcaption>
      {editing && <ImageEditor m={m} api={api} close={() => setEditing(false)} />}
    </figure>
  );
}

export function Media({ items, api }) {
  if (!items || items.length === 0) return null;
  return <div className="media">{items.map((m) => <MediaCard key={m.path} m={m} api={api} />)}</div>;
}
