/**
 * VRM 3D model renderer — source file bundled by esbuild.
 * Exposes window.VRM + dispatches 'vrm-ready' event.
 */
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";

let renderer, scene, camera, clock, vrm, mixer;
let currentExpression = null;
let blinkTimer = 0;
let animId = null;
let elapsedTime = 0;

const EXPRESSION_MAP = {
  happy:     "happy",
  sad:       "sad",
  angry:     "angry",
  sleepy:    "relaxed",
  surprised: "surprised",
  neutral:   "neutral",
};

function init(canvas, modelPath) {
  return new Promise((resolve, reject) => {
    clock = new THREE.Clock();

    renderer = new THREE.WebGLRenderer({
      canvas,
      alpha: true,
      antialias: true,
    });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    // Prevent tone mapping from darkening the scene
    renderer.toneMapping = THREE.NoToneMapping;

    scene = new THREE.Scene();

    camera = new THREE.PerspectiveCamera(
      20, window.innerWidth / window.innerHeight, 0.1, 20
    );
    camera.position.set(0, 1.35, 2.5);
    camera.lookAt(0, 1.2, 0);

    // Bright, even lighting — no harsh shadows
    const ambient = new THREE.AmbientLight(0xffffff, 2.0);
    scene.add(ambient);
    // Key light (front-above)
    const key = new THREE.DirectionalLight(0xffffff, 1.5);
    key.position.set(0.5, 2, 2);
    scene.add(key);
    // Fill light (left side)
    const fill = new THREE.DirectionalLight(0xfff0f0, 0.8);
    fill.position.set(-2, 1, 1);
    scene.add(fill);
    // Rim light (behind)
    const rim = new THREE.DirectionalLight(0xeeeeff, 0.5);
    rim.position.set(0, 1, -2);
    scene.add(rim);

    const loader = new GLTFLoader();
    loader.register((parser) => new VRMLoaderPlugin(parser));

    const onLoad = (gltf) => {
        vrm = gltf.userData.vrm;
        if (!vrm) { reject(new Error("No VRM data in file")); return; }

        VRMUtils.rotateVRM0(vrm);
        scene.add(vrm.scene);

        // Auto-frame on head bone
        const head = vrm.humanoid?.getNormalizedBoneNode("head");
        if (head) {
          const headPos = new THREE.Vector3();
          head.getWorldPosition(headPos);
          camera.position.set(0, headPos.y, 2.2);
          camera.lookAt(0, headPos.y - 0.05, 0);
        }

        mixer = new THREE.AnimationMixer(vrm.scene);
        startLoop();
        resolve(vrm);
    };
    const onError = (err) => reject(err);

    if (typeof modelPath === "string") {
      loader.load(modelPath, onLoad, undefined, onError);
    } else {
      loader.parse(modelPath, "", onLoad, onError);
    }
  });
}

// ─── Procedural idle animation ───────────────────────────
function applyIdleMotion(dt) {
  if (!vrm?.humanoid) return;
  elapsedTime += dt;

  // Gentle breathing: spine sways slightly
  const spine = vrm.humanoid.getNormalizedBoneNode("spine");
  if (spine) {
    spine.rotation.x = Math.sin(elapsedTime * 1.2) * 0.008;
    spine.rotation.z = Math.sin(elapsedTime * 0.7) * 0.003;
  }

  // Subtle head movement
  const head = vrm.humanoid.getNormalizedBoneNode("head");
  if (head) {
    head.rotation.x = Math.sin(elapsedTime * 0.8 + 0.5) * 0.015;
    head.rotation.y = Math.sin(elapsedTime * 0.5) * 0.02;
    head.rotation.z = Math.sin(elapsedTime * 0.6 + 1.0) * 0.005;
  }

  // Arms slightly down from T-pose → relaxed A-pose
  const leftUpper = vrm.humanoid.getNormalizedBoneNode("leftUpperArm");
  const rightUpper = vrm.humanoid.getNormalizedBoneNode("rightUpperArm");
  if (leftUpper) {
    leftUpper.rotation.z = 0.4 + Math.sin(elapsedTime * 0.9) * 0.01;
  }
  if (rightUpper) {
    rightUpper.rotation.z = -0.4 + Math.sin(elapsedTime * 0.9 + 0.3) * 0.01;
  }

  // Slight forearm bend
  const leftLower = vrm.humanoid.getNormalizedBoneNode("leftLowerArm");
  const rightLower = vrm.humanoid.getNormalizedBoneNode("rightLowerArm");
  if (leftLower) leftLower.rotation.y = -0.15;
  if (rightLower) rightLower.rotation.y = 0.15;
}

function startLoop() {
  function tick() {
    animId = requestAnimationFrame(tick);
    const dt = clock.getDelta();

    if (vrm) {
      blinkTimer -= dt;
      if (blinkTimer <= 0) {
        doBlink();
        blinkTimer = 3 + Math.random() * 4;
      }
      applyIdleMotion(dt);
      vrm.update(dt);
    }
    if (mixer) mixer.update(dt);
    renderer.render(scene, camera);
  }
  tick();
}

function doBlink() {
  if (!vrm?.expressionManager) return;
  vrm.expressionManager.setValue("blink", 1.0);
  setTimeout(() => {
    if (vrm?.expressionManager) {
      vrm.expressionManager.setValue("blink", 0.0);
    }
  }, 120);
}

function setExpression(emotion) {
  if (!vrm?.expressionManager) return;
  if (currentExpression && currentExpression !== "neutral") {
    vrm.expressionManager.setValue(currentExpression, 0);
  }
  const name = EXPRESSION_MAP[emotion] || "neutral";
  if (name !== "neutral") {
    vrm.expressionManager.setValue(name, 1.0);
  }
  currentExpression = name;
}

function setMouthOpen(value) {
  if (!vrm?.expressionManager) return;
  vrm.expressionManager.setValue("aa", Math.min(1, Math.max(0, value)));
}

function resize() {
  if (!renderer) return;
  renderer.setSize(window.innerWidth, window.innerHeight);
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
}

function dispose() {
  if (animId) cancelAnimationFrame(animId);
  if (vrm) {
    VRMUtils.deepDispose(vrm.scene);
    scene.remove(vrm.scene);
    vrm = null;
  }
  if (renderer) {
    renderer.dispose();
    renderer = null;
  }
}

window.addEventListener("resize", resize);
window.VRM = { init, setExpression, setMouthOpen, dispose, resize };
window.dispatchEvent(new Event("vrm-ready"));
