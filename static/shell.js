/* LiberalCare HRMS shell: dropdowns, mobile drawer, confirmations.
   Deliberately tiny - the system must stay light on slow connections. */
(function () {
  "use strict";

  // ---- dropdowns (header quick menus) ----
  document.querySelectorAll("[data-dropdown]").forEach(function (box) {
    var toggle = box.querySelector("[data-toggle]");
    var panel = box.querySelector("[data-panel]");
    if (!toggle || !panel) return;
    toggle.addEventListener("click", function (e) {
      e.stopPropagation();
      document.querySelectorAll("[data-panel]").forEach(function (p) {
        if (p !== panel) p.classList.add("hidden");
      });
      panel.classList.toggle("hidden");
    });
  });
  document.addEventListener("click", function () {
    document.querySelectorAll("[data-panel]").forEach(function (p) {
      p.classList.add("hidden");
    });
  });

  // ---- mobile drawer: clone the desktop sidebar into the overlay ----
  var drawer = document.getElementById("mobile-drawer");
  var sidebar = document.getElementById("sidebar");
  function openMobile() {
    if (!drawer || !sidebar) return;
    var target = drawer.querySelector("aside");
    target.innerHTML = "";
    sidebar.querySelectorAll("nav, .sb-brand").forEach(function (node) {
      target.appendChild(node.cloneNode(true));
    });
    target.querySelectorAll(".sb-label").forEach(function (el) { el.style.display = ""; });
    drawer.classList.remove("hidden");
    document.body.style.overflow = "hidden";
  }
  function closeMobile() {
    if (!drawer) return;
    drawer.classList.add("hidden");
    document.body.style.overflow = "";
  }
  document.querySelectorAll("[data-action='open-mobile']").forEach(function (btn) {
    btn.addEventListener("click", openMobile);
  });
  document.querySelectorAll("[data-action='close-mobile']").forEach(function (btn) {
    btn.addEventListener("click", closeMobile);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closeMobile(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      var input = document.getElementById("global-q");
      if (input) { input.focus(); input.scrollIntoView({ block: "center" }); }
    }
  });

  // ---- confirmation for dangerous actions (rule 8) ----
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      var msg = form.getAttribute("data-confirm") ||
        (document.documentElement.lang === "bn" ? "আপনি কি নিশ্চিত?" : "Are you sure?");
      if (!window.confirm(msg)) e.preventDefault();
    });
  });

  // ---- search box auto submit shortcut ----
  var searchForm = document.getElementById("global-search");
  if (searchForm) {
    searchForm.addEventListener("submit", function () { /* native */ });
  }
})();
