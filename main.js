// Moon Garden · Koi — a live 3D wallpaper for Lively Wallpaper.
//
// The whole scene is built around the yin-yang symbol (the taijitu):
//   • The pond is the symbol. Its floor is split by the S-curve into black slate
//     (yin) and pale stone (yang), and it turns slowly, because yin and yang are
//     always flowing into each other.
//   • The koi are the two dots, the "seed of the opposite": a white koi swims in
//     the black half and a black koi in the white half, chasing each other's tail
//     round the circle as the symbol turns.
//   • The world is black, white and grey, like an ink painting. Only the cherry
//     tree keeps its colour. The moon is black and the birds are white: each is
//     the opposite of what you expect, which is the point of the symbol.
//   • Behind the pond, a misty valley: terraced hills and a village of tiled-roof
//     houses (modelled in Blender) joined by stone paths.
//
//   Move the mouse  -> the camera drifts with you and the water stirs
//   Click the pond  -> drop food; the nearest koi leaves its place to eat, then returns
//   Click anywhere  -> a gust of wind shakes petals off the cherry tree
//
// Three.js comes from a CDN through the import map in index.html.
// Everything you might want to tweak is in CONFIG.

(async () => {
  const THREE = await import('three');
  const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
  const { mergeGeometries, mergeVertices } = await import('three/addons/utils/BufferGeometryUtils.js');

  // -------------------------------------------------------------------------
  // CONFIG
  // -------------------------------------------------------------------------
  const CONFIG = {
    // Models in ./assets. To swap one, replace the file (same name).
    assets: {
      koi: 'assets/koi_sculpt.glb',   // built by tools/build_koi.py
      lily: 'assets/lily.glb',
      rocks: 'assets/rocks.glb',          // six photo-scanned mossy rocks (Poly Haven)
      fern: 'assets/fern.glb',
      village: 'assets/village.glb',      // 14 different buildings, made by tools/build_village.py
    },
    moonTexture: 'assets/moon.jpg',
    waterNormals: 'assets/water_normals.jpg',
    birdModel: 'assets/stork.glb',

    pondRadius: 5,
    yinYangTurnSpeed: 0.2,     // how fast the symbol (and the koi chasing round it) turns, radians per second
    koiSize: 1.15,
    koiColors: ['#f4f2ee', '#0a0a0a'],   // the koi in the black half, the koi in the white half
    birds: 6,
    fallingPetals: 140,
    // The only colour in the scene: cherry blossom pinks (and a little white).
    blossomColors: ['#f7c3d2', '#f4a6bf', '#fbd6e2', '#ec8aac', '#fff1f5'],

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
  renderer.toneMappingExposure = 0.95;
  renderer.shadowMap.enabled = CONFIG.shadows;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  document.body.appendChild(renderer.domElement);

  const HAZE = new THREE.Color('#6f6f6f');   // grey mist, like ink washed thin on paper
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(HAZE, 0.012);

  const camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.1, 700);
  const CAM_HOME = new THREE.Vector3(0, 6.8, 16.8);
  // For close-up checks only: ?cam=x,y,z,targetX,targetY,targetZ
  const DEBUG_CAM = new URLSearchParams(location.search).get('cam')?.split(',').map(Number);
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

  // Photo-scanned surfaces (Poly Haven, CC0), stored as greyscale with their
  // average brightness set to the middle, so they add texture without changing
  // how light or dark a material is. They are projected from three sides
  // ("triplanar"), so they wrap any shape without UV maps, and a second, much
  // larger sample of the same photo breaks up any visible repeat. The photo
  // also varies the shine. (No bump: at wallpaper distance it is finer than a
  // pixel and only sparkles.)
  const SURFACES = ['plaster', 'wood', 'cliff', 'rock', 'ground', 'gravel', 'bark'];
  const TEX = {};
  async function loadSurfaces(renderer) {
    const aniso = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    await Promise.all(SURFACES.map(async (n) => {
      const t = await loadTexture(`assets/tex/${n}.jpg`);
      if (!t) return;
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.anisotropy = aniso;
      TEX[n] = t;
    }));
  }
  function triplanar(material, name, { scale = 1, space = 'world', strength = 1, macro = 0.5 } = {}) {
    const tex = TEX[name];
    if (!tex) return material;
    const uniforms = {
      triMap: { value: tex }, triScale: { value: 1 / scale },       triStrength: { value: strength }, triMacro: { value: macro },
    };
    material.defines = { ...(material.defines || {}), TRI_OBJECT: space === 'object' ? 1 : 0 };
    const before = material.onBeforeCompile;
    material.onBeforeCompile = (shader, r) => {
      before.call(material, shader, r);
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = shader.vertexShader
        .replace('#include <common>', '#include <common>\nvarying vec3 vTriPos;\nvarying vec3 vTriNrm;')
        .replace('#include <worldpos_vertex>', `#include <worldpos_vertex>
          #if TRI_OBJECT
            vTriPos = position; vTriNrm = normal;
          #else
            mat4 triM = modelMatrix;
            #ifdef USE_INSTANCING
              triM = modelMatrix * instanceMatrix;
            #endif
            vTriPos = (triM * vec4(transformed, 1.0)).xyz;
            vTriNrm = normalize(mat3(triM) * objectNormal);
          #endif`);
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <common>', `#include <common>
          uniform sampler2D triMap; uniform float triScale, triStrength, triMacro;
          varying vec3 vTriPos; varying vec3 vTriNrm;
          float triSample(vec3 p, vec3 w) {
            return texture2D(triMap, p.zy).r * w.x + texture2D(triMap, p.xz).r * w.y + texture2D(triMap, p.xy).r * w.z;
          }`)
        .replace('#include <map_fragment>', `#include <map_fragment>
          vec3 triW = pow(abs(normalize(vTriNrm)), vec3(4.0));
          triW /= triW.x + triW.y + triW.z;
          vec3 triP = vTriPos * triScale;
          float triH = triSample(triP, triW);
          float triBig = triSample(triP * 0.113 + 0.37, triW);
          float triV = pow(triH, 2.2) * 4.6 * mix(1.0, pow(triBig, 2.2) * 4.6, triMacro);
          diffuseColor.rgb *= mix(1.0, triV, triStrength);`)
        .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
          roughnessFactor = clamp(roughnessFactor * (1.3 - triH * 0.6), 0.04, 1.0);`);
    };
    material.customProgramCacheKey = () => 'tri' + material.defines.TRI_OBJECT;
    material.needsUpdate = true;
    return material;
  }

  // Black, white and grey: every material is turned to greyscale as it is drawn,
  // except the ones marked keepColor (the cherry blossoms).
  const MONO = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <fog_fragment>',
      '#include <fog_fragment>\n\tgl_FragColor.rgb = vec3(dot(gl_FragColor.rgb, vec3(0.2126, 0.7152, 0.0722)));');
  };
  function makeMonochrome(root) {
    root.traverse((o) => {
      for (const m of [].concat(o.material || [])) {
        if (m.userData.keepColor || m.userData.mono) continue;
        const before = m.onBeforeCompile;      // keep any other change (the koi's swimming)
        const key = m.customProgramCacheKey();
        m.onBeforeCompile = (shader, r) => { before.call(m, shader, r); MONO(shader); };
        m.customProgramCacheKey = () => key + '|mono';
        m.userData.mono = true;
        m.needsUpdate = true;
      }
    });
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
    // Gradient dome: charcoal overhead, pale grey mist at the horizon.
    const dome = new THREE.Mesh(
      new THREE.SphereGeometry(600, 32, 16),
      new THREE.MeshBasicMaterial({
        side: THREE.BackSide, fog: false, depthWrite: false,
        map: canvasTexture(256, (g, s) => {
          const grad = g.createLinearGradient(0, 0, 0, s);
          grad.addColorStop(0, '#070707');
          grad.addColorStop(0.3, '#1c1c1c');
          grad.addColorStop(0.44, '#4c4c4c');
          grad.addColorStop(0.5, '#6a6a6a');
          grad.addColorStop(1, '#3a3a3a');
          g.fillStyle = grad;
          g.fillRect(0, 0, s, s);
        }),
      }),
    );
    scene.add(dome);
    skyParts.push(dome);
  }

  // Reflections: the water, stone and koi reflect this scene's own sky
  // (grey mist, the black moon and its glow), captured once at start-up.
  const skyParts = [];
  function captureSky() {
    const sky = new THREE.Scene();
    for (const part of skyParts) sky.add(part.clone());
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(sky, 0.02, 1, 1000).texture;
    scene.environmentIntensity = 0.9;
    pmrem.dispose();
  }

  scene.add(new THREE.HemisphereLight('#d8d8d8', '#0c0c0c', 0.35));

  // The key light comes from behind, on the moon's side, low in the sky:
  // it rims the tree, rocks and koi with light and throws long shadows forward.
  const moonLight = new THREE.DirectionalLight('#ffffff', 3.2);
  moonLight.position.set(15, 15, -28);
  moonLight.castShadow = true;
  moonLight.shadow.mapSize.set(2048, 2048);
  moonLight.shadow.radius = 4;
  Object.assign(moonLight.shadow.camera, { left: -17, right: 17, top: 17, bottom: -17, near: 1, far: 90 });
  moonLight.shadow.bias = -0.0004;
  moonLight.shadow.normalBias = 0.03;
  scene.add(moonLight);

  const frontFill = new THREE.DirectionalLight('#ffffff', 0.28);
  frontFill.position.set(-3, 6, 12);
  scene.add(frontFill);

  async function createMoon() {
    const map = await loadTexture(CONFIG.moonTexture);
    if (map) map.colorSpace = THREE.SRGBColorSpace;
    // A black moon: the yin of the night sky, its craters just visible,
    // with a white glow around its edge like an eclipse.
    const moon = new THREE.Mesh(
      new THREE.SphereGeometry(16, 64, 64),
      new THREE.MeshBasicMaterial({ color: map ? '#3a3a3a' : '#0a0a0a', map, fog: false }),
    );
    moon.position.set(95, 70, -420);
    moon.rotation.y = -0.4;
    scene.add(moon);
    skyParts.push(moon);

    const halo = new THREE.Sprite(new THREE.SpriteMaterial({
      fog: false, depthWrite: false, transparent: true,
      // An eclipse corona: a bright rim, then uneven wispy streamers fading out.
      map: canvasTexture(512, (g, s) => {
        const c = s / 2, edge = s * 0.11;          // the moon's edge (the sprite is 150 wide, the moon 32)
        g.filter = 'blur(3px)';
        for (let i = 0; i < 220; i++) {
          const a = Math.random() * Math.PI * 2;
          const len = edge * (1.3 + Math.random() ** 2.5 * 2.6 * (1 + 0.6 * Math.sin(a * 2 + 0.8)));
          const grad = g.createLinearGradient(c + Math.cos(a) * edge, c + Math.sin(a) * edge, c + Math.cos(a) * len, c + Math.sin(a) * len);
          grad.addColorStop(0, `rgba(255,255,255,${0.12 + Math.random() * 0.2})`);
          grad.addColorStop(1, 'rgba(255,255,255,0)');
          g.strokeStyle = grad;
          g.lineWidth = 2 + Math.random() * 7;
          g.beginPath();
          g.moveTo(c + Math.cos(a) * edge, c + Math.sin(a) * edge);
          g.quadraticCurveTo(c + Math.cos(a + 0.05) * len * 0.6, c + Math.sin(a + 0.05) * len * 0.6, c + Math.cos(a + 0.08) * len, c + Math.sin(a + 0.08) * len);
          g.stroke();
        }
        g.filter = 'blur(1.5px)';
        const ring = g.createRadialGradient(c, c, edge * 0.96, c, c, edge * 1.45);
        ring.addColorStop(0, 'rgba(255,255,255,0.95)');
        ring.addColorStop(0.25, 'rgba(255,255,255,0.5)');
        ring.addColorStop(1, 'rgba(255,255,255,0)');
        g.fillStyle = ring;
        g.beginPath();
        g.arc(c, c, edge * 1.45, 0, Math.PI * 2);
        g.arc(c, c, edge * 0.96, 0, Math.PI * 2, true);
        g.fill();
      }),
    }));
    halo.scale.setScalar(150);
    halo.position.copy(moon.position).z += 17;
    scene.add(halo);
    skyParts.push(halo);

    // Its light, faint in the haze all around.
    const glow = new THREE.Sprite(new THREE.SpriteMaterial({
      fog: false, depthWrite: false, transparent: true,
      map: canvasTexture(256, (g, s) => {
        const grad = g.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s / 2);
        grad.addColorStop(0, 'rgba(255,255,255,0.16)');
        grad.addColorStop(1, 'rgba(255,255,255,0)');
        g.fillStyle = grad;
        g.fillRect(0, 0, s, s);
      }),
    }));
    glow.scale.setScalar(460);
    glow.position.copy(moon.position).z += 20;
    glow.renderOrder = -1;
    scene.add(glow);
    skyParts.push(glow);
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
      color: '#ffffff', size: 1.3, transparent: true, opacity: 0.55, fog: false, depthWrite: false,
    }));
    scene.add(stars);
    return stars;
  }

  // -------------------------------------------------------------------------
  // The valley: garden plateau, a gentle drop to the valley floor,
  // terraced hills with the village on them, and mountain ridges fading into mist.
  // -------------------------------------------------------------------------
  const FLOOR = -4;                       // valley floor height
  const HILLS = [                         // terraced hills: x, z, radius, height
    { x: -27, z: -50, r: 21, h: 9 },
    { x: 29, z: -55, r: 21, h: 10 },
    { x: -58, z: -86, r: 26, h: 15 },
    { x: 60, z: -96, r: 26, h: 14 },
  ];

  // The village: [x, z, turn, size, pad radius], one line per building, in the
  // order tools/build_village.py makes them. Every building is different. Each
  // sits on its own levelled pad, and stone paths join them to each other and to the garden.
  const VILLAGE = [
    [-20, -37, 0.35, 1, 5.4],    // two-storey merchant house with a balcony
    [-31, -42, -0.5, 1, 5.6],    // thatched farmhouse with a woodshed
    [-13, -48, 0.6, 1, 4.8],     // tall Huizhou house with stepped white firewalls
    [-25, -56, -0.25, 0.95, 6.6],// L-shaped longhouse with a walled yard
    [-29, -67, 0.2, 1, 4.2],     // seven-tier octagonal pagoda
    [-40, -59, 0.9, 0.9, 4.4],   // drum tower on a stone base
    [-4, -42, -0.3, 1, 3.8],     // open hexagonal pavilion
    [4, -57, 0.15, 1, 6.4],      // courtyard compound
    [15, -38, 0.55, 1, 5.6],     // stilt house
    [25, -47, -0.45, 1, 6.2],    // temple hall
    [35, -55, 0.35, 0.9, 5.6],   // row of three terraced houses
    [29, -69, -0.2, 0.95, 4.6],  // square tower
    [50, -86, 0.8, 0.8, 5.0],    // small Huizhou house
    [-52, -80, -0.6, 0.8, 6.2],  // granary hall
  ];
  const BUILDING_SCALE = 0.88;

  function baseHeight(x, z) {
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
    // Blend into the flat garden.
    return h * (1 - plateau);
  }

  // Level the ground under each house.
  const PADS = VILLAGE.map(([x, z, , , r]) => ({ x, z, r, h: baseHeight(x, z) }));
  function terrainHeight(x, z) {
    let h = baseHeight(x, z);
    for (const p of PADS) {
      const d = Math.hypot(x - p.x, z - p.z);
      if (d < p.r + 3) h += (p.h - h) * (1 - smoothstep(p.r, p.r + 3, d));
    }
    return h;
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

    // Shades of grey, like layered ink washes: dark flats, lighter terrace walls
    // and rock, pale peaks, with mottling so the ground never looks flat.
    const n = geo.attributes.normal, colors = new Float32Array(p.count * 3);
    const c = new THREE.Color();
    for (let i = 0; i < p.count; i++) {
      const steep = 1 - n.getY(i), y = p.getY(i), x = p.getX(i), z = p.getZ(i);
      let g = 0.03 + fbm(x * 0.15, z * 0.15) * 0.04 + (noise(x * 1.3, z * 1.3) - 0.5) * 0.025;
      g += smoothstep(0.2, 0.6, steep) * 0.07 + smoothstep(4, 40, y) * 0.25;
      c.setScalar(g).toArray(colors, i * 3);
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    const terrain = new THREE.Mesh(geo, triplanar(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1 }),
      'ground', { scale: 3.2 }));
    terrain.receiveShadow = true;
    scene.add(terrain);
  }

  // Stone paths: the houses are joined in a network (each new house links to the
  // nearest one already joined), and the first one to the garden.
  function createPaths() {
    const nodes = [{ x: 0, z: -18 }, ...VILLAGE.map(([x, z]) => ({ x, z }))];
    const joined = [0], links = [];
    while (joined.length < nodes.length) {
      let best = null;
      for (let i = 0; i < nodes.length; i++) {
        if (joined.includes(i)) continue;
        for (const j of joined) {
          const d = Math.hypot(nodes[i].x - nodes[j].x, nodes[i].z - nodes[j].z);
          if (!best || d < best.d) best = { i, j, d };
        }
      }
      joined.push(best.i);
      links.push([nodes[best.j], nodes[best.i]]);
    }

    const pos = [], col = [], idx = [];
    const halfWidth = (x, z) => 0.4 + noise(x * 0.7, z * 0.7) * 0.3;   // uneven edges
    links.forEach(([a, b], k) => {
      // A gentle bend in each path.
      const len = Math.hypot(b.x - a.x, b.z - a.z);
      const nx = -(b.z - a.z) / len, nz = (b.x - a.x) / len, bend = Math.sin(k * 12.9) * len * 0.12;
      const curve = new THREE.QuadraticBezierCurve(
        new THREE.Vector2(a.x, a.z),
        new THREE.Vector2((a.x + b.x) / 2 + nx * bend, (a.z + b.z) / 2 + nz * bend),
        new THREE.Vector2(b.x, b.z),
      );
      const steps = Math.ceil(len / 0.5), first = pos.length / 3;
      for (let i = 0; i <= steps; i++) {
        const p = curve.getPoint(i / steps), t = curve.getTangent(i / steps);
        for (const side of [-1, 1]) {
          const w = halfWidth(p.x + side, p.y);
          const x = p.x - t.y * w * side, z = p.y + t.x * w * side;
          pos.push(x, terrainHeight(x, z) + 0.06, z);
          const g = 0.13 + (noise(x * 3, z * 3) - 0.5) * 0.06 + (noise(x * 11, z * 11) - 0.5) * 0.04;   // grey gravel
          col.push(g, g, g);
        }
        if (i) { const v = first + i * 2; idx.push(v - 2, v, v - 1, v - 1, v, v + 1); }
      }
    });
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    const paths = new THREE.Mesh(geo, triplanar(new THREE.MeshStandardMaterial({
      vertexColors: true, roughness: 0.95, side: THREE.DoubleSide,
      polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
    }), 'gravel', { scale: 1.4 }));
    paths.receiveShadow = true;
    scene.add(paths);
    return links;
  }

  // Dark pines dotted over the hills, like dabs of ink. They keep clear of the
  // garden, the houses and the paths.
  function createPines(links) {
    // Five drooping, ragged tiers of needles on a thin trunk.
    const parts = [new THREE.CylinderGeometry(0.08, 0.15, 1.4, 6).translate(0, 0.7, 0)];
    for (const [y, r, h] of [[0.8, 1.35, 1.2], [1.5, 1.15, 1.1], [2.15, 0.92, 1.0], [2.75, 0.68, 0.9], [3.3, 0.42, 0.85]]) {
      const cone = new THREE.ConeGeometry(r, h, 12, 2, true).translate(0, y + h / 2, 0);
      const cp = cone.attributes.position;
      for (let k = 0; k < cp.count; k++) {
        const x = cp.getX(k), z = cp.getZ(k), yy = cp.getY(k);
        const rough = 0.75 + hash(Math.round(x * 50), Math.round(z * 50) + Math.round(yy * 50)) * 0.5;
        cp.setX(k, x * rough);
        cp.setZ(k, z * rough);
        if (yy < y + 0.05) cp.setY(k, yy - Math.hypot(x, z) * 0.18 * rough);   // the tips droop
      }
      parts.push(cone);
    }
    const geo = mergeGeometries(parts.map((g) => g.toNonIndexed()));
    geo.computeVertexNormals();
    const near = (x, z) => {
      if (Math.hypot(x * 0.8, z) < 24) return true;
      if (PADS.some((p) => Math.hypot(x - p.x, z - p.z) < p.r + 0.6)) return true;
      return links.some(([a, b]) => {
        const dx = b.x - a.x, dz = b.z - a.z, t = Math.max(0, Math.min(1, ((x - a.x) * dx + (z - a.z) * dz) / (dx * dx + dz * dz)));
        return Math.hypot(x - a.x - dx * t, z - a.z - dz * t) < 3.5;
      });
    };
    const count = 220, pines = new THREE.InstancedMesh(geo, triplanar(new THREE.MeshStandardMaterial({ color: '#2a2a2a', roughness: 1, side: THREE.DoubleSide }), 'bark', { scale: 0.7 }), count);
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), p = new THREE.Vector3(), c = new THREE.Color();
    let n = 0;
    for (let tries = 0; n < count && tries < 6000; tries++) {
      const x = (Math.random() - 0.5) * 170, z = -22 - Math.random() * 110;
      if (near(x, z)) continue;
      // Pines grow in groves (and some next to houses, half hiding them).
      const byHouse = PADS.some((p) => Math.hypot(x - p.x, z - p.z) < p.r + 4);
      if (noise(x * 0.06 + 3, z * 0.06) < (byHouse ? 0.3 : 0.5)) continue;
      const k = 0.7 + Math.random() * 0.8;
      p.set(x, terrainHeight(x, z) - 0.2, z);
      pines.setMatrixAt(n, m.compose(p, q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.random() * 6), sc.set(k, k * (0.9 + Math.random() * 0.5), k)));
      pines.setColorAt(n++, c.setScalar(0.5 + Math.random() * 0.7));
    }
    pines.count = n;
    scene.add(pines);
  }

  // Mountain ridges in layers, each further one paler, like ink washes.
  function createRidges() {
    for (const [z, tone, peak, seed] of [[-400, 0.26, 52, 3], [-330, 0.2, 42, 9], [-260, 0.14, 32, 17]]) {
      const tex = canvasTexture(1024, (g, size) => {
        g.clearRect(0, 0, size, size);
        g.beginPath();
        g.moveTo(0, size);
        for (let i = 0; i <= 256; i++) {
          const x = i / 256;
          const h = ridged(x * 9 + seed, seed) * 0.75 + fbm(x * 20 + seed, seed * 2) * 0.25;
          g.lineTo(x * size, size - h * size * 0.92);
        }
        g.lineTo(size, size);
        g.closePath();
        const grad = g.createLinearGradient(0, 0, 0, size);
        const top = Math.round(tone * 255 + 30), bottom = Math.round(tone * 255 + 55);
        grad.addColorStop(0, `rgb(${top},${top},${top})`);
        grad.addColorStop(1, `rgb(${bottom},${bottom},${bottom})`);   // mist pooling at the foot
        g.fillStyle = grad;
        g.fill();
      });
      const w = -z * 3.2, h = peak + 30;
      const ridge = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({
        map: tex, transparent: true, fog: false, depthWrite: true, alphaTest: 0.05,
      }));
      ridge.position.set(0, FLOOR - 30 + h / 2, z);
      scene.add(ridge);
    }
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
    for (const [z, y, op, w, h] of [
      [-44, FLOOR + 1.2, 0.32, 200, 7], [-62, FLOOR + 2, 0.4, 260, 9], [-76, FLOOR + 3, 0.45, 300, 14],
      [-110, FLOOR + 9, 0.6, 440, 30], [-165, FLOOR + 18, 0.75, 600, 44],
    ]) {
      const t = tex.clone();
      t.repeat.set(w / 160, 1);
      t.offset.x = Math.random();
      const m = new THREE.Mesh(
        new THREE.PlaneGeometry(w, h),
        new THREE.MeshBasicMaterial({ map: t, color: '#c8c8c8', transparent: true, opacity: op, depthWrite: false }),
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
    const gltf = await loadModel('village');
    const SURFACE = {
      plaster: ['plaster', { scale: 2.4 }],
      timber: ['wood', { scale: 1.3 }],
      door: ['wood', { scale: 1.1 }],
      stone: ['cliff', { scale: 1.8 }],
      tile: ['rock', { scale: 3.0, strength: 0.6 }],
      ridge: ['rock', { scale: 2.0, strength: 0.5 }],
      thatch: ['bark', { scale: 1.0 }],
    };
    const lamps = [], smokes = [];
    VILLAGE.forEach(([x, z, turn, size], i) => {
      const b = gltf.scene.getObjectByName(`b${String(i).padStart(2, '0')}`);
      if (!b) return;
      prepare(b, { shadows: false, shade: 0.5 });
      b.traverse((o) => {
        if (!o.isMesh) return;
        const name = o.material.name;
        if (name === 'window_glow') o.material.emissiveIntensity = 0.7;     // soft paper screens
        if (name === 'lantern') o.material.emissiveIntensity = 1.4;
        if (SURFACE[name]) triplanar(o.material, SURFACE[name][0], { space: 'object', ...SURFACE[name][1] });
      });
      b.position.set(x, terrainHeight(x, z) - 0.12, z);   // on its levelled pad
      b.rotation.y = turn;
      b.scale.setScalar(BUILDING_SCALE * size);
      scene.add(b);
      b.updateMatrixWorld(true);
      b.traverse((o) => {
        if (o.name.startsWith('lamp')) lamps.push(o.getWorldPosition(new THREE.Vector3()));
        if (o.name.startsWith('smoke')) smokes.push(o.getWorldPosition(new THREE.Vector3()));
      });
    });

    // The few lanterns nearest the garden really light their surroundings.
    lamps.sort((a, b) => a.distanceTo(CAM_HOME) - b.distanceTo(CAM_HOME));
    for (const p of lamps.slice(0, 4)) {
      const l = new THREE.PointLight('#ffffff', 14, 14, 2);
      l.position.copy(p);
      scene.add(l);
    }
    return createSmoke(smokes);
  }

  // Thin wood smoke drifting up from the chimneys and leaning with the wind.
  function createSmoke(points) {
    const tex = canvasTexture(128, (g, size) => {
      const grad = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
      grad.addColorStop(0, 'rgba(255,255,255,0.55)');
      grad.addColorStop(0.5, 'rgba(255,255,255,0.18)');
      grad.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = grad;
      g.fillRect(0, 0, size, size);
    });
    const puffs = [];
    const PER = 9, LIFE = 14;
    points.forEach((p, c) => {
      for (let k = 0; k < PER; k++) {
        const m = new THREE.SpriteMaterial({ map: tex, color: '#8c8c8c', transparent: true, depthWrite: false, opacity: 0 });
        const sp = new THREE.Sprite(m);
        scene.add(sp);
        puffs.push({ sp, origin: p, phase: (k / PER) * LIFE + c * 1.7, seed: hash(c, k) });
      }
    });
    return {
      update(t) {
        for (const f of puffs) {
          const age = (t + f.phase) % LIFE, a = age / LIFE;
          f.sp.position.set(
            f.origin.x + a * a * 5 + Math.sin(t * 0.3 + f.seed * 9) * 0.3 * a,
            f.origin.y + age * 0.45,
            f.origin.z - a * 1.5,
          );
          f.sp.scale.setScalar(0.5 + a * 4.5);
          f.sp.material.opacity = Math.sin(Math.PI * Math.min(1, a * 1.3)) * 0.3 * (1 - a);
          f.sp.material.rotation = f.seed * 6 + a * 0.6;
        }
      },
    };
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
    const ring = new THREE.Mesh(new THREE.ShapeGeometry(ringShape, 96), triplanar(new THREE.MeshStandardMaterial({ color: '#3b3b3b', roughness: 1 }), 'ground', { scale: 2.4 }));
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.03;
    ring.receiveShadow = true;
    scene.add(ring);

    // Stone wall of the basin.
    const wall = new THREE.Mesh(
      new THREE.CylinderGeometry(R + 0.05, bedRadius, POND_DEPTH, 128, 1, true),
      new THREE.MeshStandardMaterial({ color: '#1a1a1a', roughness: 0.95, side: THREE.BackSide }),
    );
    wall.position.y = -POND_DEPTH / 2;
    wall.receiveShadow = true;
    scene.add(wall);

    // The outer circle of the symbol: a ring of pale cut granite slabs, each a
    // little different in height, tilt and tone, overhanging the water.
    const slabs = [], count = 34, gap = 0.014;
    for (let i = 0; i < count; i++) {
      const a0 = (i / count) * Math.PI * 2 + gap, a1 = ((i + 1) / count) * Math.PI * 2 - gap;
      const inner = R - 0.1, outer = R + 0.4 + Math.sin(i * 4.1) * 0.05;
      const shape = new THREE.Shape();
      shape.absarc(0, 0, outer, a0, a1, false);
      shape.absarc(0, 0, inner, a1, a0, true);
      const g = new THREE.ExtrudeGeometry(shape, {
        depth: 0.22, curveSegments: 4, bevelEnabled: true, bevelThickness: 0.025, bevelSize: 0.02, bevelSegments: 2,
      });
      g.rotateX(Math.PI / 2);                       // lie flat, extruded downwards
      g.translate(0, 0.035 + Math.sin(i * 2.7) * 0.015, 0);
      const tone = 0.34 + Math.sin(i * 9.7) * 0.06 + Math.sin(i * 2.3) * 0.04;
      const colors = new Float32Array(g.attributes.position.count * 3);
      for (let k = 0; k < g.attributes.position.count; k++) {
        const x = g.attributes.position.getX(k), z = g.attributes.position.getZ(k);
        const v = tone + (noise(x * 4 + i, z * 4) - 0.5) * 0.08;
        colors.set([v, v, v], k * 3);
      }
      g.setAttribute('color', new THREE.BufferAttribute(colors, 3));
      slabs.push(g);
    }
    const rim = new THREE.Mesh(mergeGeometries(slabs), triplanar(new THREE.MeshStandardMaterial({
      vertexColors: true, roughness: 0.82,
    }), 'rock', { scale: 1.3 }));
    rim.castShadow = rim.receiveShadow = true;
    scene.add(rim);

    // The pond floor is the taijitu: black slate and pale stone, turning slowly.
    const pivot = new THREE.Group();
    pivot.position.y = -POND_DEPTH;
    scene.add(pivot);
    const shapeGeo = new THREE.ShapeGeometry(taijituShape(bedRadius), 64);
    const yin = new THREE.Mesh(shapeGeo, new THREE.MeshStandardMaterial({ color: '#050505', roughness: 0.45 }));
    const yang = new THREE.Mesh(shapeGeo, new THREE.MeshStandardMaterial({ color: '#e8e8e8', roughness: 0.8 }));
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
      color: '#151515', roughness: 0.03, ior: 1.33, clearcoat: 1, clearcoatRoughness: 0.05,
      normalMap, normalScale: new THREE.Vector2(0.15, 0.15),
      transparent: true, opacity: 0.34, envMapIntensity: 1.4, depthWrite: false,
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
  // The cherry tree: the only colour in the world
  // -------------------------------------------------------------------------
  // Small seeded random numbers, so the tree grows the same every time.
  function seeded(a) {
    return () => {
      a |= 0; a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // A tube along a curve whose radius shrinks from r0 to r1.
  function taperedTube(curve, r0, r1, tubular, radial) {
    const geo = new THREE.TubeGeometry(curve, tubular, 1, radial, false);
    const pos = geo.attributes.position, v = new THREE.Vector3();
    for (let i = 0; i <= tubular; i++) {
      const center = curve.getPointAt(i / tubular), r = THREE.MathUtils.lerp(r0, r1, i / tubular);
      for (let j = 0; j <= radial; j++) {
        const k = i * (radial + 1) + j;
        v.fromBufferAttribute(pos, k).sub(center).multiplyScalar(r).add(center);
        pos.setXYZ(k, v.x, v.y, v.z);
      }
    }
    geo.computeVertexNormals();
    return geo;
  }

  // One petal, gently curled; five of them make a flower.
  function petalShape() {
    const s = new THREE.Shape();
    s.moveTo(0, 0);
    s.bezierCurveTo(0.4, 0.3, 0.3, 0.9, 0.08, 1.0);
    s.lineTo(0, 0.9);                  // the little notch at the tip of a cherry petal
    s.lineTo(-0.08, 1.0);
    s.bezierCurveTo(-0.3, 0.9, -0.4, 0.3, 0, 0);
    return s;
  }
  function flowerGeometry() {
    const parts = [];
    for (let i = 0; i < 5; i++) {
      const g = new THREE.ShapeGeometry(petalShape(), 5);
      g.rotateX(-0.35);
      g.rotateZ((i / 5) * Math.PI * 2);
      parts.push(g);
    }
    const geo = mergeGeometries(parts);
    geo.rotateX(-Math.PI / 2);
    geo.computeVertexNormals();
    return geo;
  }
  function singlePetalGeometry() {
    const g = new THREE.ShapeGeometry(petalShape(), 5);
    const p = g.attributes.position;
    for (let i = 0; i < p.count; i++) p.setZ(i, p.getX(i) ** 2 * 0.6);
    g.computeVertexNormals();
    return g;
  }

  const blossomMaterial = new THREE.MeshPhysicalMaterial({
    roughness: 0.55, sheen: 0.7, sheenRoughness: 0.5, sheenColor: '#ffe3ec',
    emissive: '#5c2c3a', side: THREE.DoubleSide,
  });
  blossomMaterial.userData.keepColor = true;
  const pickBlossom = (c) => c.set(CONFIG.blossomColors[Math.floor(Math.random() * CONFIG.blossomColors.length)]);

  function createCherryTree() {
    const rand = seeded(7);
    const branches = [], tips = [];
    // The trunk bends in an S, like the line through the yin-yang.
    const trunk = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0.2, -0.1, 0), new THREE.Vector3(0.9, 1.3, 0.1), new THREE.Vector3(-0.6, 2.9, -0.1),
      new THREE.Vector3(-0.3, 4.4, 0.1), new THREE.Vector3(0.6, 5.6, 0),
    ]);
    branches.push(taperedTube(trunk, 0.5, 0.22, 40, 14));

    const grow = (start, dir, length, radius, depth) => {
      const pts = [start.clone()], p = start.clone(), d = dir.clone();
      for (let k = 0; k < 4; k++) {
        d.x += (rand() - 0.5) * 0.5; d.z += (rand() - 0.5) * 0.5; d.y += (rand() - 0.5) * 0.3 + 0.04;
        d.normalize();
        p.addScaledVector(d, length / 4);
        pts.push(p.clone());
      }
      const curve = new THREE.CatmullRomCurve3(pts);
      branches.push(taperedTube(curve, radius, radius * 0.62, 10, 6));
      if (depth === 0) { tips.push(p.clone()); return; }
      for (let c = 0, n = depth > 2 ? 2 : 3; c < n; c++) {
        const axis = new THREE.Vector3(rand() - 0.5, rand() - 0.5, rand() - 0.5).normalize();
        const childDir = d.clone().applyAxisAngle(axis, 0.45 + rand() * 0.5);
        childDir.y = Math.max(childDir.y, -0.15);
        grow(curve.getPointAt(0.55 + rand() * 0.45), childDir.normalize(), length * (0.68 + rand() * 0.1), radius * 0.6, depth - 1);
      }
      if (depth <= 2) tips.push(p.clone());
    };
    grow(trunk.getPointAt(0.78), new THREE.Vector3(-1, 0.45, 0.15).normalize(), 2.6, 0.2, 4);
    grow(trunk.getPointAt(0.88), new THREE.Vector3(-0.5, 1, -0.3).normalize(), 2.2, 0.17, 4);
    grow(trunk.getPointAt(1.0), new THREE.Vector3(0.6, 1, 0.2).normalize(), 2.0, 0.15, 4);
    grow(trunk.getPointAt(0.95), new THREE.Vector3(1, 0.35, -0.2).normalize(), 1.8, 0.13, 3);
    grow(trunk.getPointAt(0.55), new THREE.Vector3(1, 0.25, 0.3).normalize(), 1.5, 0.11, 3);
    // Roots gripping the ground.
    for (let i = 0; i < 7; i++) {
      const a = (i / 7) * Math.PI * 2 + rand() * 0.5;
      const end = new THREE.Vector3(Math.cos(a) * (1.5 + rand()), -0.6, Math.sin(a) * (1.3 + rand() * 0.6));
      branches.push(taperedTube(new THREE.CatmullRomCurve3([new THREE.Vector3(0.2, 0.8, 0), new THREE.Vector3(end.x * 0.4, 0.2, end.z * 0.4), end]), 0.26, 0.05, 14, 7));
    }

    // Dark cherry bark (a photo scan of real sakura bark).
    const tree = new THREE.Group();
    const wood = new THREE.Mesh(mergeGeometries(branches), triplanar(new THREE.MeshStandardMaterial({
      color: '#57524c', roughness: 0.95,
    }), 'bark', { scale: 0.9, space: 'object' }));
    wood.castShadow = wood.receiveShadow = true;
    tree.add(wood);

    // Clouds of blossom round every branch tip.
    const perTip = 34;
    const blossoms = new THREE.InstancedMesh(flowerGeometry(), blossomMaterial, tips.length * perTip);
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), sc = new THREE.Vector3(), p = new THREE.Vector3(), c = new THREE.Color();
    let n = 0;
    for (const tip of tips) {
      for (let i = 0; i < perTip; i++) {
        p.set(rand() - 0.5, (rand() - 0.3) * 0.8, rand() - 0.5).multiplyScalar(1.25).add(tip);
        q.setFromEuler(e.set(rand() * 6.28, rand() * 6.28, rand() * 6.28));
        sc.setScalar(0.08 + rand() * 0.06);
        blossoms.setMatrixAt(n, m.compose(p, q, sc));
        blossoms.setColorAt(n++, pickBlossom(c));
      }
    }
    blossoms.castShadow = true;
    tree.add(blossoms);
    tree.userData.tips = tips;
    return tree;
  }

  // Thousands of small grass tufts in shades of grey, thicker away from paths.
  function createGrass(R) {
    const blades = [];
    for (let i = 0; i < 12; i++) {
      const h = 0.14 + Math.random() * 0.12;
      const g = new THREE.PlaneGeometry(0.04, h, 1, 3);
      const p = g.attributes.position;
      for (let k = 0; k < p.count; k++) {
        const t = (p.getY(k) + h / 2) / h;
        p.setX(k, p.getX(k) * (1 - t));             // taper to a point
        p.setZ(k, t * t * 0.08);                     // bend over
      }
      g.translate(0, h / 2, 0);
      g.rotateY((i / 12) * Math.PI * 2 + Math.random() * 0.4);
      g.translate((Math.random() - 0.5) * 0.12, 0, (Math.random() - 0.5) * 0.12);
      blades.push(g);
    }
    const geo = mergeGeometries(blades);
    const count = 6000;
    const grass = new THREE.InstancedMesh(geo, new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.9, side: THREE.DoubleSide }), count);
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), p = new THREE.Vector3(), c = new THREE.Color();
    let n = 0;
    for (let tries = 0; n < count && tries < 20000; tries++) {
      const a = Math.random() * Math.PI * 2, d = R + 0.55 + Math.pow(Math.random(), 1.6) * 11;
      const x = Math.cos(a) * d, z = Math.sin(a) * d;
      if (noise(x * 0.5, z * 0.5) < 0.35) continue;       // leave bare patches
      if (Math.abs(x) < 1.6 && z < -R && z > -20) continue;   // the path to the village
      const k = 0.6 + Math.random() * 0.9;
      p.set(x, terrainHeight(x, z) - 0.02, z);
      grass.setMatrixAt(n, m.compose(p, q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.random() * 6), sc.set(k, k * (0.7 + Math.random() * 0.6), k)));
      grass.setColorAt(n++, c.setScalar(0.03 + Math.random() * 0.06));
    }
    grass.count = n;
    grass.receiveShadow = true;
    scene.add(grass);
  }

  // Moss under the tree, stepping stones to the village path, shrubs on the
  // lawn's edge, irises at the water and dark waxy lily pads.
  function createGardenDetails(R, tree) {
    const soft = (inner, outer) => canvasTexture(128, (g, size) => {
      const grad = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
      grad.addColorStop(inner, 'rgba(255,255,255,1)');
      grad.addColorStop(outer, 'rgba(255,255,255,0)');
      g.fillStyle = grad;
      g.fillRect(0, 0, size, size);
    });
    const moss = new THREE.Mesh(new THREE.CircleGeometry(2.6, 32), new THREE.MeshStandardMaterial({
      color: '#2a2a2a', roughness: 1, transparent: true, opacity: 0.55, alphaMap: soft(0.3, 1), depthWrite: false,
    }));
    moss.rotation.x = -Math.PI / 2;
    moss.position.set(tree.position.x, 0.045, tree.position.z);
    moss.receiveShadow = true;
    scene.add(moss);

    // Stepping stones from the rim to the path down to the village.
    const stoneGeo = new THREE.CylinderGeometry(1, 1.05, 0.12, 9);
    const sp = stoneGeo.attributes.position;
    for (let k = 0; k < sp.count; k++) {
      const r = 0.8 + hash(Math.round(sp.getX(k) * 9), Math.round(sp.getZ(k) * 9)) * 0.3;
      sp.setX(k, sp.getX(k) * r); sp.setZ(k, sp.getZ(k) * r * 0.8);
    }
    stoneGeo.computeVertexNormals();
    const stoneMat = triplanar(new THREE.MeshStandardMaterial({ color: '#4a4a4a', roughness: 0.9 }), 'rock', { scale: 0.8 });
    for (let z = -R - 1.1, i = 0; z > -18.5; z -= 1.05, i++) {
      const st = new THREE.Mesh(stoneGeo, stoneMat);
      const x = Math.sin(i * 1.7) * 0.35;
      st.position.set(x, terrainHeight(x, z) + 0.02, z);
      st.rotation.y = i * 1.3;
      st.scale.setScalar(0.36 + hash(i, 3) * 0.1);
      st.receiveShadow = true;
      scene.add(st);
    }

    // Round shrubs, clipped like a Japanese garden, dotted around the lawn's edge.
    const bushGeo = mergeVertices(new THREE.IcosahedronGeometry(1, 4));
    const bp = bushGeo.attributes.position, v = new THREE.Vector3();
    for (let k = 0; k < bp.count; k++) {
      v.fromBufferAttribute(bp, k);
      v.multiplyScalar(0.88 + noise(v.x * 4 + 5, v.z * 4 + v.y * 3) * 0.18 + noise(v.x * 14, v.z * 14 + v.y * 9) * 0.06);
      bp.setXYZ(k, v.x, v.y * 0.65, v.z);
    }
    bushGeo.computeVertexNormals();
    const bushes = new THREE.InstancedMesh(bushGeo, triplanar(new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.95 }), 'ground', { scale: 0.5, macro: 0.2 }), 40);
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), p = new THREE.Vector3(), c = new THREE.Color();
    let n = 0;
    for (let tries = 0; n < 40 && tries < 3000; tries++) {
      const a = Math.random() * Math.PI * 2, d = 13 + Math.random() * 10;
      const x = Math.cos(a) * d * 1.2, z = Math.sin(a) * d;
      if (z > 6 || Math.abs(x) < 3 || terrainHeight(x, z) < -0.5) continue;
      if (noise(x * 0.3, z * 0.3) < 0.45) continue;            // in loose groups, not a hedge
      const k = 0.35 + Math.random() * 0.45;
      p.set(x, terrainHeight(x, z) + k * 0.2, z);
      bushes.setMatrixAt(n, m.compose(p, q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.random() * 6), sc.set(k * 1.2, k, k)));
      bushes.setColorAt(n++, c.setScalar(0.04 + Math.random() * 0.05));
    }
    bushes.count = n;
    bushes.castShadow = bushes.receiveShadow = true;
    scene.add(bushes);

    // Irises: tall sword leaves in clumps at the back of the pond.
    const leaves = [];
    for (let i = 0; i < 9; i++) {
      const h = 0.7 + Math.random() * 0.5;
      const g = new THREE.PlaneGeometry(0.07, h, 1, 4);
      const lp = g.attributes.position;
      for (let k = 0; k < lp.count; k++) {
        const t = (lp.getY(k) + h / 2) / h;
        lp.setX(k, lp.getX(k) * (1 - t * 0.8));
        lp.setZ(k, t * t * 0.15);
      }
      g.translate(0, h / 2, 0);
      g.rotateY(Math.random() * Math.PI * 2);
      g.rotateZ((Math.random() - 0.5) * 0.4);
      leaves.push(g);
    }
    const irisGeo = mergeGeometries(leaves);
    const irisMat = new THREE.MeshStandardMaterial({ color: '#1a1a1a', roughness: 0.8, side: THREE.DoubleSide });
    for (const a of [3.45, 3.7, 4.3, 4.55, 5.0, 5.9, 6.15, 0.05]) {
      const iris = new THREE.Mesh(irisGeo, irisMat);
      iris.position.set(Math.cos(a) * (R + 0.65), 0, Math.sin(a) * (R + 0.65));
      iris.rotation.y = a * 5;
      iris.scale.setScalar(0.8 + hash(a * 10, 1) * 0.5);
      iris.castShadow = true;
      scene.add(iris);
    }

    // Lily pads in clusters: dark, waxy, each with its notch.
    const padGeo = new THREE.CircleGeometry(1, 28, 0.25, Math.PI * 2 - 0.5).rotateX(-Math.PI / 2);
    const padMat = new THREE.MeshPhysicalMaterial({ color: '#1e1e1e', roughness: 0.3, clearcoat: 0.8, side: THREE.DoubleSide });
    for (const [a, count] of [[2.6, 4], [0.4, 3], [4.4, 5]]) {
      for (let i = 0; i < count; i++) {
        const pad = new THREE.Mesh(padGeo, padMat);
        const ang = a + (i - count / 2) * 0.1, d = R - 0.7 - hash(a, i) * 0.8;
        pad.position.set(Math.cos(ang) * d, 0.012 + i * 0.001, Math.sin(ang) * d);
        pad.rotation.y = hash(i, a) * 6.28;
        pad.scale.setScalar(0.18 + hash(a + i, 7) * 0.22);
        pad.renderOrder = 3;
        pad.receiveShadow = true;
        scene.add(pad);
      }
    }
  }

  // -------------------------------------------------------------------------
  // Garden: cherry tree, rocks, ferns, lilies
  // -------------------------------------------------------------------------
  async function createGarden() {
    const R = CONFIG.pondRadius;
    const [rockSet, fern, lily] = await Promise.all(['rocks', 'fern', 'lily'].map(loadModel));

    const tree = createCherryTree();
    tree.scale.setScalar(1.0);
    tree.position.set(-R - 1.2, 0, -2.4);
    tree.rotation.y = Math.PI - 0.5;     // the crown leans out over the pond
    scene.add(tree);

    // Rocks in odd-numbered groups, half sunk into the ground, like a real garden.
    // Real scanned rocks, each one different, half sunk into the ground.
    prepare(rockSet.scene, { shade: 0.6 });
    const rockParts = [];
    rockSet.scene.traverse((o) => { if (o.isMesh) rockParts.push(o); });
    let k = 0;
    for (const [a, n] of [[0.2, 3], [1.05, 1], [2.25, 3], [3.75, 5], [5.25, 3]]) {
      for (let i = 0; i < n; i++, k++) {
        const src = rockParts[(k * 5 + 2) % rockParts.length].clone();
        src.position.set(0, 0, 0);
        const big = i === Math.floor(n / 2) ? 1.25 : 0.55 + (k % 3) * 0.18;
        const r = fit(src, { width: 1.5 * big });
        const ang = a + (i - (n - 1) / 2) * 0.2 + Math.sin(k * 7.3) * 0.05;
        const dist = R + 1.3 + Math.sin(k * 3.1) * 0.5 + (i % 2) * 0.6;
        r.position.set(Math.cos(ang) * dist, -0.25 * big, Math.sin(ang) * dist);
        r.rotation.set((hash(k, 1) - 0.5) * 0.4, k * 2.4, (hash(k, 2) - 0.5) * 0.4);
        scene.add(r);
      }
    }
    createGrass(R);
    createGardenDetails(R, tree);

    const ferns = fit(prepare(fern.scene, { shade: 0.7 }), { width: 2.4 });
    for (const [a, s] of [[2.3, 1], [2.9, 0.8], [3.5, 0.9], [4.2, 1.1], [4.9, 0.8], [0.9, 0.8], [1.5, 1], [5.6, 0.9], [6.1, 0.7]]) {
      const f = ferns.clone();
      f.position.set(Math.cos(a) * (R + 2.4), 0, Math.sin(a) * (R + 2.4));
      f.rotation.y = a * 3 + hash(a, 2) * 2;
      f.scale.set(s * (0.7 + hash(a, 5) * 0.6), s * (0.6 + hash(a, 9) * 0.8), s * (0.7 + hash(a, 5) * 0.6));
      f.position.y = -0.05;
      scene.add(f);
    }

    // Lilies stay near the rim so the symbol stays clear.
    const lilies = [];
    const lilyModel = fit(prepare(lily.scene, { shade: 0.55 }), { width: 1.2 });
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
  // Overlapping rows of scales, drawn once and used as a bump map on the body.
  // The head (the first fifth of the body) stays smooth.
  function scaleTexture() {
    const W = 512, H = 1024;
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    const g = c.getContext('2d');
    g.fillStyle = '#ffffff';
    g.fillRect(0, 0, W, H);
    const cols = 26, size = W / cols;
    for (let row = 0; row * size * 0.55 < H; row++) {
      const y = H * 0.2 + row * size * 0.55;
      for (let col = -1; col <= cols; col++) {
        const x = (col + (row % 2) * 0.5) * size;
        const grad = g.createRadialGradient(x, y - size * 0.35, 0, x, y - size * 0.35, size * 0.75);
        grad.addColorStop(0, '#ffffff');
        grad.addColorStop(0.75, '#bdbdbd');
        grad.addColorStop(1, '#6a6a6a');
        g.fillStyle = grad;
        g.beginPath();
        g.arc(x, y - size * 0.35, size * 0.72, 0, Math.PI);
        g.fill();
      }
    }
    const t = new THREE.CanvasTexture(c);
    t.wrapS = THREE.RepeatWrapping;
    return t;
  }

  // The koi swims by bending its body in a travelling wave; its fins and tail
  // ripple more the further they are from the body. (Model: head at +z.)
  function addSwim(material, uniforms) {
    const before = material.onBeforeCompile;
    material.onBeforeCompile = (shader) => {
      if (before) before(shader);
      shader.uniforms.swimTime = uniforms.time;
      shader.uniforms.swimTurn = uniforms.turn;
      shader.vertexShader = 'uniform float swimTime;\nuniform float swimTurn;\n' + shader.vertexShader.replace('#include <begin_vertex>', `
        vec3 transformed = vec3(position);
        float back = clamp((1.0 - transformed.z) / 2.0, 0.0, 2.0);       // 0 at the snout, 1 at the tail root
        float sway = sin(swimTime * 3.2 - back * 3.4) * 0.13 * back * back;
        float off = length(transformed.xy);                                  // how far into a fin
        transformed.x += sway + swimTurn * back * back * 0.35;
        transformed.y += sin(swimTime * 2.6 - back * 4.0 + transformed.x * 3.0) * 0.06 * smoothstep(0.25, 1.0, off + back * 0.4);
      `);
    };
    material.customProgramCacheKey = () => 'koi-swim';
  }

  async function createKoi() {
    const gltf = await loadModel('koi');
    const scales = scaleTexture();
    const make = (color, sign, phase) => {
      const model = gltf.scene.clone(true);
      const uniforms = { time: { value: 0 }, turn: { value: 0 } };
      const dark = new THREE.Color(color).getHSL({}).l < 0.5;
      model.traverse((o) => {
        if (!o.isMesh) return;
        const name = o.material.name;
        const mat = new THREE.MeshPhysicalMaterial({
          color: name === 'koi_eye' ? (dark ? '#3a3a3a' : '#050505') : color,
          // Porcelain: soft and matte on the white koi, a glazed sheen on the black one.
          roughness: name === 'koi_eye' ? 0.1 : dark ? 0.32 : 0.55,
          clearcoat: dark ? 0.7 : 0.2, clearcoatRoughness: 0.3,
          sheen: dark ? 0.3 : 0.6, sheenColor: '#ffffff',
          emissive: dark || name === 'koi_eye' ? '#000000' : '#4a4a4a',   // porcelain glows faintly
          side: name === 'koi_fin' ? THREE.DoubleSide : THREE.FrontSide,
          transparent: name === 'koi_fin', opacity: name === 'koi_fin' ? 0.72 : 1,
        });
        if (name === 'koi_body') { mat.bumpMap = scales; mat.bumpScale = 1.2; }
        addSwim(mat, uniforms);
        const depth = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking });
        addSwim(depth, uniforms);
        o.material = mat;
        o.customDepthMaterial = depth;
        o.castShadow = true;
        o.frustumCulled = false;        // the swim moves vertices outside the model's bounds
      });
      model.scale.setScalar(CONFIG.koiSize * 0.5);   // the model is 2 units from snout to tail root
      const holder = new THREE.Group();
      holder.add(model);
      scene.add(holder);
      return { holder, uniforms, sign, phase, target: null, feedUntil: 0, wake: 0, heading: 0, turn: 0 };
    };
    // sign +1: the white koi, in the black half; sign -1: the black koi, in the white half.
    return [make(CONFIG.koiColors[0], 1, 0), make(CONFIG.koiColors[1], -1, 0.5)];
  }

  const tmp = new THREE.Vector3(), UP = new THREE.Vector3(0, 1, 0);
  function updateKoi(fish, pivot, dt, t, water) {
    for (const f of fish) {
      const pos = f.holder.position;
      let goal;
      if (f.target && t < f.feedUntil) {
        goal = f.target;
      } else {
        f.target = null;
        // Chase a point just ahead of its dot: the two koi follow each other
        // round the circle, head to tail, as the symbol turns.
        goal = dotPosition(pivot, f.sign, tmp).applyAxisAngle(UP, Math.sign(CONFIG.yinYangTurnSpeed) * 0.45);
      }
      const delta = goal.clone().sub(pos).setY(0);
      const dist = delta.length();
      let diff = 0;
      if (dist > 0.05) {
        diff = Math.atan2(delta.x, delta.z) - f.heading;
        diff = Math.atan2(Math.sin(diff), Math.cos(diff));
        f.heading += diff * Math.min(1, dt * 2.2);
        const speed = (f.target ? 1.2 : 0.7) * Math.min(1, dist);
        pos.x += Math.sin(f.heading) * speed * dt;
        pos.z += Math.cos(f.heading) * speed * dt;
      }
      // Bend the body into the turn, and beat faster when chasing food.
      f.turn += (THREE.MathUtils.clamp(-diff * 1.5, -1, 1) - f.turn) * Math.min(1, dt * 3);
      f.uniforms.turn.value = f.turn;
      f.uniforms.time.value += dt * (f.target ? 1.8 : 1);
      pos.y = -0.34 + Math.sin(t * 1.3 + f.phase * 7) * 0.04;
      f.holder.rotation.set(0, f.heading, Math.sin(t * 2 + f.phase * 9) * 0.03);
      f.wake -= dt;
      if (f.wake <= 0) { water.addRipple(pos.x, pos.z, 0.22); f.wake = 1.3; }
    }
  }

  // -------------------------------------------------------------------------
  // Cherry petals that fall, land and drift on the water
  // -------------------------------------------------------------------------
  function createLeaves(tree) {
    const count = CONFIG.fallingPetals;
    const mesh = new THREE.InstancedMesh(singlePetalGeometry(), blossomMaterial, count);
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
      l.fall = 0.16 + Math.random() * 0.16;
      l.rot.set(Math.random() * 6, Math.random() * 6, Math.random() * 6);
      l.spin.set(Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5).multiplyScalar(3);
      l.phase = Math.random() * 100;
      l.floating = 0;
    };
    for (let i = 0; i < count; i++) {
      const l = { pos: new THREE.Vector3(), rot: new THREE.Euler(), spin: new THREE.Vector3(), fall: 0, phase: 0, floating: 0 };
      spawn(l, true);
      leaves.push(l);
      mesh.setColorAt(i, pickBlossom(color));
    }
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), scale = new THREE.Vector3(0.1, 0.1, 0.1);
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
            if (l.floating > (onPond ? 40 : 30)) spawn(l, false);    // petals gather and linger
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
  // White birds gliding in wide circles over the valley
  // -------------------------------------------------------------------------
  async function createBirds() {
    let gltf;
    try { gltf = await gltfLoader.loadAsync(CONFIG.birdModel); } catch (err) { console.warn('Birds did not load.', err); return []; }
    const source = gltf.scene.children[0];
    const span = new THREE.Box3().setFromObject(source).getSize(new THREE.Vector3());
    // Flat white, like birds left as bare paper in an ink painting.
    const material = new THREE.MeshBasicMaterial({ color: '#f0f0f0', side: THREE.DoubleSide, transparent: true, opacity: 0.85 });
    const birds = [];
    for (let i = 0; i < CONFIG.birds; i++) {
      const bird = source.clone();
      bird.traverse((o) => { if (o.isMesh) o.material = material; });
      bird.scale.setScalar((1.3 + Math.random() * 0.4) / Math.max(span.x, span.z));
      const mixer = new THREE.AnimationMixer(bird);
      const action = mixer.clipAction(gltf.animations[0]);
      action.timeScale = 0.32 + Math.random() * 0.12;   // slow, gentle wingbeats
      action.startAt(-Math.random()).play();
      scene.add(bird);
      birds.push({
        bird, mixer,
        cx: -10 + i * 4, cz: -34 - (i % 3) * 8,
        radius: 14 + i * 3, height: 12 + (i % 3) * 2.5,
        speed: (0.045 + Math.random() * 0.02) * (i % 2 ? 1 : -1),
        angle: Math.random() * Math.PI * 2,
      });
    }
    return birds;
  }

  function updateBirds(birds, dt, t) {
    for (const b of birds) {
      b.mixer.update(dt);
      b.angle += b.speed * dt;
      const x = b.cx + Math.cos(b.angle) * b.radius, z = b.cz + Math.sin(b.angle) * b.radius * 0.5;
      const y = b.height + Math.sin(t * 0.3 + b.radius) * 0.8;
      const ahead = b.angle + Math.sign(b.speed) * 0.05;
      b.bird.position.set(x, y, z);
      b.bird.lookAt(b.cx + Math.cos(ahead) * b.radius, y, b.cz + Math.sin(ahead) * b.radius * 0.5);
      b.bird.rotateZ(-Math.sign(b.speed) * 0.2);     // bank into the turn
    }
  }

  // -------------------------------------------------------------------------
  // Build everything
  // -------------------------------------------------------------------------
  await loadSurfaces(renderer);
  createTerrain();
  createPines(createPaths());
  createRidges();
  const mist = createMist();
  const pond = createPond();
  const [, , water, garden, fish, smoke, birds] = await Promise.all([
    setupSky(), createMoon(), createWater(), createGarden(), createKoi(), createVillage(), createBirds(),
  ]);
  const stars = createStars();
  const leaves = createLeaves(garden.tree);
  makeMonochrome(scene);
  captureSky();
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

  const foodMat = new THREE.MeshStandardMaterial({ color: '#bdbdbd', roughness: 0.8 });
  foodMat.onBeforeCompile = MONO;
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
    if (DEBUG_CAM) { camera.position.set(...DEBUG_CAM.slice(0, 3)); camera.lookAt(...DEBUG_CAM.slice(3, 6)); }

    gust = Math.max(0, gust - dt * 0.7);
    wind.set(0.18 + Math.sin(t * 0.27) * 0.12 + gust * 1.6, 0, Math.sin(t * 0.19) * 0.1);

    pond.pivot.rotation.y += dt * CONFIG.yinYangTurnSpeed;
    garden.tree.rotation.z = Math.sin(t * 0.5) * 0.006 + gust * 0.01;
    garden.lilies.forEach((l, i) => { l.position.y = -0.12 + Math.sin(t * 0.8 + i) * 0.01; });
    for (const b of mist) b.mesh.material.map.offset.x += dt * b.speed;
    smoke.update(t);
    stars.rotation.y += dt * 0.002;

    updateKoi(fish, pond.pivot, dt, t, water);
    updateBirds(birds, dt, t);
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
    grainEl.style.backgroundPosition = `${(Math.random() * 160) | 0}px ${(Math.random() * 160) | 0}px`;
  }

  // Film grain: one tile of noise, shifted to a random spot every frame.
  const grainEl = document.getElementById('grain');
  const grainTile = document.createElement('canvas');
  grainTile.width = grainTile.height = 160;
  const gctx = grainTile.getContext('2d'), gimg = gctx.createImageData(160, 160);
  for (let i = 0; i < gimg.data.length; i += 4) {
    const v = Math.random() * 255;
    gimg.data[i] = gimg.data[i + 1] = gimg.data[i + 2] = v;
    gimg.data[i + 3] = 255;
  }
  gctx.putImageData(gimg, 0, 0);
  grainEl.style.backgroundImage = `url(${grainTile.toDataURL()})`;

  document.getElementById('veil').classList.add('gone');
  setPaused(document.hidden);
})().catch((err) => {
  console.error(err);
  const box = document.getElementById('error');
  box.textContent = 'The wallpaper did not start:\n\n' + (err && (err.stack || err.message) || err);
  box.hidden = false;
});
