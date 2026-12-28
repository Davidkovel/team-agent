// Farol 3D VRM Avatar Engine — 100% local (Three.js + @pixiv/three-vrm)
// Model: Seed-san (CC0 1.0 Universal, VRM Consortium) — see /hub/assets/AVATAR-LICENSE.txt
// Architecture inspired by moeru-ai/airi & Open-LLM-VTuber (MIT)

import * as THREE from "three";
import { GLTFLoader } from "three/addons/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";

const STATE_COLORS = {
  idle:      { rim: 0x24c9d1, key: 0xdff6ff, bg: 0x0b1117 },
  listening: { rim: 0x38b6ff, key: 0xe6f4ff, bg: 0x0a131c },
  thinking:  { rim: 0xf5543c, key: 0xffe4d6, bg: 0x160d0c },
  speaking:  { rim: 0x6ee7ff, key: 0xffffff, bg: 0x0a141d },
};

export class FarolAvatar {
  constructor(container, opts = {}) {
    this.container = container;
    this.modelUrl = opts.modelUrl || "/hub/assets/farol-avatar.vrm";
    this.maxFps = opts.maxFps || 36;
    this.state = "idle";
    this.vrm = null;
    this.loaded = false;
    this.externalLevel = 0;
    this.mouthOpen = 0;
    this.cameraMirror = false;
    this._camStream = null;
    this._fps = 0;
    this._frameCount = 0;
    this._fpsAt = performance.now();
    this._lastRender = 0;
    this._blinkTimer = 2.8 + Math.random() * 2.2;
    this._blinkPhase = 0;
    this._audioCtx = null;
    this._analyser = null;
    this._freqData = null;
    this._timeData = null;
    this._attachedEls = new WeakSet();
    this._viseme = { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 };
    this._initScene();
    this._loadModel();
    this._loop = this._loop.bind(this);
    this._raf = requestAnimationFrame(this._loop);
  }

  _initScene() {
    const w = Math.max(this.container.clientWidth || 260, 160);
    const h = Math.max(this.container.clientHeight || 220, 140);
    this.scene = new THREE.Scene();

    this.camera = new THREE.PerspectiveCamera(26, w / h, 0.1, 20);
    this.camera.position.set(0, 1.42, 1.05);
    this.camera.lookAt(0, 1.38, 0);

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.renderer.setSize(w, h, false);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.06;
    this.renderer.domElement.style.cssText = "width:100%;height:100%;display:block;";
    this.container.innerHTML = "";
    this.container.appendChild(this.renderer.domElement);

    // Sober studio lighting
    this.hemi = new THREE.HemisphereLight(0xdceeff, 0x16202a, 0.95);
    this.scene.add(this.hemi);

    this.keyLight = new THREE.DirectionalLight(0xeef6ff, 1.35);
    this.keyLight.position.set(1.2, 2.0, 2.2);
    this.scene.add(this.keyLight);

    this.rimLight = new THREE.DirectionalLight(STATE_COLORS.idle.rim, 1.45);
    this.rimLight.position.set(-1.6, 1.7, -1.2);
    this.scene.add(this.rimLight);

    this.fillLight = new THREE.PointLight(0x24c9d1, 0.55, 5);
    this.fillLight.position.set(0.8, 1.2, 1.1);
    this.scene.add(this.fillLight);

    this._ro = new ResizeObserver(() => this.resize());
    this._ro.observe(this.container);
  }

