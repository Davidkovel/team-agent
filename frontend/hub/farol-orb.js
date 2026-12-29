// Farol: reator arc-reactor do painel, igual ao FOrbMini da app do Mac.
(function () {
  "use strict";
  function mount(stage) {
    const canvas = document.createElement("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", "Estado do Farol");
    canvas.style.cssText = "display:block;width:100%;height:100%";
    stage.innerHTML = "";
    stage.appendChild(canvas);
    const g = canvas.getContext("2d");
    let ctx = null, an = null, buf = null, sourceAudio = null;
    let rot = 0, rot2 = 0, last = 0, energy = 0;
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const api = {
      state: "idle", level: 0, muted: false,
      setState(s) {
        this.state = ["idle","listening","thinking","working","speaking","done"].includes(s) ? s : "idle";
        stage.dataset.state = this.state;
        if (this.state !== "speaking") this.level = 0;
      },
      setLevel(v) { this.level = Math.max(0, Math.min(1, Number(v) || 0)); },
      setMuted(v) { this.muted = !!v; },
      attachAudioElement(a) {
        if (!a || a.__farolOrbAudio) return;
        try {
          if (!ctx) {
            ctx = new (window.AudioContext || window.webkitAudioContext)();
            an = ctx.createAnalyser();
            an.fftSize = 512;
            buf = new Uint8Array(an.fftSize);
            an.connect(ctx.destination);
          }
          if (ctx.state === "suspended") ctx.resume().catch(() => {});
          const src = ctx.createMediaElementSource(a);
          src.connect(an);
          a.__farolOrbAudio = true;
          sourceAudio = a;
        } catch (e) { console.warn("Farol: não foi possível analisar a voz", e); }
      }
    };

    function arc(cx, cy, r, a, b) {
      g.beginPath(); g.arc(cx, cy, r, a, b); g.stroke();
    }
    function rgba(c, a) { return "rgba(" + c.join(",") + "," + Math.max(0, Math.min(1, a)) + ")"; }

    function draw(now) {
      requestAnimationFrame(draw);
      if (document.hidden) { last = now; return; }
      if (now - last < 30) return;
      const dt = last ? Math.min(.1, (now-last)/1000) : .03;
      last = now;
      const w = stage.clientWidth, h = stage.clientHeight;
      if (!w || !h) return;
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== Math.round(w*dpr) || canvas.height !== Math.round(h*dpr)) {
        canvas.width = Math.round(w*dpr); canvas.height = Math.round(h*dpr);
      }
      if (an && sourceAudio && !sourceAudio.paused && !sourceAudio.ended && api.state === "speaking") {
        an.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i=0; i<buf.length; i++) { const v=(buf[i]-128)/128; sum += v*v; }
        api.level = Math.min(1, Math.sqrt(sum/buf.length)*4.2);
      }
      const s = api.state;
      const target = (s === "speaking" || s === "listening") ? api.level : 0;
      energy += (target-energy) * .35;
      const busy = s === "thinking" || s === "working";
      let c = [36,201,209];
      if (s === "listening") c = [71,184,255];
      else if (s === "thinking") c = [236,174,80];
      else if (s === "working") c = [245,92,60];
      else if (s === "speaking") c = [110,231,255];
      else if (s === "done") c = [95,207,140];
      else if (api.muted) c = [130,140,146];

      const t = now/1000;
      const speed = s === "working" ? 1.5 : s === "thinking" ? .95 : s === "speaking" ? .75 : s === "listening" ? .5 : .22;
      if (!reduced) { rot += dt*speed; rot2 -= dt*speed*.6; }
      g.setTransform(dpr,0,0,dpr,0,0);
      g.clearRect(0,0,w,h);
      const cx=w/2, cy=(h-16)/2;
      const R=Math.min(w,h-20)*.36*(1+.018*Math.sin(t*1.5)+energy*.08);

      let glow=g.createRadialGradient(cx,cy,R*.15,cx,cy,R*1.4);
      glow.addColorStop(0,rgba(c,.30+energy*.3));
      glow.addColorStop(1,rgba(c,0));
      g.fillStyle=glow; g.fillRect(0,0,w,h);

      // Órbitas exteriores
      for (let i=0;i<2;i++) {
        g.beginPath();
        g.ellipse(cx,cy,R*1.25,R*.43, (i===0?.48:-.52)+rot*.15,0,Math.PI*2);
        g.strokeStyle=rgba(c,busy?.55:.30); g.lineWidth=1; g.stroke();
      }

      const sphere=g.createRadialGradient(cx-R*.25,cy-R*.25,R*.05,cx,cy,R);
      sphere.addColorStop(0,"#202b30"); sphere.addColorStop(.65,"#0a1115"); sphere.addColorStop(1,"#05080b");
      g.fillStyle=sphere; g.beginPath(); g.arc(cx,cy,R,0,Math.PI*2); g.fill();
      g.strokeStyle=rgba(c,.65); g.lineWidth=1.4; g.stroke();

      g.lineCap="round";
      g.strokeStyle=rgba(c,.9); g.lineWidth=3;
      g.shadowColor=rgba(c,.8); g.shadowBlur=8;
      for(let i=0;i<6;i++){const a=rot+i*Math.PI/3; arc(cx,cy,R*.78,a,a+Math.PI/4.2);}
      g.shadowBlur=0;

      g.strokeStyle=rgba(c,.48); g.lineWidth=1;
      for(let i=0;i<36;i++){
        const a=rot2+i*Math.PI/18;
        const inner=R*(i%3===0?.60:.64);
        g.beginPath();
        g.moveTo(cx+Math.cos(a)*inner,cy+Math.sin(a)*inner);
        g.lineTo(cx+Math.cos(a)*R*.67,cy+Math.sin(a)*R*.67);
        g.stroke();
      }
      g.strokeStyle=rgba(c,.75); g.lineWidth=1.5;
      for(let i=0;i<3;i++){const a=rot2+i*Math.PI*2/3; arc(cx,cy,R*.49,a,a+Math.PI*.48);}

      const cr=R*(.29+energy*.19);
      const core=g.createRadialGradient(cx,cy,0,cx,cy,cr*1.5);
      core.addColorStop(0,"rgba(255,255,255,.98)");
      core.addColorStop(.30,rgba(c,.95));
      core.addColorStop(1,rgba(c,0));
      g.fillStyle=core; g.beginPath(); g.arc(cx,cy,cr*1.5,0,Math.PI*2); g.fill();

      if(busy||energy>.03){
        g.strokeStyle=rgba(c,busy?.5:energy*.8); g.lineWidth=1.3;
        arc(cx,cy,R*(1.08+(busy?.05*Math.sin(t*3.8):energy*.2)),0,Math.PI*2);
      }
    }
    api.setState("idle");
    requestAnimationFrame(draw);
    return api;
  }
  window.FarolOrb = { mount };
})();
