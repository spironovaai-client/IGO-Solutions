/* IGO Solutions: core interactions (no animation-library dependency).
 * Header state · accessible product tabs · back to top · menu behaviour. */
(function () {
  'use strict';

  var doc = document;
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---- Header: solid background once the page scrolls ------------------ */
  var header = doc.querySelector('[data-header]');
  if (header) {
    var ticking = false;
    var update = function () {
      header.classList.toggle('is-scrolled', window.scrollY > 24);
      ticking = false;
    };
    update();
    window.addEventListener('scroll', function () {
      if (!ticking) { window.requestAnimationFrame(update); ticking = true; }
    }, { passive: true });
    // Desktop only: keep the header bar readable while a mega menu is open over the hero.
    // (On mobile the dropdowns live inside the off-canvas menu; the bar must not change.)
    var desktopNav = window.matchMedia('(min-width: 1200px)');
    doc.addEventListener('show.bs.dropdown', function () {
      if (desktopNav.matches) header.classList.add('is-scrolled');
    });
    doc.addEventListener('hidden.bs.dropdown', update);
    // The off-canvas menu lives inside the fixed header; lift the header above the backdrop.
    doc.addEventListener('show.bs.offcanvas', function () { header.classList.add('menu-open'); });
    doc.addEventListener('hidden.bs.offcanvas', function () { header.classList.remove('menu-open'); });
  }

  /* ---- Product showcase: WAI-ARIA tabs ------------------------------------ */
  doc.querySelectorAll('[data-showcase]').forEach(function (root) {
    var tabs = Array.prototype.slice.call(root.querySelectorAll('[role="tab"]'));
    var panels = tabs.map(function (t) { return doc.getElementById(t.getAttribute('aria-controls')); });
    var list = root.querySelector('[role="tablist"]');

    function select(index, focus) {
      tabs.forEach(function (tab, i) {
        var on = i === index;
        tab.setAttribute('aria-selected', on ? 'true' : 'false');
        tab.tabIndex = on ? 0 : -1;
        if (on) { panels[i].removeAttribute('data-hidden'); } else { panels[i].setAttribute('data-hidden', ''); }
      });
      if (focus) tabs[index].focus({ preventScroll: true });
      // Keep the active tab visible in the horizontally scrolling (mobile) tab list.
      if (list && list.scrollWidth > list.clientWidth) {
        var t = tabs[index];
        list.scrollTo({ left: t.offsetLeft - 16, behavior: reduceMotion ? 'auto' : 'smooth' });
      }
      root.dispatchEvent(new CustomEvent('showcase:change', { detail: { panel: panels[index] } }));
    }

    tabs.forEach(function (tab, i) {
      tab.addEventListener('click', function () { select(i, false); });
      tab.addEventListener('keydown', function (e) {
        var next = null;
        if (e.key === 'ArrowDown' || e.key === 'ArrowRight') next = (i + 1) % tabs.length;
        else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') next = (i - 1 + tabs.length) % tabs.length;
        else if (e.key === 'Home') next = 0;
        else if (e.key === 'End') next = tabs.length - 1;
        if (next !== null) { e.preventDefault(); select(next, true); }
      });
    });
  });

  /* ---- Back to top -------------------------------------------------------- */
  doc.querySelectorAll('[data-back-to-top]').forEach(function (a) {
    a.addEventListener('click', function (e) {
      e.preventDefault();
      if (window.igoLenis) { window.igoLenis.scrollTo(0); }
      else { window.scrollTo({ top: 0, behavior: reduceMotion ? 'auto' : 'smooth' }); }
      var main = doc.getElementById('main');
      if (main) main.focus({ preventScroll: true });
    });
  });

  /* ---- Off-canvas menu: close after choosing an in-page link -------------- */
  var menu = doc.getElementById('site-menu');
  if (menu) {
    menu.addEventListener('click', function (e) {
      var link = e.target.closest('a[href^="#"]');
      if (link && window.bootstrap) {
        var oc = window.bootstrap.Offcanvas.getInstance(menu);
        if (oc) oc.hide();
      }
    });
  }

  /* ---- Pause the marquee when it is off screen (saves work) --------------- */
  if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        en.target.querySelectorAll('.marquee__track').forEach(function (t) {
          t.style.animationPlayState = en.isIntersecting ? '' : 'paused';
        });
      });
    });
    doc.querySelectorAll('[data-marquee]').forEach(function (m) { io.observe(m); });
  }
})();
