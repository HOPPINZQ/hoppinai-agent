/* globe.js：地图套件的夜间地球（three.js，lib/vendor/ 由 geo.py --globe 生成），跑在 beat 时钟上，横竖两种
   舞台（SW x SH）都适用。整部影片一个 WebGL canvas，通过 foreignObject 移入每个 beat 的面板，所以 beat 不会
   堆积上下文。相机是正交的：半径 1 的地球在 H 下显示为 450 / H 舞台像素（舞台短边的一半），纸地图
   （map.js 的 paperMap，同样在经纬度上的正交视图）接受完全相同的 view 对象：镜头可以从地球无缝交给地图。
   贴图是 ../img/night.webp（NASA Black Marble）。由 loadGlobe()（map.js）加载，通过 globeShot() 使用；
   window.Globe = { canvas, draw, mount, dot, arc, vec, clearMarks }。
   控制台：Chromium 会记录 "GPU stall due to ReadPixels"（导出截图需要 preserveDrawingBuffer）：无害。 */
import * as THREE from './vendor/three.module.js';

const W = SW, Hpx = SH, R0 = Math.min(SW, SH) / 2, DEG = Math.PI / 180;
const canvas = document.createElement('canvas');
canvas.width = W; canvas.height = Hpx;
canvas.style.cssText = `width:${W}px;height:${Hpx}px;display:block`;
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.outputColorSpace = THREE.SRGBColorSpace;
const scene = new THREE.Scene();
const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, .01, 100);

// 经纬度（度）换算成单位球面上的点，与 SphereGeometry 的 UV 一致（经度 -180 处 u = 0，北朝上）
const vec = (lon, lat, r = 1) => new THREE.Vector3(
  r * Math.cos(lat * DEG) * Math.cos(lon * DEG), r * Math.sin(lat * DEG), -r * Math.cos(lat * DEG) * Math.sin(lon * DEG));

const loader = new THREE.TextureLoader();
// 贴图上传与着色器编译在页面加载时完成：若留到第一次渲染，地球首次出现的帧会卡 250-350 ms
   // （任何地球不是第一个镜头的影片都会遇到）
const warm = () => { renderer.initTexture(night); renderer.compile(scene, cam); window.GLOBE_READY = true; };
const night = loader.load(new URL('../img/night.webp', import.meta.url).href, warm, undefined,
  () => { console.error('globe.js: no ../img/night.webp (geo.py --globe makes it)'); window.GLOBE_READY = true; });
night.colorSpace = THREE.SRGBColorSpace;
night.anisotropy = renderer.capabilities.getMaxAnisotropy();

const earth = new THREE.Mesh(new THREE.SphereGeometry(1, 160, 120), new THREE.ShaderMaterial({
  uniforms: { map: { value: night }, gain: { value: 1.6 }, tint: { value: new THREE.Color('#ffcf8a') }, sea: { value: new THREE.Color('#06101c') } },
  // 每个 varying 都会被片元着色器读取：未读取的 varying 会让 Firefox 在每个地球 beat 都发出警告
  vertexShader: `varying vec2 vUv; varying vec3 vN;
    void main() { vUv = uv; vN = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`,
  fragmentShader: `uniform sampler2D map; uniform float gain; uniform vec3 tint, sea; varying vec2 vUv; varying vec3 vN;
    void main() { vec3 c = texture2D(map, vUv).rgb; float l = max(c.r, max(c.g, c.b));
      vec3 lights = tint * pow(l, 1.4) * gain;
      float rim = pow(1. - max(dot(vN, vec3(0., 0., 1.)), 0.), 3.);
      vec3 col = sea + c * .35 + lights + vec3(.15, .35, .7) * rim * .35;
      gl_FragColor = vec4(col, 1.);
      #include <colorspace_fragment>
    }`,
}));
scene.add(earth);

// 大气层：圆盘后的一层柔光，在边缘最亮，到 1.22 个半径处消失（一个面向相机的 sprite）
const air = (() => {
  const c = document.createElement('canvas'); c.width = c.height = 512; const x = c.getContext('2d');
  const g = x.createRadialGradient(256, 256, 0, 256, 256, 256), r0 = 1 / 1.22;
  g.addColorStop(0, 'rgba(90,150,255,0)'); g.addColorStop(r0 * .96, 'rgba(90,150,255,.0)'); g.addColorStop(r0, 'rgba(110,170,255,.55)');
  g.addColorStop(r0 + (1 - r0) * .3, 'rgba(80,140,255,.18)'); g.addColorStop(1, 'rgba(60,120,255,0)');
  x.fillStyle = g; x.fillRect(0, 0, 512, 512);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
  s.scale.setScalar(2.44); s.renderOrder = -1; return s;
})();
scene.add(air);

