/**
 * PREET v2.0.0 — Ultra-Cute Stylish Indian Girl Companion + Dynamic Cyber-Chic Animations
 * - Renders centered 9:16 cute realistic young Indian girl in midnight-indigo HJ tech jacket & boots
 * - Rich lifelike motion: hair breeze wave, rhythmic chest breathing, gentle floating sway, lively head tilt
 * - Triple orbiting holographic gyro-rings, ground anti-gravity wave, and rising stardust motes
 * - 5,200+ glowing dot particle assembly on login startup (5-8s, skippable)
 */
(function (global) {
  "use strict";

  const AVATAR_ASPECT = 756 / 1344; // Matches photorealistic HJ Full-Body Portrait

  const VS_SOURCE = `#version 300 es
    precision highp float;
    in vec2 aPos;
    in vec2 aUv;
    uniform float uTime;
    uniform float uBreath;
    uniform float uHoverTilt;
    uniform float uVoice;
    out vec2 vUv;

    void main() {
      vec2 pos = aPos;
      vec2 uv = aUv;

      // Pure undistorted whole-body poise float anchored gently near boots (zero face/lip/body-part stretching)
      float standFactor = 1.0 - smoothstep(0.55, 0.94, uv.y);
      pos.x += sin(uTime * 0.55) * 0.0055 * standFactor;
      pos.y += sin(uTime * 1.15) * 0.0022 * standFactor;

      vUv = uv;
      gl_Position = vec4(pos, 0.0, 1.0);
    }
  `;

  const FS_SOURCE = `#version 300 es
    precision highp float;
    uniform sampler2D uTex;
    uniform float uTime;
    uniform float uOpacity;
    uniform float uVoice;
    uniform float uHoverTilt;
    uniform float uScanY;
    uniform float uScanActive;
    uniform vec3 uAccent;
    in vec2 vUv;
    out vec4 outColor;

    void main() {
      // Crystal-sharp untouched DSLR portrait pixels (zero unnatural face/lip warping)
      vec4 tex = texture(uTex, vUv);
      vec3 col = tex.rgb;

      // Animated pulse on HJ chest emblem (0.580, 0.242) & cyber jacket seams
      float hjD = length((vUv - vec2(0.580, 0.242)) * vec2(1.4, 1.1));
      col += uAccent * smoothstep(0.048, 0.008, hjD) * (0.09 + 0.24 * uVoice + 0.04 * sin(uTime * 2.8));
      float suitCyan = max(0.0, tex.b - max(tex.r, tex.g) * 0.85) * smoothstep(0.20, 0.90, vUv.y);
      float suitWave = 0.5 + 0.5 * sin(vUv.y * 22.0 - uTime * (2.2 + uVoice * 3.8));
      col += uAccent * suitCyan * suitWave * (0.10 + 0.22 * uVoice);

      if (uScanActive > 0.01) {
        float beam = exp(-abs(vUv.y - uScanY) * 48.0) * uScanActive;
        col += uAccent * beam * 0.36;
      }

      vec2 edgeD = (vUv - vec2(0.50, 0.50)) * vec2(2.04, 1.98);
      float outerFade = 1.0 - smoothstep(0.76, 1.03, length(edgeD));
      float centerCore = (1.0 - smoothstep(0.22, 0.38, abs(vUv.x - 0.50))) * smoothstep(0.04, 0.12, vUv.y) * (1.0 - smoothstep(0.88, 0.97, vUv.y));
      float alpha = max(centerCore, outerFade) * uOpacity;

      outColor = vec4(col, clamp(alpha, 0.0, 1.0));
    }
  `;

  function createGrid(cols, rows) {
    const pos = [], uvs = [], idx = [];
    for (let y = 0; y <= rows; y++) {
      const v = y / rows;
      for (let x = 0; x <= cols; x++) {
        const u = x / cols;
        pos.push(u * 2 - 1, 1 - v * 2);
        uvs.push(u, v);
      }
    }
    const s = cols + 1;
    for (let y = 0; y < rows; y++) {
      for (let x = 0; x < cols; x++) {
        const i = y * s + x;
        idx.push(i, i + s, i + 1, i + 1, i + s, i + s + 1);
      }
    }
    return { pos: new Float32Array(pos), uvs: new Float32Array(uvs), idx: new Uint16Array(idx) };
  }

  class PreetCharacterEngine {
    constructor(options) {
      this.stageCanvas = options.stageCanvas;
      this.webglCanvas = options.webglCanvas;
      this.avatarUrl = options.avatarUrl || "/preet_avatar.png";
      this.onIntroComplete = options.onIntroComplete || function () {};

      this.ctx = this.stageCanvas.getContext("2d");
      this.gl = null;
      this.glReady = false;
      this.img = new Image();
      this.imgReady = false;
      this.featheredFallback = null;

      this.state = {
        mode: "idle",
        expression: "idle",
        gesture: "none",
        gestureStartedAt: 0,
        gestureDuration: 2.8,
        audioLevel: 0,
        halted: false,
        standby: false,
        sessionLocked: false,
        visible: true,
        qualityMode: "balanced",
        indianGesturesEnabled: true,
        characterPos: { x: 0.5, y: 0.50, scale: 1.0 },
      };

      this.smoothVoice = 0;
      this.smoothTilt = 0;
      this.ambientStars = this._makeStars(140);
      this.hoverMotes = this._makeMotes(48);
      this.codeMotes = this._makeCodeMotes(22);
      this.orbitalDebris = this._makeOrbitalDebris(26);
      this.matrixColumns = this._makeMatrixColumns(32);
      this.assemblyDots = [];
      this.blasts = [];
      this.dragSparks = [];
      this.auroraPhase = 0;
      this.intro = { active: false, startedAt: 0, duration: 6.5, progress: 1.0 };

      this._initWebGL();
      this._loadPortrait();
      this.resize();
      window.addEventListener("resize", () => this.resize());
      this._lastMs = 0;
      this.startLoop();
    }

    _makeStars(n) {
      return Array.from({ length: n }, () => ({
        x: Math.random(), y: Math.random(), r: 0.6 + Math.random() * 1.6,
        s: 0.12 + Math.random() * 0.42, ph: Math.random() * Math.PI * 2,
      }));
    }

    _makeMotes(n) {
      return Array.from({ length: n }, () => ({
        ox: (Math.random() - 0.5) * 180, prog: Math.random(), spd: 0.22 + Math.random() * 0.42, r: 1.0 + Math.random() * 1.6,
      }));
    }

    _makeCodeMotes(n) {
      const tags = ["SYS.SYNC", "AES-256", "OFFLINE", "NEURAL.L2", "HF-LINK", "CEREBRO", "CORE.OK", "0xFF3A", "PREET.CORE", "LAN:READY"];
      return Array.from({ length: n }, (_, i) => ({
        text: tags[i % tags.length],
        ang: (i / n) * Math.PI * 2,
        rScale: 0.58 + (i % 4) * 0.14,
        spd: (0.06 + (i % 5) * 0.025) * (i % 2 === 0 ? 1 : -1),
        tilt: ((i % 3) - 1) * 0.24,
      }));
    }

    _makeMatrixColumns(n) {
      const glyphs = "01A7F9C3E5B8<>/{}[]#$*+-";
      return Array.from({ length: n }, (_, i) => ({
        colNorm: ((i + 0.5) / n),
        speed: 0.05 + (i % 5) * 0.025,
        offset: Math.random(),
        len: 7 + (i % 6),
        seed: i * 17,
        glyphs,
      }));
    }

    _makeOrbitalDebris(n) {
      return Array.from({ length: n }, (_, i) => ({
        ang: Math.random() * Math.PI * 2,
        rScale: 0.52 + Math.random() * 0.48,
        tilt: (Math.random() - 0.5) * 0.72,
        spd: (0.35 + Math.random() * 0.55) * (i % 2 === 0 ? 1 : -1),
        sz: 1.6 + Math.random() * 2.2,
      }));
    }

    setConfig(cfg) {
      if (!cfg) return;
      if (cfg.quality_mode) {
        this.state.qualityMode = cfg.quality_mode;
        const n = cfg.quality_mode === "performance" ? 65 : (cfg.quality_mode === "high" ? 260 : 150);
        if (this.ambientStars.length !== n) this.ambientStars = this._makeStars(n);
        this.resize();
      }
      if (typeof cfg.indian_gestures_enabled === "boolean") this.state.indianGesturesEnabled = cfg.indian_gestures_enabled;
      if (cfg.character) {
        this.state.visible = cfg.character.visible !== false;
        this.state.characterPos = {
          x: Number(cfg.character.x ?? 0.5),
          y: Number(cfg.character.y ?? 0.50),
          scale: Number(cfg.character.scale ?? 1.0),
        };
      }
    }

    setRuntimeState(patch) {
      if (!patch) return;
      if (patch.mode !== undefined) this.state.mode = patch.mode;
      if (patch.expression !== undefined) this.state.expression = patch.expression;
      if (patch.audioLevel !== undefined) this.state.audioLevel = Number(patch.audioLevel || 0);
      if (patch.halted !== undefined) this.state.halted = !!patch.halted;
      if (patch.standby !== undefined) this.state.standby = !!patch.standby;
      if (patch.sessionLocked !== undefined) this.state.sessionLocked = !!patch.sessionLocked;
      if (patch.gesture && patch.gesture !== "none" && this.state.indianGesturesEnabled) {
        this.triggerGesture(patch.gesture);
      }
    }

    triggerGesture(name, durationSec) {
      if (!this.state.indianGesturesEnabled && name !== "none") return;
      this.state.gesture = name;
      this.state.gestureStartedAt = performance.now() * 0.001;
      this.state.gestureDuration = durationSec || 3.0;
    }

    startIntro(durationSec) {
      const dur = Math.max(5.0, Math.min(8.0, Number(durationSec || 6.5)));
      if (!this.imgReady) {
        this._pendingIntro = dur;
        return;
      }
      if (this.assemblyDots.length === 0) this._sampleDots();
      const w = window.innerWidth, h = window.innerHeight;
      for (const d of this.assemblyDots) {
        d.sx = Math.random() * w;
        d.sy = Math.random() * h;
        d.arc = (Math.random() - 0.5) * 190;
      }
      this.intro = { active: true, startedAt: performance.now() * 0.001, duration: dur, progress: 0 };
      this.triggerGesture("pulse", 2.4);
    }

    skipIntro() {
      if (!this.intro.active) return;
      this.intro.active = false;
      this.intro.progress = 1.0;
      this.onIntroComplete();
    }

    _sampleDots() {
      const sw = 160, sh = 240;
      const off = document.createElement("canvas");
      off.width = sw; off.height = sh;
      const octx = off.getContext("2d");
      octx.drawImage(this.img, 0, 0, sw, sh);
      const px = octx.getImageData(0, 0, sw, sh).data;
      const dots = [];
      const target = this.state.qualityMode === "performance" ? 2400 : 5200;
      let tries = 0;
      while (dots.length < target && tries < target * 7) {
        tries++;
        const x = Math.floor(Math.random() * sw);
        const y = Math.floor(Math.random() * sh);
        const i = (y * sw + x) * 4;
        const r = px[i], g = px[i + 1], b = px[i + 2];
        if (r * 0.299 + g * 0.587 + b * 0.114 < 22) continue;
        const ny = y / sh;
        // Stage order: hover ring/feet (bottom) -> legs/coat -> torso/HJ -> hair/visor head
        const stage = ny > 0.72 ? 0 : (ny > 0.44 ? 1 : (ny > 0.24 ? 2 : 3));
        dots.push({ nx: x / sw, ny, stage, r, g, b, sz: stage >= 2 ? 1.5 : 1.3, sx: 0, sy: 0, arc: 0 });
      }
      this.assemblyDots = dots;
    }

    _loadPortrait() {
      this.img.onload = () => {
        this.imgReady = true;
        const off = document.createElement("canvas");
        off.width = 756; off.height = 1344;
        const octx = off.getContext("2d");
        octx.drawImage(this.img, 0, 0, 756, 1344);
        octx.globalCompositeOperation = "destination-in";
        const m = octx.createRadialGradient(378, 650, 210, 378, 672, 600);
        m.addColorStop(0.0, "rgba(255,255,255,1)");
        m.addColorStop(0.76, "rgba(255,255,255,0.95)");
        m.addColorStop(1.0, "rgba(255,255,255,0)");
        octx.fillStyle = m;
        octx.fillRect(0, 0, 756, 1344);
        this.featheredFallback = off;

        if (this.glReady && this.glTex) {
          this.gl.bindTexture(this.gl.TEXTURE_2D, this.glTex);
          this.gl.texImage2D(this.gl.TEXTURE_2D, 0, this.gl.RGBA, this.gl.RGBA, this.gl.UNSIGNED_BYTE, this.img);
        }
        if (this._pendingIntro) {
          const d = this._pendingIntro; this._pendingIntro = null;
          this.startIntro(d);
        }
      };
      this.img.src = this.avatarUrl;
    }

    _initWebGL() {
      if (!this.webglCanvas) return;
      const gl = this.webglCanvas.getContext("webgl2", { alpha: true, premultipliedAlpha: false, antialias: true });
      if (!gl) return;
      this.gl = gl;

      const comp = (type, src) => {
        const s = gl.createShader(type);
        gl.shaderSource(s, src);
        gl.compileShader(s);
        return gl.getShaderParameter(s, gl.COMPILE_STATUS) ? s : null;
      };
      const vs = comp(gl.VERTEX_SHADER, VS_SOURCE);
      const fs = comp(gl.FRAGMENT_SHADER, FS_SOURCE);
      if (!vs || !fs) return;
      const prog = gl.createProgram();
      gl.attachShader(prog, vs); gl.attachShader(prog, fs);
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return;

      this.glProg = prog;
      const grid = createGrid(60, 96);
      this.glCount = grid.idx.length;
      this.glVao = gl.createVertexArray();
      gl.bindVertexArray(this.glVao);

      const pb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, pb); gl.bufferData(gl.ARRAY_BUFFER, grid.pos, gl.STATIC_DRAW);
      const aPos = gl.getAttribLocation(prog, "aPos"); gl.enableVertexAttribArray(aPos); gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);

      const ub = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, ub); gl.bufferData(gl.ARRAY_BUFFER, grid.uvs, gl.STATIC_DRAW);
      const aUv = gl.getAttribLocation(prog, "aUv"); gl.enableVertexAttribArray(aUv); gl.vertexAttribPointer(aUv, 2, gl.FLOAT, false, 0, 0);

      const ib = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, grid.idx, gl.STATIC_DRAW);

      this.glTex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, this.glTex);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);

      this.uLocs = {};
      for (const n of ["uTime", "uBreath", "uHoverTilt", "uVoice", "uOpacity", "uScanY", "uScanActive", "uAccent"]) {
        this.uLocs[n] = gl.getUniformLocation(prog, n);
      }
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      this.glReady = true;
    }

    resize() {
      const q = this.state.qualityMode;
      const dpr = q === "performance" ? 1 : Math.min(window.devicePixelRatio || 1, q === "high" ? 2 : 1.5);
      const w = window.innerWidth, h = window.innerHeight;
      this.stageCanvas.width = Math.floor(w * dpr);
      this.stageCanvas.height = Math.floor(h * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (this.webglCanvas) {
        this.webglCanvas.width = Math.floor(w * dpr);
        this.webglCanvas.height = Math.floor(h * dpr);
      }
    }

    startLoop() {
      const tick = (ms) => {
        const minDt = this.state.qualityMode === "performance" ? 33 : 20;
        if (!document.hidden && (ms - this._lastMs >= minDt)) {
          this._lastMs = ms;
          this.render(ms * 0.001);
        }
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }

    _getPortraitRect(w, h) {
      const ch = this.state.characterPos;
      const height = Math.min(h * 0.90, (w * 0.90) / AVATAR_ASPECT) * (ch.scale || 1.0);
      const width = height * AVATAR_ASPECT;
      const cx = w * (ch.x ?? 0.5);
      const cy = h * (ch.y ?? 0.50);
      return { x: cx - width * 0.5, y: cy - height * 0.5, w: width, h: height, cx, cy };
    }

    render(t) {
      const w = window.innerWidth, h = window.innerHeight;
      const ctx = this.ctx;
      ctx.clearRect(0, 0, w, h);

      if (this.state.sessionLocked) {
        if (this.glReady) { this.gl.clearColor(0, 0, 0, 0); this.gl.clear(this.gl.COLOR_BUFFER_BIT); }
        return;
      }

      const mode = this.state.halted ? "halted" : (this.state.standby ? "standby" : this.state.mode);
      const expr = this.state.expression || mode;
      const accentRgb = mode === "alert" || mode === "halted" ? "244,63,94" : (mode === "listening" ? "74,222,128" : "126,226,255");
      const accentGl = mode === "alert" || mode === "halted" ? [0.95, 0.25, 0.37] : (mode === "listening" ? [0.29, 0.87, 0.50] : [0.49, 0.88, 1.0]);

      const targetV = mode === "speaking" ? (0.4 + 0.6 * Math.abs(Math.sin(t * 11))) : (mode === "listening" ? Math.min(1, this.state.audioLevel * 1.4 + 0.25) : 0);
      this.smoothVoice += (targetV - this.smoothVoice) * 0.2;
      const targetTilt = mode === "listening" ? -0.055 : (expr === "thinking" ? 0.05 : Math.sin(t * 0.7) * 0.02);
      this.smoothTilt += (targetTilt - this.smoothTilt) * 0.08;

      const rect = this._getPortraitRect(w, h);
      const hoverY = Math.sin(t * 1.65) * (rect.h * 0.022) + (this.smoothVoice * Math.sin(t * 6.5) * 4.0);
      const hoverX = Math.sin(t * 0.85) * (rect.w * 0.018);

      // 1. Hacker / Cyber-Ops Atmospheric Backdrop, Matrix Streams, Tactical Grid & Hex Crosshair
      const screenDiag = Math.hypot(w, h);
      const aur = ctx.createRadialGradient(rect.cx, rect.cy * 0.78, 28, rect.cx, rect.cy, Math.max(w, h) * 0.78);
      aur.addColorStop(0, `rgba(${accentRgb}, ${(0.24 + this.smoothVoice * 0.16).toFixed(2)})`);
      aur.addColorStop(0.45, "rgba(6, 56, 98, 0.26)");
      aur.addColorStop(0.80, "rgba(3, 18, 42, 0.14)");
      aur.addColorStop(1, "rgba(2, 7, 18, 0)");
      ctx.fillStyle = aur;
      ctx.fillRect(0, 0, w, h);

      // Subtle hacker telemetry matrix columns flanking stage edges (never obscuring center portrait)
      if (this.state.qualityMode !== "performance" && this.matrixColumns) {
        ctx.save();
        ctx.font = "600 10.5px ui-monospace, 'SF Mono', Menlo, monospace";
        ctx.textAlign = "center";
        for (const col of this.matrixColumns) {
          const cxPos = col.colNorm * w;
          const distCenter = Math.abs(cxPos - rect.cx);
          if (distCenter < rect.w * 0.36) continue;
          const headY = ((col.offset + t * col.speed) % 1.25) * h;
          for (let k = 0; k < col.len; k++) {
            const cyPos = headY - k * 14;
            if (cyPos < 16 || cyPos > h - 18) continue;
            const fade = (1 - k / col.len) * (k === 0 ? 0.36 : 0.15);
            const gIdx = Math.floor((t * 4 + col.seed + k * 7) % col.glyphs.length);
            ctx.fillStyle = k === 0
              ? `rgba(126, 252, 232, ${fade.toFixed(2)})`
              : `rgba(${accentRgb}, ${fade.toFixed(2)})`;
            ctx.fillText(col.glyphs[gIdx], cxPos, cyPos);
          }
        }
        ctx.restore();
      }

      // Tactical oscilloscope frequency waves & perspective cyber grid
      ctx.save();
      for (let rib = 0; rib < 2; rib++) {
        ctx.strokeStyle = rib === 0 ? `rgba(${accentRgb}, ${(0.18 + this.smoothVoice * 0.18).toFixed(2)})` : "rgba(34, 211, 238, 0.14)";
        ctx.lineWidth = rib === 0 ? 2.0 : 1.4;
        ctx.beginPath();
        const yBase = h * (0.32 + rib * 0.32);
        for (let x = 0; x <= w; x += Math.max(20, w / 32)) {
          const wy = yBase + Math.sin(x * 0.006 + t * (1.2 + rib * 0.45) + rib * 1.9) * (28 + this.smoothVoice * 38);
          if (x === 0) ctx.moveTo(x, wy); else ctx.lineTo(x, wy);
        }
        ctx.stroke();
      }
      const horizonY = h * 0.74;
      const gridTop = horizonY;
      ctx.strokeStyle = `rgba(${accentRgb}, 0.13)`;
      ctx.lineWidth = 1;
      for (let g = 0; g < 6; g++) {
        const gp = ((g / 6) + (t * 0.18) % (1 / 6));
        const gy = gridTop + Math.pow(gp, 1.8) * (h - gridTop);
        ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(w, gy); ctx.stroke();
      }
      for (let v = -6; v <= 6; v++) {
        ctx.beginPath();
        ctx.moveTo(w * 0.5 + v * 46, gridTop);
        ctx.lineTo(w * 0.5 + v * 210, h);
        ctx.stroke();
      }
      // Subtle cyber scan beam sweeping softly across portrait zone
      const sweepY = ((t * 0.14) % 1.0) * h;
      const sweepGrad = ctx.createLinearGradient(0, sweepY - 14, 0, sweepY + 14);
      sweepGrad.addColorStop(0, "rgba(56, 226, 255, 0)");
      sweepGrad.addColorStop(0.5, `rgba(${accentRgb}, 0.08)`);
      sweepGrad.addColorStop(1, "rgba(56, 226, 255, 0)");
      ctx.fillStyle = sweepGrad;
      ctx.fillRect(0, sweepY - 14, w, 28);
      ctx.restore();

      for (const st of this.ambientStars) {
        const dy = ((st.y + t * 0.008 * st.s) % 1) * h;
        const a = 0.18 + 0.42 * Math.sin(t * (st.s + 0.5) + st.ph);
        ctx.fillStyle = `rgba(182, 232, 255, ${Math.max(0.06, a).toFixed(2)})`;
        ctx.beginPath(); ctx.arc(st.x * w, dy, st.r, 0, Math.PI * 2); ctx.fill();
      }

      if (!this.state.visible) {
        if (this.glReady) { this.gl.clearColor(0, 0, 0, 0); this.gl.clear(this.gl.COLOR_BUFFER_BIT); }
        this._drawBlasts(ctx, t, screenDiag);
        return;
      }

      let modelOpacity = this.state.standby ? 0.62 : (this.state.halted ? 0.48 : 1.0);
      let scanY = 0, scanActive = 0;

      if (this.intro.active) {
        const p = Math.min(1.0, (t - this.intro.startedAt) / this.intro.duration);
        this.intro.progress = p;
        modelOpacity *= Math.max(0, Math.min(1, (p - 0.66) / 0.24));
        if (p > 0.60 && p < 0.92) { scanActive = 1.0; scanY = (p - 0.60) / 0.32; }
        this._drawStartupDots(ctx, p, rect, hoverX, hoverY, accentRgb);
        if (p >= 1.0) { this.intro.active = false; this.onIntroComplete(); }
      }

      // 2. Next-Gen JARVIS Tactical Reactor, Radar Sweep Cone, Hex Core & 48-Bar Dual Equalizer
      ctx.save();
      ctx.globalAlpha = modelOpacity;
      const gcx = rect.cx + hoverX;
      const gcy = rect.y + rect.h * 0.36 + hoverY;
      ctx.save();
      ctx.translate(gcx, gcy);

      // Rotating hexagonal reactor core behind character
      ctx.save();
      ctx.rotate(-t * 0.14);
      const hexR = rect.w * (0.52 + this.smoothVoice * 0.04);
      ctx.strokeStyle = `rgba(${accentRgb}, ${(0.20 + this.smoothVoice * 0.25).toFixed(2)})`;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      for (let s = 0; s <= 6; s++) {
        const a = (s / 6) * Math.PI * 2;
        if (s === 0) ctx.moveTo(Math.cos(a) * hexR, Math.sin(a) * hexR);
        else ctx.lineTo(Math.cos(a) * hexR, Math.sin(a) * hexR);
      }
      ctx.stroke();
      ctx.restore();

      // Rotating holographic radar sweep cone
      ctx.save();
      ctx.rotate(t * 0.65);
      const sweepR = rect.w * 0.92;
      const radarSweepGrad = ctx.createRadialGradient(0, 0, rect.w * 0.18, 0, 0, sweepR);
      radarSweepGrad.addColorStop(0, `rgba(${accentRgb}, 0.0)`);
      radarSweepGrad.addColorStop(0.65, `rgba(${accentRgb}, 0.11)`);
      radarSweepGrad.addColorStop(1, `rgba(${accentRgb}, 0.24)`);
      ctx.fillStyle = radarSweepGrad;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.arc(0, 0, sweepR, -0.34, 0);
      ctx.closePath();
      ctx.fill();
      ctx.strokeStyle = `rgba(${accentRgb}, 0.55)`;
      ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(sweepR, 0); ctx.stroke();
      ctx.restore();

      // Outer precision degree tick ring (360-degree command reticle)
      const outerDialR = rect.w * 0.94;
      ctx.save();
      ctx.rotate(t * 0.08);
      for (let deg = 0; deg < 72; deg++) {
        const a = (deg / 72) * Math.PI * 2;
        const major = (deg % 6 === 0);
        const r1 = outerDialR;
        const r2 = outerDialR + (major ? 10 : 4.5);
        ctx.strokeStyle = major ? `rgba(${accentRgb}, 0.55)` : `rgba(${accentRgb}, 0.22)`;
        ctx.lineWidth = major ? 1.8 : 1.0;
        ctx.beginPath();
        ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1);
        ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2);
        ctx.stroke();
      }
      ctx.restore();

      // Audio-reactive 48-bar dual-tone radial spectrum ring around core
      const barBaseR = rect.w * 0.64;
      for (let b = 0; b < 48; b++) {
        const a = (b / 48) * Math.PI * 2 - t * 0.20;
        const barAmp = (4.0 + this.smoothVoice * 28 * (0.45 + 0.55 * Math.abs(Math.sin(t * 10 + b * 0.85))));
        ctx.strokeStyle = b % 4 === 0 ? `rgba(74, 222, 128, ${(0.38 + this.smoothVoice * 0.52).toFixed(2)})` : `rgba(${accentRgb}, ${(0.36 + this.smoothVoice * 0.52).toFixed(2)})`;
        ctx.lineWidth = 2.1;
        ctx.beginPath();
        ctx.moveTo(Math.cos(a) * barBaseR, Math.sin(a) * barBaseR);
        ctx.lineTo(Math.cos(a) * (barBaseR + barAmp), Math.sin(a) * (barBaseR + barAmp));
        ctx.stroke();
      }

      // Segmented glowing arcs (JARVIS Command Core Rings)
      ctx.save();
      ctx.strokeStyle = `rgba(${accentRgb}, ${(0.42 + this.smoothVoice * 0.30).toFixed(2)})`;
      ctx.lineWidth = 2.4;
      ctx.setLineDash([42, 16]);
      ctx.rotate(t * 0.32);
      ctx.beginPath(); ctx.arc(0, 0, rect.w * (0.58 + this.smoothVoice * 0.04), 0, Math.PI * 2); ctx.stroke();
      ctx.rotate(-t * 0.58);
      ctx.setLineDash([12, 18]);
      ctx.strokeStyle = `rgba(34, 211, 238, ${(0.36 + this.smoothVoice * 0.28).toFixed(2)})`;
      ctx.beginPath(); ctx.arc(0, 0, rect.w * 0.75, 0, Math.PI * 2); ctx.stroke();
      ctx.rotate(t * 0.85);
      ctx.setLineDash([8, 24]);
      ctx.strokeStyle = `rgba(74, 222, 128, 0.30)`;
      ctx.beginPath(); ctx.arc(0, 0, rect.w * 0.88, 0, Math.PI * 2); ctx.stroke();
      ctx.setLineDash([]);
      ctx.restore();

      // Tactical targeting corner brackets around center
      const brkR = rect.w * 0.99;
      ctx.strokeStyle = `rgba(${accentRgb}, 0.45)`;
      ctx.lineWidth = 1.6;
      for (let q = 0; q < 4; q++) {
        ctx.save();
        ctx.rotate((q * Math.PI) / 2 + Math.PI / 4);
        ctx.beginPath();
        ctx.arc(0, 0, brkR, -0.14, 0.14);
        ctx.stroke();
        ctx.restore();
      }

      for (let g = 0; g < 3; g++) {
        ctx.save();
        ctx.rotate(g * 0.95 + t * (0.18 + g * 0.07) * (g % 2 === 0 ? 1 : -1));
        ctx.scale(1, 0.34 + 0.14 * Math.sin(t * 0.7 + g));
        ctx.strokeStyle = g === 1 ? `rgba(167, 139, 250, ${(0.22 + this.smoothVoice * 0.15).toFixed(2)})` : `rgba(${accentRgb}, ${(0.20 + this.smoothVoice * 0.15).toFixed(2)})`;
        ctx.lineWidth = 1.3;
        ctx.beginPath(); ctx.arc(0, 0, rect.w * (0.64 + g * 0.11), 0, Math.PI * 2); ctx.stroke();
        ctx.restore();
      }

      for (const db of this.orbitalDebris) {
        const ang = db.ang + t * db.spd;
        const rx = Math.cos(ang) * rect.w * db.rScale;
        const ry = Math.sin(ang) * rect.w * db.rScale * (0.38 + Math.abs(db.tilt) * 0.4);
        const tx = Math.cos(ang - 0.16 * Math.sign(db.spd)) * rect.w * db.rScale;
        const ty = Math.sin(ang - 0.16 * Math.sign(db.spd)) * rect.w * db.rScale * (0.38 + Math.abs(db.tilt) * 0.4);
        ctx.strokeStyle = `rgba(${accentRgb}, 0.25)`;
        ctx.lineWidth = 1.1;
        ctx.beginPath(); ctx.moveTo(tx, ty); ctx.lineTo(rx, ry); ctx.stroke();
        ctx.fillStyle = `rgba(${accentRgb}, ${(0.55 + this.smoothVoice * 0.35).toFixed(2)})`;
        ctx.beginPath(); ctx.arc(rx, ry, db.sz, 0, Math.PI * 2); ctx.fill();
      }

      if (this.state.qualityMode !== "performance") {
        ctx.font = "600 9.5px ui-monospace, 'Courier New', monospace";
        ctx.textAlign = "center";
        for (const cm of this.codeMotes) {
          const ang = cm.ang + t * cm.spd;
          const depth = Math.sin(ang);
          const alpha = Math.max(0.08, Math.min(0.46, 0.24 + depth * 0.18 + this.smoothVoice * 0.15));
          const mx = Math.cos(ang) * rect.w * (cm.rScale + 0.16);
          const my = Math.sin(ang) * rect.w * 0.42 + cm.tilt * rect.h * 0.32;
          ctx.fillStyle = depth > 0 ? `rgba(${accentRgb}, ${alpha.toFixed(2)})` : `rgba(167, 139, 250, ${alpha.toFixed(2)})`;
          ctx.fillText(cm.text, mx, my);
        }
      }

      for (let nd = 0; nd < 4; nd++) {
        const ang = t * 0.72 + (nd * Math.PI) / 2;
        const nx = Math.cos(ang) * rect.w * 0.88;
        const ny = Math.sin(ang) * rect.w * 0.88;
        ctx.fillStyle = nd % 2 === 0 ? `rgba(${accentRgb}, 0.82)` : "rgba(167, 139, 250, 0.82)";
        ctx.beginPath(); ctx.arc(nx, ny, 3.6 + this.smoothVoice * 2.0, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();

      // Anti-gravity holographic floor vortex beneath boots
      ctx.save();
      ctx.translate(rect.cx + hoverX, rect.y + rect.h * 0.93 + hoverY * 0.4);
      ctx.scale(1, 0.24);
      ctx.strokeStyle = `rgba(${accentRgb}, ${(0.42 + 0.18 * Math.sin(t * 3)).toFixed(2)})`;
      ctx.lineWidth = 2.8;
      ctx.beginPath(); ctx.arc(0, 0, rect.w * 0.50, 0, Math.PI * 2); ctx.stroke();
      ctx.strokeStyle = "rgba(167, 139, 250, 0.30)";
      ctx.beginPath(); ctx.arc(0, 0, rect.w * 0.72, 0, Math.PI * 2); ctx.stroke();
      ctx.restore();

      for (const m of this.hoverMotes) {
        const mp = (m.prog + t * m.spd * (1.0 + this.smoothVoice * 0.8)) % 1.0;
        const my = rect.y + rect.h * (0.94 - mp * 0.78);
        const mx = rect.cx + m.ox * (rect.w / 340) + Math.sin(t * 2.6 + m.ox) * 12;
        ctx.fillStyle = `rgba(${accentRgb}, ${(Math.sin(mp * Math.PI) * 0.72).toFixed(2)})`;
        ctx.beginPath(); ctx.arc(mx, my, m.r * (1.0 + this.smoothVoice * 0.38), 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();

      // 3. Real-Body Female Hologram (WebGL2 Mesh Shader)
      if (this.glReady && this.imgReady && modelOpacity > 0.01) {
        const gl = this.gl;
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.useProgram(this.glProg);
        gl.bindVertexArray(this.glVao);
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, this.glTex);

        const q = this.state.qualityMode;
        const dpr = q === "performance" ? 1 : Math.min(window.devicePixelRatio || 1, q === "high" ? 2 : 1.5);
        const vx = Math.floor((rect.x + hoverX) * dpr);
        const vy = Math.floor((h - (rect.y + hoverY + rect.h)) * dpr);
        gl.viewport(vx, vy, Math.max(1, Math.floor(rect.w * dpr)), Math.max(1, Math.floor(rect.h * dpr)));

        gl.uniform1f(this.uLocs.uTime, t);
        gl.uniform1f(this.uLocs.uBreath, Math.sin(t * 1.55));
        gl.uniform1f(this.uLocs.uHoverTilt, this.smoothTilt);
        gl.uniform1f(this.uLocs.uVoice, this.smoothVoice);
        gl.uniform1f(this.uLocs.uOpacity, modelOpacity);
        gl.uniform1f(this.uLocs.uScanY, scanY);
        gl.uniform1f(this.uLocs.uScanActive, scanActive);
        gl.uniform3f(this.uLocs.uAccent, accentGl[0], accentGl[1], accentGl[2]);
        gl.drawElements(gl.TRIANGLES, this.glCount, gl.UNSIGNED_SHORT, 0);
      } else if (this.featheredFallback && modelOpacity > 0.01) {
        ctx.save();
        ctx.globalAlpha = modelOpacity;
        ctx.drawImage(this.featheredFallback, rect.x + hoverX, rect.y + hoverY, rect.w, rect.h);
        ctx.restore();
      }

      // 4. Multi-line Glowing Side Speaking Waves + Huge Shockwave Blasts + Drag Sparks
      if (modelOpacity > 0.45) this._drawGestures(ctx, t, rect, hoverX, hoverY, accentRgb);
      if ((this.smoothVoice > 0.03 || this.state.mode === "speaking" || this.state.mode === "listening") && modelOpacity > 0.35) {
        this._drawSideWaves(ctx, t, rect, hoverX, hoverY, accentRgb);
      }
      this._drawDragSparks(ctx, t);
      this._drawBlasts(ctx, t, screenDiag);
    }

    addDragSpark(x, y) {
      for (let i = 0; i < 4; i++) {
        const ang = Math.random() * Math.PI * 2;
        const spd = 25 + Math.random() * 65;
        this.dragSparks.push({
          x: x + (Math.random() - 0.5) * 16,
          y: y + (Math.random() - 0.5) * 16,
          vx: Math.cos(ang) * spd,
          vy: Math.sin(ang) * spd,
          r: 2.0 + Math.random() * 3.4,
          hue: i % 2 === 0 ? "56,226,255" : "167,139,250",
          born: performance.now() * 0.001,
          life: 0.45 + Math.random() * 0.25,
        });
      }
      if (this.dragSparks.length > 140) this.dragSparks.splice(0, this.dragSparks.length - 140);
    }

    _drawDragSparks(ctx, t) {
      if (!this.dragSparks || this.dragSparks.length === 0) return;
      this.dragSparks = this.dragSparks.filter((s) => (t - s.born) < s.life);
      ctx.save();
      for (const s of this.dragSparks) {
        const el = t - s.born;
        const fade = Math.max(0, 1 - el / s.life);
        const px = s.x + s.vx * el;
        const py = s.y + s.vy * el;
        ctx.fillStyle = `rgba(${s.hue}, ${(fade * 0.85).toFixed(2)})`;
        ctx.beginPath();
        ctx.arc(px, py, s.r * fade, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    triggerBlast(x, y, options) {
      const opts = options || {};
      const large = opts.large !== false;
      const count = large ? 42 : 20;
      const particles = Array.from({ length: count }, (_, i) => {
        const ang = (i / count) * Math.PI * 2 + (Math.random() - 0.5) * 0.12;
        const spd = (large ? 460 : 220) + Math.random() * (large ? 680 : 240);
        const hues = ["56,226,255", "167,139,250", "224,247,255"];
        return { ang, spd, len: (large ? 44 : 22) + Math.random() * 48, width: 1.4 + Math.random() * 2.0, hue: hues[i % hues.length] };
      });
      this.blasts.push({
        x, y,
        startedAt: performance.now() * 0.001,
        duration: large ? 1.05 : 0.65,
        large,
        particles,
      });
    }

    _drawBlasts(ctx, t, screenDiag) {
      if (!this.blasts || this.blasts.length === 0) return;
      this.blasts = this.blasts.filter((b) => (t - b.startedAt) < b.duration);
      for (const b of this.blasts) {
        const el = t - b.startedAt;
        const p = Math.min(1, el / b.duration);
        const fade = 1 - p;
        const easeOut = 1 - Math.pow(1 - p, 3);
        const maxR = b.large ? Math.max(680, (screenDiag || 1400) * 0.65) : 190;

        ctx.save();
        if (p < 0.34) {
          const coreA = (1 - p / 0.34) * 0.78;
          const rCore = 40 + easeOut * 260;
          const flare = ctx.createRadialGradient(b.x, b.y, 2, b.x, b.y, rCore);
          flare.addColorStop(0, `rgba(255,255,255,${coreA.toFixed(2)})`);
          flare.addColorStop(0.25, `rgba(56,226,255,${(coreA * 0.78).toFixed(2)})`);
          flare.addColorStop(0.55, `rgba(167,139,250,${(coreA * 0.35).toFixed(2)})`);
          flare.addColorStop(1, "rgba(56,226,255,0)");
          ctx.fillStyle = flare;
          ctx.beginPath(); ctx.arc(b.x, b.y, rCore, 0, Math.PI * 2); ctx.fill();
        }

        for (let hx = 0; hx < 2; hx++) {
          const hp = Math.max(0, Math.min(1, (p - hx * 0.12) * 1.15));
          const hr = 24 + (1 - Math.pow(1 - hp, 2.5)) * (maxR * (hx === 0 ? 0.85 : 0.55));
          ctx.save();
          ctx.translate(b.x, b.y);
          ctx.rotate((hx === 0 ? 1 : -1.4) * el * 2.2);
          ctx.strokeStyle = hx === 0 ? `rgba(56,226,255,${(fade * 0.82).toFixed(2)})` : `rgba(167,139,250,${(fade * 0.72).toFixed(2)})`;
          ctx.lineWidth = Math.max(1.2, (3.2 - hx) * fade);
          ctx.beginPath();
          for (let s = 0; s <= 6; s++) {
            const a = (s / 6) * Math.PI * 2;
            const px = Math.cos(a) * hr;
            const py = Math.sin(a) * hr;
            if (s === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
          }
          ctx.stroke();
          ctx.restore();
        }

        const arcSpecs = [
          { r: 22 + easeOut * maxR, rot: el * 2.8, dash: [38, 14, 10, 14], col: "56,226,255", lw: 3.4 },
          { r: 16 + Math.pow(p, 0.72) * maxR * 0.76, rot: -el * 3.4, dash: [18, 22], col: "167,139,250", lw: 2.2 },
          { r: 12 + Math.pow(p, 0.55) * maxR * 0.52, rot: el * 4.5, dash: [6, 16], col: "224,247,255", lw: 1.6 },
        ];
        for (const sp of arcSpecs) {
          ctx.save();
          ctx.translate(b.x, b.y);
          ctx.rotate(sp.rot);
          ctx.setLineDash(sp.dash);
          ctx.strokeStyle = `rgba(${sp.col},${(fade * 0.88).toFixed(2)})`;
          ctx.lineWidth = Math.max(1.0, sp.lw * fade);
          ctx.beginPath(); ctx.arc(0, 0, sp.r, 0, Math.PI * 2); ctx.stroke();
          ctx.restore();
        }

        for (const pt of b.particles) {
          const dist = pt.spd * el * (1 - p * 0.25);
          const tail = Math.max(0, dist - pt.len * (0.4 + fade));
          const x1 = b.x + Math.cos(pt.ang) * tail;
          const y1 = b.y + Math.sin(pt.ang) * tail;
          const x2 = b.x + Math.cos(pt.ang) * dist;
          const y2 = b.y + Math.sin(pt.ang) * dist;
          ctx.strokeStyle = `rgba(${pt.hue}, ${(fade * 0.94).toFixed(2)})`;
          ctx.lineWidth = Math.max(0.8, pt.width * fade);
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        }

        if (b.large && p < 0.65) {
          const scanAlpha = (1 - p / 0.65) * 0.35;
          ctx.strokeStyle = `rgba(56,226,255,${scanAlpha.toFixed(2)})`;
          ctx.lineWidth = 1.5;
          const span = easeOut * maxR * 0.95;
          ctx.beginPath();
          ctx.moveTo(b.x - span, b.y); ctx.lineTo(b.x + span, b.y);
          ctx.moveTo(b.x, b.y - span * 0.5); ctx.lineTo(b.x, b.y + span * 0.5);
          ctx.stroke();
        }
        ctx.restore();
      }
    }

    _drawSideWaves(ctx, t, rect, hx, hy, accentRgb) {
      const isSpk = this.state.mode === "speaking";
      const isLst = this.state.mode === "listening";
      const ampBase = isSpk ? Math.max(0.62, this.smoothVoice) : (isLst ? Math.max(0.28, this.smoothVoice * 0.85) : this.smoothVoice);
      if (ampBase <= 0.02) return;

      const midY = rect.y + rect.h * 0.35 + hy;
      const waveSpan = Math.min(220, Math.max(118, rect.w * 0.38));
      const heightSpan = Math.min(230, Math.max(140, rect.h * 0.30));
      const lineColors = [
        `rgba(56, 226, 255, ${(0.92 * Math.min(1, ampBase + 0.15)).toFixed(2)})`,
        `rgba(129, 140, 248, ${(0.78 * Math.min(1, ampBase + 0.1)).toFixed(2)})`,
        `rgba(34, 211, 238, ${(0.62 * Math.min(1, ampBase + 0.05)).toFixed(2)})`,
        `rgba(224, 247, 255, ${(0.52 * ampBase).toFixed(2)})`,
      ];

      ctx.save();
      for (const side of [-1, 1]) {
        const anchorX = rect.cx + hx + side * (rect.w * 0.36);
        // 4 Layered large fluid harmonic wave ribbons beside PREET (no shadowBlur for crisp 60fps speed)
        for (let l = 0; l < 4; l++) {
          ctx.strokeStyle = lineColors[l];
          ctx.lineWidth = l === 0 ? 3.2 : 2.0;
          ctx.beginPath();
          const steps = 40;
          for (let s = 0; s <= steps; s++) {
            const u = s / steps;
            const env = Math.sin(u * Math.PI);
            const y = midY - heightSpan * 0.5 + u * heightSpan;
            const freq = 5.5 + l * 1.9;
            const speed = (isSpk ? 12.0 : 5.5) + l * 2.1;
            const dx = side * (
              Math.sin(u * freq - t * speed + l * 1.1) * (22 + 34 * ampBase) * env
              + Math.cos(u * (freq * 1.6) + t * (speed * 0.7)) * 13 * ampBase * env
            );
            const px = anchorX + side * (l * 9) + dx;
            if (s === 0) ctx.moveTo(px, y); else ctx.lineTo(px, y);
          }
          ctx.stroke();
        }
        // Vertical glowing spectrum bars next to waves
        const barAnchorX = anchorX + side * (waveSpan * 0.40);
        for (let b = 0; b < 9; b++) {
          const offsetY = (b - 4) * 18;
          const bLen = (10 + 36 * ampBase * Math.abs(Math.sin(t * 9.5 + b * 0.85 + side)));
          ctx.fillStyle = b % 2 === 0 ? `rgba(${accentRgb}, 0.82)` : "rgba(167, 139, 250, 0.75)";
          ctx.fillRect(side > 0 ? barAnchorX : barAnchorX - bLen, midY + offsetY - 2.5, bLen, 5);
        }
      }
      ctx.restore();
    }

    _drawStartupDots(ctx, p, rect, hx, hy, accentRgb) {
      const dots = this.assemblyDots;
      const fade = p > 0.70 ? Math.max(0, 1 - (p - 0.70) / 0.25) : 1.0;
      if (fade <= 0.01) return;
      for (let i = 0; i < dots.length; i++) {
        const d = dots[i];
        const tx = rect.x + hx + d.nx * rect.w;
        const ty = rect.y + hy + d.ny * rect.h;
        const tStart = 0.14 + d.stage * 0.05;
        const raw = Math.max(0, Math.min(1, (p - tStart) / 0.44));
        const ease = raw < 0.5 ? 4 * raw * raw * raw : 1 - Math.pow(-2 * raw + 2, 3) / 2;
        const x = d.sx + (tx - d.sx) * ease + Math.sin(raw * Math.PI) * d.arc * (1 - ease);
        const y = d.sy + (ty - d.sy) * ease + Math.cos(raw * Math.PI) * (d.arc * 0.35) * (1 - ease);
        const blend = Math.max(0, (ease - 0.55) / 0.45);
        const cr = Math.round(135 + (d.r - 135) * blend);
        const cg = Math.round(226 + (d.g - 226) * blend);
        const cb = Math.round(255 + (d.b - 255) * blend);
        ctx.fillStyle = `rgba(${cr},${cg},${cb},${((0.45 + 0.55 * ease) * fade).toFixed(2)})`;
        ctx.fillRect(x, y, d.sz, d.sz);
      }
    }

    _drawGestures(ctx, t, rect, hx, hy, accentRgb) {
      const g = this.state.gesture;
      if (!g || g === "none" || g === "nod") return;
      const el = t - this.state.gestureStartedAt;
      if (el > this.state.gestureDuration) { this.state.gesture = "none"; return; }
      const fade = Math.min(1, el / 0.35) * Math.min(1, (this.state.gestureDuration - el) / 0.45);
      // Clean holographic pulse wave around center without text/emoji gimmick
      const cx = rect.cx + hx, cy = rect.y + rect.h * 0.28 + hy;
      ctx.save();
      ctx.globalAlpha = fade * 0.65;
      ctx.strokeStyle = `rgba(${accentRgb}, 0.72)`;
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.arc(cx, cy, rect.w * (0.28 + 0.18 * (el / this.state.gestureDuration)), 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    showCornerConnectedToast(label, batteryPct, isOffline = false) {
      let el = document.getElementById("preetCornerToast");
      if (!el) {
        el = document.createElement("div");
        el.id = "preetCornerToast";
        el.style.cssText = "position:fixed;right:20px;top:20px;z-index:9999;pointer-events:none;padding:10px 16px;border-radius:14px;background:rgba(8,22,54,0.86);border:1px solid rgba(56,226,255,0.45);color:#e6f7ff;font:600 13px system-ui;backdrop-filter:blur(16px);box-shadow:0 8px 28px rgba(0,0,0,0.4);opacity:0;transform:translateY(-8px);transition:all .28s ease;";
        document.body.appendChild(el);
      }
      if (isOffline) {
        el.style.borderColor = "rgba(244,63,94,0.65)";
        el.style.color = "#fecdd3";
        el.textContent = `○ Disconnected • ${label}`;
      } else {
        el.style.borderColor = "rgba(56,226,255,0.45)";
        el.style.color = "#e6f7ff";
        const bat = typeof batteryPct === "number" && batteryPct >= 0 ? ` • ${batteryPct}%` : "";
        el.textContent = `● Connected • ${label}${bat}`;
      }
      requestAnimationFrame(() => { el.style.opacity = "1"; el.style.transform = "translateY(0)"; });
      clearTimeout(this._toastTimer);
      this._toastTimer = setTimeout(() => { el.style.opacity = "0"; el.style.transform = "translateY(-8px)"; }, 3200);
    }
  }

  global.attachCornerBlastButton = function (btn, engine, options) {
    if (!btn || !engine) return;
    const opts = options || {};
    let dragging = false, moved = false;
    let startX = 0, startY = 0, origLeft = 0, origTop = 0;

    function applyPos(x, y) {
      if (typeof x === "number" && typeof y === "number" && x >= 0 && y >= 0) {
        const clampedX = Math.max(10, Math.min(window.innerWidth - btn.offsetWidth - 10, x));
        const clampedY = Math.max(10, Math.min(window.innerHeight - btn.offsetHeight - 10, y));
        btn.style.right = "auto";
        btn.style.bottom = "auto";
        btn.style.left = clampedX + "px";
        btn.style.top = clampedY + "px";
      } else {
        btn.style.left = "auto";
        btn.style.top = "auto";
        btn.style.right = "22px";
        btn.style.bottom = "22px";
      }
    }

    btn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      dragging = true;
      moved = false;
      const r = btn.getBoundingClientRect();
      startX = e.clientX;
      startY = e.clientY;
      origLeft = r.left;
      origTop = r.top;
      btn.setPointerCapture?.(e.pointerId);
      btn.classList.add("dragging");
    });

    btn.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      const dx = e.clientX - startX;
      const dy = e.clientY - startY;
      if (Math.hypot(dx, dy) > 6) moved = true;
      if (!moved) return;
      if (moved) {
        engine.addDragSpark(e.clientX, e.clientY);
      }
      applyPos(origLeft + dx, origTop + dy);
    });

    btn.addEventListener("pointerup", (e) => {
      if (!dragging) return;
      dragging = false;
      btn.classList.remove("dragging");
      btn.releasePointerCapture?.(e.pointerId);
      if (moved) {
        const r = btn.getBoundingClientRect();
        opts.onMove?.(Math.round(r.left), Math.round(r.top));
      } else {
        opts.onClick?.();
      }
    });

    return { applyPos };
  };

  global.renderCyberEyeIcon = function (btn, desktopVisible) {
    if (!btn) return;
    const stroke = desktopVisible ? "#38e2ff" : "#a78bfa";
    const glow = desktopVisible ? "rgba(56,226,255,0.65)" : "rgba(167,139,250,0.65)";
    btn.style.borderColor = stroke;
    btn.style.boxShadow = `0 0 24px ${glow}, inset 0 0 12px ${desktopVisible ? "rgba(56,226,255,0.22)" : "rgba(167,139,250,0.22)"}`;
    btn.title = desktopVisible
      ? "Eye Shield: Tap to Hide Desktop Items • Drag anywhere"
      : "Eye Vision: Tap to Reveal Desktop Items • Drag anywhere";
    btn.innerHTML = `
      <svg width="26" height="26" viewBox="0 0 36 36" fill="none" style="filter:drop-shadow(0 0 6px ${glow});pointer-events:none">
        <circle cx="18" cy="18" r="16" stroke="${stroke}" stroke-opacity="0.4" stroke-width="1" stroke-dasharray="4 3"/>
        <path d="M4 18C7.5 11.5 12.4 8.5 18 8.5C23.6 8.5 28.5 11.5 32 18C28.5 24.5 23.6 27.5 18 27.5C12.4 27.5 7.5 24.5 4 18Z" stroke="${stroke}" stroke-width="2" stroke-linejoin="round"/>
        <circle cx="18" cy="18" r="5.5" stroke="${stroke}" stroke-width="1.8"/>
        <circle cx="18" cy="18" r="2.3" fill="${stroke}"/>
        ${desktopVisible ? `<line x1="18" y1="6" x2="18" y2="9" stroke="${stroke}" stroke-width="1.4"/><line x1="18" y1="27" x2="18" y2="30" stroke="${stroke}" stroke-width="1.4"/>` : `<line x1="7" y1="29" x2="29" y2="7" stroke="#f472b6" stroke-width="2.2" stroke-linecap="round"/>`}
      </svg>`;
  };

  global.PreetCharacterEngine = PreetCharacterEngine;
})(window);
