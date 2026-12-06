/* Global delivery globe (About page). Progressive enhancement:
 * - Decorative only (aria-hidden); the country list beside it is the accessible content.
 * - Three.js is imported lazily, only when the section approaches the viewport, on
 *   screens >= 768px, with WebGL available, no reduced-motion and no Save-Data.
 * - Otherwise the static SVG fallback stays in place. */

const root = document.querySelector('[data-globe]');
if (root) init(root);

function canRun() {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return false;
  if (!window.matchMedia('(min-width: 768px)').matches) return false;
  if (navigator.connection && navigator.connection.saveData) return false;
  try {
    const c = document.createElement('canvas');
    return !!(c.getContext('webgl2') || c.getContext('webgl'));
  } catch (_) {
    return false;
  }
}

function init(el) {
  if (!canRun() || !('IntersectionObserver' in window)) return;
  const io = new IntersectionObserver(async (entries) => {
    if (!entries.some((e) => e.isIntersecting)) return;
    io.disconnect();
    try {
      const THREE = await import(el.dataset.threeSrc);
      start(THREE, el);
    } catch (err) {
      console.warn('Globe unavailable, showing static illustration.', err);
    }
  }, { rootMargin: '300px' });
  io.observe(el);
}

function makeGlow(THREE) {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext('2d');
  const g = ctx.createRadialGradient(size / 2, size / 2, size * 0.18, size / 2, size / 2, size / 2);
  g.addColorStop(0, 'rgba(24,160,240,0.42)');
  g.addColorStop(0.45, 'rgba(24,160,240,0.14)');
  g.addColorStop(1, 'rgba(24,160,240,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(canvas);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthWrite: false, transparent: true }));
  sprite.position.z = -1.2;
  return sprite;
}

function start(THREE, el) {
  const data = JSON.parse(el.querySelector('[data-globe-data]').textContent);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  el.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100);
  camera.position.set(0, 0, 4.4);
  const R = 1;
  const globe = new THREE.Group();
  scene.add(makeGlow(THREE));
  scene.add(globe);

  // Occluding core hides dots on the far side.
  const core = new THREE.Mesh(
    new THREE.SphereGeometry(R * 0.993, 48, 48),
    new THREE.MeshBasicMaterial({ color: 0x0b2450, transparent: true, opacity: 0.94 })
  );
  core.renderOrder = 0;
  globe.add(core);

  // Fibonacci dot sphere.
  const N = 2600;
  const pos = new Float32Array(N * 3);
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < N; i++) {
    const y = 1 - (i / (N - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    const th = golden * i;
    pos[i * 3] = Math.cos(th) * r * R;
    pos[i * 3 + 1] = y * R;
    pos[i * 3 + 2] = Math.sin(th) * r * R;
  }
  const dotGeo = new THREE.BufferGeometry();
  dotGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  const dots = new THREE.Points(dotGeo, new THREE.PointsMaterial({ color: 0x9fc9e8, size: 0.015, transparent: true, opacity: 0.7 }));
  dots.renderOrder = 1;
  globe.add(dots);

  const toVec = (lat, lon, r = R) => {
    const phi = (90 - lat) * Math.PI / 180;
    const th = (lon + 180) * Math.PI / 180;
    return new THREE.Vector3(-r * Math.sin(phi) * Math.cos(th), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(th));
  };

  const markerGeo = new THREE.SphereGeometry(0.02, 14, 14);
  const deliveryMat = new THREE.MeshBasicMaterial({ color: 0x18a0f0 });
  const officeMat = new THREE.MeshBasicMaterial({ color: 0xfda50f });
  data.delivery.forEach((p) => {
    const m = new THREE.Mesh(markerGeo, deliveryMat);
    m.position.copy(toVec(p.lat, p.lon, R * 1.006));
    m.renderOrder = 2;
    globe.add(m);
  });
  data.offices.forEach((p) => {
    const m = new THREE.Mesh(markerGeo, officeMat);
    m.scale.setScalar(1.35);
    m.position.copy(toVec(p.lat, p.lon, R * 1.01));
    m.renderOrder = 2;
    globe.add(m);
  });

  // Arcs from the primary office to each location.
  const origin = data.offices.find((o) => o.primary) || data.offices[0];
  const from = toVec(origin.lat, origin.lon, R);
  const seen = new Set();
  const arcs = [];
  [...data.delivery, ...data.offices].forEach((p) => {
    const key = Math.round(p.lat) + ',' + Math.round(p.lon);
    if (seen.has(key) || Math.abs(p.lat - origin.lat) + Math.abs(p.lon - origin.lon) < 3) return;
    seen.add(key);
    const to = toVec(p.lat, p.lon, R);
    const mid = from.clone().add(to).multiplyScalar(0.5);
    mid.normalize().multiplyScalar(R + from.distanceTo(to) * 0.42);
    const pts = new THREE.QuadraticBezierCurve3(from, mid, to).getPoints(72);
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    geo.setDrawRange(0, 0);
    const line = new THREE.Line(geo, new THREE.LineBasicMaterial({
      color: arcs.length % 3 === 0 ? 0xfda50f : 0x5aa9e6, transparent: true, opacity: 0.9
    }));
    line.renderOrder = 3;
    globe.add(line);
    arcs.push({ geo, total: pts.length, delay: arcs.length * 0.32 });
  });

  // Face slightly east of the primary office so the swing reveals Europe and Oceania in turn
  // (rotation about Y brings longitude L to the camera when y = -90° - L).
  const baseY = (-90 - (origin.lon + 22)) * Math.PI / 180;
  const baseX = 0.36;
  globe.rotation.set(baseX, baseY, 0);

  const resize = () => {
    const w = el.clientWidth;
    const h = el.clientHeight || w;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(el);
  resize();

  let tx = 0;
  let ty = 0;
  el.addEventListener('pointermove', (e) => {
    const r = el.getBoundingClientRect();
    tx = (e.clientX - r.left) / r.width - 0.5;
    ty = (e.clientY - r.top) / r.height - 0.5;
  });
  el.addEventListener('pointerleave', () => { tx = 0; ty = 0; });

  const clock = new THREE.Clock();
  let visible = true;
  let raf = 0;
  const tick = () => {
    if (!visible || document.hidden) { raf = 0; return; }
    const t = clock.getElapsedTime();
    globe.rotation.y += (baseY + Math.sin(t * 0.13) * 0.75 + tx * 0.5 - globe.rotation.y) * 0.04;
    globe.rotation.x += (baseX + ty * 0.3 - globe.rotation.x) * 0.04;
    arcs.forEach((a) => {
      const p = Math.max(0, Math.min(1, ((t - a.delay) % 8) / 2.4));
      a.geo.setDrawRange(0, Math.floor(p * a.total));
    });
    renderer.render(scene, camera);
    raf = requestAnimationFrame(tick);
  };
  const play = () => { if (!raf) raf = requestAnimationFrame(tick); };
  new IntersectionObserver((entries) => { visible = entries[0].isIntersecting; if (visible) play(); }).observe(el);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && visible) play(); });

  el.classList.add('is-live');
  play();
}
