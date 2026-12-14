// Stand-alone runtime for the public demo (GitHub Pages). It implements the small part of the dashboard API the
// page uses: dash.data / draw / calc / loader / colors / setLink, plus browser-local saved views in place of the
// hosted database. Data comes from static files listed in window.NM_DATASETS.
(() => {
  const store = new Map();      // id -> { status, data, error }
  const draws = new Map();      // name -> renderer (function or { mount, update, unmount })
  const made = new WeakMap();   // element -> mount result
  const loaders = new Map(), calcs = new Map();
  let queued = false;

  const num = (v) => (v !== '' && v != null && !isNaN(v) ? +v : v);
  const parseCSV = (text) => {
    const rows = [], re = /("([^"]|"")*"|[^,\n\r]*)(,|\r?\n|$)/g;
    let row = [], m;
    while ((m = re.exec(text)) && m[0] !== '') {
      let v = m[1]; if (v[0] === '"') v = v.slice(1, -1).replace(/""/g, '"');
      row.push(v);
      if (m[3] !== ',') { rows.push(row); row = []; }
    }
    const head = rows.shift() || [];
    return rows.filter((r) => r.length === head.length).map((r) => Object.fromEntries(head.map((h, i) => [h, num(r[i])])));
  };

  const redrawAll = () => {
    if (queued) return; queued = true;
    requestAnimationFrame(() => { queued = false; for (const name of draws.keys()) dash.draw(name); });
  };

  const load = (id) => {
    const src = (window.NM_DATASETS || {})[id];
    if (!src) return;
    store.set(id, { status: 'loading' });
    if (src.local) {   // saved views kept in this browser
      store.set(id, { status: 'ok', data: JSON.parse(localStorage.getItem(src.local) || '[]') });
      return;
    }
    fetch(src.url).then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return src.format === 'csv' ? r.text() : r.json(); })
      .then((raw) => {
        let data = src.format === 'csv' ? parseCSV(raw) : raw;
        if (loaders.has(id)) data = loaders.get(id)({ answer: raw }).data;
        store.set(id, { status: 'ok', data });
      })
      .catch((e) => store.set(id, { status: 'error', error: String(e) }))
      .finally(redrawAll);
  };

  window.dash = {
    colors: ['#56B4E9', '#E69F00', '#009E73', '#F0E442', '#0072B2', '#D55E00', '#CC79A7', '#999999'],   // Okabe-Ito, colour-blind safe
    data(id) {
      if (calcs.has(id)) {
        const c = calcs.get(id), ins = c.inputs.map((i) => dash.data(i));
        const bad = ins.find((d) => d.status !== 'ok');
        return bad ? { status: bad.status } : { status: 'ok', data: c.fn(...ins.map((d) => d.data)) };
      }
      if (!store.has(id)) load(id);
      return store.get(id) || { status: 'error', error: 'unknown dataset ' + id };
    },
    draw(name, def) {
      if (def) draws.set(name, def);
      const r = draws.get(name); if (!r) return;
      document.querySelectorAll(`[data-draw="${name}"]`).forEach((el) => {
        try {
          if (typeof r === 'function') r(el);
          else {
            if (!made.has(el)) made.set(el, r.mount ? r.mount(el) : {});
            if (r.update) r.update(el, made.get(el));
          }
          if (typeof r !== 'function') el.classList.remove('dash-skeleton');
        } catch (e) { console.error('draw ' + name, e); }
      });
    },
    calc(name, spec) { calcs.set(name, spec); },
    loader(id, spec) { loaders.set(id, spec.fn); },
    setLink(code) { history.replaceState(null, '', '#' + code); },
  };

  // claude.use('db' | 'user') stand-in: views are saved in this browser only.
  const KEY = 'nm-demo-views';
  const coll = () => ({
    async add(row) {
      const all = JSON.parse(localStorage.getItem(KEY) || '[]');
      all.push({ ...row, id: Math.random().toString(36).slice(2) });
      localStorage.setItem(KEY, JSON.stringify(all)); store.delete('myviews'); redrawAll();
    },
  });
  window.claude = {
    async use(what) {
      if (what === 'user') return { id: async () => 'me' };
      if (what !== 'db') throw new Error('not available in the demo');
      return {
        collection: (path) => { if (path.startsWith('data/shared')) throw new Error('read-only'); return coll(); },
        doc: (path) => ({ async delete() {
          const id = path.split('/').pop();
          localStorage.setItem(KEY, JSON.stringify(JSON.parse(localStorage.getItem(KEY) || '[]').filter((r) => r.id !== id)));
          store.delete('myviews'); redrawAll();
        } }),
      };
    },
  };
  addEventListener('resize', redrawAll);
})();
