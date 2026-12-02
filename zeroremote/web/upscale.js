// SPDX-License-Identifier: MIT
// Ampliar la pantalla de 320×170 del Cardputer al tamaño real del móvil con la tarjeta gráfica
// (WebGL2), en vez de estirarla con el navegador. Tres formas:
//  - pixel:  píxeles nítidos, con los bordes suavizados a cualquier escala («sharp bilinear»)
//  - xbr:    xBR (Hyllian): encuentra los bordes del dibujo y redondea diagonales y curvas
//  - sharp:  bicúbica (Catmull-Rom) + RCAS, el paso de nitidez de AMD FSR 1
//
// Los sombreadores son de BlackLight, de rwr0n1n (MIT, github.com/rwr0N1N/BlackLight,
// web/js/upscale.js), sin cambios en lo que calculan; lo de alrededor está adaptado a esta
// página (un <script> normal, sin módulos ni dependencias).
"use strict";

(() => {
const VS = `#version 300 es
in vec2 p; out vec2 uv;
void main(){ uv = vec2(p.x * .5 + .5, .5 - p.y * .5); gl_Position = vec4(p, 0., 1.); }`;

const HEAD = `#version 300 es
precision highp float;
uniform sampler2D src; uniform vec2 srcSize; uniform vec2 outSize;
in vec2 uv; out vec4 o;
vec3 T(ivec2 q){ q = clamp(q, ivec2(0), ivec2(srcSize) - 1); return texelFetch(src, q, 0).rgb; }
`;

const FS_PIXEL = HEAD + `
void main(){
  vec2 t = uv * srcSize;
  vec2 i = floor(t), f = t - i;
  vec2 s = outSize / srcSize;
  vec2 r = clamp((f - .5) * s + .5, 0., 1.);
  o = vec4(texture(src, (i + r) / srcSize).rgb, 1.);
}`;

const FS_XBR = HEAD + `
float df(vec3 a, vec3 b){
  vec3 c = a - b;
  float Y = abs(dot(c, vec3(.299, .587, .114)));
  float U = abs(dot(c, vec3(-.169, -.331, .5)));
  float V = abs(dot(c, vec3(.5, -.419, -.081)));
  return 48. * Y + 7. * U + 6. * V;
}
bool eqc(vec3 a, vec3 b){ return df(a, b) < .6; }
void main(){
  vec2 t = uv * srcSize;
  ivec2 e = ivec2(floor(t));
  vec2 fp = fract(t);
  ivec2 dir = ivec2(fp.x < .5 ? -1 : 1, fp.y < .5 ? -1 : 1);
  #define P(x, y) T(e + ivec2(x, y) * dir)
  vec3 E = P(0, 0), F = P(1, 0), H = P(0, 1), I = P(1, 1), C = P(1, -1), G = P(-1, 1),
       B = P(0, -1), D = P(-1, 0), F4 = P(2, 0), H5 = P(0, 2), I4 = P(2, 1), I5 = P(1, 2);
  float wd1 = df(E, C) + df(E, G) + df(I, H5) + df(I, F4) + 4. * df(H, F);
  float wd2 = df(H, D) + df(H, I5) + df(F, I4) + df(F, B) + 4. * df(E, I);
  vec3 col = E;
  if (wd1 < wd2 && !eqc(E, F) && !eqc(E, H)) {
    vec3 nc = df(E, F) <= df(E, H) ? F : H;
    vec2 q = abs(fp - .5);
    float u = q.x + q.y;
    float w = max(fwidth(u), .02);
    col = mix(E, nc, smoothstep(.5 - w, .5 + w, u));
  }
  o = vec4(col, 1.);
}`;

const FS_CUBIC = HEAD + `
vec4 cr(float x){
  float x2 = x * x, x3 = x2 * x;
  return vec4(-.5 * x3 + x2 - .5 * x, 1.5 * x3 - 2.5 * x2 + 1., -1.5 * x3 + 2. * x2 + .5 * x, .5 * x3 - .5 * x2);
}
void main(){
  vec2 t = uv * srcSize - .5;
  ivec2 i = ivec2(floor(t));
  vec2 f = fract(t);
  vec4 wx = cr(f.x), wy = cr(f.y);
  vec3 acc = vec3(0.);
  for (int y = 0; y < 4; y++) {
    vec3 row = T(i + ivec2(-1, y - 1)) * wx.x + T(i + ivec2(0, y - 1)) * wx.y + T(i + ivec2(1, y - 1)) * wx.z + T(i + ivec2(2, y - 1)) * wx.w;
    acc += row * wy[y];
  }
  o = vec4(clamp(acc, 0., 1.), 1.);
}`;

const FS_RCAS = `#version 300 es
precision highp float;
uniform sampler2D src; uniform float sharp; in vec2 uv; out vec4 o;
void main(){
  ivec2 p = ivec2(gl_FragCoord.xy);
  ivec2 m = textureSize(src, 0) - 1;
  vec3 b = texelFetch(src, clamp(p + ivec2(0, 1), ivec2(0), m), 0).rgb;
  vec3 d = texelFetch(src, clamp(p + ivec2(-1, 0), ivec2(0), m), 0).rgb;
  vec3 e = texelFetch(src, p, 0).rgb;
  vec3 f = texelFetch(src, clamp(p + ivec2(1, 0), ivec2(0), m), 0).rgb;
  vec3 hh = texelFetch(src, clamp(p + ivec2(0, -1), ivec2(0), m), 0).rgb;
  vec3 mn4 = min(min(b, d), min(f, hh));
  vec3 mx4 = max(max(b, d), max(f, hh));
  vec3 hitMin = mn4 / (4. * mx4 + 1e-5);
  vec3 hitMax = (1. - mx4) / (4. * mn4 - 4. - 1e-5);
  vec3 lobeRGB = max(-hitMin, hitMax);
  float lobe = max(-.1875, min(max(lobeRGB.r, max(lobeRGB.g, lobeRGB.b)), 0.)) * sharp;
  o = vec4(clamp((lobe * (b + d + hh + f) + e) / (4. * lobe + 1.), 0., 1.), 1.);
}`;

function compile(gl, vs, fs) {
  const mk = (type, src) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  };
  const p = gl.createProgram();
  gl.attachShader(p, mk(gl.VERTEX_SHADER, vs));
  gl.attachShader(p, mk(gl.FRAGMENT_SHADER, fs));
  gl.bindAttribLocation(p, 0, "p");
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  return p;
}

// Pinta `source` (un ImageData de 320×170) en `canvas`, al tamaño que tiene en pantalla.
// Sin WebGL2 (o si falla), `ok` es false y la página sigue con su lienzo de siempre.
class Upscaler {
  constructor(canvas) {
    this.canvas = canvas;
    this.w = 0; this.h = 0;
    const gl = canvas.getContext("webgl2", { antialias: false, premultipliedAlpha: false, preserveDrawingBuffer: true });
    this.gl = null;
    if (!gl) return;
    try {
      this.prog = { pixel: compile(gl, VS, FS_PIXEL), xbr: compile(gl, VS, FS_XBR),
                    cubic: compile(gl, VS, FS_CUBIC), rcas: compile(gl, VS, FS_RCAS) };
    } catch (e) {
      console.warn("upscale", e);
      return;
    }
    this.gl = gl;
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    this.tex = this.texture(gl.LINEAR);
    this.fboTex = this.texture(gl.NEAREST);
    this.fbo = gl.createFramebuffer();
    this.fboSize = [0, 0];
  }

  get ok() { return !!this.gl; }

  texture(filter) {
    const gl = this.gl;
    const tx = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tx);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return tx;
  }

  upload(img) {
    const gl = this.gl;
    gl.bindTexture(gl.TEXTURE_2D, this.tex);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    if (img.width !== this.w || img.height !== this.h) {
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, img.width, img.height, 0, gl.RGBA, gl.UNSIGNED_BYTE, img.data);
      this.w = img.width; this.h = img.height;
    } else {
      gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, img.width, img.height, gl.RGBA, gl.UNSIGNED_BYTE, img.data);
    }
  }

  // La resolución interna del lienzo, la de los píxeles reales de la pantalla del móvil.
  resize() {
    const dpr = window.devicePixelRatio || 1;
    const cw = Math.max(1, Math.round(this.canvas.clientWidth * dpr));
    const ch = Math.max(1, Math.round(this.canvas.clientHeight * dpr));
    if (this.canvas.width !== cw || this.canvas.height !== ch) { this.canvas.width = cw; this.canvas.height = ch; }
  }

  render(mode) {
    if (!this.gl || !this.w) return;
    this.resize();
    const gl = this.gl, W = this.canvas.width, H = this.canvas.height;
    const use = (prog, tex) => {
      gl.useProgram(prog);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.uniform1i(gl.getUniformLocation(prog, "src"), 0);
      const s = gl.getUniformLocation(prog, "srcSize");
      if (s) gl.uniform2f(s, this.w, this.h);
      const o = gl.getUniformLocation(prog, "outSize");
      if (o) gl.uniform2f(o, W, H);
    };
    if (mode === "sharp") {
      if (this.fboSize[0] !== W || this.fboSize[1] !== H) {
        gl.bindTexture(gl.TEXTURE_2D, this.fboTex);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
        gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, this.fboTex, 0);
        this.fboSize = [W, H];
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo);
      gl.viewport(0, 0, W, H);
      use(this.prog.cubic, this.tex);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      use(this.prog.rcas, this.fboTex);
      gl.uniform1f(gl.getUniformLocation(this.prog.rcas, "sharp"), 0.87);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      return;
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, W, H);
    use(mode === "pixel" ? this.prog.pixel : this.prog.xbr, this.tex);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
}

window.Upscaler = Upscaler;
})();
