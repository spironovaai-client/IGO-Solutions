/* Contact form: progressive enhancement over the server-rendered form.
 * - Client-side validation with accessible inline errors and an error summary.
 * - Submits with fetch (JSON); the server re-validates everything.
 * - Lottie loading and success animations (lottie-web light, loaded on demand).
 * Without JavaScript the form posts normally and the server renders errors/success. */
(function () {
  'use strict';
  var form = document.querySelector('[data-contact-form]');
  if (!form || !window.fetch || !window.FormData) return;

  var card = document.querySelector('[data-contact-card]');
  var alertBox = card.querySelector('[data-form-alert]');
  var alertText = card.querySelector('[data-form-alert-text]');
  var alertList = card.querySelector('[data-form-alert-list]');
  var submit = form.querySelector('[data-submit]');
  var busyText = form.querySelector('[data-busy-text]');
  var success = card.querySelector('[data-form-success]');
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var MESSAGES = {
    full_name: 'Please enter your full name.',
    email: 'Please enter a valid email address, for example name@company.com.',
    phone: 'Please enter a valid phone number or leave this field empty.',
    company: 'Please enter your company name.',
    subject: 'Please choose a subject.',
    message: 'Please enter a message of at least 20 characters.',
    privacy_consent: 'Please confirm that you have read the privacy policy.'
  };
  var PHONE = /^[0-9+()\-.\s]{6,30}$/;

  /* ---------------------------------------------------------- Lottie (lazy) */
  var lottiePromise = null;
  function loadLottie() {
    if (reduceMotion) return Promise.resolve(null);
    if (window.lottie) return Promise.resolve(window.lottie);
    if (lottiePromise) return lottiePromise;
    lottiePromise = new Promise(function (resolve) {
      var s = document.createElement('script');
      s.src = form.getAttribute('data-lottie-src');
      s.async = true;
      s.onload = function () { resolve(window.lottie || null); };
      s.onerror = function () { resolve(null); };
      document.head.appendChild(s);
    });
    return lottiePromise;
  }
  // Warm the library once the visitor starts filling the form.
  form.addEventListener('focusin', function once() { loadLottie(); form.removeEventListener('focusin', once); });

  var loader = null;
  function startLoading() {
    submit.setAttribute('aria-busy', 'true');
    submit.disabled = true;
    busyText.textContent = 'Sending your message…';
    loadLottie().then(function (lottie) {
      if (!lottie || submit.getAttribute('aria-busy') !== 'true') return;
      var target = form.querySelector('[data-loader]');
      if (!loader) loader = lottie.loadAnimation({ container: target, renderer: 'svg', loop: true, autoplay: true, path: form.getAttribute('data-loading-anim') });
      else loader.play();
    });
  }
  function stopLoading() {
    submit.removeAttribute('aria-busy');
    submit.disabled = false;
    busyText.textContent = '';
    if (loader) loader.stop();
  }

  /* ---------------------------------------------------------- validation */
  function fieldError(name, msg) {
    var input = form.elements[name];
    var slot = card.querySelector('[data-error-for="' + name + '"]');
    if (!input || !slot) return;
    if (msg) {
      input.setAttribute('aria-invalid', 'true');
      slot.innerHTML = '';
      var span = document.createElement('span');
      span.textContent = msg;
      slot.appendChild(span);
    } else {
      input.removeAttribute('aria-invalid');
      slot.textContent = '';
    }
  }

  function validate() {
    var errors = {};
    var v = function (n) { return (form.elements[n].value || '').trim(); };
    if (v('full_name').length < 2) errors.full_name = MESSAGES.full_name;
    var email = form.elements.email;
    if (!v('email') || (email.validity && email.validity.typeMismatch)) errors.email = MESSAGES.email;
    if (v('phone') && !PHONE.test(v('phone'))) errors.phone = MESSAGES.phone;
    if (v('company').length < 2) errors.company = MESSAGES.company;
    if (!v('subject')) errors.subject = MESSAGES.subject;
    if (v('message').length < 20) errors.message = MESSAGES.message;
    if (!form.elements.privacy_consent.checked) errors.privacy_consent = MESSAGES.privacy_consent;
    return errors;
  }

  function showErrors(errors, message) {
    Object.keys(MESSAGES).concat(['interest']).forEach(function (n) { fieldError(n, errors[n]); });
    var names = Object.keys(errors);
    alertList.innerHTML = '';
    names.forEach(function (n) {
      var li = document.createElement('li');
      var a = document.createElement('a');
      a.href = '#' + n;
      a.textContent = errors[n];
      a.addEventListener('click', function (e) { e.preventDefault(); form.elements[n].focus(); });
      li.appendChild(a);
      alertList.appendChild(li);
    });
    if (names.length || message) {
      alertText.textContent = message || 'Please correct the highlighted fields.';
      alertBox.hidden = false;
      alertBox.focus();
    } else {
      alertBox.hidden = true;
    }
  }

  // Re-validate a field when it changes after an error was shown.
  form.addEventListener('input', function (e) {
    var n = e.target.name;
    if (!n || !e.target.hasAttribute('aria-invalid')) return;
    var errs = validate();
    fieldError(n, errs[n]);
  });

  /* ---------------------------------------------------------- submit */
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var errors = validate();
    if (Object.keys(errors).length) { showErrors(errors); return; }
    showErrors({});
    startLoading();

    fetch(form.action, {
      method: 'POST',
      body: new FormData(form),
      headers: { Accept: 'application/json' },
      credentials: 'same-origin'
    })
      .then(function (res) {
        return res.json().catch(function () { return { ok: false, message: 'Unexpected response from the server.' }; });
      })
      .then(function (data) {
        stopLoading();
        if (data.csrf_token) form.querySelector('[data-csrf]').value = data.csrf_token;
        if (!data.ok) { showErrors(data.errors || {}, data.message); return; }
        showSuccess(data);
      })
      .catch(function () {
        stopLoading();
        showErrors({}, 'We could not reach the server. Please check your connection and try again, or email us directly.');
      });
  });

  function showSuccess(data) {
    form.hidden = true;
    alertBox.hidden = true;
    if (data.message) success.querySelector('[data-success-text]').textContent = data.message;
    if (data.development) success.querySelector('[data-dev-note]').hidden = false;
    success.hidden = false;
    success.focus();
    var target = success.querySelector('[data-success-anim-target]');
    loadLottie().then(function (lottie) {
      if (lottie) {
        lottie.loadAnimation({ container: target, renderer: 'svg', loop: false, autoplay: true, path: form.getAttribute('data-success-anim') });
      } else {
        target.innerHTML = '<svg viewBox="0 0 120 120" width="120" height="120" aria-hidden="true"><circle cx="60" cy="60" r="48" fill="#E6F1FB" stroke="#0277C4" stroke-width="6"/><path d="M40 62 L54 76 L82 46" fill="none" stroke="#F7820C" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/></svg>';
      }
    });
    if (window.igoLenis) window.igoLenis.scrollTo(card, { offset: -100 });
  }
})();
