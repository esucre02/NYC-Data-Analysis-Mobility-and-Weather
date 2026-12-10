// 3D street map (WebGL): every NYC building in 3D (loaded in tiles as you zoom in), every street
// coloured by modelled traffic, animated traffic dots on every street, zone towers, and the 15
// busiest routes as street ribbons or 3D arcs. Drag to pan, right-drag / Shift-drag to rotate and
// tilt, wheel or pinch to zoom, two-finger twist to rotate.
(function () {
  const NM = window.NM;
  const LNG0 = -73.95, LAT0 = 40.72, KX = 111.32 * Math.cos(LAT0 * Math.PI / 180), KY = 110.54;
  const GX = -74.27, GY = 40.49, TILE = 0.04;              // 1e-5 degree grid used by the binary assets
  const W2 = (lng, lat) => [(lng - LNG0) * KX, (lat - LAT0) * KY];
  const gx = (x) => (GX + x / 1e5 - LNG0) * KX, gy = (y) => (GY + y / 1e5 - LAT0) * KY;
  const HOME = { tx: W2(-73.975, 40.745)[0], ty: W2(-73.975, 40.745)[1], dist: 30, pitch: 0.95, bearing: -0.52 };
  const BLDG_DIST = 11;                                       // buildings show below this camera distance (km)
  NM.HOME = HOME;
  NM.cam = NM.cam || Object.assign({}, HOME);
  const A = () => window.NM_ASSETS || {};

  // ---------- binary assets: our payload sits in the BIN chunk of a minimal .glb ----------
  const cache = new Map();
  NM.asset = (url) => {
    if (!cache.has(url)) {
      cache.set(url, fetch(url).then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.arrayBuffer(); }).then((ab) => {
        const dv = new DataView(ab), jl = dv.getUint32(12, true);
        const json = JSON.parse(new TextDecoder().decode(new Uint8Array(ab, 20, jl)));
        const bl = dv.getUint32(20 + jl, true);
        return { json, bin: ab.slice(28 + jl, 28 + jl + bl) };
      }));
      cache.get(url).catch(() => cache.delete(url));
    }
    return cache.get(url);
  };

  // ---------- matrices ----------
  const persp = (fovy, asp, n, f) => { const t = 1 / Math.tan(fovy / 2), nf = 1 / (n - f); return [t / asp, 0, 0, 0, 0, t, 0, 0, 0, 0, (f + n) * nf, -1, 0, 0, 2 * f * n * nf, 0]; };
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const lookAt = (e, c, up) => { const z = norm(sub(e, c)), x = norm(cross(up, z)), y = cross(z, x); return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, e), -dot(y, e), -dot(z, e), 1]; };
  const mul = (a, b) => { const o = new Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k]; o[i * 4 + j] = s; } return o; };
  const project = (m, p, W, H) => { const x = m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12], y = m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13], w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15]; if (w <= 0) return null; return [(x / w * 0.5 + 0.5) * W, (1 - (y / w * 0.5 + 0.5)) * H, w]; };

  // ---------- shaders ----------
  const VS_LINE = 'attribute vec3 p;attribute vec4 c;uniform mat4 m;varying vec4 v;void main(){gl_Position=m*vec4(p,1.0);v=c;}';
  const FS_FLAT = 'precision mediump float;varying vec4 v;void main(){gl_FragColor=vec4(v.rgb*v.a,v.a);}';
  const VS_MESH = 'attribute vec3 p;attribute vec3 n;attribute vec4 c;uniform mat4 m;uniform float o;varying vec4 v;void main(){gl_Position=m*vec4(p,1.0);float l=0.58+0.42*max(dot(normalize(n),normalize(vec3(0.35,0.55,0.85))),0.0);v=vec4(c.rgb*l,c.a*o);}';
  const VS_PT = 'attribute vec3 p;attribute vec4 c;attribute float s;uniform mat4 m;uniform float k;varying vec4 v;void main(){gl_Position=m*vec4(p,1.0);gl_PointSize=s*k;v=c;}';
  const FS_PT = 'precision mediump float;varying vec4 v;void main(){vec2 d=gl_PointCoord-0.5;float r=dot(d,d);if(r>0.25)discard;float a=v.a*smoothstep(0.25,0.0,r);gl_FragColor=vec4(v.rgb*a,a);}';
  // every street: base alpha by class, colour by modelled traffic q (0..1)
  const VS_ST = 'attribute vec2 p;attribute float b;attribute float q;uniform mat4 m;uniform vec4 base;uniform vec4 cool;uniform vec4 mid;uniform vec4 hot;uniform float heat;uniform float minor;varying vec4 v;'
    + 'void main(){gl_Position=m*vec4(p,0.0,1.0);float a=b*(b<0.25?minor:1.0);'
    + 'if(heat>0.5&&q>0.0){vec3 c=q<0.6?mix(cool.rgb,mid.rgb,q/0.6):mix(mid.rgb,hot.rgb,(q-0.6)/0.4);v=vec4(c,max(a,0.12+0.78*q*q));}else{v=vec4(base.rgb,a);}}';
  // traffic dots that move along every street: position from a clock, no CPU work per frame
  const VS_FLOW = 'attribute vec4 ab;attribute vec2 pq;uniform mat4 m;uniform float clock;uniform float k;uniform vec4 cool;uniform vec4 mid;uniform vec4 hot;varying vec4 v;'
    + 'void main(){float len=max(distance(ab.xy,ab.zw),0.001);float t=fract(pq.x+clock/len);gl_Position=m*vec4(mix(ab.xy,ab.zw,t),0.006,1.0);'
    + 'gl_PointSize=(1.4+2.6*pq.y)*k;float q=pq.y;vec3 c=q<0.6?mix(cool.rgb,mid.rgb,q/0.6):mix(mid.rgb,hot.rgb,(q-0.6)/0.4);v=vec4(c,0.55+0.45*q);}';
  // buildings: position + baked shade
  const VS_B = 'attribute vec3 p;attribute float s;uniform mat4 m;uniform vec4 base;uniform vec4 tall;varying vec4 v;void main(){gl_Position=m*vec4(p,1.0);vec3 c=mix(base.rgb,tall.rgb,clamp(p.z/0.25,0.0,1.0)*0.35);v=vec4(c*s,1.0);}';

  function program(gl, vs, fs, attrs, unis) {
    const mk = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
    const p = gl.createProgram(); gl.attachShader(p, mk(gl.VERTEX_SHADER, vs)); gl.attachShader(p, mk(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const loc = {}; attrs.forEach((a) => { loc[a] = gl.getAttribLocation(p, a); }); unis.forEach((u) => { loc[u] = gl.getUniformLocation(p, u); });
    return { p, loc };
  }
  const rgba = (css, a) => { const c = d3.color(css) || d3.color('#888'); return [c.r / 255, c.g / 255, c.b / 255, a]; };

  function ribbon(out, pts, w, z, col) {
    for (let i = 0; i < pts.length - 1; i++) {
      const [x1, y1] = pts[i], [x2, y2] = pts[i + 1];
      let dx = x2 - x1, dy = y2 - y1; const l = Math.hypot(dx, dy) || 1; dx /= l; dy /= l;
      const nx = -dy * w / 2, ny = dx * w / 2;
      const q = [[x1 + nx, y1 + ny], [x1 - nx, y1 - ny], [x2 + nx, y2 + ny], [x2 - nx, y2 - ny]];
      [0, 1, 2, 2, 1, 3].forEach((j) => out.push(q[j][0], q[j][1], z, 0, 0, 1, col[0], col[1], col[2], col[3]));
    }
  }
  function box(out, x, y, s, h, col) {
    const a = s / 2, X = [x - a, x + a], Y = [y - a, y + a];
    const faces = [
      [[X[0], Y[0], h], [X[1], Y[0], h], [X[1], Y[1], h], [X[0], Y[1], h], [0, 0, 1]],
      [[X[0], Y[0], 0], [X[1], Y[0], 0], [X[1], Y[0], h], [X[0], Y[0], h], [0, -1, 0]],
      [[X[1], Y[0], 0], [X[1], Y[1], 0], [X[1], Y[1], h], [X[1], Y[0], h], [1, 0, 0]],
      [[X[1], Y[1], 0], [X[0], Y[1], 0], [X[0], Y[1], h], [X[1], Y[1], h], [0, 1, 0]],
      [[X[0], Y[1], 0], [X[0], Y[0], 0], [X[0], Y[0], h], [X[0], Y[1], h], [-1, 0, 0]],
    ];
    faces.forEach(([p0, p1, p2, p3, n]) => [p0, p1, p2, p0, p2, p3].forEach((p) => out.push(p[0], p[1], p[2], n[0], n[1], n[2], col[0], col[1], col[2], col[3])));
  }
  function pathOf(pts) { const cum = [0]; for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1], (pts[i][2] || 0) - (pts[i - 1][2] || 0))); return { pts, cum, len: cum[cum.length - 1] }; }
  function at(path, s) {
    const c = path.cum; let lo = 0, hi = c.length - 1;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (c[mid] <= s) lo = mid; else hi = mid; }
    const f = (s - c[lo]) / ((c[hi] - c[lo]) || 1), a = path.pts[lo], b = path.pts[hi];
    return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, (a[2] || 0) + ((b[2] || 0) - (a[2] || 0)) * f];
  }

  // ear clipping for a simple CCW polygon given as flat [x0,y0,x1,y1,...]; appends triangle indices (offset by base)
  function earcut(xy, n, base, out) {
    if (n === 3) { out.push(base, base + 1, base + 2); return; }
    if (n > 200) { for (let i = 1; i < n - 1; i++) out.push(base, base + i, base + i + 1); return; }   // huge footprints: fan
    const V = []; for (let i = 0; i < n; i++) V.push(i);
    const X = (i) => xy[2 * i], Y = (i) => xy[2 * i + 1];
    const cr = (a, b, c) => (X(b) - X(a)) * (Y(c) - Y(a)) - (Y(b) - Y(a)) * (X(c) - X(a));
    let guard = 0;
    while (V.length > 3 && guard++ < n * 2) {
      let cut = false;
      for (let i = 0; i < V.length; i++) {
        const a = V[(i + V.length - 1) % V.length], b = V[i], c = V[(i + 1) % V.length];
        if (cr(a, b, c) <= 0) continue;
        let inside = false;
        for (let j = 0; j < V.length && !inside; j++) {
          const p = V[j]; if (p === a || p === b || p === c) continue;
          inside = cr(a, b, p) >= 0 && cr(b, c, p) >= 0 && cr(c, a, p) >= 0;
        }
        if (inside) continue;
        out.push(base + a, base + b, base + c); V.splice(i, 1); cut = true; break;
      }
      if (!cut) break;
    }
    for (let i = 1; i < V.length - 1; i++) out.push(base + V[0], base + V[i], base + V[i + 1]);   // leftovers: fan
  }

  // one building tile -> GPU buffers (walls with baked shade, flat roofs)
  function buildTile(gl, bin) {
    const dv = new DataView(bin), n = dv.getUint32(0, true);
    const hd = new Uint16Array(bin, 4, n), nv = new Uint16Array(bin, 4 + 2 * n, n);
    let off = 4 + 4 * n; off += (4 - off % 4) % 4;
    const xy = new Uint16Array(bin, off);
    let tot = 0; for (let i = 0; i < n; i++) tot += nv[i];
    const pos = new Float32Array(tot * 5 * 5); let idx = new Uint32Array(tot * 9 + 16), ni = 0, vtx = 0, k = 0, p = 0;
    const tri = [];
    const L = norm([0.45, 0.75, 0]);
    const ring = new Float64Array(2 * 65536);
    for (let i = 0; i < n; i++) {
      const m = nv[i], h = hd[i] / 10000;   // decimetres -> km
      let area = 0;
      for (let j = 0; j < m; j++) { ring[2 * j] = gx(xy[p + 2 * j]); ring[2 * j + 1] = gy(xy[p + 2 * j + 1]); }
      for (let j = 0; j < m; j++) { const a = j, b = (j + 1) % m; area += ring[2 * a] * ring[2 * b + 1] - ring[2 * b] * ring[2 * a + 1]; }
      if (area < 0) { for (let j = 0; j < m / 2; j++) { const a = 2 * j, b = 2 * (m - 1 - j); let t = ring[a]; ring[a] = ring[b]; ring[b] = t; t = ring[a + 1]; ring[a + 1] = ring[b + 1]; ring[b + 1] = t; } }
      for (let j = 0; j < m; j++) {
        const b = (j + 1) % m, x1 = ring[2 * j], y1 = ring[2 * j + 1], x2 = ring[2 * b], y2 = ring[2 * b + 1];
        const l = Math.hypot(x2 - x1, y2 - y1) || 1, s = 0.55 + 0.4 * Math.max(0, ((y2 - y1) * L[0] - (x2 - x1) * L[1]) / l);
        pos[k++] = x1; pos[k++] = y1; pos[k++] = 0; pos[k++] = s * 0.8; pos[k++] = 0;
        pos[k++] = x2; pos[k++] = y2; pos[k++] = 0; pos[k++] = s * 0.8; pos[k++] = 0;
        pos[k++] = x2; pos[k++] = y2; pos[k++] = h; pos[k++] = s; pos[k++] = 0;
        pos[k++] = x1; pos[k++] = y1; pos[k++] = h; pos[k++] = s; pos[k++] = 0;
        idx[ni++] = vtx; idx[ni++] = vtx + 1; idx[ni++] = vtx + 2; idx[ni++] = vtx; idx[ni++] = vtx + 2; idx[ni++] = vtx + 3; vtx += 4;
      }
      const roof = vtx;
      for (let j = 0; j < m; j++) { pos[k++] = ring[2 * j]; pos[k++] = ring[2 * j + 1]; pos[k++] = h; pos[k++] = 1.0; pos[k++] = 0; vtx++; }
      tri.length = 0; earcut(ring, m, roof, tri);
      if (ni + tri.length > idx.length) { const bigger = new Uint32Array((ni + tri.length) * 2); bigger.set(idx); idx = bigger; }
      for (let t = 0; t < tri.length; t++) idx[ni++] = tri[t];
      p += 2 * m;
    }
    const vb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, vb); gl.bufferData(gl.ARRAY_BUFFER, pos.subarray(0, k), gl.STATIC_DRAW);
    const ib = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idx.subarray(0, ni), gl.STATIC_DRAW);
    return { vb, ib, count: ni, n };
  }

  // every street: line buffers + segment table for traffic dots and hover lookups
  function buildStreets(gl, asset) {
    const bin = asset.bin, dv = new DataView(bin), E = dv.getUint32(0, true);
    const tier = new Uint8Array(bin, 4, E);
    let off = 4 + E; off += (4 - off % 4) % 4;
    const name = new Uint16Array(bin, off, E), nv = new Uint16Array(bin, off + 2 * E, E);
    off += 4 * E; off += (4 - off % 4) % 4;
    const xy = new Uint16Array(bin, off);
    let S = 0; for (let e = 0; e < E; e++) S += Math.max(0, nv[e] - 1);
    const seg = new Float32Array(S * 4), segE = new Uint32Array(S), segLen = new Float32Array(S), lb = new Uint8Array(S * 2);
    const BA = [0, 150, 125, 100, 55, 80, 35];
    let p = 0, s = 0;
    for (let e = 0; e < E; e++) {
      for (let j = 0; j < nv[e] - 1; j++) {
        const o = 4 * s, x1 = gx(xy[p + 2 * j]), y1 = gy(xy[p + 2 * j + 1]), x2 = gx(xy[p + 2 * j + 2]), y2 = gy(xy[p + 2 * j + 3]);
        seg[o] = x1; seg[o + 1] = y1; seg[o + 2] = x2; seg[o + 3] = y2; segE[s] = e; segLen[s] = Math.hypot(x2 - x1, y2 - y1);
        lb[2 * s] = lb[2 * s + 1] = BA[tier[e]] || 35; s++;
      }
      p += 2 * nv[e];
    }
    const mk = (arr) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW); return b; };
    const grid = new Map(), C = 0.25;   // 250 m cells for hover lookups
    for (let i = 0; i < S; i++) {
      const k = Math.floor((seg[4 * i] + seg[4 * i + 2]) / 2 / C) * 100000 + Math.floor((seg[4 * i + 1] + seg[4 * i + 3]) / 2 / C);
      let a = grid.get(k); if (!a) grid.set(k, a = []); a.push(i);
    }
    return { E, S, tier, name, names: (asset.json.extras || {}).names || [], seg, segE, segLen, grid, C,
      pb: mk(seg), bb: mk(lb), qb: gl.createBuffer(), q: new Uint8Array(S * 2), fb: gl.createBuffer(), nFlow: 0 };
  }

  dash.draw('map3d', {
    mount: (el) => {
      el.replaceChildren();
      const cv = document.createElement('canvas'); cv.className = 'nm-gl';
      const ov = document.createElement('canvas'); ov.className = 'nm-ov';
      const status = document.createElement('div'); status.className = 'nm-mapstatus'; status.setAttribute('aria-live', 'polite');
      el.append(cv, ov, status);
      const tip = NM.tip(el);
      const gl = cv.getContext('webgl', { antialias: true, premultipliedAlpha: true, alpha: true });
      const made = { el, cv, ov, status, tip, gl, scene: {}, key: '', alive: true, t0: performance.now(), ptrs: new Map(), tiles: new Map(), clock: 0, last: performance.now() };
      if (!gl) { NM.err(el, 'This browser could not start WebGL, which the 3D map needs.'); made.alive = false; return made; }
      made.u32 = !!gl.getExtension('OES_element_index_uint');
      made.line = program(gl, VS_LINE, FS_FLAT, ['p', 'c'], ['m']);
      made.mesh = program(gl, VS_MESH, FS_FLAT, ['p', 'n', 'c'], ['m', 'o']);
      made.pt = program(gl, VS_PT, FS_PT, ['p', 'c', 's'], ['m', 'k']);
      made.stp = program(gl, VS_ST, FS_FLAT, ['p', 'b', 'q'], ['m', 'base', 'cool', 'mid', 'hot', 'heat', 'minor']);
      made.fl = program(gl, VS_FLOW, FS_PT, ['ab', 'pq'], ['m', 'clock', 'k', 'cool', 'mid', 'hot']);
      made.bd = program(gl, VS_B, FS_FLAT, ['p', 's'], ['m', 'base', 'tall']);
      made.reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const C = NM.cam;
      const onDown = (ev) => { cv.setPointerCapture(ev.pointerId); made.ptrs.set(ev.pointerId, { x: ev.clientX, y: ev.clientY, b: ev.button, sh: ev.shiftKey || ev.ctrlKey }); made.moved = 0; };
      const onMove = (ev) => {
        const p = made.ptrs.get(ev.pointerId);
        if (!p) { made.hover && made.hover(ev); return; }
        const dx = ev.clientX - p.x, dy = ev.clientY - p.y; made.moved += Math.abs(dx) + Math.abs(dy);
        if (made.ptrs.size === 2) {
          const [a, b] = [...made.ptrs.values()];
          const d0 = Math.hypot(a.x - b.x, a.y - b.y), an0 = Math.atan2(b.y - a.y, b.x - a.x);
          p.x = ev.clientX; p.y = ev.clientY;
          const [a2, b2] = [...made.ptrs.values()];
          const d1 = Math.hypot(a2.x - b2.x, a2.y - b2.y), an1 = Math.atan2(b2.y - a2.y, b2.x - a2.x);
          C.dist = Math.max(0.25, Math.min(120, C.dist * d0 / (d1 || d0)));
          C.bearing += an1 - an0;
          C.pitch = Math.max(0, Math.min(1.4, C.pitch - dy * 0.004));
        } else if (p.b === 2 || p.sh) {
          C.bearing -= dx * 0.006; C.pitch = Math.max(0, Math.min(1.4, C.pitch + dy * 0.005));
          p.x = ev.clientX; p.y = ev.clientY;
        } else {
          const wpp = 2 * C.dist * Math.tan(Math.PI / 8) / (made.H || 500);
          const s = Math.sin(C.bearing), c = Math.cos(C.bearing);
          C.tx -= (dx * c + dy * s / Math.max(0.35, Math.cos(C.pitch))) * wpp;
          C.ty -= (-dx * s + dy * c / Math.max(0.35, Math.cos(C.pitch))) * wpp;
          p.x = ev.clientX; p.y = ev.clientY;
        }
        made.dirty = true;
      };
      const onUp = (ev) => { const p = made.ptrs.get(ev.pointerId); made.ptrs.delete(ev.pointerId); if (p && made.moved < 4 && made.pick) made.pick(ev, true); };
      cv.addEventListener('pointerdown', onDown); cv.addEventListener('pointermove', onMove);
      cv.addEventListener('pointerup', onUp); cv.addEventListener('pointercancel', onUp);
      cv.addEventListener('pointerleave', () => { tip.hidden = true; });
      cv.addEventListener('contextmenu', (e) => e.preventDefault());
      cv.addEventListener('wheel', (ev) => { ev.preventDefault(); C.dist = Math.max(0.25, Math.min(120, C.dist * Math.exp(ev.deltaY * 0.0012))); made.dirty = true; }, { passive: false });
      const loop = () => { if (!made.alive) return; made.frame && made.frame(); made.raf = requestAnimationFrame(loop); };
      made.raf = requestAnimationFrame(loop);
      const sa = A().streets;   // the whole street network, once
      if (sa) NM.asset(sa).then((a) => { if (!made.alive) return; made.streets = buildStreets(gl, a); made.flowKey = ''; made.dirty = true; dash.draw('map3d'); })
        .catch(() => { made.streetErr = true; made.dirty = true; });
      else made.streetErr = true;
      return made;
    },
    update: (el, made) => {
      if (!made.alive) return;
      const ids = ['zones', 'zone_month', 'routes', 'stations_year'];
      const ds = Object.fromEntries(ids.map((i) => [i, dash.data(i)]));
      if (ids.some((i) => ds[i].status === 'loading')) return;
      el.classList.remove('dash-skeleton');
      if (ids.some((i) => ds[i].status !== 'ok')) { made.alive = false; NM.err(el, 'The map data failed to load.'); return; }
      const gl = made.gl, S = NM.state, sc = made.scene;
      const months = NM.months(ds.zone_month.data, S.mode);
      if (!months.includes(S.month)) S.month = months[months.length - 1];
      const year = S.month.slice(0, 4);
      const W = el.clientWidth, H = Math.max(480, Math.min(820, Math.round(W * 0.8))), dpr = Math.min(2, window.devicePixelRatio || 1);
      if (made.W !== W || made.H !== H) {
        made.W = W; made.H = H;
        [made.cv, made.ov].forEach((c) => { c.width = W * dpr; c.height = H * dpr; c.style.width = W + 'px'; c.style.height = H + 'px'; });
      }
      const col = { fg: NM.css(el, 'var(--color-fg)'), bg: NM.css(el, 'var(--color-bg)'), muted: NM.css(el, 'var(--color-fg-muted)'), bad: NM.css(el, 'var(--color-bad)'),
        warn: NM.css(el, 'var(--color-warn)'), mode: NM.css(el, S.mode === 'all_car' ? dash.colors[0] : NM.color(S.mode)) };
      const buf = (arr) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW); return b; };
      const drop = (b) => { if (b) gl.deleteBuffer(b); };

      if (!sc.centre) {
        const seg = [];
        sc.centre = new Map(); sc.zoneName = new Map();
        ds.zones.data.features.forEach((f) => {
          const id = f.properties.id;
          const polys = f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
          polys.forEach((poly) => poly.forEach((ring) => { for (let i = 0; i < ring.length - 1; i++) { const a = W2(...ring[i]), b = W2(...ring[i + 1]); seg.push(a[0], a[1], 0.001, b[0], b[1], 0.001); } }));
          if (!sc.centre.has(id)) { const c = d3.geoCentroid(f); sc.centre.set(id, W2(c[0], c[1])); sc.zoneName.set(id, [f.properties.zone, f.properties.borough]); }
        });
        sc.outline = { b: buf(new Float32Array(seg)), n: seg.length / 3 };
        sc.stationXY = new Map();
        ds.stations_year.data.forEach((r) => { if (!sc.stationXY.has(r.station_name)) sc.stationXY.set(r.station_name, W2(+r.lng, +r.lat)); });
      }

      // ---- traffic on every street for this mode and year: colours + moving dots
      const fi = (A().flow || {})[S.mode] || {};
      const fyears = Object.keys(fi).sort();
      const fy = fi[year] ? year : (fyears.filter((y) => y <= year).pop() || fyears[0]);
      made.flowInfo = fy ? { year: fy, vmax: fi[fy].vmax } : null;
      const fk = [S.mode, fy, !!made.streets].join('|');
      if (made.streets && fy && fk !== made.flowKey) {
        made.flowKey = fk;
        const want = fk;
        NM.asset(fi[fy].u).then((a) => {
          if (made.flowKey !== want || !made.alive) return;
          const st = made.streets, qe = new Uint8Array(a.bin), q = st.q;
          // colour and dot density by rank among streets with traffic (percentile), so the scale is not saturated
          const hist = new Float64Array(256); for (let s = 0; s < st.S; s++) hist[qe[st.segE[s]]] += st.segLen[s];
          hist[0] = 0; const rank = new Uint8Array(256); let cum = 0; const tot = hist.reduce((x, y) => x + y, 0) || 1;
          for (let i = 1; i < 256; i++) { cum += hist[i]; rank[i] = Math.max(1, Math.round(255 * (cum - hist[i] / 2) / tot)); }
          for (let s = 0; s < st.S; s++) q[2 * s] = q[2 * s + 1] = rank[qe[st.segE[s]]];
          gl.bindBuffer(gl.ARRAY_BUFFER, st.qb); gl.bufferData(gl.ARRAY_BUFFER, q, gl.DYNAMIC_DRAW);
          // dots: density grows steeply with traffic; quiet streets still get a few
          let total = 0; const lam = new Float32Array(st.S);
          for (let s = 0; s < st.S; s++) { const qq = q[2 * s] / 255; if (qq > 0) { lam[s] = st.segLen[s] * (1.5 + 90 * qq * qq * qq * qq); total += lam[s]; } }
          const scale = Math.min(1, 260000 / (total || 1));
          let seed = 12345; const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
          const cap = Math.ceil(total * scale + st.S + 16), out = new Float32Array(cap * 6); let n = 0;
          for (let s = 0; s < st.S && n < cap; s++) {
            const c = Math.floor(lam[s] * scale + rnd()); if (!c) continue;
            const qq = q[2 * s] / 255, rev = rnd() < 0.5, o = 4 * s;
            for (let i = 0; i < c && n < cap; i++) {
              const back = (i % 2 === 1) !== rev, w = 6 * n;   // traffic both ways
              if (back) { out[w] = st.seg[o + 2]; out[w + 1] = st.seg[o + 3]; out[w + 2] = st.seg[o]; out[w + 3] = st.seg[o + 1]; }
              else { out[w] = st.seg[o]; out[w + 1] = st.seg[o + 1]; out[w + 2] = st.seg[o + 2]; out[w + 3] = st.seg[o + 3]; }
              out[w + 4] = rnd(); out[w + 5] = qq; n++;
            }
          }
          gl.bindBuffer(gl.ARRAY_BUFFER, st.fb); gl.bufferData(gl.ARRAY_BUFFER, out.subarray(0, 6 * n), gl.STATIC_DRAW);
          st.nFlow = n; st.qe = qe; made.dirty = true; dash.draw('maplegend');
        }).catch(() => { made.flowErr = true; made.dirty = true; });
      }

      // ---- towers, stations, top routes
      const key = [S.mode, S.month, S.towers, S.routes, S.zone, S.routeStyle, S.stations, S.hi, W].join('|');
      if (key !== made.key) {
        made.key = key; made.tip.hidden = true;
        const vals = NM.zoneVals(ds.zone_month.data, S.mode, S.month);
        const vmax = d3.max(vals) || 1;
        const tw = []; sc.towerList = [];
        if (S.towers) {
          sc.centre.forEach((xy, id) => {
            const v = vals[id] || 0; if (v <= 0) return;
            const h = 0.02 + 6 * v / vmax, s = S.mode === 'citi_bike' ? 0.32 : 0.42;
            const c = rgba(col.mode, 0.35 + 0.6 * Math.sqrt(v / vmax));
            if (S.zone === id) { const w = rgba(col.warn, 1); c[0] = w[0]; c[1] = w[1]; c[2] = w[2]; c[3] = 1; }
            box(tw, xy[0], xy[1], s, h, c);
            sc.towerList.push({ id, x: xy[0], y: xy[1], h, v });
          });
        }
        const sv = [];
        if (S.stations && S.mode === 'citi_bike') {
          const rows = ds.stations_year.data.filter((r) => String(r.year) === year);
          const smax = d3.max(rows, (r) => +r.trips) || 1, c = rgba(col.mode, 1);
          rows.forEach((r) => { const xy = W2(+r.lng, +r.lat); box(sv, xy[0], xy[1], 0.022, 0.006 + 0.09 * Math.sqrt(+r.trips / smax), c); });
        }
        drop(sc.tower && sc.tower.b); sc.tower = { b: buf(new Float32Array(tw)), n: tw.length / 10 };
        drop(sc.stn && sc.stn.b); sc.stn = { b: buf(new Float32Array(sv)), n: sv.length / 10 };

        const routeKey = S.mode === 'citi_bike' ? 'citi_bike_station' : S.mode;
        const top = S.routes ? ((ds.routes.data.top[routeKey] || {})[S.month] || []) : [];
        const rmax = (top[0] && top[0][3]) || 1;
        const rv = [], arcs = []; sc.flows = [];
        top.forEach((r) => {
          const hi = S.hi === r[0], share = r[3] / rmax;
          const from = S.mode === 'citi_bike' ? sc.stationXY.get(r[1]) : sc.centre.get(r[1]);
          const to = S.mode === 'citi_bike' ? sc.stationXY.get(r[2]) : sc.centre.get(r[2]);
          const pc = rgba(col.warn, 1);
          if (S.routeStyle === 'arcs' && from && to) {
            const d = Math.hypot(to[0] - from[0], to[1] - from[1]), pts = [];
            for (let i = 0; i <= 48; i++) { const t = i / 48; pts.push([from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t, (0.25 + 0.35 * d) * 4 * t * (1 - t)]); }
            const c = hi ? rgba(col.warn, 1) : rgba(col.fg, 0.35 + 0.5 * share);
            for (let i = 0; i < pts.length - 1; i++) arcs.push(...pts[i], ...c, ...pts[i + 1], ...c);
            sc.flows.push({ path: pathOf(pts), n: Math.round(6 + 34 * share), col: pc, size: hi ? 9 : 5 + 4 * share, id: r[0] });
          } else {
            (ds.routes.data.routes[r[0]] || []).forEach((fl) => {
              let pts = NM.decode(fl).map((p) => W2(p[0], p[1]));
              if (from) { const a = pts[0], b = pts[pts.length - 1]; if (Math.hypot(a[0] - from[0], a[1] - from[1]) > Math.hypot(b[0] - from[0], b[1] - from[1])) pts = pts.reverse(); }
              ribbon(rv, pts, (hi ? 0.05 : 0.018 + 0.03 * share) * (S.mode === 'citi_bike' ? 1.3 : 1), 0.008, hi ? rgba(col.warn, 1) : rgba(col.fg, 0.4 + 0.4 * share));
              const path = pathOf(pts.map((p) => [p[0], p[1], 0.03]));
              sc.flows.push({ path, n: Math.max(2, Math.round((4 + 26 * share) * Math.min(1, path.len / 3))), col: pc, size: hi ? 9 : 5 + 4 * share, id: r[0] });
            });
          }
        });
        drop(sc.route && sc.route.b); sc.route = { b: buf(new Float32Array(rv)), n: rv.length / 10 };
        drop(sc.arc && sc.arc.b); sc.arc = { b: buf(new Float32Array(arcs)), n: arcs.length / 7 };
        sc.ptBuf = sc.ptBuf || gl.createBuffer();
        made.dirty = true;
      }

      // ---- building tiles around the camera
      const bt = A().bldg || {};
      made.needTiles = () => {
        const Cm = NM.cam; if (!NM.state.buildings || Cm.dist > BLDG_DIST || !made.u32) return [];
        const lon = Cm.tx / KX + LNG0, lat = Cm.ty / KY + LAT0, R = Math.max(1.2, Math.min(5, Cm.dist * 0.55));
        const dl = R / KX, da = R / KY, out = [];
        for (let x = Math.floor((lon - dl - GX) / TILE); x <= Math.floor((lon + dl - GX) / TILE); x++)
          for (let y = Math.floor((lat - da - GY) / TILE); y <= Math.floor((lat + da - GY) / TILE); y++) {
            const k = x + '_' + y; if (!bt[k]) continue;
            out.push([k, Math.hypot((GX + (x + 0.5) * TILE - lon) * KX, (GY + (y + 0.5) * TILE - lat) * KY)]);
          }
        return out.sort((a, b) => a[1] - b[1]).map((a) => a[0]);
      };
      made.syncTiles = () => {
        const need = made.needTiles();
        made.loading = need.filter((k) => !(made.tiles.get(k) || {}).ready).length;
        need.forEach((k) => {
          if (made.tiles.has(k)) return;
          const rec = { ready: false }; made.tiles.set(k, rec);
          NM.asset(bt[k]).then((a) => { if (!made.alive || made.tiles.get(k) !== rec) return; Object.assign(rec, buildTile(gl, a.bin), { ready: true }); made.dirty = true; })
            .catch(() => { made.tiles.delete(k); made.tileErr = true; });
        });
        if (made.tiles.size > 14) {           // free tiles far from view
          [...made.tiles.keys()].filter((k) => !need.includes(k)).slice(0, made.tiles.size - 14).forEach((k) => {
            const r = made.tiles.get(k); if (r.ready) { gl.deleteBuffer(r.vb); gl.deleteBuffer(r.ib); } made.tiles.delete(k);
          });
        }
        made.visibleTiles = need;
      };

      // ---- per-frame drawing
      const light = d3.hsl(col.bg).l > 0.5;
      const outlineCol = rgba(col.muted, 0.3);
      const cBase = rgba(col.fg, 1), cCool = rgba(light ? '#3d6a99' : '#7fb0e0', 1), cMid = rgba(light ? '#e0a100' : '#f2c14e', 1), cHot = rgba(col.bad, 1);
      const bBase = rgba(d3.interpolateRgb(col.bg, col.fg)(light ? 0.14 : 0.3), 1), bTall = rgba(d3.interpolateRgb(col.bg, col.fg)(light ? 0.45 : 0.55), 1);
      made.legend = { cool: d3.rgb(cCool[0] * 255, cCool[1] * 255, cCool[2] * 255).formatHex(), mid: d3.rgb(cMid[0] * 255, cMid[1] * 255, cMid[2] * 255).formatHex(), hot: col.bad };
      made.frame = () => {
        const Cm = NM.cam, S2 = NM.state, now = performance.now(), dt = Math.min(0.1, (now - made.last) / 1000); made.last = now;
        if (S2.spin && !made.reduce && !made.ptrs.size) { Cm.bearing += 0.0015; made.dirty = true; }
        const st = made.streets;
        const animate = !made.reduce && ((S2.flow && st && st.nFlow) || (S2.routes && sc.flows && sc.flows.length));
        if (!made.dirty && !animate) return;
        made.dirty = false;
        if (!made.reduce) made.clock += dt * Math.max(0.03, Math.min(1.2, Cm.dist * 0.02));
        if (!made.tileTick || now - made.tileTick > 400) { made.tileTick = now; made.syncTiles(); }
        gl.viewport(0, 0, made.W * dpr, made.H * dpr);
        gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        const h = Cm.dist * Math.sin(Cm.pitch), eye = [Cm.tx - h * Math.sin(Cm.bearing), Cm.ty - h * Math.cos(Cm.bearing), Cm.dist * Math.cos(Cm.pitch)];
        const proj = persp(Math.PI / 4, made.W / made.H, Cm.dist * 0.01, Cm.dist * 6 + 80);
        const view = lookAt(eye, [Cm.tx, Cm.ty, 0], [Math.sin(Cm.bearing), Math.cos(Cm.bearing), 0]);
        const mvp = mul(proj, view); made.mvp = mvp; made.eye = eye;
        gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        const L = made.line, Mh = made.mesh, P = made.pt;
        const attr = (loc, size, type, nrm, stride, off) => { gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, size, type, nrm, stride, off); };
        const lines = (b, n, colr) => {
          gl.useProgram(L.p); gl.uniformMatrix4fv(L.loc.m, false, mvp); gl.bindBuffer(gl.ARRAY_BUFFER, b);
          if (colr) { attr(L.loc.p, 3, gl.FLOAT, false, 0, 0); gl.disableVertexAttribArray(L.loc.c); gl.vertexAttrib4f(L.loc.c, ...colr); }
          else { attr(L.loc.p, 3, gl.FLOAT, false, 28, 0); attr(L.loc.c, 4, gl.FLOAT, false, 28, 12); }
          gl.drawArrays(gl.LINES, 0, n); gl.disableVertexAttribArray(L.loc.c);
        };
        const mesh = (o, op) => {
          if (!o || !o.n) return;
          gl.useProgram(Mh.p); gl.uniformMatrix4fv(Mh.loc.m, false, mvp); gl.uniform1f(Mh.loc.o, op == null ? 1 : op); gl.bindBuffer(gl.ARRAY_BUFFER, o.b);
          attr(Mh.loc.p, 3, gl.FLOAT, false, 40, 0); attr(Mh.loc.n, 3, gl.FLOAT, false, 40, 12); attr(Mh.loc.c, 4, gl.FLOAT, false, 40, 24);
          gl.drawArrays(gl.TRIANGLES, 0, o.n);
          gl.disableVertexAttribArray(Mh.loc.n); gl.disableVertexAttribArray(Mh.loc.c);
        };
        gl.disable(gl.DEPTH_TEST);
        lines(sc.outline.b, sc.outline.n, outlineCol);
        if (st) {   // every street
          const T = made.stp; gl.useProgram(T.p); gl.uniformMatrix4fv(T.loc.m, false, mvp);
          gl.uniform4fv(T.loc.base, cBase); gl.uniform4fv(T.loc.cool, cCool); gl.uniform4fv(T.loc.mid, cMid); gl.uniform4fv(T.loc.hot, cHot);
          gl.uniform1f(T.loc.heat, S2.volume && st.qe ? 1 : 0); gl.uniform1f(T.loc.minor, Math.max(0.15, Math.min(1, 8 / Cm.dist)));
          gl.bindBuffer(gl.ARRAY_BUFFER, st.pb); attr(T.loc.p, 2, gl.FLOAT, false, 0, 0);
          gl.bindBuffer(gl.ARRAY_BUFFER, st.bb); attr(T.loc.b, 1, gl.UNSIGNED_BYTE, true, 0, 0);
          if (st.qe) { gl.bindBuffer(gl.ARRAY_BUFFER, st.qb); attr(T.loc.q, 1, gl.UNSIGNED_BYTE, true, 0, 0); } else { gl.disableVertexAttribArray(T.loc.q); gl.vertexAttrib1f(T.loc.q, 0); }
          gl.drawArrays(gl.LINES, 0, st.S * 2);
          gl.disableVertexAttribArray(T.loc.b); gl.disableVertexAttribArray(T.loc.q);
        }
        mesh(sc.route);
        gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
        const showB = S2.buildings && Cm.dist <= BLDG_DIST && made.visibleTiles && made.visibleTiles.length;
        if (showB) {   // buildings
          const B = made.bd; gl.useProgram(B.p); gl.uniformMatrix4fv(B.loc.m, false, mvp); gl.uniform4fv(B.loc.base, bBase); gl.uniform4fv(B.loc.tall, bTall);
          made.visibleTiles.forEach((k) => {
            const r = made.tiles.get(k); if (!r || !r.ready) return;
            gl.bindBuffer(gl.ARRAY_BUFFER, r.vb); attr(B.loc.p, 3, gl.FLOAT, false, 20, 0); attr(B.loc.s, 1, gl.FLOAT, false, 20, 12);
            gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, r.ib); gl.drawElements(gl.TRIANGLES, r.count, gl.UNSIGNED_INT, 0);
          });
          gl.disableVertexAttribArray(B.loc.s);
        }
        mesh(sc.stn);
        const tOp = showB ? Math.min(0.35, (Cm.dist - 3) / 25) : Math.max(0.22, Math.min(1, (Cm.dist - 3) / 14));
        if (tOp > 0.02) { gl.depthMask(false); mesh(sc.tower, tOp); gl.depthMask(true); }
        if (sc.arc.n) lines(sc.arc.b, sc.arc.n, null);
        if (S2.flow && st && st.nFlow) {   // traffic dots on every street
          const F = made.fl; gl.depthMask(false);
          gl.useProgram(F.p); gl.uniformMatrix4fv(F.loc.m, false, mvp); gl.uniform1f(F.loc.clock, made.clock);
          gl.uniform1f(F.loc.k, dpr * Math.max(0.7, Math.min(2.2, 5 / Math.sqrt(Cm.dist)))); gl.uniform4fv(F.loc.cool, cCool); gl.uniform4fv(F.loc.mid, cMid); gl.uniform4fv(F.loc.hot, cHot);
          gl.bindBuffer(gl.ARRAY_BUFFER, st.fb); attr(F.loc.ab, 4, gl.FLOAT, false, 24, 0); attr(F.loc.pq, 2, gl.FLOAT, false, 24, 16);
          gl.drawArrays(gl.POINTS, 0, st.nFlow);
          gl.disableVertexAttribArray(F.loc.ab); gl.disableVertexAttribArray(F.loc.pq); gl.depthMask(true);
        }
        if (S2.routes && sc.flows.length) {   // dots on the 15 busiest routes
          const tsec = made.reduce ? 0 : (now - made.t0) / 1000;
          const data = [];
          sc.flows.forEach((f) => {
            if (f.path.len <= 0) return;
            const speed = 0.9 + f.path.len * 0.06;
            for (let i = 0; i < f.n; i++) {
              const s = ((tsec * speed + i * f.path.len / f.n) % f.path.len + f.path.len) % f.path.len;
              const p = at(f.path, s); data.push(p[0], p[1], p[2] + 0.02, f.col[0], f.col[1], f.col[2], f.col[3], f.size);
            }
          });
          gl.depthMask(false);
          gl.useProgram(P.p); gl.uniformMatrix4fv(P.loc.m, false, mvp); gl.uniform1f(P.loc.k, dpr);
          gl.bindBuffer(gl.ARRAY_BUFFER, sc.ptBuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.DYNAMIC_DRAW);
          attr(P.loc.p, 3, gl.FLOAT, false, 32, 0); attr(P.loc.c, 4, gl.FLOAT, false, 32, 12); attr(P.loc.s, 1, gl.FLOAT, false, 32, 28);
          gl.drawArrays(gl.POINTS, 0, data.length / 8);
          gl.disableVertexAttribArray(P.loc.s); gl.disableVertexAttribArray(P.loc.c); gl.depthMask(true);
        }
        // labels and status on the 2D overlay
        const ctx = made.ov.getContext('2d');
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, made.W, made.H);
        ctx.font = '12px ' + (getComputedStyle(el).fontFamily || 'sans-serif'); ctx.textAlign = 'center';
        if (!showB) {
          (sc.towerList || []).slice().sort((a, b) => b.v - a.v).slice(0, 6).forEach((t) => {
            const p = project(mvp, [t.x, t.y, t.h + 0.15], made.W, made.H); if (!p) return;
            const name = (sc.zoneName.get(t.id) || [])[0] || ''; const w = ctx.measureText(name).width + 10;
            ctx.fillStyle = NM.alpha(light ? 'rgb(255,255,255)' : 'rgb(30,30,30)', 0.8);
            ctx.fillRect(p[0] - w / 2, p[1] - 18, w, 16); ctx.fillStyle = col.fg; ctx.fillText(name, p[0], p[1] - 6);
          });
        }
        const msg = !st ? (made.streetErr ? 'The street network failed to load.' : 'Loading every street…')
          : !S2.buildings ? '' : Cm.dist > BLDG_DIST ? 'Zoom in to see every building in 3D'
            : made.loading ? `Loading buildings… ${made.loading} tile${made.loading > 1 ? 's' : ''} left` : made.tileErr ? 'Some building tiles failed to load.' : '';
        if (made.status.textContent !== msg) { made.status.textContent = msg; made.status.hidden = !msg; }
      };

      // ---- hover: towers first, then the nearest street when zoomed in
      const groundAt = (mx, my) => {
        const Cm = NM.cam, e = made.eye; if (!e) return null;
        const fwd = norm(sub([Cm.tx, Cm.ty, 0], e)), right = norm(cross(fwd, [Math.sin(Cm.bearing), Math.cos(Cm.bearing), 0])), up = cross(right, fwd);
        const th = Math.tan(Math.PI / 8), nx = (mx / made.W * 2 - 1) * th * made.W / made.H, ny = (1 - my / made.H * 2) * th;
        const d = norm([fwd[0] + right[0] * nx + up[0] * ny, fwd[1] + right[1] * nx + up[1] * ny, fwd[2] + right[2] * nx + up[2] * ny]);
        if (d[2] >= -1e-6) return null;
        const t = -e[2] / d[2]; return [e[0] + d[0] * t, e[1] + d[1] * t];
      };
      made.streetAt = (mx, my) => {
        const st = made.streets; if (!st || NM.cam.dist > 9) return null;
        const g = groundAt(mx, my); if (!g) return null;
        const C = st.C, cx = Math.floor(g[0] / C), cy = Math.floor(g[1] / C);
        let best = -1, bd = Math.max(0.008, NM.cam.dist * 0.004);
        for (let i = cx - 1; i <= cx + 1; i++) for (let j = cy - 1; j <= cy + 1; j++) (st.grid.get(i * 100000 + j) || []).forEach((s) => {
          const o = 4 * s, ax = st.seg[o], ay = st.seg[o + 1], vx = st.seg[o + 2] - ax, vy = st.seg[o + 3] - ay, L2 = vx * vx + vy * vy || 1e-12;
          const u = Math.max(0, Math.min(1, ((g[0] - ax) * vx + (g[1] - ay) * vy) / L2)), d = Math.hypot(g[0] - ax - u * vx, g[1] - ay - u * vy);
          if (d < bd) { bd = d; best = s; }
        });
        return best < 0 ? null : st.segE[best];
      };
      made.pick = (ev, click) => {
        if (!made.mvp || !sc.towerList) return;
        const r = made.cv.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
        let best = null, bd = 1e9;
        if (!(S.buildings && NM.cam.dist <= BLDG_DIST)) {
          sc.towerList.forEach((t) => {
            const a = project(made.mvp, [t.x, t.y, 0], made.W, made.H), b = project(made.mvp, [t.x, t.y, t.h], made.W, made.H); if (!a || !b) return;
            const vx = b[0] - a[0], vy = b[1] - a[1], L2 = vx * vx + vy * vy || 1;
            const u = Math.max(0, Math.min(1, ((mx - a[0]) * vx + (my - a[1]) * vy) / L2));
            const d = Math.hypot(mx - a[0] - u * vx, my - a[1] - u * vy);
            const tol = Math.max(5, 0.25 * made.H / (a[2] || 1) * 1.2);
            if (d < tol && d < bd) { bd = d; best = t; }
          });
        }
        if (click) {
          if (best || NM.state.zone != null) { NM.state.zone = best ? best.id : null; made.key = ''; dash.draw('map3d'); dash.draw('zonepanel'); }
          return;
        }
        if (best) {
          const nm = sc.zoneName.get(best.id) || ['Zone ' + best.id, ''];
          const rank = sc.towerList.filter((t) => t.v > best.v).length + 1;
          NM.line(made.tip, [[nm[0], ''], [nm[1] || '', 'nm-muted'], [`${NM.label[S.mode]}: ${NM.comma(best.v)} pickups in ${NM.fmtMonth(S.month)}`, ''], [`Rank ${rank} of ${sc.towerList.length} zones. Click for details`, 'nm-muted']]);
          NM.place(made.tip, el, ev); return;
        }
        const e = made.streetAt(mx, my), st = made.streets;
        if (e == null || !st.qe || !made.flowInfo) { made.tip.hidden = true; return; }
        const q = st.qe[e], v = q ? Math.expm1(q / 255 * Math.log1p(made.flowInfo.vmax)) : 0;
        const round = (x) => { const m = Math.pow(10, Math.max(0, Math.floor(Math.log10(x)) - 1)); return Math.round(x / m) * m; };
        NM.line(made.tip, [[st.names[st.name[e]] || 'Unnamed street', ''], [`${NM.label[S.mode]}, ${made.flowInfo.year}`, 'nm-muted'],
          [v >= 1 ? `About ${NM.comma(round(v))} trips a year, ${NM.comma(round(Math.max(1, v / 365)))} a day` : 'No modelled trips', ''],
          ['Modelled: trips routed on shortest street paths', 'nm-muted']]);
        NM.place(made.tip, el, ev);
      };
      made.hover = (ev) => made.pick(ev, false);
      NM.camDirty = () => { made.dirty = true; };
      NM.map3d = made;
      made.dirty = true;
    },
    unmount: (el, made) => { if (made) { made.alive = false; cancelAnimationFrame(made.raf); } },
  });
})();
