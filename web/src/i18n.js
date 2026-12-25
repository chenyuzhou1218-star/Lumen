/* The page in the interface language. Its texts are written in Chinese, like the rest of Lumen, and looked up in the same
   catalog the Qt window uses (desktop/locale/en.json, sent by the bridge when the language is not Chinese):

     t('新聊天')                 -> "New chat"
     t('{0} 步', 3)              -> "3 steps"   (a template: the catalog's "templates")

   tests/daemon/test_web_locale.py checks every t('…') here has an English entry. */
let exact = {};
let templates = {};
let lang = 'zh';
let hant = null; // 繁體中文: the Chinese texts converted by the table python sends (desktop/zh_hant.py)
let here = null; // not Windows: this computer's names for what the texts call by Windows' (desktop/here.py)
let named = new Map();

export function setCatalog(language, catalog) {
  lang = language || 'zh';
  hant = null;
  if (lang === 'zh-TW' && catalog && catalog.hant) {
    const table = {};
    const pairs = Array.from(catalog.hant.pairs);
    for (let i = 0; i + 1 < pairs.length; i += 2) table[pairs[i]] = pairs[i + 1];
    hant = { table, phrases: catalog.hant.phrases || [] };
  }
  here = (catalog && catalog.here) || null;
  named = new Map();
  exact = (catalog && catalog.exact) || {};
  templates = (catalog && catalog.templates) || {};
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : lang;
}

export function language() {
  return lang;
}

/* The terminal's shell: PowerShell, or on Linux and macOS the user's own (bash, zsh ...). */
export function shell() {
  return (here && here.shell) || 'PowerShell';
}

function hereWords(text) {
  let out = named.get(text);
  if (out === undefined) {
    out = here.alone[text] || here.pairs.reduce((s, [a, b]) => (s.includes(a) ? s.split(a).join(b) : s), text);
    named.set(text, out);
  }
  return out;
}

/* A shortcut as this computer writes it: Ctrl+N, on a Mac ⌘N. */
export function keys(text) {
  return here ? hereWords(text) : text;
}

/* Whether the key of this computer's shortcuts is held: Ctrl, on a Mac Command (there Ctrl is the terminal's own). */
export const MAC = /Mac/.test(navigator.platform);
export function command(e) {
  return MAC ? e.metaKey : e.ctrlKey;
}

/* The team's Chinese names (光, 火花 ...) are shown beside the English ones only in a Chinese interface. */
export function chinese() {
  return lang === 'zh' || lang === 'zh-TW';
}

export function t(text, ...args) {
  let out = text;
  if (hant) {
    out = text;
    for (const [a, b] of hant.phrases) if (out.includes(a)) out = out.split(a).join(b);
    out = Array.from(out, (c) => hant.table[c] || c).join('');
  } else if (lang !== 'zh') out = (args.length ? templates[text] : exact[text]) || exact[text] || templates[text] || text;
  if (here) out = hereWords(out);
  if (!args.length) return out;
  return out.replace(/\{(\d+)\}/g, (m, i) => {
    const v = args[Number(i)];
    if (v === undefined) return m;
    return typeof v === 'number' ? v.toLocaleString() : String(v);
  });
}
