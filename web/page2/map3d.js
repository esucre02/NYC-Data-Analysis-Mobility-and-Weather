// 3D street map (WebGL), neon-grid style: every NYC building in 3D as dark blocks with glowing
// edges (loaded in tiles as you zoom in), every street glowing by modelled traffic, a ground grid,
// and the 15 busiest routes as street ribbons or 3D arcs. Drag to pan, right-drag / Shift-drag to rotate and
// tilt, wheel or pinch to zoom, two-finger twist to rotate.
(function () {
  const NM = window.NM;
  const LNG0 = -73.95, LAT0 = 40.72, KX = 111.32 * Math.cos(LAT0 * Math.PI / 180), KY = 110.54;
  const GX = -74.27, GY = 40.49, TILE = 0.04;              // 1e-5 degree grid used by the binary assets
  const W2 = (lng, lat) => [(lng - LNG0) * KX, (lat - LAT0) * KY];
  const gx = (x) => (GX + x / 1e5 - LNG0) * KX, gy = (y) => (GY + y / 1e5 - LAT0) * KY;
  // default view: Midtown, close enough that the 3D buildings are on screen
  const HOME = { tx: W2(-73.982, 40.752)[0], ty: W2(-73.982, 40.752)[1], dist: 4.2, pitch: 1.0, bearing: 0.5 };
  // each borough opens on its busiest built-up centre, at the same building-level zoom
  const HUBS = { Manhattan: [-73.982, 40.752, 0.5], Brooklyn: [-73.988, 40.693, 0.3], Queens: [-73.942, 40.748, -0.4], Bronx: [-73.918, 40.818, 0.2], 'Staten Island': [-74.078, 40.640, 0.6] };
  const BLDG_DIST = 11;                                       // buildings show below this camera distance (km)
  NM.HOME = HOME;
  // colour-blind safe (Okabe-Ito hues, lifted slightly for the dark map): no pair relies on red versus green
  NM.PULSE_COLORS = { yellow_taxi: '#F0E442', green_taxi: '#1DB88E', uber: '#56B4E9', lyft: '#CC79A7', other_app: '#BBBBBB', citi_bike: '#E8730C' };
  NM.cam = NM.cam || Object.assign({}, HOME);
  const A = () => window.NM_ASSETS || {};

  // ---------- binary assets: our payload sits in the BIN chunk of a minimal .glb ----------
  const cache = new Map();
  NM.asset = (url) => {
    if (!cache.has(url)) {
      cache.set(url, fetch(url).then((r) => {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        // the public demo ships gzip-compressed assets (about half the bytes) and unpacks them here
        return url.endsWith('.gz') ? new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer() : r.arrayBuffer();
      }).then((ab) => {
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
  const VS_ST = 'attribute vec2 p;attribute float b;attribute float q;attribute vec3 cc;uniform mat4 m;uniform vec4 base;uniform vec4 cool;uniform vec4 mid;uniform vec4 hot;uniform float heat;uniform float minor;uniform float time;uniform float pulse;uniform float gain;varying vec4 v;varying vec2 wp;'
    + 'void main(){gl_Position=m*vec4(p,0.0,1.0);wp=p;float a=b*(b<0.25?minor:1.0);'
    + 'if(heat>0.5&&q>0.0){vec3 c=cc*(0.55+0.45*q);float al=max(a*0.8,0.18+0.82*q*q);'
    // heartbeat: a lub-dub pulse whose rate rises with traffic; the busiest streets beat so fast the light is nearly constant
    + 'if(pulse>0.5){float rate=mix(0.45,4.0,q*q*q);float off=fract(sin(dot(floor(p*40.0),vec2(12.9898,78.233)))*43758.5453);float t=fract(time*rate+off);'
    + 'float bt=exp(-pow((t-0.06)/0.035,2.0))+0.65*exp(-pow((t-0.24)/0.04,2.0));float floorL=mix(0.12,0.75,q*q);al*=floorL+(1.0-floorL)*min(1.0,bt)*1.35;c*=0.8+0.5*min(1.0,bt);}'
    + 'v=vec4(c,al*gain);}else{v=vec4(base.rgb,a*gain);}}';
  // buildings: position + baked shade
  const VS_B = 'attribute vec3 p;attribute float s;uniform mat4 m;uniform vec4 base;uniform vec4 tall;varying vec4 v;varying vec2 wp;void main(){gl_Position=m*vec4(p,1.0);wp=p.xy;vec3 c=mix(base.rgb,tall.rgb,clamp(p.z/0.3,0.0,1.0));v=vec4(c*s,1.0);}';
  // glowing building edges: roof outlines and corners, brighter on taller buildings
  const VS_E = 'attribute vec3 p;attribute float g;uniform mat4 m;uniform vec4 col;uniform float fd;varying vec4 v;varying vec2 wp;void main(){gl_Position=m*vec4(p,1.0);wp=p.xy;float f=clamp(1.1*fd/gl_Position.w,0.06,1.0);gl_Position.z-=0.0004*gl_Position.w;v=vec4(col.rgb,col.a*g*f*f*f);}';

  // borough focus: a mask texture over the city dims everything outside the chosen borough
  const FS_MASK = 'precision mediump float;varying vec4 v;varying vec2 wp;uniform sampler2D mk;uniform vec4 mr;uniform float mon;uniform float mlo;void main(){float k=1.0;if(mon>0.5){k=mix(mlo,1.0,texture2D(mk,(wp-mr.xy)/mr.zw).r);}gl_FragColor=vec4(v.rgb*v.a*k,v.a);}';
  const MASK_U = ['mk', 'mr', 'mon', 'mlo'];
  // ---- precipitation: seeds wrap in a world-anchored box around the camera target
  const VS_WX = 'attribute vec4 sd;uniform mat4 m;uniform vec3 ctr;uniform float W;uniform float H;uniform float t;uniform float spd;uniform vec2 wind;uniform float len;uniform float snow;uniform float ps;varying float a;varying float sn;'
    + 'void main(){sn=snow;float sp=spd*(0.75+0.5*fract(sd.x*13.7+sd.y*7.1));float ph=sd.z+t*sp;float z=H*(1.0-fract(ph));float cyc=floor(ph);'
    + 'vec2 off=sd.xy*W+wind*(t*sp*H)+vec2(fract(cyc*0.618),fract(cyc*0.382))*W;'
    + 'if(snow>0.5){off+=vec2(sin(t*1.1+sd.z*37.0),cos(t*0.9+sd.x*29.0))*W*0.006;}'
    + 'vec2 p=ctr.xy+(fract((off-ctr.xy)/W)-0.5)*W;vec3 q=vec3(p,z);q.z+=sd.w*len*(1.0-snow);q.xy-=sd.w*wind*len*(1.0-snow);'
    + 'gl_Position=m*vec4(q,1.0);gl_PointSize=snow>0.5?clamp(ps*(0.55+0.9*sd.w)/gl_Position.w,1.0,7.0):1.0;'
    + 'float fz=z/H;vec2 d=(p-ctr.xy)/(0.5*W);a=smoothstep(0.0,0.06,fz)*smoothstep(1.0,0.8,fz)*(1.0-smoothstep(0.55,1.0,length(d)))*(snow>0.5?1.0:(1.0-0.85*sd.w));}';
  const FS_WX = 'precision mediump float;varying float a;varying float sn;uniform vec4 col;void main(){float k=a*col.a;if(sn>0.5){vec2 d=gl_PointCoord-0.5;float r=dot(d,d);if(r>0.25)discard;k*=smoothstep(0.25,0.02,r);}gl_FragColor=vec4(col.rgb*k,k);}';
  const WX = { 'Light rain': ['rain', 0.3], 'Moderate rain': ['rain', 0.6], 'Heavy rain': ['rain', 1], 'Snowing': ['snow', 1], 'Snow on the ground': ['snow', 0.18] };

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
    let edges = new Float32Array(tot * 16 + 64), ne = 0;
    const pushE = (x1, y1, z1, x2, y2, z2, g) => {
      if (ne + 8 > edges.length) { const b = new Float32Array(edges.length * 2); b.set(edges); edges = b; }
      edges[ne++] = x1; edges[ne++] = y1; edges[ne++] = z1; edges[ne++] = g; edges[ne++] = x2; edges[ne++] = y2; edges[ne++] = z2; edges[ne++] = g;
    };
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
      const glow = 0.35 + 0.65 * Math.min(1, h / 0.12);
      for (let j = 0; j < m; j++) {
        const b = (j + 1) % m;
        pushE(ring[2 * j], ring[2 * j + 1], h, ring[2 * b], ring[2 * b + 1], h, glow);
        if (h > 0.018 && m <= 64) pushE(ring[2 * j], ring[2 * j + 1], 0, ring[2 * j], ring[2 * j + 1], h, glow * 0.3);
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
    const eb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, eb); gl.bufferData(gl.ARRAY_BUFFER, edges.subarray(0, ne), gl.STATIC_DRAW);
    return { vb, ib, count: ni, n, eb, ecount: ne / 4 };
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
      pb: mk(seg), bb: mk(lb), qb: gl.createBuffer(), q: new Uint8Array(S * 2), cb: gl.createBuffer(), c: new Uint8Array(S * 6) };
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
      made.stp = program(gl, VS_ST, FS_MASK, ['p', 'b', 'q', 'cc'], ['m', 'base', 'cool', 'mid', 'hot', 'heat', 'minor', 'time', 'pulse', 'gain', ...MASK_U]);
      made.ed = program(gl, VS_E, FS_MASK, ['p', 'g'], ['m', 'col', 'fd', ...MASK_U]);
      made.bd = program(gl, VS_B, FS_MASK, ['p', 's'], ['m', 'base', 'tall', ...MASK_U]);
      made.wx = program(gl, VS_WX, FS_WX, ['sd'], ['m', 'ctr', 'W', 'H', 't', 'spd', 'wind', 'len', 'snow', 'ps', 'col']);
      (() => {                                // random seeds for rain streaks (pairs) and snowflakes
        const N = 9000, r = new Float32Array(N * 8), f = new Float32Array(N * 4);
        for (let i = 0; i < N; i++) {
          const x = Math.random(), y = Math.random(), z = Math.random();
          r.set([x, y, z, 0, x, y, z, 1], i * 8); f.set([x, y, z, Math.random()], i * 4);
        }
        const mk = (a) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, a, gl.STATIC_DRAW); return b; };
        made.wxRain = mk(r); made.wxSnow = mk(f); made.wxN = N;
      })();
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
          C.dist = Math.max(0.02, Math.min(120, C.dist * d0 / (d1 || d0)));
          C.bearing += an1 - an0;
          C.pitch = Math.max(0, Math.min(1.52, C.pitch - dy * 0.004));
        } else if ((p.b === 2 || p.sh) !== (NM.state.drag !== 'move')) {   // rotate: plain drag by default, right/Shift-drag pans
          C.bearing -= dx * 0.006; C.pitch = Math.max(0, Math.min(1.52, C.pitch + dy * 0.005));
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
      cv.addEventListener('wheel', (ev) => { ev.preventDefault(); C.dist = Math.max(0.02, Math.min(120, C.dist * Math.exp(ev.deltaY * 0.0012))); made.dirty = true; }, { passive: false });
      if (window.ResizeObserver) { made.ro = new ResizeObserver(() => { if (made.alive && (el.clientWidth !== made.W || (el.clientHeight >= 200 && el.clientHeight !== made.H))) dash.draw('map3d'); }); made.ro.observe(el); }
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
      const W = el.clientWidth, H = el.clientHeight >= 200 ? el.clientHeight : Math.max(480, Math.min(820, Math.round(W * 0.8))), dpr = Math.min(2, window.devicePixelRatio || 1);
      if (made.W !== W || made.H !== H) {
        made.W = W; made.H = H;
        [made.cv, made.ov].forEach((c) => { c.width = W * dpr; c.height = H * dpr; c.style.width = W + 'px'; c.style.height = H + 'px'; });
      }
      if (!made.homed) {   // first frame: shift the default view so Midtown sits beside the menu, not under it
        made.homed = true; const side = el.parentNode && el.parentNode.querySelector('.nm-side');
        const pw = side && W > 760 ? side.offsetWidth + 28 : 0, C0 = NM.cam;
        if (pw && C0.tx === HOME.tx && C0.ty === HOME.ty) { const off = pw / 2 * (2 * C0.dist * Math.tan(Math.PI / 8) / H); C0.tx -= Math.cos(C0.bearing) * off; C0.ty += Math.sin(C0.bearing) * off; }
      }
      const col = { fg: NM.css(el, 'var(--color-fg)'), bg: NM.css(el, 'var(--color-bg)'), muted: NM.css(el, 'var(--color-fg-muted)'), bad: NM.css(el, 'var(--color-bad)'),
        warn: NM.css(el, 'var(--color-warn)'), mode: NM.css(el, S.mode === 'all_car' ? dash.colors[0] : NM.color(S.mode)) };
      const buf = (arr) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW); return b; };
      const drop = (b) => { if (b) gl.deleteBuffer(b); };

      if (!sc.centre) {
        const seg = [];
        sc.centre = new Map(); sc.zoneName = new Map(); sc.boro = new Map();
        ds.zones.data.features.forEach((f) => {
          const id = f.properties.id;
          const polys = f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
          polys.forEach((poly) => poly.forEach((ring) => { for (let i = 0; i < ring.length - 1; i++) { const a = W2(...ring[i]), b = W2(...ring[i + 1]); seg.push(a[0], a[1], 0.001, b[0], b[1], 0.001); } }));
          if (!sc.centre.has(id)) { const c = d3.geoCentroid(f); sc.centre.set(id, W2(c[0], c[1])); sc.zoneName.set(id, [f.properties.zone, f.properties.borough]); }
          const bn = f.properties.borough; if (!sc.boro.has(bn)) sc.boro.set(bn, { ids: new Set(), feats: [] }); sc.boro.get(bn).ids.add(id); sc.boro.get(bn).feats.push(f);
        });
        sc.outline = { b: buf(new Float32Array(seg)), n: seg.length / 3 };
        sc.features = ds.zones.data.features;
        NM.boroZones = (b) => (sc.boro.get(b) || {}).ids || null;
        const gmin = W2(-74.3, 40.47), gmax = W2(-73.68, 40.94), gs = [], gm = [], step = 0.5;
        for (let x = Math.floor(gmin[0] / step) * step; x <= gmax[0]; x += step) ((Math.round(x / step) % 5) ? gs : gm).push(x, gmin[1], 0, x, gmax[1], 0);
        for (let y = Math.floor(gmin[1] / step) * step; y <= gmax[1]; y += step) ((Math.round(y / step) % 5) ? gs : gm).push(gmin[0], y, 0, gmax[0], y, 0);
        sc.grid = { b: buf(new Float32Array(gs)), n: gs.length / 3 }; sc.gridMajor = { b: buf(new Float32Array(gm)), n: gm.length / 3 };
        sc.stationXY = new Map();
        ds.stations_year.data.forEach((r) => { if (!sc.stationXY.has(r.station_name)) sc.stationXY.set(r.station_name, W2(+r.lng, +r.lat)); });
      }


      // ---- borough focus: a mask texture (dims everything outside) and the borough's glowing perimeter
      if (made.boroKey !== (S.borough || '')) {
        made.boroKey = S.borough || '';
        drop(sc.boroLine && sc.boroLine.b); sc.boroLine = null; made.mask = null;
        const B = S.borough && sc.boro.get(S.borough);
        if (B) {
          const g0 = W2(-74.3, 40.47), g1 = W2(-73.68, 40.94), N = 1024, sx = N / (g1[0] - g0[0]), sy = N / (g1[1] - g0[1]);
          const c2 = document.createElement('canvas'); c2.width = c2.height = N; const x2 = c2.getContext('2d');
          x2.fillStyle = '#000'; x2.fillRect(0, 0, N, N); x2.fillStyle = '#fff'; x2.filter = 'blur(1.5px)';
          const cnt = new Map(), segs = [], kp = (q) => q[0].toFixed(6) + ',' + q[1].toFixed(6);
          B.feats.forEach((f) => {
            const polys = f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
            polys.forEach((poly) => {
              x2.beginPath();
              poly.forEach((ring) => ring.forEach((pt, i) => { const w = W2(pt[0], pt[1]), X = (w[0] - g0[0]) * sx, Y = (w[1] - g0[1]) * sy; if (i) x2.lineTo(X, Y); else x2.moveTo(X, Y); }));
              x2.fill('evenodd');
              poly.forEach((ring) => { for (let i = 0; i < ring.length - 1; i++) { const a = kp(ring[i]), b = kp(ring[i + 1]), k = a < b ? a + '|' + b : b + '|' + a; cnt.set(k, (cnt.get(k) || 0) + 1); segs.push([k, ring[i], ring[i + 1]]); } });
            });
          });
          const out = [];
          segs.forEach(([k, a, b]) => { if (cnt.get(k) === 1) { const A1 = W2(a[0], a[1]), B1 = W2(b[0], b[1]); out.push(A1[0], A1[1], 0.0025, B1[0], B1[1], 0.0025); } });
          sc.boroLine = { b: buf(new Float32Array(out)), n: out.length / 3 };
          if (!made.maskTex) made.maskTex = gl.createTexture();
          gl.bindTexture(gl.TEXTURE_2D, made.maskTex); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.LUMINANCE, gl.LUMINANCE, gl.UNSIGNED_BYTE, c2);
          [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]].forEach(([a, b]) => gl.texParameteri(gl.TEXTURE_2D, a, b));
          made.mask = [g0[0], g0[1], g1[0] - g0[0], g1[1] - g0[1]];
        }
        made.dirty = true;
      }
      // fly the camera so the chosen borough fills the part of the map beside the menu
      NM.flyBorough = (b) => {
        const B = b && sc.boro.get(b);
        if (!B) b = 'Manhattan';
        const hb = HUBS[b] || [-73.982, 40.752, 0.5], c0 = W2(hb[0], hb[1]);
        const Wd = made.W || 800, Hd = made.H || 600, side = document.querySelector('.nm-stage:not(.nm-closed) .nm-side');
        const pw = side && Wd > 760 ? side.offsetWidth + 28 : 0, th = Math.tan(Math.PI / 8);
        const bearing = hb[2], pitch = 1.0, dist = 4.2, cb = Math.cos(bearing), sb = Math.sin(bearing), cx = c0[0], cy = c0[1];
        const off = pw / 2 * (2 * dist * th / Hd);
        NM.camTo({ tx: cx - cb * off, ty: cy + sb * off, dist, pitch, bearing });
      };

      // ---- traffic on every street. Each selected mode has its own colour, and a street's colour blends the selected
      // modes by how busy the street is for each. A scenario (weather, temperature, hour of day) scales each mode's
      // modelled trips by its measured effect; "compare" colours each street by its change against another year.
      const FL = A().flow || {}, PC = NM.PULSE_COLORS;
      const pm = (S.pulseModes || Object.keys(PC)).filter((m) => FL[m] && FL[m][year]);
      const cy = S.compare && String(S.compare) !== year ? String(S.compare) : null;
      const pmB = cy ? (S.pulseModes || Object.keys(PC)).filter((m) => FL[m] && FL[m][cy]) : [];
      const hourOn = !cy && S.hour != null && S.hour !== '';
      made.flowInfo = pm.length || pmB.length ? { year, modes: pm, cmp: cy, cmpModes: pmB } : null;
      // per mode and year: traffic bytes, value table and the mode's own length-weighted rank of each byte
      const modeYear = (m, y) => {
        const k = m + '|' + y; made.myCache = made.myCache || new Map();
        if (!made.myCache.has(k)) made.myCache.set(k, NM.asset(FL[m][y].u).then((a) => {
          const st = made.streets, qe = new Uint8Array(a.bin), vmax = FL[m][y].vmax;
          const vl = new Float64Array(256); for (let i = 1; i < 256; i++) vl[i] = Math.expm1(i / 255 * Math.log1p(vmax));
          const hist = new Float64Array(256); for (let x = 0; x < st.S; x++) hist[qe[st.segE[x]]] += st.segLen[x];
          hist[0] = 0; const rk = new Float32Array(256); let cum = 0; const T = hist.reduce((p, c) => p + c, 0) || 1;
          for (let i = 1; i < 256; i++) { cum += hist[i]; rk[i] = Math.max(0.02, (cum - hist[i] / 2) / T); }
          return { mode: m, year: y, qe, vmax, vl, rk };
        }));
        return made.myCache.get(k);
      };
      const extra = (name) => { const u = A()[name]; if (!u) return Promise.resolve(null); made.exCache = made.exCache || {}; return (made.exCache[name] = made.exCache[name] || NM.asset(u).catch(() => null)); };
      const eff = dash.data('effects');
      const wkey = [S.weather || '', S.temp || '', eff.status].join(',');
      const fk = [pm.join(','), year, cy || '', pmB.join(','), wkey, hourOn ? S.hour : '', !!made.streets].join('|');
      if (made.streets && (pm.length || pmB.length) && fk !== made.flowKey) {
        made.flowKey = fk;
        const want = fk;
        Promise.all([Promise.all(pm.map((m) => modeYear(m, year))), Promise.all(pmB.map((m) => modeYear(m, cy))),
          hourOn ? extra('ez') : null, hourOn ? extra('hod') : null]).then(([per, perB, ezA, hodA]) => {
          if (made.flowKey !== want || !made.alive) return;
          const st = made.streets, q = st.q, cbuf = st.c, E = st.E;
          // measured weather effect per mode: this year's model if there is one, else all years pooled
          const rows = eff.status === 'ok' ? eff.data : [];
          const pctOf = (m, term) => { if (!term) return 0; const r = rows.find((x) => x.series === m && String(x.year) === year && x.term === term) || rows.find((x) => x.series === m && String(x.year) === '0' && x.term === term); return r ? +r.pct : 0; };
          const wf = {}; pm.forEach((m) => { wf[m] = (1 + pctOf(m, S.weather) / 100) * (1 + pctOf(m, S.temp) / 100); });
          // hour of day: each street takes its zone's share of the day's trips in that hour (x24, so 1 = an average hour)
          let ez = null; const hz = {};
          if (hourOn && ezA && hodA) {
            ez = new Uint16Array(ezA.bin, 0, E); const H = new Uint8Array(hodA.bin), ms = hodA.json.extras.modes, ys = hodA.json.extras.years, h = +S.hour;
            pm.forEach((m) => {
              const mi = ms.indexOf(m), yi = ys.indexOf(+year), z = new Float32Array(264);
              if (mi < 0 || yi < 0) { z.fill(1); hz[m] = z; return; }
              const base = (mi * ys.length + yi) * 264 * 24, city = H[base + h] / 64 || 1;
              for (let k = 0; k < 264; k++) { let s = 0; for (let j = 0; j < 24; j++) s += H[base + k * 24 + j]; z[k] = s ? H[base + k * 24 + h] / 64 : city; }
              hz[m] = z;
            });
          }
          made.scen = { wf, hz: ez ? hz : null, ez, hour: ez ? +S.hour : null, weather: S.weather || '', temp: S.temp || '' };
          // baseline busyness (no scenario) fixes the brightness scale, so a quieter hour or a rainy day reads dimmer
          const baseTot = (list) => { const t = new Float64Array(E); list.forEach((p) => { for (let e = 0; e < E; e++) { const k = p.qe[e]; if (k) t[e] += p.vl[k]; } }); return t; };
          const totA = baseTot(per), totB = cy ? baseTot(perB) : null;
          let vmx = 0; for (let e = 0; e < E; e++) { if (totA[e] > vmx) vmx = totA[e]; if (totB && totB[e] > vmx) vmx = totB[e]; }
          const L = Math.log1p(vmx || 1), qOf = (v) => (v > 0 ? Math.min(255, Math.max(1, Math.round(255 * Math.log1p(v) / L))) : 0);
          const qb = new Uint8Array(E); for (let e = 0; e < E; e++) qb[e] = qOf(totB ? Math.max(totA[e], totB[e]) : totA[e]);
          const hist = new Float64Array(256); for (let x = 0; x < st.S; x++) hist[qb[st.segE[x]]] += st.segLen[x];
          hist[0] = 0; const rank = new Uint8Array(256); let cum = 0; const T = hist.reduce((p, c) => p + c, 0) || 1;
          for (let k = 1; k < 256; k++) { cum += hist[k]; rank[k] = Math.max(1, Math.round(255 * (cum - hist[k] / 2) / T)); }
          const qt = new Uint8Array(E), cr = new Float32Array(E), cg = new Float32Array(E), cbl = new Float32Array(E), ws = new Float32Array(E);
          if (cy) {
            // change against the compare year: blue where traffic grew, orange where it fell, white where steady (colour-blind safe)
            const up = d3.rgb('#4FA8FF'), dn = d3.rgb('#FFA41B');
            for (let e = 0; e < E; e++) {
              qt[e] = qb[e]; if (!qb[e]) continue;
              const c = Math.log2((totA[e] + 50) / (totB[e] + 50)), s = Math.min(1, Math.abs(c) / 0.8), t = c >= 0 ? up : dn;
              cr[e] = 255 + (t.r - 255) * s; cg[e] = 255 + (t.g - 255) * s; cbl[e] = 255 + (t.b - 255) * s; ws[e] = 1;
            }
            made.cmpTot = { a: totA, b: totB };
          } else {
            made.cmpTot = null;
            const tot = new Float64Array(E);
            per.forEach((p) => {
              const col = d3.rgb(PC[p.mode]), f = wf[p.mode], z = ez && hz[p.mode];
              for (let e = 0; e < E; e++) {
                const k = p.qe[e]; if (!k) continue;
                const g = f * (z ? z[ez[e]] : 1), w = p.rk[k] * p.rk[k] * p.rk[k] * g;
                tot[e] += p.vl[k] * g; cr[e] += w * col.r; cg[e] += w * col.g; cbl[e] += w * col.b; ws[e] += w;
              }
            });
            for (let e = 0; e < E; e++) qt[e] = rank[qOf(tot[e])];
          }
          for (let x = 0; x < st.S; x++) {
            const e = st.segE[x], w = ws[e] || 1;
            q[2 * x] = q[2 * x + 1] = cy ? rank[qt[e]] : qt[e];
            const r = cr[e] / w, g = cg[e] / w, bb = cbl[e] / w, mx = Math.max(r, g, bb, 1), k = 255 / mx;   // keep blends bright
            for (let j = 0; j < 2; j++) { cbuf[6 * x + 3 * j] = r * k; cbuf[6 * x + 3 * j + 1] = g * k; cbuf[6 * x + 3 * j + 2] = bb * k; }
          }
          gl.bindBuffer(gl.ARRAY_BUFFER, st.qb); gl.bufferData(gl.ARRAY_BUFFER, q, gl.DYNAMIC_DRAW);
          gl.bindBuffer(gl.ARRAY_BUFFER, st.cb); gl.bufferData(gl.ARRAY_BUFFER, cbuf, gl.DYNAMIC_DRAW);
          st.qe = cy ? qb : qt; st.per = per; st.perB = cy ? perB : null; made.dirty = true; dash.draw('maplegend');
        }).catch(() => { made.flowErr = true; made.dirty = true; });
      } else if (made.streets && !pm.length && !pmB.length && made.flowKey !== fk) { made.flowKey = fk; made.streets.qe = null; made.streets.per = null; made.dirty = true; }

      // ---- selected zone, stations, top routes
      const key = [S.mode, S.month, S.routes, S.zone, S.routeStyle, S.stations, S.hi, W, S.borough, NM.rbLoaded ? NM.rbLoaded(S.borough) : ''].join('|');
      if (key !== made.key) {
        made.key = key; made.tip.hidden = true;
        const vals = NM.zoneVals(ds.zone_month.data, S.mode, S.month);
        const vmax = d3.max(vals) || 1;
        sc.vals = vals; sc.vmax = vmax; sc.valList = Object.values(vals).filter((v) => v > 0);
        const zs = [];
        if (S.zone != null) (sc.features || []).filter((f) => f.properties.id === S.zone).forEach((f) => {
          const polys = f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
          polys.forEach((poly) => poly.forEach((ring) => { for (let i = 0; i < ring.length - 1; i++) { const a = W2(...ring[i]), b = W2(...ring[i + 1]); zs.push(a[0], a[1], 0.002, b[0], b[1], 0.002); } }));
        });
        drop(sc.sel && sc.sel.b); sc.sel = { b: buf(new Float32Array(zs)), n: zs.length / 3 };
        const sv = [];
        if (S.stations && S.mode === 'citi_bike') {
          const rows = ds.stations_year.data.filter((r) => String(r.year) === year);
          const smax = d3.max(rows, (r) => +r.trips) || 1, c = [0.1, 0.9, 1, 1];
          rows.forEach((r) => { const xy = W2(+r.lng, +r.lat); box(sv, xy[0], xy[1], 0.022, 0.006 + 0.09 * Math.sqrt(+r.trips / smax), c); });
        }
        drop(sc.stn && sc.stn.b); sc.stn = { b: buf(new Float32Array(sv)), n: sv.length / 10 };

        const routeKey = S.mode === 'citi_bike' ? 'citi_bike_station' : S.mode;
        const top = S.routes ? NM.topRoutes(S.mode, S.month) : [];
        const rmax = (top[0] && top[0][3]) || 1;
        const rv = [], arcs = [];
        top.forEach((r) => {
          const hi = S.hi === r[0], share = r[3] / rmax;
          const from = S.mode === 'citi_bike' ? sc.stationXY.get(r[1]) : sc.centre.get(r[1]);
          const to = S.mode === 'citi_bike' ? sc.stationXY.get(r[2]) : sc.centre.get(r[2]);
          if (S.routeStyle === 'arcs' && from && to) {
            const d = Math.hypot(to[0] - from[0], to[1] - from[1]), pts = [];
            for (let i = 0; i <= 48; i++) { const t = i / 48; pts.push([from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t, (0.25 + 0.35 * d) * 4 * t * (1 - t)]); }
            const c = hi ? [1, 1, 1, 1] : [0.93, 0.96, 1, 0.35 + 0.5 * share];   // white: stays distinct from every mode colour
            for (let i = 0; i < pts.length - 1; i++) arcs.push(...pts[i], ...c, ...pts[i + 1], ...c);
          } else {
            (NM.routeGeo(r[0]) || []).forEach((fl) => {
              let pts = NM.decode(fl).map((p) => W2(p[0], p[1]));
              if (from) { const a = pts[0], b = pts[pts.length - 1]; if (Math.hypot(a[0] - from[0], a[1] - from[1]) > Math.hypot(b[0] - from[0], b[1] - from[1])) pts = pts.reverse(); }
              ribbon(rv, pts, (hi ? 0.05 : 0.018 + 0.03 * share) * (S.mode === 'citi_bike' ? 1.3 : 1), 0.0015, hi ? [1, 1, 1, 1] : [0.93, 0.96, 1, 0.4 + 0.45 * share]);
            });
          }
        });
        drop(sc.route && sc.route.b); sc.route = { b: buf(new Float32Array(rv)), n: rv.length / 10 };
        drop(sc.arc && sc.arc.b); sc.arc = { b: buf(new Float32Array(arcs)), n: arcs.length / 7 };
        made.dirty = true;
      }

      // ---- search: every taxi zone, and every named street split by borough
      const BORO = ['Manhattan', 'Brooklyn', 'Queens', 'Bronx', 'Staten Island', 'EWR'];
      NM.searchIndex = () => {
        if (made.sIndex) return made.sIndex;
        made.sIndex = (made.streets ? extra('ez') : Promise.resolve(null)).then((ezA) => {
          const out = [];
          (sc.features || []).forEach((f) => { const id = f.properties.id, c = sc.centre.get(id); if (c && !out.some((o) => o.kind === 'zone' && o.id === id)) out.push({ kind: 'zone', id, label: f.properties.zone, sub: f.properties.borough, x: c[0], y: c[1] }); });
          const st = made.streets; if (!st || !ezA) return out;
          const ez = new Uint16Array(ezA.bin, 0, st.E), zb = new Map(); (sc.features || []).forEach((f) => zb.set(f.properties.id, Math.max(0, BORO.indexOf(f.properties.borough))));
          const acc = new Map();
          for (let x = 0; x < st.S; x++) {
            const e = st.segE[x], n = st.name[e]; if (!n || !zb.has(ez[e]) || zb.get(ez[e]) > 4) continue;   // NYC streets only
            const b = zb.get(ez[e]), k = n * 8 + b, o = 4 * x, l = st.segLen[x];
            let a = acc.get(k); if (!a) acc.set(k, a = { n, b, len: 0, sx: 0, sy: 0 });
            a.len += l; a.sx += (st.seg[o] + st.seg[o + 2]) / 2 * l; a.sy += (st.seg[o + 1] + st.seg[o + 3]) / 2 * l;
          }
          acc.forEach((a) => { if (a.len > 0.05) out.push({ kind: 'street', n: a.n, b: a.b, label: st.names[a.n], sub: BORO[a.b], len: a.len, x: a.sx / a.len, y: a.sy / a.len }); });
          made.ezArr = ez; made.zBoro = zb;
          return out;
        });
        return made.sIndex;
      };
      NM.goSearch = (it) => {
        if (!it) return;
        if (it.kind === 'zone') { S.found = null; S.zone = it.id; NM.camTo({ tx: it.x, ty: it.y, dist: 1.8, pitch: 1.05 }); made.key = ''; dash.draw('map3d'); dash.draw('zonepanel'); return; }
        S.found = { n: it.n, b: it.b, label: it.label, sub: it.sub };
        // land on the part of the street nearest its middle, looking along it
        const st = made.streets; let best = -1, bd = 1e9;
        for (let x = 0; x < st.S; x++) { const e = st.segE[x]; if (st.name[e] !== it.n || made.zBoro.get(made.ezArr[e]) !== it.b) continue; const o = 4 * x, d = Math.hypot((st.seg[o] + st.seg[o + 2]) / 2 - it.x, (st.seg[o + 1] + st.seg[o + 3]) / 2 - it.y); if (d < bd) { bd = d; best = x; } }
        if (best < 0) return;
        const o = 4 * best, vx = st.seg[o + 2] - st.seg[o], vy = st.seg[o + 3] - st.seg[o + 1];
        let br = Math.atan2(vx, vy); const Cm = NM.cam, tau = 2 * Math.PI; if (Math.cos(br - Cm.bearing) < 0) br += Math.PI;
        br = Cm.bearing + ((((br - Cm.bearing) % tau) + tau + Math.PI) % tau - Math.PI);
        NM.camTo({ tx: (st.seg[o] + st.seg[o + 2]) / 2, ty: (st.seg[o + 1] + st.seg[o + 3]) / 2, dist: 1.2, pitch: 1.12, bearing: br });
        made.foundKey = ''; dash.draw('map3d');
      };
      const fkey = S.found && made.streets && made.ezArr ? S.found.n + ':' + S.found.b : '';
      if (fkey !== (made.foundKey || '')) {
        made.foundKey = fkey; drop(sc.found && sc.found.b); sc.found = null;
        if (fkey) {
          const st = made.streets, out = [];
          for (let x = 0; x < st.S; x++) { const e = st.segE[x]; if (st.name[e] !== S.found.n || made.zBoro.get(made.ezArr[e]) !== S.found.b) continue; const o = 4 * x; ribbon(out, [[st.seg[o], st.seg[o + 1]], [st.seg[o + 2], st.seg[o + 3]]], 0.022, 0.002, [1, 0.55, 0.12, 0.9]); }
          sc.found = { b: buf(new Float32Array(out)), n: out.length / 10 };
        }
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
            const r = made.tiles.get(k); if (r.ready) { gl.deleteBuffer(r.vb); gl.deleteBuffer(r.ib); gl.deleteBuffer(r.eb); } made.tiles.delete(k);
          });
        }
        made.visibleTiles = need;
      };

      // ---- per-frame drawing
      const NEON = { bg: '#03060c', cyan: '#19e6ff', dim: '#0b5f7a', orange: '#ff8a1f', hot: '#ff3b2f', block: '#060b14', top: '#0d2236' };
      const boroCol = rgba(NEON.cyan, 1), outlineCol = rgba(NEON.cyan, 0.22), selCol = rgba(NEON.orange, 1), gridCol = rgba(NEON.cyan, 0.07), gridMajorCol = rgba(NEON.cyan, 0.16);
      const cBase = rgba(NEON.cyan, 1), cCool = rgba(NEON.dim, 1), cMid = rgba(NEON.cyan, 1), cHot = rgba(NEON.orange, 1);
      const bBase = rgba(NEON.block, 1), bTall = rgba(NEON.top, 1), eCol = rgba(NEON.cyan, 0.75);
      made.legend = { cool: NEON.dim, mid: NEON.cyan, hot: NEON.orange, bg: NEON.bg };
      made.frame = () => {
        const Cm = NM.cam, S2 = NM.state, now = performance.now(), dt = Math.min(0.1, (now - made.last) / 1000); made.last = now;
        if (S2.spin && !made.reduce && !made.ptrs.size) { Cm.bearing += 0.0015; made.dirty = true; }
        const st = made.streets;
        const beating = !made.reduce && S2.volume && S2.pulse !== false && st && st.qe;
        const wx = !made.reduce && WX[S2.weather];
        if (!made.dirty && !beating && !wx) { if (!made.tileTick || now - made.tileTick > 400) { made.tileTick = now; made.syncTiles(); } return; }
        made.dirty = false;
        if (!made.tileTick || now - made.tileTick > 400) { made.tileTick = now; made.syncTiles(); }
        gl.viewport(0, 0, made.W * dpr, made.H * dpr);
        gl.clearColor(0.012, 0.024, 0.047, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        const h = Cm.dist * Math.sin(Cm.pitch), eye = [Cm.tx - h * Math.sin(Cm.bearing), Cm.ty - h * Math.cos(Cm.bearing), Cm.dist * Math.cos(Cm.pitch)];
        const proj = persp(Math.PI / 4, made.W / made.H, Math.max(0.0005, Cm.dist * 0.01), Cm.dist * 6 + 80 + (Cm.pitch > 1.2 ? 20 : 0));
        const view = lookAt(eye, [Cm.tx, Cm.ty, 0], [Math.sin(Cm.bearing), Math.cos(Cm.bearing), 0]);
        const mvp = mul(proj, view); made.mvp = mvp; made.eye = eye;
        gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        const L = made.line, Mh = made.mesh, P = made.pt;
        const maskU = (Pg, lo) => { const on = !!made.mask; gl.uniform1f(Pg.loc.mon, on ? 1 : 0); if (on) { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, made.maskTex); gl.uniform1i(Pg.loc.mk, 0); gl.uniform4fv(Pg.loc.mr, made.mask); gl.uniform1f(Pg.loc.mlo, lo); } };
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
        gl.blendFunc(gl.ONE, gl.ONE);   // additive: overlapping light glows
        lines(sc.grid.b, sc.grid.n, gridCol); lines(sc.gridMajor.b, sc.gridMajor.n, gridMajorCol);
        lines(sc.outline.b, sc.outline.n, outlineCol);
        if (sc.boroLine && sc.boroLine.n) lines(sc.boroLine.b, sc.boroLine.n, boroCol);
        if (sc.sel && sc.sel.n) lines(sc.sel.b, sc.sel.n, selCol);
        if (st) {   // every street
          const T = made.stp; gl.useProgram(T.p); gl.uniformMatrix4fv(T.loc.m, false, mvp); maskU(T, 0.1);
          gl.uniform4fv(T.loc.base, cBase); gl.uniform4fv(T.loc.cool, cCool); gl.uniform4fv(T.loc.mid, cMid); gl.uniform4fv(T.loc.hot, cHot);
          gl.uniform1f(T.loc.heat, S2.volume && st.qe ? 1 : 0); gl.uniform1f(T.loc.time, (now - made.t0) / 1000 % 1000); gl.uniform1f(T.loc.pulse, beating ? 1 : 0); gl.uniform1f(T.loc.gain, 1); gl.uniform1f(T.loc.minor, Math.max(0.15, Math.min(1, 8 / Cm.dist)));
          gl.bindBuffer(gl.ARRAY_BUFFER, st.pb); attr(T.loc.p, 2, gl.FLOAT, false, 0, 0);
          gl.bindBuffer(gl.ARRAY_BUFFER, st.bb); attr(T.loc.b, 1, gl.UNSIGNED_BYTE, true, 0, 0);
          if (st.qe) { gl.bindBuffer(gl.ARRAY_BUFFER, st.qb); attr(T.loc.q, 1, gl.UNSIGNED_BYTE, true, 0, 0); gl.bindBuffer(gl.ARRAY_BUFFER, st.cb); attr(T.loc.cc, 3, gl.UNSIGNED_BYTE, true, 0, 0); } else { gl.disableVertexAttribArray(T.loc.q); gl.vertexAttrib1f(T.loc.q, 0); gl.disableVertexAttribArray(T.loc.cc); gl.vertexAttrib3f(T.loc.cc, 0.1, 0.9, 1); }
          gl.drawArrays(gl.LINES, 0, st.S * 2);
          gl.disableVertexAttribArray(T.loc.b); gl.disableVertexAttribArray(T.loc.q); gl.disableVertexAttribArray(T.loc.cc);
        }
        if (st && Cm.dist < 1.5) {   // close up: streets become wide lanes of light around the camera
          const nb = made.near;
          if (!nb || Math.hypot(nb.x - Cm.tx, nb.y - Cm.ty) > 0.35 || nb.qe !== st.qe) made.buildNear(Cm.tx, Cm.ty);
          const T = made.stp, n2 = made.near;
          if (n2 && n2.n) {
            gl.useProgram(T.p); gl.uniformMatrix4fv(T.loc.m, false, mvp); maskU(T, 0.1); gl.uniform1f(T.loc.minor, 1); gl.uniform1f(T.loc.gain, 0.3);
            gl.bindBuffer(gl.ARRAY_BUFFER, n2.b); attr(T.loc.p, 2, gl.FLOAT, false, 28, 0); attr(T.loc.b, 1, gl.FLOAT, false, 28, 8); attr(T.loc.q, 1, gl.FLOAT, false, 28, 12); attr(T.loc.cc, 3, gl.FLOAT, false, 28, 16);
            gl.drawArrays(gl.TRIANGLES, 0, n2.n);
            gl.disableVertexAttribArray(T.loc.b); gl.disableVertexAttribArray(T.loc.q); gl.disableVertexAttribArray(T.loc.cc);
          }
        }
        mesh(sc.route);
        if (sc.found && sc.found.n) mesh(sc.found);
        gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
        const showB = S2.buildings && Cm.dist <= BLDG_DIST && made.visibleTiles && made.visibleTiles.length;
        if (showB) {   // buildings
          const B = made.bd; gl.useProgram(B.p); gl.uniformMatrix4fv(B.loc.m, false, mvp); gl.uniform4fv(B.loc.base, bBase); gl.uniform4fv(B.loc.tall, bTall); maskU(B, 0.35);
          made.visibleTiles.forEach((k) => {
            const r = made.tiles.get(k); if (!r || !r.ready) return;
            gl.bindBuffer(gl.ARRAY_BUFFER, r.vb); attr(B.loc.p, 3, gl.FLOAT, false, 20, 0); attr(B.loc.s, 1, gl.FLOAT, false, 20, 12);
            gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, r.ib); gl.drawElements(gl.TRIANGLES, r.count, gl.UNSIGNED_INT, 0);
          });
          gl.disableVertexAttribArray(B.loc.s);
          const E = made.ed; gl.useProgram(E.p); gl.uniformMatrix4fv(E.loc.m, false, mvp); gl.uniform4fv(E.loc.col, eCol); gl.uniform1f(E.loc.fd, Math.max(Cm.dist, 0.7)); maskU(E, 0.08);
          gl.depthMask(false); gl.blendFunc(gl.ONE, gl.ONE);
          made.visibleTiles.forEach((k) => {
            const r = made.tiles.get(k); if (!r || !r.ready || !r.ecount) return;
            gl.bindBuffer(gl.ARRAY_BUFFER, r.eb); attr(E.loc.p, 3, gl.FLOAT, false, 16, 0); attr(E.loc.g, 1, gl.FLOAT, false, 16, 12);
            gl.drawArrays(gl.LINES, 0, r.ecount);
          });
          gl.disableVertexAttribArray(E.loc.g); gl.depthMask(true); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        }
        mesh(sc.stn);
        if (sc.arc.n) { gl.blendFunc(gl.ONE, gl.ONE); lines(sc.arc.b, sc.arc.n, null); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); }
        if (wx) {                               // rain streaks or snowflakes, hidden behind buildings
          const Wp = made.wx, snow = wx[0] === 'snow', amt = wx[1], Wd = Math.max(0.25, Cm.dist * 1.7), Hd = Math.max(0.12, Cm.dist * 0.75);
          const tt = ((now - made.t0) / 1000) % 1000;
          gl.useProgram(Wp.p); gl.uniformMatrix4fv(Wp.loc.m, false, mvp);
          gl.uniform3f(Wp.loc.ctr, Cm.tx, Cm.ty, 0); gl.uniform1f(Wp.loc.W, Wd); gl.uniform1f(Wp.loc.H, Hd); gl.uniform1f(Wp.loc.t, tt);
          gl.uniform1f(Wp.loc.spd, snow ? 0.09 : 1.5 + 0.5 * amt); gl.uniform2f(Wp.loc.wind, snow ? 0.15 : 0.08, snow ? 0.05 : 0.03);
          gl.uniform1f(Wp.loc.len, Hd * (0.05 + 0.05 * amt)); gl.uniform1f(Wp.loc.snow, snow ? 1 : 0);
          gl.uniform1f(Wp.loc.ps, Cm.dist * 0.004 * made.H * dpr / (2 * Math.tan(Math.PI / 8)));
          gl.uniform4fv(Wp.loc.col, snow ? [0.92, 0.97, 1, 0.85] : [0.6, 0.9, 1, 0.4 + 0.3 * amt]);
          gl.enable(gl.DEPTH_TEST); gl.depthMask(false); gl.blendFunc(gl.ONE, gl.ONE);
          const n = Math.round(made.wxN * (snow ? 0.6 : 1) * amt);
          gl.bindBuffer(gl.ARRAY_BUFFER, snow ? made.wxSnow : made.wxRain); attr(Wp.loc.sd, 4, gl.FLOAT, false, 0, 0);
          gl.drawArrays(snow ? gl.POINTS : gl.LINES, 0, snow ? n : n * 2);
          gl.disableVertexAttribArray(Wp.loc.sd); gl.depthMask(true); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        }
        // labels and status on the 2D overlay
        const ctx = made.ov.getContext('2d');
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, made.W, made.H);
        ctx.font = '12px ' + (getComputedStyle(el).fontFamily || 'sans-serif'); ctx.textAlign = 'center';
        const msg = !st ? (made.streetErr ? 'The street network failed to load.' : 'Loading every street…')
          : !S2.buildings ? '' : Cm.dist > BLDG_DIST ? 'Zoom in to see every building in 3D'
            : made.loading ? `Loading buildings… ${made.loading} tile${made.loading > 1 ? 's' : ''} left` : made.tileErr ? 'Some building tiles failed to load.' : '';
        if (made.status.textContent !== msg) { made.status.textContent = msg; made.status.hidden = !msg; }
      };

      made.buildNear = (cx, cy) => {
        const st = made.streets, C = st.C, R = 1.6, gx0 = Math.floor((cx - R) / C), gx1 = Math.floor((cx + R) / C), gy0 = Math.floor((cy - R) / C), gy1 = Math.floor((cy + R) / C);
        const WD = [0, 0.018, 0.014, 0.011, 0.007, 0.008, 0.0045], out = [];
        for (let i = gx0; i <= gx1; i++) for (let j = gy0; j <= gy1; j++) (st.grid.get(i * 100000 + j) || []).forEach((sg) => {
          const o = 4 * sg, x1 = st.seg[o], y1 = st.seg[o + 1], x2 = st.seg[o + 2], y2 = st.seg[o + 3], e = st.segE[sg];
          const l = Math.hypot(x2 - x1, y2 - y1) || 1, w = (WD[st.tier[e]] || 0.0045) / 2, nx = -(y2 - y1) / l * w, ny = (x2 - x1) / l * w;
          const q = st.qe ? st.q[2 * sg] / 255 : 0, b = 0.5, c6 = 6 * sg, r = st.c[c6] / 255, g = st.c[c6 + 1] / 255, bl = st.c[c6 + 2] / 255;
          const v = [[x1 + nx, y1 + ny], [x1 - nx, y1 - ny], [x2 + nx, y2 + ny], [x2 - nx, y2 - ny]];
          [0, 1, 2, 2, 1, 3].forEach((k) => out.push(v[k][0], v[k][1], b, q, r, g, bl));
        });
        if (made.near && made.near.b) gl.deleteBuffer(made.near.b);
        const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(out), gl.STATIC_DRAW);
        made.near = { b, n: out.length / 7, x: cx, y: cy, qe: st.qe };
      };
      // jump to street level on the nearest street, looking along it
      NM.toStreet = () => {
        const st = made.streets, Cm = NM.cam; if (!st) return;
        const C = st.C, cx = Math.floor(Cm.tx / C), cy = Math.floor(Cm.ty / C);
        let best = -1, bd = 1e9, bp = null;
        for (let r = 1; r <= 4 && best < 0; r++) for (let i = cx - r; i <= cx + r; i++) for (let j = cy - r; j <= cy + r; j++) (st.grid.get(i * 100000 + j) || []).forEach((sg) => {
          if (st.tier[st.segE[sg]] > 5) return;
          const o = 4 * sg, ax = st.seg[o], ay = st.seg[o + 1], vx = st.seg[o + 2] - ax, vy = st.seg[o + 3] - ay, L2 = vx * vx + vy * vy || 1e-12;
          const u = Math.max(0, Math.min(1, ((Cm.tx - ax) * vx + (Cm.ty - ay) * vy) / L2)), px = ax + u * vx, py = ay + u * vy, d = Math.hypot(Cm.tx - px, Cm.ty - py);
          if (d < bd) { bd = d; best = sg; bp = [px, py, vx, vy]; }
        });
        if (!bp) return;
        let br = Math.atan2(bp[2], bp[3]); const tau = 2 * Math.PI;
        if (Math.cos(br - Cm.bearing) < 0) br += Math.PI;
        br = Cm.bearing + ((((br - Cm.bearing) % tau) + tau + Math.PI) % tau - Math.PI);
        NM.camTo({ tx: bp[0], ty: bp[1], bearing: br, dist: 0.09, pitch: 1.46 });
      };
      // ---- hover: zone when zoomed out, nearest street when zoomed in; click selects a zone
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
      made.zoneAt = (mx, my) => {
        const g = groundAt(mx, my); if (!g || !sc.features) return null;
        const ll = [g[0] / KX + LNG0, g[1] / KY + LAT0];
        const f = sc.features.find((ft) => d3.geoContains(ft, ll)); return f ? f.properties.id : null;
      };
      made.pick = (ev, click) => {
        if (!made.mvp || !sc.vals) return;
        const r = made.cv.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
        if (click) {
          const z = made.zoneAt(mx, my);
          if (z != null || NM.state.zone != null) { NM.state.zone = z === NM.state.zone ? null : z; made.key = ''; dash.draw('map3d'); dash.draw('zonepanel'); }
          return;
        }
        if (NM.cam.dist > 9) {
          const z = made.zoneAt(mx, my); if (z == null) { made.tip.hidden = true; return; }
          const nm = sc.zoneName.get(z) || ['Zone ' + z, ''], v = sc.vals[z] || 0;
          const rank = sc.valList.filter((x) => x > v).length + 1;
          NM.line(made.tip, [[nm[0], ''], [nm[1] || '', 'nm-muted'], [`${NM.label[S.mode]}: ${NM.comma(v)} pickups in ${NM.fmtMonth(S.month)}`, ''], [v > 0 ? `Rank ${rank} of ${sc.valList.length} zones. Click for details` : 'Click for details', 'nm-muted']]);
          NM.place(made.tip, el, ev); return;
        }
        const e = made.streetAt(mx, my), st = made.streets;
        if (e == null || !st.qe || !made.flowInfo) { made.tip.hidden = true; return; }
        const round = (x) => { const m = Math.pow(10, Math.max(0, Math.floor(Math.log10(x)) - 1)); return Math.round(x / m) * m; };
        const val = (pp) => { const k = pp.qe[e]; return k ? Math.expm1(k / 255 * Math.log1p(pp.vmax)) : 0; };
        const fi = made.flowInfo;
        if (made.cmpTot && st.perB) {
          const a = (st.per || []).reduce((t, pp) => t + val(pp), 0), b2 = st.perB.reduce((t, pp) => t + val(pp), 0);
          const ch = b2 > 0 ? (a / b2 - 1) * 100 : null;
          NM.line(made.tip, [[st.names[st.name[e]] || 'Unnamed street', ''], ['Modelled trips a year, selected modes', 'nm-muted'],
            [`${fi.year}: about ${NM.comma(round(Math.max(a, 0)))}`, ''], [`${fi.cmp}: about ${NM.comma(round(Math.max(b2, 0)))}`, ''],
            [ch == null ? 'No modelled trips in ' + fi.cmp : `Change: ${NM.pct(ch)}`, ''], ['Routed on shortest street paths', 'nm-muted']]);
          NM.place(made.tip, el, ev); return;
        }
        const sc2 = made.scen || {}, fac = (m) => (sc2.wf ? sc2.wf[m] : 1) * (sc2.hz && sc2.hz[m] ? sc2.hz[m][sc2.ez[e]] : 1);
        const rows = (st.per || []).map((pp) => [pp.mode, val(pp)]).filter((r) => r[1] >= 1).sort((a, b) => b[1] - a[1]);
        const sum = rows.reduce((t, r) => t + r[1], 0);
        const scenOn = sc2.weather || sc2.temp || sc2.hour != null;
        const perHour = rows.reduce((t, r) => t + r[1] / 365 / 24 * fac(r[0]), 0);
        const what = [sc2.hour != null ? `at ${NM.hourLabel(sc2.hour)}` : 'in an average hour', sc2.weather ? 'in ' + sc2.weather.toLowerCase() : '', sc2.temp ? 'at ' + sc2.temp : ''].filter(Boolean).join(', ');
        NM.line(made.tip, [[st.names[st.name[e]] || 'Unnamed street', ''], [`Modelled trips a year, ${fi.year}`, 'nm-muted'],
          ...(rows.length ? rows.map((r) => [`${NM.label[r[0]]}: about ${NM.comma(round(r[1]))} (${NM.comma(round(Math.max(1, r[1] / 365)))} a day)`, '']) : [['No modelled trips for the selected modes', '']]),
          ...(rows.length > 1 ? [[`All selected: about ${NM.comma(round(sum))} a year`, '']] : []),
          ...(rows.length && scenOn ? [[`About ${NM.comma(round(Math.max(1, perHour)))} trips an hour ${what}`, '']] : []),
          ['Routed on shortest street paths', 'nm-muted']]);
        NM.place(made.tip, el, ev);
      };
      made.hover = (ev) => made.pick(ev, false);
      NM.camDirty = () => { made.dirty = true; };
      NM.map3d = made;
      made.dirty = true;
    },
    unmount: (el, made) => { if (made) { made.alive = false; cancelAnimationFrame(made.raf); if (made.ro) made.ro.disconnect(); } },
  });
})();
