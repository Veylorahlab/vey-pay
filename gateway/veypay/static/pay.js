(function () {
  'use strict';
  var box = document.getElementById('invoice');
  if (!box) { return; }
  var id = box.dataset.id;
  var paid = box.dataset.status === 'confirmed' || box.dataset.status === 'overpaid';
  var finished = paid || box.dataset.status === 'expired';

  document.querySelectorAll('button[data-copy]').forEach(function (button) {
    button.addEventListener('click', function () {
      var text = document.getElementById(button.dataset.copy).textContent;
      if (navigator.clipboard) {
        navigator.clipboard.writeText(text).then(function () {
          button.textContent = 'Copied';
          setTimeout(function () { button.textContent = 'Copy'; }, 1500);
        });
      }
    });
  });

  var countdown = document.getElementById('countdown');
  function tick() {
    if (!countdown) { return; }
    var left = Number(box.dataset.expires) - Math.floor(Date.now() / 1000);
    if (left <= 0) { countdown.textContent = 'a moment'; return; }
    var hours = Math.floor(left / 3600);
    var minutes = Math.floor((left % 3600) / 60);
    var seconds = left % 60;
    countdown.textContent = (hours ? hours + ' h ' : '') + minutes + ' min ' + seconds + ' s';
  }
  tick();
  setInterval(tick, 1000);

  if (paid && box.dataset.success) {
    setTimeout(function () { window.location.href = box.dataset.success; }, 4000);
  }
  if (finished) { return; }

  function poll() {
    fetch('/pay/' + encodeURIComponent(id) + '/status', { cache: 'no-store' })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (invoice) {
        if (!invoice) { return; }
        if (invoice.status !== box.dataset.status ||
            String(invoice.confirmations) !== box.dataset.confirmations ||
            invoice.received_atomic !== box.dataset.received) {
          window.location.reload();
        }
      })
      .catch(function () { /* try again on the next tick */ });
  }
  setInterval(poll, 5000);
}());
