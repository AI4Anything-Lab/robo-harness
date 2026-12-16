import * as T from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { buildModel, illuminate } from "./scene.js";

// Display-only. Pointer selections always go through the calibrated RGB-D view.
window.createStudioScene = (canvas, geometry) => {
  const context = canvas.getContext("webgl2", {
    alpha: true,
    antialias: true,
    preserveDrawingBuffer: true,
  });
  if (!context) return null;
  const renderer = new T.WebGLRenderer({ canvas, context, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  const scene = new T.Scene();
  illuminate(scene);
  const rim = new T.DirectionalLight(0x7cbfff, 1.35);
  rim.position.set(-1, 1, 2);
  scene.add(rim);
  const { robot, setFrame } = buildModel(geometry);
  scene.add(robot);
  function box(size, position, color, bevel = 0.007) {
    const block = new T.Mesh(
      new RoundedBoxGeometry(...size, 4, bevel),
      new T.MeshStandardMaterial({ color, roughness: 0.58, metalness: 0.13 }),
    );
    block.position.set(...position);
    block.receiveShadow = true;
    scene.add(block);
    return block;
  }
  box([0.8, 0.8, 0.039], [0, 0, 0.7804], 0x333944);
  box([0.782, 0.782, 0.005], [0, 0, 0.758], 0x7cf5ce, 0.002);
  box([0.778, 0.778, 0.042], [0, 0, 0.734], 0x191d27);
  box([0.235, 0.255, 0.2], [-0.56, 0, 0.81], 0x222833);
  box([0.258, 0.278, 0.024], [-0.56, 0, 0.9], 0x576677);
  box([0.258, 0.278, 0.004], [-0.56, 0, 0.883], 0x70d6c4);
  box([1.12, 0.84, 0.048], [-0.14, 0, 0.69], 0x171b22, 0.02);
  const grid = new T.GridHelper(0.78, 26, 0x55747c, 0x46505e);
  grid.rotation.x = Math.PI / 2;
  grid.position.z = 0.8002;
  scene.add(grid);
  const glow = new T.MeshBasicMaterial({
    color: 0x72ffca,
    depthTest: false,
    transparent: true,
    opacity: 0.95,
  });
  const path = new T.Line(
    new T.BufferGeometry(),
    new T.LineDashedMaterial({
      color: 0x85ffcf,
      dashSize: 0.009,
      gapSize: 0.005,
      depthTest: false,
      transparent: true,
    }),
  );
  path.frustumCulled = false;
  scene.add(path);
  const marker = new T.Mesh(new T.RingGeometry(0.027, 0.03, 48), glow);
  marker.renderOrder = 5;
  scene.add(marker);
  const camera = new T.PerspectiveCamera(32, 1, 0.02, 10);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, canvas);
  controls.maxPolarAngle = Math.PI * 0.48;
  controls.maxDistance = 3.8;
  controls.minDistance = 0.21;
  controls.enablePan = false;
  const views = {
    wide: [[-0.21, 0, 1.131], [0.54, -1, 0.41], 1.18],
    detail: [[0, 0, 0.917], [0.43, -1, 0.47], 0.39],
    top: [[0, 0, 0.817], [0, -0.001, 1], 0.54],
  };
  let current,
    view = "wide",
    queued = false;
  function render() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      if (current && canvas.clientWidth && !context.isContextLost()) renderer.render(scene, camera);
    });
  }
  function update(frame) {
    current = frame;
    setFrame(frame.poses.flat(), 0, view === "top");
    const points = [frame.hand, ...frame.waypoints].map((p) => new T.Vector3(...p));
    path.visible = points.length > 1;
    if (path.visible) {
      path.geometry.dispose();
      path.geometry = new T.BufferGeometry().setFromPoints(points);
      path.computeLineDistances();
      path.renderOrder = 4;
    }
    marker.visible = path.visible;
    const last = points.at(-1);
    marker.position.set(last.x, last.y, 0.802);
    render();
  }
  function reset(name) {
    view = name;
    const [aim, dir, h] = views[name];
    controls.target.set(...aim);
    camera.position
      .set(...dir)
      .setLength(h / 2 / Math.tan((camera.fov * Math.PI) / 360) / Math.min(1, camera.aspect / 0.96))
      .add(controls.target);
    controls.update();
    if (current) update(current);
  }
  function resize() {
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    reset(view);
  }
  controls.addEventListener("change", render);
  new ResizeObserver(resize).observe(canvas);
  resize();
  return { update, reset };
};