  resize() {
    if (!this.container || !this.renderer) return;
    const w = Math.max(this.container.clientWidth, 120);
    const h = Math.max(this.container.clientHeight, 120);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h, false);
  }

  async _loadModel() {
    const loader = new GLTFLoader();
    loader.register((parser) => new VRMLoaderPlugin(parser));
    try {
      const gltf = await loader.loadAsync(this.modelUrl);
      const vrm = gltf.userData.vrm;
      if (!vrm) throw new Error("VRM userData missing");
      VRMUtils.removeUnnecessaryVertices(gltf.scene);
      VRMUtils.removeUnnecessaryJoints(gltf.scene);
      vrm.scene.traverse((obj) => { if (obj.isMesh) obj.frustumCulled = false; });

      // VRM 0.x faces -Z, VRM 1.0 faces +Z: orient cleanly toward camera (+Z)
      if (vrm.meta?.metaVersion === "0") {
        VRMUtils.rotateVRM0(vrm);
      }

      this.vrm = vrm;
      this.scene.add(vrm.scene);
      this._applyNaturalPose();
      this._frameHead();
      this.loaded = true;
      this.container.dispatchEvent(new CustomEvent("avatar-ready", { detail: { vrm } }));
    } catch (err) {
      console.error("[FarolAvatar] load error:", err);
      this.container.dispatchEvent(new CustomEvent("avatar-error", { detail: { error: String(err) } }));
    }
  }

  _bone(name) {
    return this.vrm?.humanoid?.getNormalizedBoneNode(name) || null;
  }

  _applyNaturalPose() {
    const lua = this._bone("leftUpperArm");
    const rua = this._bone("rightUpperArm");
    const lla = this._bone("leftLowerArm");
    const rla = this._bone("rightLowerArm");
    if (lua) { lua.rotation.z = -1.18; lua.rotation.x = 0.06; }
    if (rua) { rua.rotation.z = 1.18; rua.rotation.x = 0.06; }
    if (lla) { lla.rotation.y = 0.22; lla.rotation.z = 0.14; }
    if (rla) { rla.rotation.y = -0.22; rla.rotation.z = -0.14; }
  }

  _frameHead() {
    const head = this._bone("head");
    const pos = new THREE.Vector3(0, 1.42, 0);
    if (head) {
      this.vrm.scene.updateMatrixWorld(true);
      head.getWorldPosition(pos);
    }
    this._headY = pos.y;
    this.camera.position.set(0, pos.y + 0.03, 1.10);
    this.camera.lookAt(0, pos.y - 0.03, 0);
  }

  setState(next) {
    if (!STATE_COLORS[next]) return;
    this.state = next;
  }

  setAudioLevel(level) {
    this.externalLevel = Math.max(0, Math.min(1, Number(level) || 0));
  }

  attachAudioElement(audioEl) {
    if (!audioEl || this._attachedEls.has(audioEl)) return;
    try {
      if (!this._audioCtx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        this._audioCtx = new AC();
        this._analyser = this._audioCtx.createAnalyser();
        this._analyser.fftSize = 512;
        this._analyser.smoothingTimeConstant = 0.42;
        this._freqData = new Uint8Array(this._analyser.frequencyBinCount);
        this._timeData = new Uint8Array(this._analyser.fftSize);
      }
      if (this._audioCtx.state === "suspended") {
        this._audioCtx.resume().catch(() => {});
      }
      const src = this._audioCtx.createMediaElementSource(audioEl);
      src.connect(this._analyser);
      this._analyser.connect(this._audioCtx.destination);
      this._attachedEls.add(audioEl);
    } catch (e) {
      console.warn("[FarolAvatar] WebAudio attach fallback:", e);
    }
  }

  async setCameraMirror(enabled) {
    this.cameraMirror = Boolean(enabled);
    if (!this.cameraMirror) {
      if (this._camStream) {
        this._camStream.getTracks().forEach((t) => t.stop());
        this._camStream = null;
      }
      return { ok: true, enabled: false };
    }
    try {
      this._camStream = await navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240, frameRate: 15 }, audio: false });
      return { ok: true, enabled: true };
    } catch (e) {
      this.cameraMirror = false;
      return { ok: false, enabled: false, error: "Sem permissão de câmara." };
    }
  }

  _sampleLipSync() {
    let rms = 0, low = 0, mid = 0, high = 0;
    if (this._analyser && this._freqData && this._timeData) {
      this._analyser.getByteTimeDomainData(this._timeData);
      let sum = 0;
      for (let i = 0; i < this._timeData.length; i++) {
        const v = (this._timeData[i] - 128) / 128;
        sum += v * v;
      }
      rms = Math.sqrt(sum / this._timeData.length);

      this._analyser.getByteFrequencyData(this._freqData);
      // With 48kHz / 512 FFT -> ~93.75 Hz per bin
      const avg = (a, b) => {
        let s = 0;
        for (let i = a; i <= b && i < this._freqData.length; i++) s += this._freqData[i];
        return s / ((b - a + 1) * 255);
      };
      low = avg(2, 7);    // ~190-650 Hz -> oh / ou
      mid = avg(8, 20);   // ~750-1900 Hz -> aa
      high = avg(21, 44); // ~2000-4100 Hz -> ih / ee
    }

    const energy = Math.max(rms * 3.8, this.externalLevel);
    const talking = this.state === "speaking" || energy > 0.045;
    if (!talking) {
      for (const k of Object.keys(this._viseme)) this._viseme[k] *= 0.72;
      this.mouthOpen *= 0.72;
      return;
    }

    // Formant-weighted viseme blend driven by real Duarte audio
    const tAa = Math.min(1, (mid * 1.45 + energy * 0.65));
    const tOh = Math.min(0.85, low * 1.25);
    const tIh = Math.min(0.75, high * 1.35);
    const tOu = Math.min(0.65, low * 0.75 * (1 - high));
    const tEe = Math.min(0.6, (mid * 0.4 + high * 0.8));

    const lerp = (cur, tgt, a) => cur + (tgt - cur) * a;
    this._viseme.aa = lerp(this._viseme.aa, tAa, 0.45);
    this._viseme.oh = lerp(this._viseme.oh, tOh, 0.40);
    this._viseme.ih = lerp(this._viseme.ih, tIh, 0.40);
    this._viseme.ou = lerp(this._viseme.ou, tOu, 0.35);
    this._viseme.ee = lerp(this._viseme.ee, tEe, 0.35);
    this.mouthOpen = Math.max(this._viseme.aa, this._viseme.oh * 0.8, this._viseme.ih * 0.6);
  }

  _setExpr(em, names, val) {
    for (const n of names) {
      try { em.setValue(n, val); } catch {}
    }
  }

  _loop(now) {
    this._raf = requestAnimationFrame(this._loop);
    if (document.hidden) return;
    const minDt = 1000 / this.maxFps;
    if (now - this._lastRender < minDt) return;
    const dt = Math.min((now - (this._lastRender || now)) / 1000, 0.1);
    this._lastRender = now;

    this._frameCount++;
    if (now - this._fpsAt >= 1000) {
      this._fps = Math.round((this._frameCount * 1000) / (now - this._fpsAt));
      this._frameCount = 0;
      this._fpsAt = now;
    }

    const t = now * 0.001;
    const sc = STATE_COLORS[this.state] || STATE_COLORS.idle;
    this.rimLight.color.lerp(new THREE.Color(sc.rim), 0.08);
    this.fillLight.color.lerp(new THREE.Color(sc.rim), 0.08);

    if (this.vrm) {
      this._sampleLipSync();

      // 1) Idle breathing (chest + spine)
      const breath = Math.sin(t * 1.55);
      const chest = this._bone("chest");
      const spine = this._bone("spine");
      if (chest) chest.rotation.x = breath * 0.024;
      if (spine) spine.rotation.x = breath * 0.014;

      // 2) State-driven head & neck motion
      const head = this._bone("head");
      const neck = this._bone("neck");
      let targetYaw = Math.sin(t * 0.45) * 0.045;
      let targetPitch = Math.sin(t * 0.7) * 0.02;
      let targetRoll = Math.sin(t * 0.35) * 0.02;

      if (this.state === "listening") {
        targetPitch = -0.045 + Math.sin(t * 1.4) * 0.018;
        targetRoll = 0.055;
      } else if (this.state === "thinking") {
        targetYaw = 0.11 + Math.sin(t * 0.9) * 0.04;
        targetPitch = -0.06 + Math.sin(t * 1.8) * 0.02;
        targetRoll = -0.04;
      } else if (this.state === "speaking") {
        const emphasis = this.mouthOpen * 0.08;
        targetYaw = Math.sin(t * 1.35) * (0.05 + emphasis);
        targetPitch = Math.sin(t * 2.4) * (0.025 + emphasis * 0.7);
        targetRoll = Math.cos(t * 1.1) * 0.035;
      }

      if (head) {
        head.rotation.y += (targetYaw - head.rotation.y) * 0.09;
        head.rotation.x += (targetPitch - head.rotation.x) * 0.09;
        head.rotation.z += (targetRoll - head.rotation.z) * 0.09;
      }
      if (neck) {
        neck.rotation.y += (targetYaw * 0.4 - neck.rotation.y) * 0.07;
      }

      // 3) Natural blinking
      this._blinkTimer -= dt;
      if (this._blinkTimer <= 0) {
        this._blinkPhase = 1;
        this._blinkTimer = 2.6 + Math.random() * 2.8;
      }
      let blinkVal = 0;
      if (this._blinkPhase > 0) {
        this._blinkPhase = Math.max(0, this._blinkPhase - dt * 7.2);
        blinkVal = Math.sin(this._blinkPhase * Math.PI);
      }

      // 4) Apply expressions (lip-sync visemes + blink + subtle mood)
      const em = this.vrm.expressionManager;
      if (em) {
        this._setExpr(em, ["blink"], blinkVal);
        this._setExpr(em, ["aa", "a"], this._viseme.aa);
        this._setExpr(em, ["ih", "i"], this._viseme.ih);
        this._setExpr(em, ["ou", "u"], this._viseme.ou);
        this._setExpr(em, ["ee", "e"], this._viseme.ee);
        this._setExpr(em, ["oh", "o"], this._viseme.oh);
        this._setExpr(em, ["happy", "joy"], this.state === "listening" ? 0.14 : this.state === "speaking" ? 0.10 : 0.04);
      }

      this.vrm.update(dt);
    }

    this.renderer.render(this.scene, this.camera);
  }

  getStats() {
    return { fps: this._fps, state: this.state, loaded: this.loaded, mouthOpen: Number(this.mouthOpen.toFixed(3)), cameraMirror: this.cameraMirror };
  }

  destroy() {
    cancelAnimationFrame(this._raf);
    this._ro?.disconnect();
    this.setCameraMirror(false);
    this.renderer?.dispose();
  }
}

window.FarolAvatar = FarolAvatar;