// 星星：远在后方固定不动的点，用独立的随机种子
const stars = (() => {
  let s = 7; const R = () => (s = (s * 16807) % 2147483647) / 2147483647;
  const p = [];
  for (let i = 0; i < 2500; i++) { const u = R() * 2 - 1, a = R() * Math.PI * 2, r = 40; p.push(r * Math.sqrt(1 - u * u) * Math.cos(a), r * u, r * Math.sqrt(1 - u * u) * Math.sin(a)); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
  return new THREE.Points(g, new THREE.PointsMaterial({ color: 0xc8d8ff, size: 1.6, sizeAttenuation: false, transparent: true, opacity: .7 }));
})();
scene.add(stars);

// 发光的点（有病例的城市）与弧线（病毒传播的路径）：只构建一次，由 draw() 显示
const dots = new THREE.Group(); scene.add(dots);
const dotTex = (() => { const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d');
  const g = x.createRadialGradient(32, 32, 0, 32, 32, 32); g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(.25, 'rgba(255,90,70,.95)'); g.addColorStop(1, 'rgba(255,40,30,0)');
  x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();
function dot(lon, lat) {
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: dotTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
  s.position.copy(vec(lon, lat, 1.002)); s.visible = false; dots.add(s); return s;
}
const arcs = new THREE.Group(); scene.add(arcs);
function arc(a, b, lift = .25, color = 0xff6a50) {
  const A = vec(...a), B = vec(...b), n = 96, pts = [];
  for (let i = 0; i <= n; i++) {
    const q = i / n, p = A.clone().lerp(B, q).normalize(), ang = A.angleTo(B);
    pts.push(p.multiplyScalar(1 + lift * ang / Math.PI * 2 * Math.sin(Math.PI * q) + .003));
  }
  const g = new THREE.BufferGeometry().setFromPoints(pts);
  const l = new THREE.Line(g, new THREE.LineBasicMaterial({ color, transparent: true, opacity: .95, blending: THREE.AdditiveBlending }));
  l.geometry.setDrawRange(0, 0); l._n = n + 1; arcs.add(l); return l;
}

/* 绘制一个视图：lon/lat 是屏幕中心对应的点（北朝上），H 是视图半高（按地球半径计）
   （1.15 让整个地球铺满画框），dx/dy 按屏幕像素平移画框，roll 以度为单位，`gain` 是城市灯光的增益；
   dotsOn(i) → 每个点 0..1，arcsOn(i) → 每条弧线已绘制的比例 0..1。 */
function draw({ lon = 0, lat = 0, H = 1.15, dx = 0, dy = 0, roll = 0, gain = 1.6, dotScale = .03 } = {}, dotsOn, arcsOn) {
  const k = R0 / H;   // 每个地球半径对应多少舞台像素
  cam.left = (-W / 2 - dx) / k; cam.right = (W / 2 - dx) / k; cam.top = (Hpx / 2 + dy) / k; cam.bottom = (-Hpx / 2 + dy) / k;
  cam.updateProjectionMatrix();
  cam.position.copy(vec(lon, lat, 10)); cam.up.set(0, 1, 0); cam.lookAt(0, 0, 0);
  if (roll) cam.rotateZ(roll * DEG);
  earth.material.uniforms.gain.value = gain;
  dots.children.forEach((s, i) => { const v = dotsOn ? dotsOn(i) : 0; s.visible = v > 0; s.material.opacity = v; s.scale.setScalar(dotScale * H * (.6 + .4 * v)); });
  arcs.children.forEach((l, i) => { const v = arcsOn ? arcsOn(i) : 0; l.visible = v > 0; l.geometry.setDrawRange(0, Math.round(l._n * v)); });
  stars.material.opacity = Math.min(.7, .7 * (H - .3) / .8);
  renderer.render(scene, cam);
}

// 把 canvas 放进面板：返回 foreignObject（像普通元素一样淡入淡出它）
function mount(p) {
  const fo = document.createElementNS('http://www.w3.org/2000/svg', 'foreignObject');
  fo.setAttribute('x', 0); fo.setAttribute('y', 0); fo.setAttribute('width', W); fo.setAttribute('height', Hpx);
  const g = G(p, {}); g.appendChild(fo); fo.appendChild(canvas);
  return g;
}

window.Globe = { canvas, draw, mount, dot, arc, vec, clearMarks };
// 重建的 beat 会重新画标记：释放旧标记的 GPU 缓冲（sprite 共用一个几何体，圆点共用一张贴图：保留）
function clearMarks() {
  for (const grp of [dots, arcs]) { for (const o of grp.children) { if (!o.isSprite) o.geometry.dispose(); o.material.dispose(); } grp.clear(); }
}
