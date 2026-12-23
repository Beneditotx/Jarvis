// Esfera de partículas do Jarvis (interface nova e apresentação). WebGL puro, sem biblioteca; sem WebGL, Canvas 2D
// com menos partículas. Uso:
//   const e = new Esfera(canvas, { lugar: () => ({ x, y, r }) });   // centro e raio em px da página
//   e.estado("repouso" | "ouvindo" | "pensando" | "falando" | "erro");  e.nivel(0..1);  e.reduzido(true);  e.pausar(true)
//   e.montar(0..1, vel): 0 = partículas espalhadas, 1 = esfera formada (a apresentação "acorda" assim); vel = rapidez (1.4)
(function () {
  const ESTADOS = {  // cores: gradiente de 3 tons; giro em rad/s; onda = faixas atravessando; agita = reação à voz
    repouso:  { cores: ["#2f6bff", "#22d3ee", "#b8f53a"], giro: .10, onda: 0, agita: .15, brilho: .9 },
    ouvindo:  { cores: ["#06a46e", "#3cf7a8", "#22d3ee"], giro: .16, onda: 0, agita: .7, brilho: 1.05 },
    pensando: { cores: ["#2457ff", "#1fd6f0", "#3cf7a8"], giro: .65, onda: 1, agita: .25, brilho: 1.05 },
    falando:  { cores: ["#f5a00b", "#ffd76a", "#3ce0a0"], giro: .14, onda: 0, agita: .85, brilho: 1.15 },
    erro:     { cores: ["#e5252a", "#ff6a48", "#ffc1a8"], giro: .22, onda: 0, agita: .3, brilho: 1.2 },
  };
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
  const PARAMS = ["giro", "onda", "agita", "brilho"];

  function gerar(n) {  // casca (Fibonacci), um pouco de volume por dentro e poeira em volta
    const pos = new Float32Array(n * 3), rnd = new Float32Array(n);
    const casca = Math.floor(n * .78), dentro = Math.floor(n * .1), ga = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < n; i++) {
      let x, y, z;
      if (i < casca) {
        y = 1 - 2 * (i + .5) / casca;
        const r = Math.sqrt(1 - y * y), th = ga * i, j = 1 + (Math.random() - .5) * .035;
        x = Math.cos(th) * r * j; z = Math.sin(th) * r * j; y *= j;
      } else {
        const u = Math.random() * 2 - 1, th = Math.random() * Math.PI * 2, r = Math.sqrt(1 - u * u);
        const R = i < casca + dentro ? .3 + Math.random() * .62 : 1.12 + Math.random() ** 2 * .75;
        x = Math.cos(th) * r * R; y = u * R; z = Math.sin(th) * r * R;
      }
      pos[i * 3] = x; pos[i * 3 + 1] = y; pos[i * 3 + 2] = z; rnd[i] = Math.random();
    }
    return { pos, rnd };
  }

  const VS = `
attribute vec3 aP; attribute float aR;
uniform float uT, uGiro, uOnda, uAgita, uNivel, uPulso, uMontar, uTam, uRaio;
uniform vec2 uRes, uCentro;
uniform vec3 uC1, uC2, uC3;
varying vec3 vCor; varying float vA;
void main() {
  vec3 p = aP; float L = length(p);
  float n = sin(p.x * 3.1 + uT * .7 + aR * 6.28) * sin(p.y * 2.7 - uT * .55) * sin(p.z * 3.3 + uT * .63);
  float banda = pow(sin(p.y * 6. - uT * 4.5) * .5 + .5, 8.);
  float d = 1. + n * .05 * (1. + uAgita * 2.) + uOnda * .07 * banda
          + uNivel * uAgita * .16 * sin(aR * 50. + uT * 14.) * (.5 + .5 * n) + uNivel * uAgita * .12
          + .015 * sin(uT * 1.1 + L * 2.) + uPulso * .2 * (1. - smoothstep(0., 1., L - 1.));
  p *= d;
  vec3 solto = normalize(aP + vec3(.0001)) * (2.2 + aR * 3.5) + vec3(sin(aR * 91.), cos(aR * 57.), sin(aR * 23.)) * 1.4;
  p = mix(solto, p, uMontar);
  float c = cos(uGiro), s = sin(uGiro);
  p = vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
  c = cos(.38); s = sin(.38);
  p = vec3(p.x, c * p.y - s * p.z, s * p.y + c * p.z);
  float persp = 3.2 / max(3.2 - p.z, .4);  // partículas soltas perto da "câmera" não viram bolhas gigantes
  vec2 px = uCentro + vec2(p.x, -p.y) * persp * uRaio;
  gl_Position = vec4(px.x / uRes.x * 2. - 1., 1. - px.y / uRes.y * 2., 0., 1.);
  gl_PointSize = uTam * min(persp, 2.5) * (.55 + aR * .9);  // perto da câmera não passa de 2,5x: ponto enorme travava a tela cheia
  float g = .5 + .5 * sin(p.y * 1.7 + p.x * 1.1 + uT * .35 + aR * .6);
  vCor = g < .5 ? mix(uC1, uC2, g * 2.) : mix(uC2, uC3, g * 2. - 1.);
  vA = clamp(p.z * .5 + .6, .15, 1.) * (.55 + aR * .45) * (L > 1.1 ? .45 : 1.);
}`;
  const FS = `
precision mediump float;
varying vec3 vCor; varying float vA; uniform float uBrilho;
void main() {
  float r = length(gl_PointCoord - .5) * 2.; float a = 1. - smoothstep(0., 1., r); a *= a;
  gl_FragColor = vec4(vCor * a * vA * uBrilho * 1.5 + vec3(pow(a, 6.) * .35 * vA), 1.);
}`;

  class Esfera {
    constructor(canvas, op = {}) {
      this.cv = canvas;
      this.lugar = op.lugar || (() => ({ x: innerWidth / 2, y: innerHeight / 2, r: Math.min(innerWidth, innerHeight) * .3 }));
      this.fundo = rgb(op.fundo || "#06080c");
      this._red = op.reduzido ?? matchMedia("(prefers-reduced-motion: reduce)").matches;
      this._pausa = false; this._nome = "repouso"; this._volta = null;
      this.alvo = { ...ESTADOS.repouso }; this.cur = { ...ESTADOS.repouso, cores: ESTADOS.repouso.cores.map(rgb) };
      this.niv = 0; this.nivAlvo = 0; this.pulso = 0; this.giroAc = 0; this.t = 0;
      this.mont = op.montado === false ? 0 : 1; this.montAlvo = this.mont;
      this.fps = 0; this._q = 0; this._qt = performance.now();
      this.gl = canvas.getContext("webgl", { alpha: false, antialias: false, powerPreference: "low-power" });
      this.modo = this.gl ? "webgl" : "canvas";
      this.n = this.gl ? (op.particulas || 14000) : 1800;
      this.dados = gerar(this.n);
      this.gl ? this._iniciarGL() : (this.g2 = canvas.getContext("2d"));
      this._medir(); addEventListener("resize", () => this._medir());
      this._ultimo = performance.now();
      requestAnimationFrame(t => this._quadro(t));
    }
    estado(nome) {
      if (!ESTADOS[nome]) return;
      clearTimeout(this._volta);
      if (nome === "erro") {  // pulso curto e volta ao que estava, sem travar a tela
        this.pulso = 1;
        this._volta = setTimeout(() => this.estado(this._nome), 1200);
      } else this._nome = nome;
      this.alvo = { ...ESTADOS[nome] };
    }
    nivel(x) { this.nivAlvo = Math.max(0, Math.min(1, +x || 0)); }
    reduzido(sim) { this._red = !!sim; this._medir(); }
    pausar(sim) { this._pausa = !!sim; }
    montar(x, vel = 1.4) { this.montAlvo = Math.max(0, Math.min(1, x)); this.montVel = vel; }

    _medir() {  // densidade limitada: em tela grande cada pixel a mais custa no vídeo integrado
      // clientWidth ignora o zoom do CSS (menu circular): sem ele o canvas sai esticado e pixelado
      this.zoom = this.cv.currentCSSZoom || 1;
      this.dpr = (this._red ? 1 : Math.min(devicePixelRatio || 1, 1.5)) * this.zoom;
      this.cv.width = Math.round(this.cv.clientWidth * this.dpr);
      this.cv.height = Math.round(this.cv.clientHeight * this.dpr);
      if (this.gl) this.gl.viewport(0, 0, this.cv.width, this.cv.height);
    }
    _iniciarGL() {
      const gl = this.gl, sh = (tipo, src) => {
        const s = gl.createShader(tipo); gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
        return s;
      };
      const pr = this.pr = gl.createProgram();
      gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS));
      gl.linkProgram(pr); gl.useProgram(pr);
      for (const [nome, arr, k] of [["aP", this.dados.pos, 3], ["aR", this.dados.rnd, 1]]) {
        const b = gl.createBuffer(), loc = gl.getAttribLocation(pr, nome);
        gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW);
        gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, k, gl.FLOAT, false, 0, 0);
      }
      this.u = {};
      for (const n of ["uT", "uGiro", "uOnda", "uAgita", "uNivel", "uPulso", "uMontar", "uTam", "uRaio", "uRes", "uCentro",
                       "uC1", "uC2", "uC3", "uBrilho"]) this.u[n] = gl.getUniformLocation(pr, n);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);  // somar luz: onde as partículas se juntam, brilha
    }
    _quadro(agora) {
      requestAnimationFrame(t => this._quadro(t));
      const dt = Math.min(.05, (agora - this._ultimo) / 1000); this._ultimo = agora;
      if (this._pausa || document.hidden) return;
      this._q++;
      if (agora - this._qt >= 1000) { this.fps = Math.round(this._q * 1000 / (agora - this._qt)); this._q = 0; this._qt = agora; }
      const k = 1 - Math.exp(-dt * 2.6), red = this._red ? .3 : 1;  // transições suaves entre estados
      for (const p of PARAMS) this.cur[p] += (this.alvo[p] - this.cur[p]) * k;
      this.cur.cores = this.cur.cores.map((c, i) => c.map((v, j) => v + (rgb(this.alvo.cores[i])[j] - v) * k));
      this.niv += (this.nivAlvo - this.niv) * (this.nivAlvo > this.niv ? .45 : .12);
      this.pulso *= Math.exp(-dt * 2.2);
      this.mont += (this.montAlvo - this.mont) * (1 - Math.exp(-dt * (this.montVel || 1.4)));
      this.t += dt * red; this.giroAc += this.cur.giro * dt * red;
      const L = this.lugar(), d = this.dpr;
      const v = { t: this.t, giro: this.giroAc, onda: this.cur.onda * red, agita: this.cur.agita * red, nivel: this.niv,
                  pulso: this.pulso, montar: this.mont, x: L.x * d, y: L.y * d, r: L.r * d,
                  tam: this.zoom * Math.max(2.4, Math.min(7, L.r * d / this.zoom / 62)) };  // zoom: mesmo visual, mais pixels
      this.modo === "webgl" ? this._gl(v) : this._2d(v);
    }
    _gl(v) {
      const gl = this.gl, u = this.u, c = this.cur;
      gl.clearColor(...this.fundo, 1); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform1f(u.uT, v.t); gl.uniform1f(u.uGiro, v.giro); gl.uniform1f(u.uOnda, v.onda); gl.uniform1f(u.uAgita, v.agita);
      gl.uniform1f(u.uNivel, v.nivel); gl.uniform1f(u.uPulso, v.pulso); gl.uniform1f(u.uMontar, v.montar);
      gl.uniform1f(u.uTam, v.tam); gl.uniform1f(u.uRaio, v.r); gl.uniform1f(u.uBrilho, c.brilho);
      gl.uniform2f(u.uRes, this.cv.width, this.cv.height); gl.uniform2f(u.uCentro, v.x, v.y);
      gl.uniform3fv(u.uC1, c.cores[0]); gl.uniform3fv(u.uC2, c.cores[1]); gl.uniform3fv(u.uC3, c.cores[2]);
      gl.drawArrays(gl.POINTS, 0, this._red ? Math.floor(this.n * .35) : this.n);
    }
    _2d(v) {  // a mesma conta do shader, no processador
      const g = this.g2, W = this.cv.width, H = this.cv.height, { pos, rnd } = this.dados, cs = this.cur.cores;
      g.globalCompositeOperation = "source-over";
      g.fillStyle = `rgb(${this.fundo.map(x => x * 255 | 0)})`; g.fillRect(0, 0, W, H);
      g.globalCompositeOperation = "lighter";
      const cg = Math.cos(v.giro), sg = Math.sin(v.giro), ct = Math.cos(.38), st = Math.sin(.38), sin = Math.sin;
      const m = this._red ? Math.floor(this.n * .35) : this.n;
      for (let i = 0; i < m; i++) {
        let x = pos[i * 3], y = pos[i * 3 + 1], z = pos[i * 3 + 2]; const a = rnd[i], L = Math.hypot(x, y, z);
        const n = sin(x * 3.1 + v.t * .7 + a * 6.28) * sin(y * 2.7 - v.t * .55) * sin(z * 3.3 + v.t * .63);
        const d = 1 + n * .05 * (1 + v.agita * 2) + v.onda * .07 * ((sin(y * 6 - v.t * 4.5) * .5 + .5) ** 8)
                + v.nivel * v.agita * (.16 * sin(a * 50 + v.t * 14) * (.5 + .5 * n) + .12) + v.pulso * .2 * (L < 1.1 ? 1 : 0);
        x *= d; y *= d; z *= d;
        const s = 2.2 + a * 3.5, nl = L || 1;
        x = x * v.montar + (x / d / nl * s + sin(a * 91) * 1.4) * (1 - v.montar);
        y = y * v.montar + (y / d / nl * s + Math.cos(a * 57) * 1.4) * (1 - v.montar);
        z = z * v.montar + (z / d / nl * s + sin(a * 23) * 1.4) * (1 - v.montar);
        const rx = cg * x + sg * z, rz = -sg * x + cg * z, ry = ct * y - st * rz, rz2 = st * y + ct * rz;
        const p = 3.2 / Math.max(3.2 - rz2, .4), px = v.x + rx * p * v.r, py = v.y - ry * p * v.r;
        if (px < 0 || py < 0 || px > W || py > H) continue;
        const gg = .5 + .5 * sin(ry * 1.7 + rx * 1.1 + v.t * .35 + a * .6);
        const [c1, c2] = gg < .5 ? [cs[0], cs[1]] : [cs[1], cs[2]], f = gg < .5 ? gg * 2 : gg * 2 - 1;
        const al = Math.min(1, Math.max(.15, rz2 * .5 + .6)) * (.55 + a * .45) * (L > 1.1 ? .45 : 1) * this.cur.brilho;
        g.fillStyle = `rgba(${(c1[0] + (c2[0] - c1[0]) * f) * 255 | 0},${(c1[1] + (c2[1] - c1[1]) * f) * 255 | 0},${(c1[2] + (c2[2] - c1[2]) * f) * 255 | 0},${al.toFixed(2)})`;
        const t = v.tam * Math.min(p, 2.5) * (.55 + a * .9) * .7;
        g.fillRect(px - t / 2, py - t / 2, t, t);
      }
    }
  }
  window.Esfera = Esfera;
})();
