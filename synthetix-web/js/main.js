(function () {
  var I18N = window.SX_I18N || {};
  var SUPPORTED = { ca: true, es: true, en: true };
  var htmlLang = { ca: "ca", es: "es", en: "en" };
  var menuBtn = document.getElementById("menu-btn");
  var nav = document.getElementById("site-nav");
  var form = document.getElementById("contact-form");
  var statusEl = document.getElementById("form-status");

  function t(lang, key) {
    var pack = I18N[lang] || I18N.ca || {};
    return pack[key] || (I18N.ca && I18N.ca[key]) || key;
  }

  function currentLang() {
    var params = new URLSearchParams(window.location.search);
    var fromUrl = (params.get("lang") || "").toLowerCase();
    if (SUPPORTED[fromUrl]) return fromUrl;
    try {
      var stored = localStorage.getItem("sx-lang");
      if (SUPPORTED[stored]) return stored;
    } catch (e) { /* ignore */ }
    return "ca";
  }

  function applyLang(lang) {
    if (!SUPPORTED[lang]) lang = "ca";
    document.documentElement.lang = htmlLang[lang];
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      var key = el.getAttribute("data-i18n");
      var val = t(lang, key);
      if (el.tagName === "META") {
        el.setAttribute("content", val);
      } else if (el.tagName === "TITLE") {
        document.title = val;
      } else {
        el.textContent = val;
      }
    });
    document.querySelectorAll("[data-i18n-aria]").forEach(function (el) {
      el.setAttribute("aria-label", t(lang, el.getAttribute("data-i18n-aria")));
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach(function (el) {
      el.setAttribute("placeholder", t(lang, el.getAttribute("data-i18n-placeholder")));
    });
    document.querySelectorAll(".lang button").forEach(function (btn) {
      var on = btn.getAttribute("data-lang") === lang;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    try { localStorage.setItem("sx-lang", lang); } catch (e) { /* ignore */ }
    var url = new URL(window.location.href);
    if (lang === "ca") url.searchParams.delete("lang");
    else url.searchParams.set("lang", lang);
    var next = url.pathname + url.search + url.hash;
    if (next !== window.location.pathname + window.location.search + window.location.hash) {
      history.replaceState(null, "", next);
    }
  }

  document.querySelectorAll(".lang button").forEach(function (btn) {
    btn.addEventListener("click", function () {
      applyLang(btn.getAttribute("data-lang"));
    });
  });

  if (menuBtn && nav) {
    menuBtn.addEventListener("click", function () {
      var open = document.body.classList.toggle("nav-open");
      menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
      menuBtn.setAttribute(
        "aria-label",
        t(currentLang(), open ? "nav.close" : "nav.open")
      );
    });
    nav.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        document.body.classList.remove("nav-open");
        menuBtn.setAttribute("aria-expanded", "false");
      });
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        document.body.classList.remove("nav-open");
        menuBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  if (form && statusEl) {
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var lang = currentLang();
      var name = (form.elements.namedItem("name") || {}).value || "";
      var email = (form.elements.namedItem("email") || {}).value || "";
      var message = (form.elements.namedItem("message") || {}).value || "";
      var subject = t(lang, "form.subject");
      var body =
        name + "\n" +
        (email ? email + "\n" : "") +
        "\n" +
        message;
      var mailto = "mailto:?subject=" + encodeURIComponent(subject) +
        "&body=" + encodeURIComponent(body);
      statusEl.classList.add("is-on");
      statusEl.querySelector("[data-role='ok']").textContent = t(lang, "form.ok");
      statusEl.querySelector("[data-role='copy-label']").textContent = t(lang, "form.copy");
      statusEl.querySelector("pre").textContent =
        subject + "\n\n" + body +
        "\n\n— synthetix.es";
      window.location.href = mailto;
    });
  }

  applyLang(currentLang());
})();
