(function () {
  const LABELS = { idle: "Parado", listening: "A ouvir", thinking: "A pensar", working: "A trabalhar", speaking: "A falar", done: "Terminou" };

  function pct(n) { return (n / 1024 * 100) + "%"; }


  function injectCSS() {
    if (document.getElementById("leow-css")) return;
    const st = document.createElement("style");
    st.id = "leow-css";
    st.textContent = ".leow{position:relative;overflow:hidden;background:#402512}.leow .crop{position:absolute;inset:0}.leow.small .crop{transform:scale(1.72);transform-origin:50% 40%}.leow .world{position:absolute;inset:0;transform-origin:50% 78%;will-change:transform}.leow img.full{position:absolute;inset:0;width:100%;height:100%;display:block}.leow .pose{opacity:0;transition:opacity .28s ease}.leow .smoke{position:absolute;border-radius:50%;background:radial-gradient(circle at 40% 35%,rgba(245,245,245,.92),rgba(210,210,210,.55) 55%,rgba(190,190,190,0) 72%);opacity:0;pointer-events:none}.leow .ring{position:absolute;border-radius:50%;border:3px solid rgba(235,235,235,.85);opacity:0;pointer-events:none;box-sizing:border-box}.leow .wisp{position:absolute;width:10px;height:28px;border-radius:50%;background:radial-gradient(ellipse,rgba(235,235,235,.7),rgba(220,220,220,0) 70%);opacity:0;pointer-events:none}.leow .glint{position:absolute;width:18px;height:18px;border-radius:50%;background:radial-gradient(circle,rgba(255,248,220,.95),rgba(255,220,120,0) 70%);opacity:0;pointer-events:none}.leow .tipglow{position:absolute;border-radius:50%;background:radial-gradient(circle,rgba(255,170,60,.95),rgba(255,110,20,.35) 45%,rgba(255,90,0,0) 72%);opacity:0;mix-blend-mode:screen;pointer-events:none;transition:opacity .4s ease}";
    document.head.appendChild(st);
  }

  function mount(el, opts) {
    opts = opts || {};
    injectCSS();
    el.classList.add("leow");
    if (opts.small) el.classList.add("small");
    el.innerHTML = "";
    const crop = document.createElement("div");
    crop.className = "crop";
    el.appendChild(crop);
    const world = document.createElement("div");
    world.className = "world";
    crop.appendChild(world);
    const dir = opts.base || "";

    function full(src, cls) {
      const img = document.createElement("img");
      img.className = "full" + (cls ? " " + cls : "");
      img.src = dir + src;
      img.alt = "";
      world.appendChild(img);
      return img;
    }
    const base = full("leow-base.webp");
    const blink = full("pose-blink.webp", "pose");
    const half = full("pose-half.webp", "pose");
    const speak = full("pose-speak.webp", "pose");
    const puff = full("pose-puff.webp", "pose");

    function eye(src, left, top, w, h) {
      const clip = document.createElement("div");
      clip.className = "eyeclip";
      const pad = 28, grow = 4;
      clip.style.cssText = "position:absolute;overflow:hidden;border-radius:50%;-webkit-mask-image:radial-gradient(ellipse at center, #000 62%, transparent 78%);mask-image:radial-gradient(ellipse at center, #000 62%, transparent 78%);left:" + pct(left + pad - grow) + ";top:" + pct(top + pad - grow) + ";width:" + pct(w - 2 * pad + 2 * grow) + ";height:" + pct(h - 2 * pad + 2 * grow) + ";";
      const img = document.createElement("img");
      img.className = "eye";
      img.src = dir + src;
      const cw = w - 2 * pad + 2 * grow, ch = h - 2 * pad + 2 * grow;
      img.style.cssText = "position:absolute;left:" + (-(pad - grow) / cw * 100) + "%;top:" + (-(pad - grow) / ch * 100) + "%;width:" + (w / cw * 100) + "%;height:" + (h / ch * 100) + "%;transition:transform .55s cubic-bezier(.4,0,.2,1);";
      clip.appendChild(img);
      world.appendChild(clip);
      img._clip = clip;
      return img;
    }
    // layer crops include 16 px pad
    const eyeL = eye("layer-eye-L.webp", 284, 334, 134, 130);
    const eyeR = eye("layer-eye-R.webp", 614, 332, 132, 132);

    const tip = document.createElement("div");
    tip.className = "tipglow";
    tip.style.left = pct(678);
    tip.style.top = pct(628);
    tip.style.width = pct(58);
    tip.style.height = pct(58);
    world.appendChild(tip);

    const smokes = [];
    for (let i = 0; i < 3; i++) {
      const s = document.createElement("div");
      s.className = "smoke";
      world.appendChild(s);
      smokes.push(s);
    }
    const ring = document.createElement("div");
    ring.className = "ring";
    ring.style.left = pct(700);
    ring.style.top = pct(560);
    ring.style.width = pct(46);
    ring.style.height = pct(46);
    world.appendChild(ring);

    const wisp = document.createElement("div");
    wisp.className = "wisp";
    wisp.style.left = pct(708);
    wisp.style.top = pct(600);
    world.appendChild(wisp);

    const glint = document.createElement("div");
    glint.className = "glint";
    glint.style.left = pct(470);
    glint.style.top = pct(880);
    world.appendChild(glint);

    const api = {
      state: "idle",
      soundOn: true,
      muted: false,
      level: 0,
      _timers: [],
      _raf: 0,
      setSound(on) { this.soundOn = !!on; },
      setMuted(on) { this.muted = !!on; },
      setLevel(v) { this.level = Math.max(0, Math.min(1, Number(v) || 0)); },
      setState(s) {
        const n = LABELS[s] ? s : "idle";
        this.state = n;
        el.dataset.state = n;
        this._clear();
        this._enter(n);
      },
      _clear() {
        this._timers.forEach(t => clearTimeout(t));
        this._timers = [];
        if (this._raf) cancelAnimationFrame(this._raf);
        this._raf = 0;
        [blink, half, speak, puff].forEach(p => p.style.opacity = 0);
        eyeL._clip.style.opacity = 1;
        eyeR._clip.style.opacity = 1;
        this._look(0, 0);
        world.style.transition = "transform 1.2s ease";
        world.style.transform = "scale(1)";
        tip.style.opacity = 0;
        smokes.forEach(s => { s.style.transition = "none"; s.style.opacity = 0; });
        ring.style.opacity = 0;
        wisp.style.opacity = 0;
        glint.style.opacity = 0;
      },
      _later(fn, ms) { const t = setTimeout(fn, ms); this._timers.push(t); return t; },
      _look(dx, dy) {
        const x = dx * 1.8;
        const y = dy * 1.8;
        eyeL.style.transform = "translate(" + x + "%, " + y + "%)";
        eyeR.style.transform = "translate(" + x + "%, " + y + "%)";
      },
      _blink(thenHalf) {
        eyeL._clip.style.opacity = 0;
        eyeR._clip.style.opacity = 0;
        half.style.opacity = 1;
        this._later(() => {
          half.style.opacity = 0;
          blink.style.opacity = 1;
        }, 90);
        this._later(() => {
          blink.style.opacity = 0;
          half.style.opacity = thenHalf ? 1 : 0;
        }, 220);
        this._later(() => {
          half.style.opacity = 0;
          if (this.state !== "speaking") {
            eyeL._clip.style.opacity = 1;
            eyeR._clip.style.opacity = 1;
          }
        }, 340);
        if (Math.random() < 0.22) this._squeak(0.035);
      },
      _squeak(vol) {
        if (!this.soundOn || this.muted || opts.small) return;
        try {
          const ctx = audio();
          const o = ctx.createOscillator();
          const g = ctx.createGain();
          o.type = "sine";
          const t = ctx.currentTime;
          o.frequency.setValueAtTime(1480, t);
          o.frequency.exponentialRampToValueAtTime(2100, t + 0.07);
          o.frequency.exponentialRampToValueAtTime(1320, t + 0.16);
          g.gain.setValueAtTime(0.0001, t);
          g.gain.exponentialRampToValueAtTime(vol, t + 0.02);
          g.gain.exponentialRampToValueAtTime(0.0001, t + 0.18);
          o.connect(g); g.connect(ctx.destination);
          o.start(t); o.stop(t + 0.2);
        } catch (e) {}
      },
      _puffSound() {
        if (!this.soundOn || this.muted || opts.small) return;
        try {
          const ctx = audio();
          const n = ctx.createBuffer(1, ctx.sampleRate * 0.28, ctx.sampleRate);
          const d = n.getChannelData(0);
          for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length);
          const src = ctx.createBufferSource();
          src.buffer = n;
          const f = ctx.createBiquadFilter();
          f.type = "lowpass";
          f.frequency.value = 680;
          const g = ctx.createGain();
          const t = ctx.currentTime;
          g.gain.setValueAtTime(0.0001, t);
          g.gain.exponentialRampToValueAtTime(0.045, t + 0.04);
          g.gain.exponentialRampToValueAtTime(0.0001, t + 0.28);
          src.connect(f); f.connect(g); g.connect(ctx.destination);
          src.start(t);
        } catch (e) {}
      },
      _smokePuffs(count, dots) {
        smokes.forEach((s, i) => {
          if (i >= count) { s.style.opacity = 0; return; }
          const size = dots ? 16 : 22 + i * 6;
          s.style.width = pct(size);
          s.style.height = pct(size);
          s.style.left = pct(dots ? 700 + i * 22 : 700 + i * 10);
          s.style.top = pct(dots ? 545 : 600 - i * 8);
          s.style.transition = "none";
          s.style.opacity = 0;
          s.style.transform = "translate(0, 0) scale(.5)";
          const delay = i * 280;
          this._later(() => {
            s.style.transition = "transform 1.8s ease-out, opacity 1.8s ease-out";
            s.style.opacity = dots ? 0.9 : 0.85;
            s.style.transform = dots ? "translate(0, -8%) scale(1)" : "translate(" + (8 + i * 6) + "%, -120%) scale(1.15)";
          }, 30 + delay);
          this._later(() => { s.style.opacity = 0; }, 1400 + delay);
        });
      },
      _breathe() {
        const start = performance.now();
        const loop = (now) => {
          if (this.state !== "idle" && this.state !== "listening") return;
          const t = (now - start) / 1000;
          const s = 1 + Math.sin(t * Math.PI * 2 / 5.6) * 0.008;
          const chin = this.state === "done" ? -1.6 : 0;
          world.style.transition = "none";
          world.style.transform = "translateY(" + chin + "%) scale(" + s + ")";
          this._raf = requestAnimationFrame(loop);
        };
        this._raf = requestAnimationFrame(loop);
      },
      _enter(s) {
        if (s === "idle") {
          this._breathe();
          const blinkLoop = () => {
            this._blink(false);
            this._later(blinkLoop, 4000 + Math.random() * 3000);
          };
          this._later(blinkLoop, 1800);
          const glance = () => {
            const dir = Math.random() < 0.5 ? -7 : 7;
            this._look(dir, 0);
            this._later(() => this._look(0, 0), 1100);
            this._later(glance, 5200 + Math.random() * 2800);
          };
          this._later(glance, 2600);
          const wispLoop = () => {
            wisp.style.transition = "none";
            wisp.style.opacity = 0;
            wisp.style.transform = "translate(0,0)";
            this._later(() => {
              wisp.style.transition = "transform 2.6s ease-out, opacity 2.6s ease-out";
              wisp.style.opacity = 0.7;
              wisp.style.transform = "translate(40%, -180%)";
            }, 30);
            this._later(() => { wisp.style.opacity = 0; }, 2200);
            this._later(wispLoop, 4200);
          };
          wispLoop();
        } else if (s === "listening") {
          this._look(0, 0);
          this._breathe();
          const blinkLoop = () => { this._blink(false); this._later(blinkLoop, 4500 + Math.random() * 2000); };
          this._later(blinkLoop, 2400);
        } else if (s === "thinking") {
          this._look(0, -8);
          this._smokePuffs(3, true);
          const again = () => { this._smokePuffs(3, true); this._later(again, 3600); };
          this._later(again, 3600);
        } else if (s === "working") {
          let side = -1;
          const read = () => {
            side *= -1;
            this._look(side * 8, 1);
            this._later(read, 1400);
          };
          read();
          const nodStart = performance.now();
          const nod = (now) => {
            if (this.state !== "working") return;
            const t = (now - nodStart) / 1000;
            const a = Math.sin(t * Math.PI * 2 / 3.2) * 1.3;
            world.style.transition = "none";
            world.style.transform = "rotate(" + a + "deg)";
            this._raf = requestAnimationFrame(nod);
          };
          this._raf = requestAnimationFrame(nod);
          const puffOnce = () => {
            puff.style.opacity = 1;
            tip.style.opacity = 0.95;
            this._puffSound();
            this._later(() => { puff.style.opacity = 0; tip.style.opacity = 0.15; }, 900);
            this._later(() => this._smokePuffs(3, false), 1000);
            this._later(puffOnce, 6200);
          };
          this._later(puffOnce, 800);
        } else if (s === "speaking") {
          eyeL._clip.style.opacity = 0;
          eyeR._clip.style.opacity = 0;
          const start = performance.now();
          const talk = (now) => {
            if (this.state !== "speaking") return;
            // demo level if nothing drives it
            if (!api._externalLevel) {
              const t = (now - start) / 1000;
              api.level = Math.max(0, Math.sin(t * 9) * 0.55 + Math.sin(t * 15.5) * 0.35);
            }
            speak.style.opacity = String(Math.min(1, api.level * 1.35));
            this._raf = requestAnimationFrame(talk);
          };
          this._raf = requestAnimationFrame(talk);
        } else if (s === "done") {
          world.style.transition = "transform 1.1s ease";
          world.style.transform = "translateY(-2.2%)";
          this._later(() => {
            ring.style.transition = "none";
            ring.style.opacity = 0;
            ring.style.transform = "translate(0,0) scale(.4)";
            this._later(() => {
              ring.style.transition = "transform 2s ease-out, opacity 2s ease-out";
              ring.style.opacity = 0.9;
              ring.style.transform = "translate(10%, -160%) scale(1.5)";
            }, 30);
            this._later(() => { ring.style.opacity = 0; }, 1800);
          }, 400);
          glint.style.transition = "opacity .5s ease, transform 1.2s ease";
          this._later(() => {
            glint.style.opacity = 1;
            glint.style.transform = "translateX(180%)";
          }, 500);
          this._later(() => { glint.style.opacity = 0; glint.style.transform = "translateX(0)"; }, 1600);
          this._squeak(0.04);
          const again = () => {
            ring.style.transition = "none";
            ring.style.opacity = 0;
            ring.style.transform = "scale(.4)";
            this._later(() => {
              ring.style.transition = "transform 2s ease-out, opacity 2s ease-out";
              ring.style.opacity = 0.85;
              ring.style.transform = "translate(10%, -160%) scale(1.5)";
            }, 30);
            this._later(() => { ring.style.opacity = 0; }, 1800);
            this._later(again, 4200);
          };
          this._later(again, 4200);
        }
      },
      attachAudioElement(audioEl) {
        try {
          const ctx = audio();
          if (!this._an) {
            this._an = ctx.createAnalyser();
            this._an.fftSize = 512;
            this._buf = new Uint8Array(this._an.fftSize);
          }
          if (!audioEl.__leowTapped) {
            const src = ctx.createMediaElementSource(audioEl);
            src.connect(this._an);
            this._an.connect(ctx.destination);
            audioEl.__leowTapped = true;
          }
          this._externalLevel = true;
          const self = this;
          const tick = () => {
            if (self._an && self.state === "speaking") {
              self._an.getByteTimeDomainData(self._buf);
              let sum = 0;
              for (let i = 0; i < self._buf.length; i++) {
                const v = (self._buf[i] - 128) / 128;
                sum += v * v;
              }
              self.level = Math.min(1, Math.sqrt(sum / self._buf.length) * 4.2);
            }
            requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        } catch (e) {}
      }
    };
    api.setState("idle");
    return api;
  }

  let _ctx = null;
  function audio() {
    if (!_ctx) _ctx = new (window.AudioContext || window.webkitAudioContext)();
    if (_ctx.state === "suspended") _ctx.resume().catch(function () {});
    return _ctx;
  }

  window.Leow = { mount: mount };
})();
