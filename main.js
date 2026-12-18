// Moon Garden · Koi — a live 3D wallpaper for Lively Wallpaper.
//
// The whole scene is built around the yin-yang symbol (the taijitu):
//   • The pond is the symbol. Its floor is split by the S-curve into black slate
//     (yin) and pale stone (yang), and it turns slowly, because yin and yang are
//     always flowing into each other.
//   • The koi are the two dots, the "seed of the opposite": the light koi swims in
//     the dark half and the dark koi in the light half, turning with the symbol.
//   • Above it, the full moon; behind it, a misty valley with terraced hills, a
//     river, a village of tiled-roof houses (modelled in Blender) and a pagoda.
//
//   Move the mouse  -> the camera drifts with you and the water stirs
//   Click the pond  -> drop food; the nearest koi leaves its place to eat, then returns
//   Click anywhere  -> a gust of wind shakes leaves off the maple
//
// Three.js comes from a CDN through the import map in index.html.
// Everything you might want to tweak is in CONFIG.

(async () => {
  const THREE = await import('three');
  const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
  const { RGBELoader } = await import('three/addons/loaders/RGBELoader.js');
  const SkeletonUtils = await import('three/addons/utils/SkeletonUtils.js');

  // -------------------------------------------------------------------------
  // CONFIG
  // -------------------------------------------------------------------------
  const THREE_REPO = 'https://cdn.jsdelivr.net/gh/mrdoob/three.js@r170/examples';
  const CONFIG = {
    // Models in ./assets. To swap one, replace the file (same name).
    assets: {
      koi: 'assets/koi.glb',
      maple: 'assets/maple.glb',
      lily: 'assets/lily.glb',
      boulders: 'assets/boulders.glb',
      fern: 'assets/fern.glb',
      courtyard: 'assets/courtyard.glb',
      houseSmall: 'assets/house_small.glb',
      houseLong: 'assets/house_long.glb',
      houseTall: 'assets/house_tall.glb',
      pagoda: 'assets/pagoda.glb',
      sky: 'assets/moonlit_night_1k.hdr',
    },
    moonTexture: `${THREE_REPO}/textures/planets/moon_1024.jpg`,
    waterNormals: `${THREE_REPO}/textures/waternormals.jpg`,

    pondRadius: 5,
    yinYangTurnSpeed: 0.06,    // how fast the pond symbol turns (radians per second)
    koiSize: 0.55,
    darkKoiTint: '#4a4240',    // the yin koi; '#ffffff' leaves it in natural colors
    fallingLeaves: 240,
    leafColors: ['#9e1420', '#c22a2a', '#7a0e18', '#d9534a', '#efe6dc'],

    maxPixelRatio: 2,          // lower to 1 on a weak laptop
    maxFps: 60,                // 30 is plenty for a wallpaper and halves GPU use
    shadows: true,
  };

  // -------------------------------------------------------------------------
  // Renderer, scene, camera
  // -------------------------------------------------------------------------
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, CONFIG.maxPixelRatio));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = CONFIG.shadows;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  document.body.appendChild(renderer.domElement);

  const HAZE = new THREE.Color('#1a2230');   // moonlit mist on the horizon
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(HAZE, 0.0105);

  const camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.1, 700);
  const CAM_HOME = new THREE.Vector3(0, 6.2, 15);
  const LOOK_AT = new THREE.Vector3(0, 2.2, -9);

  // -------------------------------------------------------------------------
  // Helpers
  // -------------------------------------------------------------------------
  const smoothstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

  // Small value-noise for the hills and mountains (seeded, so the valley never changes).
  const hash = (x, y) => { const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return s - Math.floor(s); };
  function noise(x, y) {
    const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
    const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    const a = hash(xi, yi), b = hash(xi + 1, yi), c = hash(xi, yi + 1), d = hash(xi + 1, yi + 1);
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
  }
  function fbm(x, y, octaves = 5) {
    let sum = 0, amp = 0.5, f = 1;
    for (let i = 0; i < octaves; i++) { sum += amp * noise(x * f, y * f); f *= 2.03; amp *= 0.5; }
    return sum;
  }
  function ridged(x, y) {
    let sum = 0, amp = 0.55, f = 1;
    for (let i = 0; i < 5; i++) { sum += amp * (1 - Math.abs(noise(x * f, y * f) * 2 - 1)) ** 2; f *= 2.1; amp *= 0.5; }
    return sum;
  }

  const assetUrl = (name) => CONFIG.assets[name];
  const gltfLoader = new GLTFLoader();
  const loadModel = (name) => gltfLoader.loadAsync(assetUrl(name));
  const texLoader = new THREE.TextureLoader();
  const loadTexture = (url) => texLoader.loadAsync(url).catch(() => null);

  // shade < 1 darkens a model so it sits in the night; shadows only near the pond.
  function prepare(root, { shade = 1, shadows = true } = {}) {
    root.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = o.receiveShadow = shadows;
      if (shade !== 1) {
        o.material = o.material.clone();
        o.material.color.multiplyScalar(shade);
      }
    });
    return root;
  }

  // Scale a model to a height or width and stand it on y = 0.
  function fit(root, { height, width }) {
    const box = new THREE.Box3().setFromObject(root);
    const size = box.getSize(new THREE.Vector3());
    root.scale.multiplyScalar(height ? height / size.y : width / Math.max(size.x, size.z));
    box.setFromObject(root);
    root.position.y -= box.min.y;
    const holder = new THREE.Group();
    holder.add(root);
    return holder;
  }

  function canvasTexture(size, draw) {
    const c = document.createElement('canvas');
    c.width = c.height = size;
    draw(c.getContext('2d'), size);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace;
    return t;
  }

  // -------------------------------------------------------------------------
  // Sky, light, moon, stars
  // -------------------------------------------------------------------------
  async function setupSky() {
    // Gradient dome: deep night overhead, misty blue at the horizon.
    const dome = new THREE.Mesh(
      new THREE.SphereGeometry(600, 32, 16),
      new THREE.MeshBasicMaterial({
        side: THREE.BackSide, fog: false, depthWrite: false,
        map: canvasTexture(256, (g, s) => {
          const grad = g.createLinearGradient(0, 0, 0, s);
          grad.addColorStop(0, '#05070c');
          grad.addColorStop(0.3, '#0f1521');
          grad.addColorStop(0.47, '#2e3a4b');
          grad.addColorStop(0.5, '#334052');
          grad.addColorStop(1, '#1a2230');
          g.fillStyle = grad;
          g.fillRect(0, 0, s, s);
        }),
      }),
    );
    scene.add(dome);

    try {
      const hdr = await new RGBELoader().loadAsync(assetUrl('sky'));
      const pmrem = new THREE.PMREMGenerator(renderer);
      scene.environment = pmrem.fromEquirectangular(hdr).texture;
      scene.environmentIntensity = 0.8;
      hdr.dispose();
      pmrem.dispose();
    } catch (err) {
      console.warn('Sky HDRI did not load; using lights only.', err);
    }
  }

  scene.add(new THREE.HemisphereLight('#7d93b5', '#0c0a08', 0.55));

  const moonLight = new THREE.DirectionalLight('#cddcff', 2.4);
  moonLight.position.set(10, 14, -12);
  moonLight.castShadow = true;
  moonLight.shadow.mapSize.set(2048, 2048);
  Object.assign(moonLight.shadow.camera, { left: -11, right: 11, top: 11, bottom: -11, near: 1, far: 45 });
  moonLight.shadow.bias = -0.0004;
  moonLight.shadow.normalBias = 0.03;
  scene.add(moonLight);

  const frontFill = new THREE.DirectionalLight('#9fb4d8', 0.45);
  frontFill.position.set(-3, 6, 12);
  scene.add(frontFill);

  async function createMoon() {
    const map = await loadTexture(CONFIG.moonTexture);
    if (map) map.colorSpace = THREE.SRGBColorSpace;
    const moon = new THREE.Mesh(
      new THREE.SphereGeometry(16, 64, 64),
      new THREE.MeshStandardMaterial({
        color: '#ffffff', map, emissive: '#f3ead8', emissiveMap: map,
        emissiveIntensity: map ? 1.3 : 0.9, roughness: 1, fog: false,
      }),
    );
    moon.position.set(95, 70, -420);
    moon.rotation.y = -0.4;
    scene.add(moon);

    const halo = new THREE.Sprite(new THREE.SpriteMaterial({
      fog: false, depthWrite: false, transparent: true,
      map: canvasTexture(256, (g, s) => {
        const grad = g.createRadialGradient(s / 2, s / 2, s * 0.15, s / 2, s / 2, s / 2);
        grad.addColorStop(0, 'rgba(255,240,220,0.32)');
        grad.addColorStop(1, 'rgba(255,240,220,0)');
        g.fillStyle = grad;
        g.fillRect(0, 0, s, s);
      }),
    }));
    halo.scale.setScalar(90);
    halo.position.copy(moon.position).z += 5;
    scene.add(halo);
  }

  function createStars() {
    const count = 1500;
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const r = 520;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.random() * Math.PI * 0.38;
      pos.set([r * Math.sin(phi) * Math.cos(theta), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(theta)], i * 3);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const stars = new THREE.Points(geo, new THREE.PointsMaterial({
      color: '#d6deff', size: 1.4, transparent: true, opacity: 0.7, fog: false, depthWrite: false,
    }));
    scene.add(stars);
    return stars;
  }

  // -------------------------------------------------------------------------
  // The valley: garden plateau, a drop to the valley floor, a river,
  // terraced hills and mountain ridges fading into mist.
  // -------------------------------------------------------------------------
  const FLOOR = -7;                       // valley floor height
  const HILLS = [                         // terraced hills: x, z, radius, height
    { x: -36, z: -70, r: 26, h: 12 },
    { x: 40, z: -86, r: 28, h: 13 },
    { x: -70, z: -115, r: 28, h: 16 },
  ];
  const riverX = (z) => 14 + Math.sin(z * 0.032 + 0.9) * 10 + Math.sin(z * 0.011) * 7;

  function terrainHeight(x, z) {
    // The garden plateau around the pond, falling away to the valley.
    const plateau = 1 - smoothstep(14, 26, Math.hypot(x * 0.8, z));
    let h = FLOOR + fbm(x * 0.05, z * 0.05) * 1.6;
    // Terraced hills: the height is cut into flat steps, like rice terraces.
    for (const hill of HILLS) {
      const d = Math.hypot(x - hill.x, z - hill.z) / hill.r;
      if (d >= 1) continue;
      const bump = hill.h * (0.5 + 0.5 * Math.cos(Math.PI * d)) * (0.85 + 0.3 * fbm(x * 0.1, z * 0.1));
      const step = 1.3, k = bump / step, frac = k - Math.floor(k);
      h += (Math.floor(k) + smoothstep(0.82, 1, frac)) * step;
    }
    // Mountains: ridges that grow taller with distance and to the sides.
    const far = smoothstep(120, 230, -z) + smoothstep(90, 170, Math.abs(x)) * smoothstep(0, 80, -z);
    h += far * (ridged(x * 0.011, z * 0.011) * 34 + fbm(x * 0.03, z * 0.03) * 8);
    // Carve the river channel.
    const rd = Math.abs(x - riverX(z));
    const width = 2.2 + smoothstep(-200, -30, z) * 2.5;
    h = Math.min(h, h - (1 - smoothstep(width, width + 3, rd)) * (h - (FLOOR - 1.2)));
    // Blend into the flat garden.
    return h * (1 - plateau);
  }

  function createTerrain() {
    const R = CONFIG.pondRadius;
    const W = 520, D = 520, nx = 300, nz = 300;
    const geo = new THREE.PlaneGeometry(W, D, nx, nz);
    geo.rotateX(-Math.PI / 2);
    geo.translate(0, 0, -D / 2 + 40);
    const p = geo.attributes.position;
    for (let i = 0; i < p.count; i++) p.setY(i, terrainHeight(p.getX(i), p.getZ(i)));
    // Cut a hole where the pond goes (the ring of ground below hides the edge).
    const idx = geo.index.array, keep = [];
    for (let i = 0; i < idx.length; i += 3) {
      let cx = 0, cz = 0;
      for (let k = 0; k < 3; k++) { cx += p.getX(idx[i + k]); cz += p.getZ(idx[i + k]); }
      if (Math.hypot(cx / 3, cz / 3) > R + 1.5) keep.push(idx[i], idx[i + 1], idx[i + 2]);
    }
    geo.setIndex(keep);
    geo.computeVertexNormals();

    // Color by height and steepness: dark grass, mossy terrace walls, grey rock up high.
    const n = geo.attributes.normal, colors = new Float32Array(p.count * 3);
    const grass = new THREE.Color('#1f2b1d'), moss = new THREE.Color('#2f3a24'), rock = new THREE.Color('#2a2f33'), c = new THREE.Color();
    for (let i = 0; i < p.count; i++) {
      const steep = 1 - n.getY(i), y = p.getY(i);
      c.copy(grass).lerp(moss, fbm(p.getX(i) * 0.2, p.getZ(i) * 0.2));
      c.lerp(rock, Math.min(1, smoothstep(0.25, 0.6, steep) * 0.8 + smoothstep(8, 40, y)));
      c.toArray(colors, i * 3);
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    const terrain = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1 }));
    terrain.receiveShadow = true;
    scene.add(terrain);
  }

  function createRiver() {
    const pts = [];
    for (let z = -330; z <= -12; z += 2) pts.push(new THREE.Vector3(riverX(z), 0, z));
    const pos = [], idx = [];
    pts.forEach((pt, i) => {
      const w = 2.4 + smoothstep(-200, -30, pt.z) * 2.4;
      pos.push(pt.x - w, FLOOR - 0.55, pt.z, pt.x + w, FLOOR - 0.55, pt.z);
      if (i) idx.push(i * 2 - 2, i * 2, i * 2 - 1, i * 2 - 1, i * 2, i * 2 + 1);
    });
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    const river = new THREE.Mesh(geo, new THREE.MeshPhysicalMaterial({
      color: '#0d1a22', roughness: 0.08, clearcoat: 1, envMapIntensity: 1.6,
    }));
    scene.add(river);
  }

  // Soft drifting mist banks between the hills.
  function createMist() {
    const tex = canvasTexture(512, (g, s) => {
      g.clearRect(0, 0, s, s);
      for (let i = 0; i < 70; i++) {
        const x = Math.random() * s, y = s * (0.35 + Math.random() * 0.4), r = s * (0.06 + Math.random() * 0.14);
        const grad = g.createRadialGradient(x, y, 0, x, y, r);
        grad.addColorStop(0, 'rgba(255,255,255,0.22)');
        grad.addColorStop(1, 'rgba(255,255,255,0)');
        g.fillStyle = grad;
        for (const dx of [-s, 0, s]) { g.beginPath(); g.arc(x + dx, y, r, 0, Math.PI * 2); g.fill(); }
      }
    });
    tex.wrapS = THREE.RepeatWrapping;
    const banks = [];
    for (const [z, y, op, w] of [[-44, FLOOR + 3, 0.5, 240], [-78, FLOOR + 6, 0.55, 320], [-115, FLOOR + 10, 0.65, 440], [-165, FLOOR + 18, 0.75, 600]]) {
      const t = tex.clone();
      t.repeat.set(w / 160, 1);
      t.offset.x = Math.random();
      const m = new THREE.Mesh(
        new THREE.PlaneGeometry(w, 24 + -z * 0.12),
        new THREE.MeshBasicMaterial({ map: t, color: '#9aa8ba', transparent: true, opacity: op, depthWrite: false }),
      );
      m.position.set(0, y, z);
      scene.add(m);
      banks.push({ mesh: m, speed: 0.0025 + Math.random() * 0.002 });
    }
    return banks;
  }

  // -------------------------------------------------------------------------
  // The village: houses on the terraces, a pagoda on the hill, glowing windows
  // -------------------------------------------------------------------------
  async function createVillage() {
    const names = ['houseSmall', 'houseLong', 'houseTall', 'pagoda', 'courtyard'];
    const models = Object.fromEntries(await Promise.all(names.map(async (n) => [n, await loadModel(n)])));
    const templates = {};
    for (const n of names) {
      const root = prepare(models[n].scene, { shadows: false, shade: n === 'courtyard' ? 0.45 : 0.72 });
      if (n !== 'courtyard') root.scale.setScalar(0.8);
      root.traverse((o) => {
        if (o.isMesh && o.material.name === 'window_glow') o.material.emissiveIntensity = 2.2;
      });
      templates[n] = n === 'courtyard' ? fit(root, { width: 11 }) : root;
    }

    // [model, x, z, turn]
    const layout = [
      // Left hill village, stepping up the terraces.
      ['houseLong', -24, -38, 0.15], ['houseSmall', -34, -40, 0.35], ['houseTall', -18, -46, -0.2],
      ['houseSmall', -38, -50, 0.5], ['houseLong', -27, -56, 0.05], ['houseSmall', -14, -56, -0.35],
      ['pagoda', -31, -63, 0.2], ['houseTall', -42, -62, 0.4],
      // Across the river.
      ['houseSmall', 24, -46, -0.3], ['houseTall', 31, -58, -0.25], ['houseLong', 42, -64, -0.4],
      ['courtyard', 30, -76, -0.2], ['houseSmall', 20, -66, -0.1], ['houseSmall', 46, -78, -0.5],
      // Far up the valley.
      ['pagoda', -58, -96, 0.3], ['houseLong', -48, -88, 0.25], ['houseSmall', 6, -98, 0],
    ];
    for (const [n, x0, z0, turn] of layout) {
      const x = x0 * 1.15, z = z0 - 18;         // the layout sits further up the valley
      const b = templates[n].clone();
      // Sit on the lowest point under the footprint so nothing floats off a terrace edge.
      let ground = Infinity;
      for (const [dx, dz] of [[0, 0], [-2.5, -2], [2.5, -2], [-2.5, 2], [2.5, 2]]) ground = Math.min(ground, terrainHeight(x + dx, z + dz));
      b.position.set(x, ground - 0.25, z);
      b.rotation.y = turn;
      scene.add(b);
    }

    // A few warm lights spill out of the windows.
    for (const [x, z] of [[-30, -64], [37, -80], [-36, -79]]) {
      const l = new THREE.PointLight('#ff9a52', 60, 26, 2);
      l.position.set(x, terrainHeight(x, z) + 3, z + 4);
      scene.add(l);
    }
  }

  // -------------------------------------------------------------------------
  // The yin-yang pond
  // -------------------------------------------------------------------------
  const POND_DEPTH = 0.95;
  const bedRadius = CONFIG.pondRadius - 0.2;

  function taijituShape(R) {
    // The yin (dark) half: the big left half-circle, plus the top small lobe,
    // minus the bottom small lobe. The two small arcs make the S-curve.
    const s = new THREE.Shape();
    s.moveTo(0, R);
    s.absarc(0, 0, R, Math.PI / 2, (3 * Math.PI) / 2, false);
    s.absarc(0, -R / 2, R / 2, -Math.PI / 2, Math.PI / 2, true);
    s.absarc(0, R / 2, R / 2, -Math.PI / 2, Math.PI / 2, false);
    return s;
  }

  function createPond() {
    const R = CONFIG.pondRadius;
    const group = new THREE.Group();
    scene.add(group);

    // Ground ring around the pond (hides the terrain's cut edge).
    const ringShape = new THREE.Shape();
    ringShape.absarc(0, 0, R + 4, 0, Math.PI * 2);
    const hole = new THREE.Path();
    hole.absarc(0, 0, R + 0.05, 0, Math.PI * 2, true);
    ringShape.holes.push(hole);
    const ring = new THREE.Mesh(new THREE.ShapeGeometry(ringShape, 96), new THREE.MeshStandardMaterial({ color: '#1f2a1d', roughness: 1 }));
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.03;
    ring.receiveShadow = true;
    scene.add(ring);

    // Stone wall of the basin.
    const wall = new THREE.Mesh(
      new THREE.CylinderGeometry(R + 0.05, bedRadius, POND_DEPTH, 128, 1, true),
      new THREE.MeshStandardMaterial({ color: '#1b1d1e', roughness: 0.95, side: THREE.BackSide }),
    );
    wall.position.y = -POND_DEPTH / 2;
    wall.receiveShadow = true;
    scene.add(wall);

    // Dressed-stone rim: the outer circle of the symbol.
    const rim = new THREE.Mesh(
      new THREE.TorusGeometry(R + 0.1, 0.11, 12, 160),
      new THREE.MeshStandardMaterial({ color: '#5b5852', roughness: 0.85 }),
    );
    rim.rotation.x = -Math.PI / 2;
    rim.position.y = -0.02;
    rim.castShadow = rim.receiveShadow = true;
    scene.add(rim);

    // The pond floor is the taijitu: black slate and pale stone, turning slowly.
    const pivot = new THREE.Group();
    pivot.position.y = -POND_DEPTH;
    scene.add(pivot);
    const shapeGeo = new THREE.ShapeGeometry(taijituShape(bedRadius), 64);
    const yin = new THREE.Mesh(shapeGeo, new THREE.MeshStandardMaterial({ color: '#0b0c0e', roughness: 0.45 }));
    const yang = new THREE.Mesh(shapeGeo, new THREE.MeshStandardMaterial({ color: '#d9d3c5', roughness: 0.8 }));
    yang.rotation.z = Math.PI;                 // the same shape turned half-way round
    const disc = new THREE.Group();
    disc.add(yin, yang);
    disc.rotation.x = -Math.PI / 2;
    for (const m of [yin, yang]) m.receiveShadow = true;
    pivot.add(disc);

    return { group, pivot };
  }

  // Where each koi "dot" sits right now. In the shape, the light koi sits in the
  // dark lobe at (0, +R/2) and the dark koi in the light lobe at (0, -R/2).
  function dotPosition(pivot, sign, out) {
    out.set(0, 0, -sign * bedRadius / 2).applyAxisAngle(new THREE.Vector3(0, 1, 0), pivot.rotation.y);
    return out;
  }

  // -------------------------------------------------------------------------
  // Water: see-through so the symbol shows; ripples move real vertices
  // -------------------------------------------------------------------------
  async function createWater() {
    const R = CONFIG.pondRadius;
    const rings = 70, segs = 180;
    const pos = [], uv = [], idx = [];
    for (let r = 0; r <= rings; r++) {
      const t = r / rings;
      for (let a = 0; a <= segs; a++) {
        const q = (a / segs) * Math.PI * 2;
        pos.push(Math.cos(q) * R * t, 0, Math.sin(q) * R * t);
        uv.push(0.5 + Math.cos(q) * t * 0.5, 0.5 + Math.sin(q) * t * 0.5);
      }
    }
    for (let r = 0; r < rings; r++) {
      for (let a = 0; a < segs; a++) {
        const i = r * (segs + 1) + a, j = i + segs + 1;
        idx.push(i, i + 1, j, j, i + 1, j + 1);
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    geo.setIndex(idx);
    geo.computeVertexNormals();

    const normalMap = await loadTexture(CONFIG.waterNormals);
    if (normalMap) {
      normalMap.wrapS = normalMap.wrapT = THREE.RepeatWrapping;
      normalMap.repeat.set(3, 3);
    }
    const material = new THREE.MeshPhysicalMaterial({
      color: '#0e2b30', roughness: 0.04, ior: 1.33, clearcoat: 1, clearcoatRoughness: 0.05,
      normalMap, normalScale: new THREE.Vector2(0.15, 0.15),
      transparent: true, opacity: 0.48, envMapIntensity: 1.0, depthWrite: false,
    });
    const water = new THREE.Mesh(geo, material);
    water.receiveShadow = true;
    water.renderOrder = 2;
    scene.add(water);

    const base = Float32Array.from(pos);
    const ripples = [];
    let still = true;
    return {
      addRipple(x, z, strength = 1) {
        if (x * x + z * z > R * R) return;
        ripples.push({ x, z, age: 0, strength });
        if (ripples.length > 10) ripples.shift();
      },
      update(dt, t) {
        if (normalMap) { normalMap.offset.x = t * 0.004; normalMap.offset.y = t * 0.0025; }
        for (const r of ripples) r.age += dt;
        while (ripples.length && ripples[0].age > 3.5) ripples.shift();
        if (!ripples.length) {
          if (!still) { geo.attributes.position.array.set(base); geo.attributes.position.needsUpdate = true; geo.computeVertexNormals(); still = true; }
          return;
        }
        still = false;
        const p = geo.attributes.position.array;
        for (let i = 0; i < p.length; i += 3) {
          const x = base[i], z = base[i + 2];
          let h = 0;
          for (const r of ripples) {
            const band = Math.hypot(x - r.x, z - r.z) - r.age * 1.6;
            if (band > 0.2 || band < -1.6) continue;
            h += Math.sin(band * 9) * Math.exp(-band * band * 3) * Math.max(0, 1 - r.age / 3.5) * r.strength * 0.045;
          }
          p[i + 1] = h;
        }
        geo.attributes.position.needsUpdate = true;
        geo.computeVertexNormals();
      },
    };
  }

  // -------------------------------------------------------------------------
  // Garden: maple, rocks, ferns, lilies
  // -------------------------------------------------------------------------
  async function createGarden() {
    const R = CONFIG.pondRadius;
    const [maple, boulders, fern, lily] = await Promise.all(['maple', 'boulders', 'fern', 'lily'].map(loadModel));

    const tree = fit(prepare(maple.scene, { shade: 0.62 }), { height: 7 });
    tree.position.set(-R - 0.6, 0, -2.6);
    tree.rotation.y = 0.6;
    scene.add(tree);

    const rocks = fit(prepare(boulders.scene, { shade: 0.5 }), { width: 3.4 });
    for (let i = 0; i < 9; i++) {
      const a = (i / 9) * Math.PI * 2 + 0.3 + Math.sin(i * 7.3) * 0.2;
      const r = rocks.clone();
      const dist = R + 1.1 + Math.sin(i * 3.1) * 0.35;
      r.position.set(Math.cos(a) * dist, -0.12 + Math.sin(i * 5.7) * 0.06, Math.sin(a) * dist);
      r.rotation.y = -a + Math.PI / 2 + Math.sin(i * 2.3) * 0.4;
      r.scale.set(0.9 + (i % 3) * 0.2, 0.8 + (i % 2) * 0.5, 0.9 + (i % 3) * 0.2);
      scene.add(r);
    }

    const ferns = fit(prepare(fern.scene, { shade: 0.7 }), { width: 2.4 });
    for (const [a, s] of [[2.3, 1], [2.9, 0.8], [3.5, 0.9], [4.2, 1.1], [4.9, 0.8], [0.9, 0.8], [1.5, 1], [5.6, 0.9], [6.1, 0.7]]) {
      const f = ferns.clone();
      f.position.set(Math.cos(a) * (R + 2.4), 0, Math.sin(a) * (R + 2.4));
      f.rotation.y = a * 3;
      f.scale.setScalar(s);
      scene.add(f);
    }

    // Lilies stay near the rim so the symbol stays clear.
    const lilies = [];
    const lilyModel = fit(prepare(lily.scene), { width: 1.2 });
    for (const [a, s] of [[2.6, 1], [0.4, 0.85], [4.4, 0.8]]) {
      const l = lilyModel.clone();
      l.position.set(Math.cos(a) * (R - 0.9), -0.12, Math.sin(a) * (R - 0.9));
      l.rotation.y = a;
      l.scale.setScalar(s);
      l.renderOrder = 3;
      scene.add(l);
      lilies.push(l);
    }
    return { tree, lilies };
  }

  // -------------------------------------------------------------------------
  // Koi: the two dots of the symbol
  // -------------------------------------------------------------------------
  async function createKoi() {
    const gltf = await loadModel('koi');
    const make = (tint, sign, phase) => {
      const model = SkeletonUtils.clone(gltf.scene);
      model.traverse((o) => {
        if (o.isMesh) {
          o.castShadow = true;
          o.material = o.material.clone();
          o.material.color.set(tint);
          o.material.roughness = 0.35;
          o.frustumCulled = false; // skinned bounds don't follow the swim animation
        }
      });
      model.scale.setScalar(CONFIG.koiSize);
      const holder = new THREE.Group();
      holder.add(model);
      scene.add(holder);
      const mixer = new THREE.AnimationMixer(model);
      const action = mixer.clipAction(gltf.animations[0]);
      action.time = phase * action.getClip().duration;
      action.play();
      return { holder, mixer, sign, phase, target: null, feedUntil: 0, wake: 0, heading: sign > 0 ? Math.PI / 2 : -Math.PI / 2 };
    };
    // sign +1: light koi in the dark lobe; sign -1: dark koi in the light lobe.
    return [make('#ffffff', 1, 0), make(CONFIG.darkKoiTint, -1, 0.5)];
  }

  const tmp = new THREE.Vector3();
  function updateKoi(fish, pivot, dt, t, water) {
    for (const f of fish) {
      f.mixer.update(dt);
      const pos = f.holder.position;
      let goal;
      if (f.target && t < f.feedUntil) {
        goal = f.target;
      } else {
        f.target = null;
        // Swim a slow loop around its dot, which itself turns with the symbol.
        dotPosition(pivot, f.sign, tmp);
        const a = t * 0.35 + f.phase * Math.PI * 2;
        goal = tmp.add(new THREE.Vector3(Math.cos(a) * 0.55, 0, Math.sin(a) * 0.55));
      }
      const delta = goal.clone().sub(pos).setY(0);
      const dist = delta.length();
      if (dist > 0.05) {
        let diff = Math.atan2(delta.x, delta.z) - f.heading;
        diff = Math.atan2(Math.sin(diff), Math.cos(diff));
        f.heading += diff * Math.min(1, dt * 2.2);
        const speed = (f.target ? 1.2 : 0.7) * Math.min(1, dist);
        pos.x += Math.sin(f.heading) * speed * dt;
        pos.z += Math.cos(f.heading) * speed * dt;
      }
      pos.y = -0.38 + Math.sin(t * 1.3 + f.phase * 7) * 0.04;
      f.holder.rotation.set(0, f.heading, Math.sin(t * 2 + f.phase * 9) * 0.03);
      f.wake -= dt;
      if (f.wake <= 0) { water.addRipple(pos.x, pos.z, 0.22); f.wake = 1.3; }
    }
  }

  // -------------------------------------------------------------------------
  // Falling maple leaves that land and drift on the water
  // -------------------------------------------------------------------------
  function leafGeometry() {
    const s = new THREE.Shape();
    for (let i = 0; i <= 10; i++) {
      const a = (i / 10) * Math.PI * 1.6 - Math.PI * 0.3;
      const r = i % 2 === 0 ? 1 : 0.45;
      const x = Math.cos(a) * r, y = Math.sin(a) * r + 0.3;
      if (i === 0) s.moveTo(x, y); else s.lineTo(x, y);
    }
    s.lineTo(0, -0.4);
    const g = new THREE.ShapeGeometry(s);
    const p = g.attributes.position;
    for (let i = 0; i < p.count; i++) p.setZ(i, (p.getX(i) ** 2) * 0.25);
    g.computeVertexNormals();
    return g;
  }

  function createLeaves(tree) {
    const count = CONFIG.fallingLeaves;
    const mesh = new THREE.InstancedMesh(leafGeometry(), new THREE.MeshStandardMaterial({ roughness: 0.7, side: THREE.DoubleSide }), count);
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.castShadow = true;
    mesh.renderOrder = 3;
    scene.add(mesh);

    const crown = new THREE.Box3().setFromObject(tree);
    const center = crown.getCenter(new THREE.Vector3()), size = crown.getSize(new THREE.Vector3());
    const R = CONFIG.pondRadius, color = new THREE.Color(), leaves = [];
    const spawn = (l, anywhere) => {
      l.pos.set(center.x + (Math.random() - 0.5) * size.x * 0.8, crown.min.y + size.y * (0.45 + Math.random() * 0.5), center.z + (Math.random() - 0.5) * size.z * 0.8);
      if (anywhere) l.pos.y *= Math.random();
      l.fall = 0.3 + Math.random() * 0.3;
      l.rot.set(Math.random() * 6, Math.random() * 6, Math.random() * 6);
      l.spin.set(Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5).multiplyScalar(3);
      l.phase = Math.random() * 100;
      l.floating = 0;
    };
    for (let i = 0; i < count; i++) {
      const l = { pos: new THREE.Vector3(), rot: new THREE.Euler(), spin: new THREE.Vector3(), fall: 0, phase: 0, floating: 0 };
      spawn(l, true);
      leaves.push(l);
      mesh.setColorAt(i, color.set(CONFIG.leafColors[Math.floor(Math.random() * CONFIG.leafColors.length)]));
    }
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), scale = new THREE.Vector3(0.11, 0.11, 0.11);
    return {
      update(dt, t, wind) {
        for (let i = 0; i < count; i++) {
          const l = leaves[i];
          const onPond = l.pos.x * l.pos.x + l.pos.z * l.pos.z < R * R;
          const floor = onPond ? 0.01 : 0.05;
          if (l.pos.y <= floor) {
            l.pos.y = floor;
            l.floating += dt;
            if (onPond) { l.pos.x += (-l.pos.z * 0.02 + wind.x * 0.05) * dt; l.pos.z += l.pos.x * 0.02 * dt; }
            if (l.floating > (onPond ? 14 : 6)) spawn(l, false);
            e.set(-Math.PI / 2, 0, l.rot.z);
          } else {
            const flutter = Math.sin(t * 2.1 + l.phase);
            l.pos.x += (wind.x + flutter * 0.3) * dt;
            l.pos.y -= (l.fall - Math.abs(flutter) * 0.12) * dt;
            l.pos.z += (wind.z + Math.cos(t * 1.4 + l.phase) * 0.25) * dt;
            l.rot.x += l.spin.x * dt; l.rot.y += l.spin.y * dt; l.rot.z += l.spin.z * dt;
            e.copy(l.rot);
          }
          mesh.setMatrixAt(i, m.compose(l.pos, q.setFromEuler(e), scale));
        }
        mesh.instanceMatrix.needsUpdate = true;
      },
    };
  }

  // -------------------------------------------------------------------------
  // Build everything
  // -------------------------------------------------------------------------
  createTerrain();
  createRiver();
  const mist = createMist();
  const pond = createPond();
  const [, , water, garden, fish] = await Promise.all([setupSky(), createMoon(), createWater(), createGarden(), createKoi(), createVillage()]);
  const stars = createStars();
  const leaves = createLeaves(garden.tree);
  for (const f of fish) dotPosition(pond.pivot, f.sign, f.holder.position);

  // -------------------------------------------------------------------------
  // Input
  // -------------------------------------------------------------------------
  const clock = new THREE.Clock();
  const mouse = new THREE.Vector2(), smoothMouse = new THREE.Vector2();
  const raycaster = new THREE.Raycaster();
  const pondPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  const hit = new THREE.Vector3();
  let lastStir = 0, gust = 0;

  function pondPoint(e) {
    raycaster.setFromCamera(new THREE.Vector2((e.clientX / window.innerWidth) * 2 - 1, 1 - (e.clientY / window.innerHeight) * 2), camera);
    return raycaster.ray.intersectPlane(pondPlane, hit);
  }
  window.addEventListener('pointermove', (e) => {
    mouse.set((e.clientX / window.innerWidth) * 2 - 1, (e.clientY / window.innerHeight) * 2 - 1);
    const now = performance.now();
    if (now - lastStir > 350 && pondPoint(e)) { water.addRipple(hit.x, hit.z, 0.35); lastStir = now; }
  });

  const foodMat = new THREE.MeshStandardMaterial({ color: '#a8743e', roughness: 0.8 });
  const foodGeo = new THREE.SphereGeometry(0.05, 10, 8);
  const food = [];
  window.addEventListener('pointerdown', (e) => {
    gust = 1;
    if (!pondPoint(e) || hit.x * hit.x + hit.z * hit.z > CONFIG.pondRadius ** 2) return;
    water.addRipple(hit.x, hit.z, 1.4);
    const pellet = new THREE.Mesh(foodGeo, foodMat);
    pellet.position.set(hit.x, 0.02, hit.z);
    scene.add(pellet);
    const nearest = fish.reduce((a, b) => (a.holder.position.distanceTo(hit) < b.holder.position.distanceTo(hit) ? a : b));
    nearest.target = pellet.position.clone();
    nearest.feedUntil = clock.elapsedTime + 8;
    food.push({ mesh: pellet, life: 9, fish: nearest });
  });

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });

  // -------------------------------------------------------------------------
  // Pause when hidden (minimised, covered by a full-screen app, or Lively says so)
  // -------------------------------------------------------------------------
  function setPaused(paused) {
    if (paused) renderer.setAnimationLoop(null);
    else { clock.getDelta(); renderer.setAnimationLoop(loop); }
  }
  document.addEventListener('visibilitychange', () => setPaused(document.hidden));
  window.livelyWallpaperPlaybackChanged = (data) => {
    try { setPaused(JSON.parse(data).IsPaused); } catch { /* ignore */ }
  };

  // -------------------------------------------------------------------------
  // Animation loop
  // -------------------------------------------------------------------------
  const wind = new THREE.Vector3();
  let pending = 0;

  function loop() {
    pending += Math.min(clock.getDelta(), 0.1);
    if (pending < 1 / CONFIG.maxFps - 0.002) return;
    const dt = pending;
    pending = 0;
    const t = clock.elapsedTime;

    smoothMouse.lerp(mouse, 1 - Math.exp(-dt * 2.2));
    camera.position.set(
      CAM_HOME.x + Math.sin(t * 0.06) * 0.7 + smoothMouse.x * 1.5,
      CAM_HOME.y + Math.sin(t * 0.09) * 0.2 - smoothMouse.y * 0.6,
      CAM_HOME.z + Math.cos(t * 0.05) * 0.4,
    );
    camera.lookAt(LOOK_AT.x + smoothMouse.x * 0.6, LOOK_AT.y, LOOK_AT.z);

    gust = Math.max(0, gust - dt * 0.7);
    wind.set(0.18 + Math.sin(t * 0.27) * 0.12 + gust * 1.6, 0, Math.sin(t * 0.19) * 0.1);

    pond.pivot.rotation.y += dt * CONFIG.yinYangTurnSpeed;
    garden.tree.rotation.z = Math.sin(t * 0.5) * 0.006 + gust * 0.01;
    garden.lilies.forEach((l, i) => { l.position.y = -0.12 + Math.sin(t * 0.8 + i) * 0.01; });
    for (const b of mist) b.mesh.material.map.offset.x += dt * b.speed;
    stars.rotation.y += dt * 0.002;

    updateKoi(fish, pond.pivot, dt, t, water);
    for (let i = food.length - 1; i >= 0; i--) {
      const f = food[i];
      f.life -= dt;
      f.mesh.position.y = 0.02 + Math.sin(t * 4 + i) * 0.01;
      const fp = f.fish.holder.position;
      const eaten = Math.hypot(fp.x - f.mesh.position.x, fp.z - f.mesh.position.z) < 0.3;
      if (eaten) water.addRipple(f.mesh.position.x, f.mesh.position.z, 0.8);
      if (eaten || f.life <= 0) { scene.remove(f.mesh); food.splice(i, 1); }
    }
    water.update(dt, t);
    leaves.update(dt, t, wind);

    renderer.render(scene, camera);
  }

  document.getElementById('veil').classList.add('gone');
  setPaused(document.hidden);
})().catch((err) => {
  console.error(err);
  const box = document.getElementById('error');
  box.textContent = 'The wallpaper did not start:\n\n' + (err && (err.stack || err.message) || err);
  box.hidden = false;
});
