/* The pages under the home page (market.html, developers.html): the language the home page uses (its saved choice, else the
   browser's), the texts of T (each page's own), and the header's line once the page scrolls. */
const HTML_LANG = {en: "en", zh: "zh-CN", fr: "fr", es: "es", de: "de", it: "it", pt: "pt"};
const HTML_KEYS = new Set(window.HTML_KEYS || []);

function pickLang() {
  const langs = Object.keys(T), asked = askedLang(langs);
  if (asked) return asked;
  try { const saved = localStorage.getItem("lumen-site-lang"); if (langs.includes(saved)) return saved; } catch (e) {}
  for (const l of navigator.languages || [navigator.language || "en"]) {
    const code = String(l).toLowerCase().slice(0, 2);
    if (langs.includes(code)) return code;
  }
  return "en";
}

function tr(key, ...args) {
  let text = (T[window.lang] || T.en)[key] ?? T.en[key] ?? key;
  args.forEach((a, i) => { text = text.split(`{${i}}`).join(a); });
  return text;
}

function applyLang(lang) {
  window.lang = lang;
  document.documentElement.lang = HTML_LANG[lang];
  document.querySelectorAll("[data-i]").forEach(el => {
    if (HTML_KEYS.has(el.dataset.i)) el.innerHTML = tr(el.dataset.i); else el.textContent = tr(el.dataset.i);
  });
  tellSearch(Object.keys(T), HTML_LANG, tr("page_title") + " — Lumen AI", tr(SITE_PAGE === "market" ? "m_sub" : "d_sub"));
  document.getElementById("lang").value = lang;
  if (window.onLang) window.onLang(lang);
}

applyLang(pickLang());
document.getElementById("lang").addEventListener("change", e => {
  try { localStorage.setItem("lumen-site-lang", e.target.value); } catch (err) {}
  keepAskedLang(e.target.value);
  applyLang(e.target.value);
});
addEventListener("scroll", () => document.querySelector("header").classList.toggle("scrolled", scrollY > 4), {passive: true});
