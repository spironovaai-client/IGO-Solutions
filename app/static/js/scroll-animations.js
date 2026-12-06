/* ScrollTrigger reveals: sections, staggered cards, parallax, SVG line drawing.
 * Reveals clear their inline styles afterwards so CSS hover effects keep working. */
(function () {
  'use strict';
  var gsap = window.gsap;
  var ScrollTrigger = window.ScrollTrigger;
  if (!gsap || !ScrollTrigger) return;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  function done(el) { el.classList.add('is-revealed'); }

  gsap.utils.toArray('[data-reveal]').forEach(function (el) {
    gsap.fromTo(el, { opacity: 0, y: 28 }, {
      opacity: 1, y: 0, duration: 0.9, ease: 'power3.out', clearProps: 'opacity,transform',
      scrollTrigger: { trigger: el, start: 'top 88%', once: true },
      onStart: function () { done(el); }
    });
  });

  ScrollTrigger.batch('[data-reveal-item]', {
    start: 'top 90%',
    once: true,
    onEnter: function (batch) {
      gsap.fromTo(batch, { opacity: 0, y: 32 }, {
        opacity: 1, y: 0, duration: 0.8, ease: 'power3.out', stagger: 0.08, overwrite: true,
        clearProps: 'opacity,transform',
        onStart: function () { batch.forEach(done); }
      });
    }
  });

  gsap.utils.toArray('[data-parallax]').forEach(function (el) {
    var amount = parseFloat(el.getAttribute('data-parallax')) || 20;
    gsap.fromTo(el, { y: -amount }, {
      y: amount, ease: 'none',
      scrollTrigger: { trigger: el.closest('section') || el, start: 'top bottom', end: 'bottom top', scrub: true }
    });
  });

  gsap.utils.toArray('.section [data-draw]').forEach(function (p) {
    var len = p.getTotalLength();
    p.style.strokeDasharray = len + ' ' + len;
    p.style.strokeDashoffset = len;
    gsap.to(p, { strokeDashoffset: 0, duration: 1.6, ease: 'power2.out', scrollTrigger: { trigger: p, start: 'top 85%', once: true } });
  });

  // Layout can shift once web fonts arrive; recalculate trigger positions.
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () { ScrollTrigger.refresh(); });
  }
  window.addEventListener('load', function () { ScrollTrigger.refresh(); });
})();
