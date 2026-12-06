/* Lenis smooth scrolling, synchronised with GSAP ScrollTrigger.
 * Disabled for reduced-motion users; touch devices keep native scrolling. */
(function () {
  'use strict';
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  if (typeof window.Lenis !== 'function') return;

  var lenis = new window.Lenis({
    duration: 1.05,
    easing: function (t) { return Math.min(1, 1.001 - Math.pow(2, -10 * t)); },
    smoothWheel: true,
    syncTouch: false
  });
  window.igoLenis = lenis;

  if (window.gsap && window.ScrollTrigger) {
    lenis.on('scroll', window.ScrollTrigger.update);
    window.gsap.ticker.add(function (time) { lenis.raf(time * 1000); });
    window.gsap.ticker.lagSmoothing(0);
  } else {
    var raf = function (t) { lenis.raf(t); window.requestAnimationFrame(raf); };
    window.requestAnimationFrame(raf);
  }

  /* In-page anchors: smooth scroll, then move focus for keyboard/screen-reader users. */
  document.addEventListener('click', function (e) {
    var a = e.target.closest('a[href^="#"]');
    if (!a || a.hasAttribute('data-back-to-top')) return;
    var id = a.getAttribute('href');
    if (id.length < 2) return;
    var target = document.getElementById(id.slice(1));
    if (!target) return;
    e.preventDefault();
    lenis.scrollTo(target, {
      offset: -72,
      onComplete: function () {
        if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
        target.focus({ preventScroll: true });
      }
    });
    if (history.pushState) history.pushState(null, '', id);
  });

  /* Stop smooth scrolling while overlays are open. */
  document.addEventListener('show.bs.offcanvas', function () { lenis.stop(); });
  document.addEventListener('hidden.bs.offcanvas', function () { lenis.start(); });
})();
