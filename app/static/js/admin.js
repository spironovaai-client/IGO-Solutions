/* IGO Admin: small progressive enhancements. Every feature also works without JavaScript. */
(function () {
  'use strict';
  var doc = document;

  /* Web address (slug) follows the title until the editor changes it by hand. */
  var source = doc.querySelector('[data-slug-source]');
  var target = doc.querySelector('[data-slug-target]');
  if (source && target) {
    var manual = target.value.trim() !== '';
    var slugify = function (s) {
      return s.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
        .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 80).replace(/-+$/, '');
    };
    source.addEventListener('input', function () { if (!manual) target.value = slugify(source.value); });
    target.addEventListener('input', function () { manual = target.value.trim() !== ''; });
  }

  /* Character counters. */
  doc.querySelectorAll('[data-counter]').forEach(function (el) {
    var limit = parseInt(el.getAttribute('data-counter'), 10);
    var out = doc.createElement('span');
    out.className = 'admin-counter';
    out.setAttribute('aria-live', 'polite');
    el.insertAdjacentElement('afterend', out);
    var update = function () {
      var n = el.value.length;
      out.textContent = n + ' / ' + limit;
      out.classList.toggle('admin-counter--over', n > limit);
    };
    el.addEventListener('input', update);
    update();
  });

  /* Confirm destructive actions. */
  doc.querySelectorAll('form[data-confirm]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (!window.confirm(form.getAttribute('data-confirm'))) e.preventDefault();
    });
  });

  /* Warn about unsaved changes; prevent double submits. */
  doc.querySelectorAll('form[data-dirty-guard]').forEach(function (form) {
    var dirty = false;
    form.addEventListener('input', function () { dirty = true; });
    form.addEventListener('change', function () { dirty = true; });
    window.addEventListener('beforeunload', function (e) {
      if (dirty) { e.preventDefault(); e.returnValue = ''; }
    });
    form.addEventListener('submit', function () {
      dirty = false;
      // Disable after the browser has captured the clicked button's value (prevents double posts).
      setTimeout(function () {
        form.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = true; });
      }, 0);
    });
  });

  /* Image preview before upload. */
  doc.querySelectorAll('input[type="file"][data-image-preview]').forEach(function (input) {
    var img = doc.getElementById(input.getAttribute('data-image-preview'));
    input.addEventListener('change', function () {
      var file = input.files && input.files[0];
      if (!img) return;
      if (file && file.type.indexOf('image/') === 0) {
        img.src = URL.createObjectURL(file);
        img.alt = 'Preview of the selected image';
        img.hidden = false;
      } else {
        img.hidden = true;
      }
    });
  });

  /* Leadership photo: live framing preview (the sliders also work without JavaScript). */
  doc.querySelectorAll('[data-portrait-editor]').forEach(function (editor) {
    var frames = editor.querySelectorAll('[data-portrait-frame]');
    var imgs = editor.querySelectorAll('[data-portrait-img]');
    var initials = editor.querySelectorAll('[data-portrait-initials]');
    var ranges = editor.querySelectorAll('[data-portrait-range]');
    var reset = editor.querySelector('[data-portrait-reset]');
    var defaults = { photo_x: 50, photo_y: 30, photo_zoom: 100 };
    var value = function (name) {
      var el = editor.querySelector('[name="' + name + '"]');
      var n = parseInt(el && el.value, 10);
      return isNaN(n) ? defaults[name] : n;
    };
    var apply = function () {
      frames.forEach(function (f) {
        f.style.setProperty('--fx', value('photo_x') + '%');
        f.style.setProperty('--fy', value('photo_y') + '%');
        f.style.setProperty('--zoom', (value('photo_zoom') / 100).toFixed(2));
      });
      ranges.forEach(function (r) {
        var out = r.parentNode.querySelector('[data-portrait-output]');
        if (out) out.textContent = r.value + '%';
      });
    };
    ranges.forEach(function (r) { r.addEventListener('input', apply); });
    if (reset) {
      reset.hidden = false;
      reset.addEventListener('click', function () {
        ranges.forEach(function (r) { r.value = defaults[r.name]; });
        apply();
        editor.dispatchEvent(new Event('input', { bubbles: true }));
      });
    }
    var input = editor.querySelector('[data-portrait-input]');
    if (input) {
      input.addEventListener('change', function () {
        var file = input.files && input.files[0];
        if (!file || file.type.indexOf('image/') !== 0) return;
        var url = URL.createObjectURL(file);
        imgs.forEach(function (img) { img.src = url; img.hidden = false; });
        initials.forEach(function (el) { el.hidden = true; });
      });
    }
  });

  /* Show / hide password. */
  doc.querySelectorAll('[data-toggle-password]').forEach(function (btn) {
    var input = doc.getElementById(btn.getAttribute('data-toggle-password'));
    btn.addEventListener('click', function () {
      var show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.setAttribute('aria-pressed', show ? 'true' : 'false');
      btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    });
  });

  /* Generate a strong password (shown so the admin can copy it). */
  doc.querySelectorAll('[data-generate-password]').forEach(function (btn) {
    var input = doc.getElementById(btn.getAttribute('data-generate-password'));
    btn.addEventListener('click', function () {
      var chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789-_!';
      var bytes = new Uint32Array(18);
      window.crypto.getRandomValues(bytes);
      input.value = Array.prototype.map.call(bytes, function (b) { return chars[b % chars.length]; }).join('');
      input.type = 'text';
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.focus();
      input.select();
    });
  });

  /* Show times in the viewer's local time zone. */
  doc.querySelectorAll('time[data-localtime]').forEach(function (t) {
    var d = new Date(t.getAttribute('datetime'));
    if (!isNaN(d)) {
      t.title = t.textContent;
      t.textContent = d.toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
    }
  });

  /* Move focus to an error summary so screen readers announce it. */
  var summary = doc.querySelector('[data-focus-on-load]');
  if (summary) summary.focus();
})();
