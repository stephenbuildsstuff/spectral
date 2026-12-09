// SPDX-License-Identifier: GPL-3.0-or-later
/* Spectral on the phone (job 363): added to the kit's own page by digi-phone-web. A touch bar for what the kit's B and Y
   buttons do, the views below a header that may wrap, the waterfall slowed to suit the Bluetooth link, and back to
   pairing if the kit forgot this phone, or the "off" page when phone access is closed from the kit. */
(function () {
  const H = document.documentElement;
  H.classList.add('phone');
  const bar = document.createElement('nav');
  bar.id = 'pbar';
  bar.innerHTML = '<button type="button" data-k="back">‹ Back</button>'
    + '<button type="button" data-k="home">⌂ Home</button>'
    + '<button type="button" data-k="stop" class="stop">■ Stop radio</button>';
  document.body.appendChild(bar);
  bar.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    e.stopPropagation();
    if (b.dataset.k === 'back') document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
    else if (b.dataset.k === 'home') show('home');
    else if (b.dataset.k === 'stop') act({a: 'quiet'});
  });
  const hdr = document.querySelector('header');
  const fit = () => H.style.setProperty('--hdrh', Math.ceil(hdr.getBoundingClientRect().height) + 'px');
  if (window.ResizeObserver) new ResizeObserver(fit).observe(hdr);
  addEventListener('resize', fit);
  fit();
  const f0 = window.fetch.bind(window);
  let wfLast = 0;
  window.fetch = function (u, o) {
    if (typeof u === 'string' && u.indexOf('/api/spectrum') === 0) {
      const now = Date.now();
      if (now - wfLast < 300) return Promise.resolve(new Response(null, {status: 204}));
      wfLast = now;
    }
    return f0(u, o).then(r => { if (r.status === 401 || r.headers.get('X-Phone-Access') === 'off') location.replace('/'); return r; });
  };
})();
