/* What search engines read, for every page: each language has an address of its own (?lang=zh), so a page is found in every
   language it is written in; and https://lumenai.ca is the one home of the site, whichever copy of it is being looked at. */
const SITE = "https://lumenai.ca/";
const SITE_PAGE = {market: "market", developers: "developers"}[(location.pathname.split("/").pop() || "").replace(/\.html$/, "").toLowerCase()] || "";

/* The language in the address, when it has one. */
function askedLang(langs) {
  const l = (new URLSearchParams(location.search).get("lang") || "").toLowerCase().slice(0, 2);
  return langs.includes(l) ? l : null;
}

/* The user chose a language on the page: an address that names one follows. */
function keepAskedLang(lang) {
  const q = new URLSearchParams(location.search);
  if (!q.has("lang")) return;
  q.set("lang", lang);
  history.replaceState(null, "", location.pathname + "?" + q + location.hash);
}

function tellSearch(langs, htmlLang, title, about) {
  const asked = askedLang(langs), page = SITE + SITE_PAGE;
  document.title = title;
  const meta = (kind, name, content) => {
    let m = document.head.querySelector(`meta[${kind}="${name}"]`);
    if (!m) { m = document.createElement("meta"); m.setAttribute(kind, name); document.head.append(m); }
    m.content = content;
  };
  const self = asked ? `${page}?lang=${asked}` : page;
  meta("name", "description", about);
  meta("property", "og:title", title);
  meta("property", "og:description", about);
  meta("property", "og:url", self);
  document.head.querySelectorAll("link[data-seo]").forEach(l => l.remove());
  const link = (rel, href, hreflang) => {
    const l = document.createElement("link");
    l.rel = rel; l.href = href; l.dataset.seo = "";
    if (hreflang) l.hreflang = hreflang;
    document.head.append(l);
  };
  link("canonical", self);
  link("alternate", page, "x-default");
  langs.forEach(l => link("alternate", `${page}?lang=${l}`, htmlLang[l]));
}
