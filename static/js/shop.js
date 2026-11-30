(function () {
  'use strict';

  var toastEl = document.getElementById('toast');
  var toastTimer;
  function toast(message, isError) {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.classList.toggle('is-error', !!isError);
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.hidden = true; }, 2800);
  }

  function setCount(n) {
    var el = document.getElementById('cart-count');
    if (!el) return;
    el.textContent = n;
    el.classList.toggle('is-empty', !n);
    el.classList.remove('bump'); void el.offsetWidth; el.classList.add('bump');
  }

  function euro(value) { return '€' + Number(value).toFixed(2); }

  // Product cards: size selector + add to cart. Prices come from data-price attributes
  // rendered by the server from the database; the server re-validates everything.
  document.querySelectorAll('.js-add-form').forEach(function (form) {
    var radios = form.querySelectorAll('input[type=radio][name=variant_id]');
    var priceEl = form.querySelector('.js-price');
    var errorEl = form.querySelector('.js-size-error');

    radios.forEach(function (r) {
      r.addEventListener('change', function () {
        if (priceEl) priceEl.textContent = euro(r.dataset.price);
        if (errorEl) errorEl.hidden = true;
      });
    });

    form.addEventListener('submit', function (e) {
      if (radios.length && !form.querySelector('input[type=radio]:checked')) {
        e.preventDefault();
        if (errorEl) errorEl.hidden = false;
        return;
      }
      if (!window.fetch) return; // plain form post fallback
      e.preventDefault();
      var btn = form.querySelector('button[type=submit]');
      btn.disabled = true;
      fetch(form.action, {
        method: 'POST',
        body: new FormData(form),
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
        credentials: 'same-origin'
      }).then(function (res) {
        return res.json().then(function (data) { return { ok: res.ok, data: data }; });
      }).then(function (r) {
        toast(r.data.message, !r.ok);
        if (r.data.count !== undefined) setCount(r.data.count);
      }).catch(function () {
        toast('Something went wrong. Please try again.', true);
      }).then(function () { btn.disabled = false; });
    });
  });

  // Prevent double submits on the one-click card payment.
  document.querySelectorAll('form.js-once').forEach(function (f) {
    f.addEventListener('submit', function () {
      var b = f.querySelector('button[type=submit]');
      setTimeout(function () { b.disabled = true; }, 0);
    });
  });

  // Checkout: live total of inserted coins (display only; the server recalculates).
  var pay = document.getElementById('pay-form');
  if (pay) {
    var due = Math.round(parseFloat(pay.dataset.due) * 100);
    var inputs = pay.querySelectorAll('input[data-cents]');
    var recvEl = document.getElementById('received');
    var diffEl = document.getElementById('diff');
    var diffLabel = document.getElementById('diff-label');
    var update = function () {
      var cents = 0;
      inputs.forEach(function (i) {
        var n = parseInt(i.value, 10);
        if (n > 0) cents += n * parseInt(i.dataset.cents, 10);
      });
      recvEl.textContent = euro(cents / 100);
      if (cents >= due) {
        diffLabel.textContent = 'Change to return';
        diffEl.textContent = euro((cents - due) / 100);
        diffEl.classList.add('ok');
      } else {
        diffLabel.textContent = 'Still to insert';
        diffEl.textContent = euro((due - cents) / 100);
        diffEl.classList.remove('ok');
      }
    };
    inputs.forEach(function (i) { i.addEventListener('input', update); });
    update();
  }
})();
