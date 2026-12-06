/* GSAP: hero timeline, port-scene loops, counters, AICON orbit, page heroes.
 * Content is visible without this file (see animations.css fallbacks). */
(function () {
  'use strict';
  var html = document.documentElement;
  var gsap = window.gsap;
  if (!gsap || !window.ScrollTrigger) return;
  gsap.registerPlugin(window.ScrollTrigger);
  var ScrollTrigger = window.ScrollTrigger;
  window.__igoAnimReady = true;

  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    html.classList.add('reduced-motion');
    return; // CSS shows everything in its final state
  }

  function $$(root, sel) { return Array.prototype.slice.call(root.querySelectorAll(sel)); }
  function prepDraw(paths) {
    paths.forEach(function (p) {
      var len = p.getTotalLength ? p.getTotalLength() : 0;
      p.style.strokeDasharray = len + ' ' + len;
      p.style.strokeDashoffset = len;
    });
    return paths;
  }

  /* ------------------------------------------------------------ Home hero */
  var hero = document.querySelector('[data-hero-section]');
  if (hero) {
    var q = function (s) { return $$(hero, s); };
    gsap.set(q('[data-hero="ctas"]'), { opacity: 1 });
    var tl = gsap.timeline({ defaults: { ease: 'power3.out' } });
    tl.fromTo(q('[data-hero="eyebrow"]'), { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.6 }, 0.1)
      // y:0 overrides the CSS pre-state (translateY(110%)), which GSAP would otherwise keep as a pixel offset.
      .fromTo(q('.hero__title .w__i'), { y: 0, yPercent: 110 }, { y: 0, yPercent: 0, duration: 1.05, stagger: 0.055, ease: 'power4.out' }, 0.2)
      .fromTo(q('.hero__accent'), { scaleX: 0 }, { scaleX: 1, duration: 1, ease: 'expo.out' }, 0.75)
      .fromTo(q('[data-hero="accent"]'), { opacity: 0 }, { opacity: 1, duration: 0.3 }, 0.75)
      .fromTo(q('[data-hero="lead"]'), { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: 0.8 }, 0.85)
      .fromTo(q('[data-hero="ctas"] > *'), { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.7, stagger: 0.1, clearProps: 'transform' }, 1.0)
      .fromTo(q('[data-hero="proof"]'), { opacity: 0 }, { opacity: 1, duration: 0.8 }, 1.2)
      .fromTo(q('[data-hero="scroll"]'), { opacity: 0 }, { opacity: 1, duration: 0.8 }, 1.4);

    var sceneWrap = hero.querySelector('[data-hero-scene]');
    var svg = sceneWrap && sceneWrap.querySelector('svg');
    if (svg) {
      gsap.set(sceneWrap, { opacity: 1 });
      var frame = prepDraw($$(svg, '#hs-crane-frame .draw'));
      tl.to(frame, { strokeDashoffset: 0, duration: 1.6, stagger: 0.07, ease: 'power2.inOut' }, 0.15)
        .from(svg.querySelector('.hs-ship'), { x: -160, opacity: 0, duration: 1.7, ease: 'power3.out' }, 0.3)
        .from($$(svg, '.hs-box'), { y: -26, opacity: 0, duration: 0.5, stagger: { each: 0.012, from: 'random' }, ease: 'back.out(1.6)' }, 0.95)
        .from($$(svg, '.hs-node'), { scale: 0, transformOrigin: '50% 50%', duration: 0.5, stagger: 0.05, ease: 'back.out(2)' }, 0.8)
        .from($$(svg, '.hs-link'), { opacity: 0, duration: 1, stagger: 0.03 }, 0.9)
        .from($$(svg, '.hs-skyline, .hs-yard, #hs-trolley, #hs-agv'), { opacity: 0, duration: 1.2 }, 0.6)
        .add(function () { startSceneLoops(svg); }, 1.8);

      gsap.to(sceneWrap, { yPercent: 10, ease: 'none',
        scrollTrigger: { trigger: hero, start: 'top top', end: 'bottom top', scrub: true } });
    }
    var content = hero.querySelector('[data-hero-content]');
    if (content) {
      gsap.to(content, { y: -70, opacity: 0.15, ease: 'none',
        scrollTrigger: { trigger: hero, start: 'top top', end: 'bottom top', scrub: true } });
    }
  }

  function startSceneLoops(svg) {
    var loops = [];
    $$(svg, '.hs-pulse').forEach(function (p, i) {
      var len = p.getTotalLength();
      loops.push(gsap.fromTo(p, { strokeDashoffset: 16 }, {
        strokeDashoffset: -len, duration: 1.4 + len / 260, ease: 'none',
        repeat: -1, delay: i * 0.45, repeatDelay: 1 + (i % 3) * 0.8
      }));
    });
    loops.push(gsap.fromTo($$(svg, '.hs-ring'), { scale: 0.4, opacity: 0.55, svgOrigin: '1260 240' },
      { scale: 2.6, opacity: 0, duration: 3.6, ease: 'power1.out', stagger: { each: 1.2, repeat: -1 } }));
    loops.push(gsap.to($$(svg, '.hs-node__halo'), { scale: 1.6, opacity: 0.05, transformOrigin: '50% 50%',
      duration: 1.8, ease: 'sine.inOut', repeat: -1, yoyo: true, stagger: { each: 0.25, from: 'random' } }));

    // Ship-to-shore crane cycle: lift from the vessel, travel, set down on the AGV, return.
    var trolley = svg.querySelector('#hs-trolley');
    var hoist = svg.querySelector('#hs-hoist');
    var box = svg.querySelector('#hs-hoist-box');
    var agv = svg.querySelector('#hs-agv');
    var agvBox = svg.querySelector('#hs-agv-box');
    if (trolley && hoist && box && agv && agvBox) {
      var c = gsap.timeline({ repeat: -1, defaults: { ease: 'power2.inOut' } });
      c.set(trolley, { x: 880 }).set(hoist, { y: 0 }).set(box, { opacity: 1 })
        .set(agv, { x: 0, opacity: 1 }).set(agvBox, { opacity: 0 })
        .to(hoist, { y: -110, duration: 1.6 }, '+=0.6')
        .to(trolley, { x: 1260, duration: 2.4 })
        .to(hoist, { y: 28, duration: 1.5 })
        .set(box, { opacity: 0 }).set(agvBox, { opacity: 1 })
        .to(hoist, { y: -110, duration: 1.3 }, '+=0.3')
        .to(agv, { x: 520, duration: 3, ease: 'power1.in' }, '<')
        .to(trolley, { x: 880, duration: 2.4 }, '<+=0.4')
        .set(agvBox, { opacity: 0 }).set(agv, { x: 0, opacity: 0 })
        .to(agv, { opacity: 1, duration: 0.6 })
        .to(hoist, { y: 0, duration: 1.5 }, '<')
        .set(box, { opacity: 1 }, '+=0.2');
      loops.push(c);
    }

    ScrollTrigger.create({
      trigger: svg, start: 'top bottom', end: 'bottom top',
      onToggle: function (self) { loops.forEach(function (l) { self.isActive ? l.resume() : l.pause(); }); }
    });
  }

  /* ------------------------------------------------------------ Inner page heroes */
  $$(document, '[data-hero-reveal]').forEach(function (el) {
    gsap.fromTo(el.children, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.9, stagger: 0.09, ease: 'power3.out', delay: 0.1 });
  });
  $$(document, '.page-hero [data-draw]').forEach(function (p, i) {
    prepDraw([p]);
    gsap.to(p, { strokeDashoffset: 0, duration: 2, delay: 0.2 + i * 0.25, ease: 'power2.inOut' });
  });

  /* ------------------------------------------------------------ Counters */
  $$(document, '[data-count]').forEach(function (el) {
    var end = parseFloat(el.getAttribute('data-count'));
    var decimals = parseInt(el.getAttribute('data-decimals') || '0', 10);
    if (isNaN(end)) return;
    var fmt = function (v) { return v.toLocaleString('en-GB', { minimumFractionDigits: decimals, maximumFractionDigits: decimals }); };
    // Screen readers get the final value; the animated digits are hidden from them.
    var sr = document.createElement('span');
    sr.className = 'visually-hidden';
    sr.textContent = fmt(end);
    el.parentNode.insertBefore(sr, el);
    el.setAttribute('aria-hidden', 'true');
    var state = { v: 0 };
    el.textContent = fmt(0);
    ScrollTrigger.create({
      trigger: el, start: 'top 92%', once: true,
      onEnter: function () {
        gsap.to(state, { v: end, duration: 1.8, ease: 'power2.out', onUpdate: function () { el.textContent = fmt(state.v); } });
      }
    });
  });

  /* ------------------------------------------------------------ AICON orbit */
  var orbit = document.querySelector('[data-orbit]');
  if (orbit) {
    var osvg = orbit.querySelector('svg');
    var links = prepDraw($$(osvg, '.orbit__link'));
    var otl = gsap.timeline({ scrollTrigger: { trigger: orbit, start: 'top 78%', once: true } });
    otl.from(osvg.querySelector('.orbit__core'), { scale: 0.6, opacity: 0, transformOrigin: '50% 50%', duration: 0.9, ease: 'back.out(1.7)' })
      .to(links, { strokeDashoffset: 0, duration: 0.8, stagger: 0.08, ease: 'power2.out' }, '-=0.4')
      .from($$(osvg, '.orbit__node'), { opacity: 0, scale: 0.7, transformOrigin: '50% 50%', duration: 0.6, stagger: 0.08, ease: 'back.out(2)' }, '-=0.7')
      .add(function () {
        $$(osvg, '.orbit__pulse').forEach(function (p, i) {
          var len = p.getTotalLength();
          gsap.fromTo(p, { strokeDashoffset: 14 }, { strokeDashoffset: -len, duration: 1.6, ease: 'power1.in', repeat: -1, delay: i * 0.35, repeatDelay: 2.2 });
        });
      });
  }

  /* ------------------------------------------------------------ Showcase tab change */
  $$(document, '[data-showcase]').forEach(function (root) {
    root.addEventListener('showcase:change', function (e) {
      var panel = e.detail.panel;
      var visual = panel.querySelector('.showcase__visual');
      var body = panel.querySelector('.showcase__body');
      gsap.fromTo(visual, { opacity: 0, x: -24, scale: 0.98 }, { opacity: 1, x: 0, scale: 1, duration: 0.6, ease: 'power3.out', clearProps: 'transform' });
      if (body) gsap.fromTo(body.children, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.5, stagger: 0.04, ease: 'power2.out', clearProps: 'transform' });
      var bars = panel.querySelectorAll('.pv-bar, .pv-bar-h');
      if (bars.length) gsap.from(bars, { scaleY: 0, scaleX: 0, transformOrigin: '0% 100%', duration: 0.7, stagger: 0.04, ease: 'power3.out', delay: 0.15 });
      var lines = prepDraw($$(panel, '.pv-line'));
      if (lines.length) gsap.to(lines, { strokeDashoffset: 0, duration: 1.1, ease: 'power2.out', delay: 0.2 });
    });
  });
})();
