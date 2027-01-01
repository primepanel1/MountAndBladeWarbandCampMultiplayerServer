// Draws the game's models: skinning, normal maps, a soft shadow on the floor.
// World: right-handed, z up, people look towards +y.
export const mat = {
  one: () => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]),
  mul(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) {
      let s = 0;
      for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k];
      o[c * 4 + r] = s;
    }
    return o;
  },
  perspective(fov, aspect, near, far) {
    const f = 1 / Math.tan(fov / 2), o = new Float32Array(16);
    o[0] = f / aspect; o[5] = f; o[10] = (far + near) / (near - far); o[11] = -1; o[14] = 2 * far * near / (near - far);
    return o;
  },
  box(half, near, far) {
    const o = mat.one();
    o[0] = o[5] = 1 / half; o[10] = 2 / (near - far); o[14] = (far + near) / (near - far);
    return o;
  },
  look(eye, at, up) {
    const z = norm(sub(eye, at)), x = norm(cross(up, z)), y = cross(z, x);
    return new Float32Array([x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1]);
  },
  point: (m, p) => [0, 1, 2].map(r => m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r]),
};
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = a => { const l = Math.hypot(...a) || 1; return a.map(v => v / l); };
const UPRIGHT = new Float32Array([1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1]);   // the file's y up
const lean = a => new Float32Array([Math.cos(a), 0, -Math.sin(a), 0, 0, 1, 0, 0, Math.sin(a), 0, Math.cos(a), 0, 0, 0, 0, 1]);
const LEANING = mat.mul(lean(.75), UPRIGHT);

const BONES = 32, SHADOW = 2048;
const VERTEX = `#version 300 es
layout(location=0) in vec3 aPoint; layout(location=1) in vec3 aNormal; layout(location=2) in vec2 aUv;
layout(location=3) in vec4 aColour; layout(location=4) in uvec4 aBones; layout(location=5) in vec4 aWeights;
uniform mat4 uBones[${BONES}], uModel, uView, uSun; uniform bool uSkinned;
out vec3 vPoint, vNormal; out vec2 vUv; out vec4 vColour, vSun;
void main() {
  mat4 m = uModel;
  if (uSkinned) m = uModel * (uBones[aBones.x] * aWeights.x + uBones[aBones.y] * aWeights.y + uBones[aBones.z] * aWeights.z + uBones[aBones.w] * aWeights.w);
  vec4 p = m * vec4(aPoint, 1.);
  vPoint = p.xyz; vNormal = mat3(m) * aNormal; vUv = aUv; vColour = aColour; vSun = uSun * p;
  gl_Position = uView * p;
}`;
const LIGHT = `
uniform highp sampler2DShadow uShadow; uniform vec3 uSunWay; uniform float uShadowOn;
float lit(vec4 sun, float slope) {
  if (uShadowOn < .5) return 1.;
  vec3 s = sun.xyz / sun.w * .5 + .5;
  if (any(lessThan(s, vec3(0.))) || any(greaterThan(s, vec3(1.)))) return 1.;
  float sum = 0.;
  for (int x = -2; x <= 2; x++) for (int y = -2; y <= 2; y++)
    sum += texture(uShadow, vec3(s.xy + vec2(x, y) * 1.3 / ${SHADOW}., s.z - mix(.0012, .004, slope)));
  return sum / 25.;
}`;
const PIXEL = `#version 300 es
precision highp float;
in vec3 vPoint, vNormal; in vec2 vUv; in vec4 vColour, vSun;
uniform sampler2D uTexture, uBump; uniform vec3 uEye, uTint, uGloss; uniform float uShine, uCut, uBright;
uniform int uBumpKind; uniform bool uTextured, uFlat, uBlend, uUnlit;
out vec4 colour;
${LIGHT}
vec3 bumped(vec3 n) {
  if (uBumpKind == 0) return n;
  vec4 t = texture(uBump, vUv);
  vec3 b; b.xy = (uBumpKind == 2 ? t.ag : t.rg) * 2. - 1.; b.z = sqrt(max(0., 1. - dot(b.xy, b.xy)));
  vec3 dx = dFdx(vPoint), dy = dFdy(vPoint); vec2 ux = dFdx(vUv), uy = dFdy(vUv);
  vec3 a = cross(dy, n), c = cross(n, dx);
  vec3 T = a * ux.x + c * uy.x, B = a * ux.y + c * uy.y;
  float l = max(dot(T, T), dot(B, B));
  if (l <= 1e-20) return n;
  float k = inversesqrt(l);
  return normalize(mat3(T * k, B * k, n) * b);
}
void main() {
  vec4 t = uTextured ? texture(uTexture, vUv) : vec4(.62, .6, .57, 1.);
  float alpha = uTextured ? t.a * vColour.a : 1.;
  if (alpha < uCut) discard;
  vec3 base = pow(t.rgb * (uTextured ? vColour.rgb : vec3(1.)) * uTint, vec3(2.2));
  vec3 eye = normalize(uEye - vPoint), n = normalize(vNormal);
  if (uFlat) n = normalize(cross(dFdx(vPoint), dFdy(vPoint)));
  if (dot(n, eye) < 0.) n = -n;
  if (!uFlat) n = bumped(n);
  float sun = max(0., dot(n, uSunWay)), open = lit(vSun, 1. - sun);
  vec3 sky = mix(vec3(.36, .31, .27), vec3(.78, .84, .95), n.z * .5 + .5);
  vec3 back = vec3(.32, .30, .34) * max(0., dot(n, normalize(vec3(-uSunWay.x, -uSunWay.y, .25))));
  vec3 front = vec3(.45) * max(0., dot(n, eye));
  vec3 light = sky + back + front + vec3(2.9, 2.7, 2.4) * sun * open;
  float shine = pow(max(0., dot(n, normalize(uSunWay + eye))), max(8., uShine)) * open * (.15 + dot(t.rgb, vec3(.5)));
  float edge = pow(1. - max(0., dot(n, eye)), 4.) * .10;
  vec3 c = uUnlit ? base * 1.6 : base * light + min(uGloss * .03, vec3(1.)) * shine + edge * sky;
  c *= uBright; c = c * (1. + c / 9.) / (1. + c * .55);
  colour = vec4(pow(c, vec3(1. / 2.2)), uBlend ? alpha : 1.);
  colour.rgb *= colour.a;
}`;
const FLOOR_V = `#version 300 es
layout(location=0) in vec2 aPoint; uniform mat4 uView, uSun; uniform vec4 uFloor; out vec3 vPoint; out vec4 vSun;
void main() { vec4 p = vec4(aPoint * uFloor.w + uFloor.xy, uFloor.z, 1.); vPoint = p.xyz; vSun = uSun * p; gl_Position = uView * p; }`;
const FLOOR_P = `#version 300 es
precision highp float; in vec3 vPoint; in vec4 vSun; uniform vec4 uFloor; uniform float uStep, uGrid; uniform vec3 uLine; out vec4 colour;
${LIGHT}
float lines(float s) { vec2 g = vPoint.xy / s, w = fwidth(g), d = abs(fract(g - .5) - .5) / w; return 1. - min(min(d.x, d.y), 1.); }
void main() {
  float far = 1. - smoothstep(.25, 1., length(vPoint.xy - uFloor.xy) / uFloor.w);
  float shade = (1. - lit(vSun, 0.)) * .5;
  float grid = uGrid * max(lines(uStep) * .16, lines(uStep * 10.) * .34);
  float a = max(shade, grid) * far;
  colour = vec4(uLine * grid * far * (1. - shade), a);
}`;
const DARK = `#version 300 es
precision highp float; in vec2 vUv; in vec4 vColour; uniform sampler2D uTexture; uniform float uCut; uniform bool uTextured;
void main() { if (uTextured && texture(uTexture, vUv).a * vColour.a < uCut) discard; }`;

export class Renderer {
  constructor(canvas) {
    this.canvas = canvas;
    const gl = this.gl = canvas.getContext("webgl2", { antialias: true, alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true });
    if (!gl) throw new Error("WebGL2");
    this.dxt = gl.getExtension("WEBGL_compressed_texture_s3tc");
    this.sharp = gl.getExtension("EXT_texture_filter_anisotropic");
    this.main = this.program(VERTEX, PIXEL); this.dark = this.program(VERTEX, DARK); this.floor = this.program(FLOOR_V, FLOOR_P);
    this.quad = gl.createVertexArray(); gl.bindVertexArray(this.quad);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    this.shadow = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, this.shadow);
    gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, SHADOW, SHADOW);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE],
      [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    this.shadowBuffer = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, this.shadowBuffer);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, this.shadow, 0);
    gl.drawBuffers([gl.NONE]); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }
  program(vertex, pixel) {
    const gl = this.gl, p = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, pixel]]) {
      const s = gl.createShader(kind); gl.shaderSource(s, text); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const at = {};
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
      const name = gl.getActiveUniform(p, i).name.replace("[0]", "");
      at[name] = gl.getUniformLocation(p, name);
    }
    return { p, at };
  }
  // the server's bytes: counts, box, points, triangles
  geometry(bytes) {
    const gl = this.gl, head = new DataView(bytes), points = head.getUint32(0, true), corners = head.getUint32(4, true);
    const box = [...new Float32Array(bytes, 8, 6)], index = new Uint32Array(bytes, 32 + points * 44, corners);
    const array = gl.createVertexArray(), a = gl.createBuffer(), b = gl.createBuffer(), c = gl.createBuffer();
    gl.bindVertexArray(array);
    gl.bindBuffer(gl.ARRAY_BUFFER, a); gl.bufferData(gl.ARRAY_BUFFER, new Uint8Array(bytes, 32, points * 44), gl.STATIC_DRAW);
    [[3, gl.FLOAT, 0], [3, gl.FLOAT, 12], [2, gl.FLOAT, 24], [4, gl.UNSIGNED_BYTE, 32], [4, 0, 36], [4, gl.UNSIGNED_BYTE, 40]].forEach(([n, kind, at], i) => {
      gl.enableVertexAttribArray(i);
      if (kind) gl.vertexAttribPointer(i, n, kind, kind === gl.UNSIGNED_BYTE, 44, at); else gl.vertexAttribIPointer(i, n, gl.UNSIGNED_BYTE, 44, at);
    });
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, b); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, index, gl.STATIC_DRAW);
    gl.bindVertexArray(null);
    const edges = new Uint32Array(corners * 2);
    for (let i = 0; i < corners; i += 3) edges.set([index[i], index[i + 1], index[i + 1], index[i + 2], index[i + 2], index[i]], i * 2);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, c); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, edges, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, null);
    return { array, corners, box, solid: b, edges: c, free: () => { gl.deleteVertexArray(array); [a, b, c].forEach(x => gl.deleteBuffer(x)); } };
  }
  texture(bytes) {
    const gl = this.gl, head = new DataView(bytes), kind = String.fromCharCode(...new Uint8Array(bytes, 12, 4));
    let w = head.getUint32(0, true), h = head.getUint32(4, true), at = 16;
    const levels = head.getUint32(8, true), block = kind === "DXT1" ? 8 : 16, x = this.dxt;
    const format = { DXT1: x.COMPRESSED_RGBA_S3TC_DXT1_EXT, DXT3: x.COMPRESSED_RGBA_S3TC_DXT3_EXT, DXT5: x.COMPRESSED_RGBA_S3TC_DXT5_EXT }[kind];
    const t = gl.createTexture(), size = [w, h]; gl.bindTexture(gl.TEXTURE_2D, t);
    for (let i = 0; i < levels; i++) {
      const n = Math.max(1, w + 3 >> 2) * Math.max(1, h + 3 >> 2) * block;
      gl.compressedTexImage2D(gl.TEXTURE_2D, i, format, w, h, 0, new Uint8Array(bytes, at, n));
      at += n; w = Math.max(1, w >> 1); h = Math.max(1, h >> 1);
    }
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAX_LEVEL, levels - 1);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, levels > 1 ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
    if (this.sharp) gl.texParameterf(gl.TEXTURE_2D, this.sharp.TEXTURE_MAX_ANISOTROPY_EXT, 8);
    return { t, size, kind, free: () => gl.deleteTexture(t) };
  }
  // where a part stands, with the skeleton as it is now
  place(scene, part) {
    let m = mat.one();
    if (part.bone >= 0 && scene.bones) m = scene.bones[part.bone];
    else if (scene.up) m = scene.lean ? LEANING : UPRIGHT;
    if (part.beside) { m = m.slice(); m[12] += part.beside; }
    return m;
  }
  box(scene) {
    const low = [1e9, 1e9, 1e9], high = [-1e9, -1e9, -1e9], person = scene.parts.some(p => p.rigged);
    for (const part of scene.parts) {
      if (!part.shape || !part.shape.corners || (person && part.held)) continue;       // a lance must not make its owner small
      const b = part.shape.box, m = this.place(scene, part);
      let corners = [];
      if (part.rigged && scene.bones) corners = scene.bones.map(x => [x[12], x[13], x[14]]);
      else for (let i = 0; i < 8; i++) corners.push(mat.point(m, [b[i & 1 ? 3 : 0], b[i & 2 ? 4 : 1], b[i & 4 ? 5 : 2]]));
      for (const p of corners) for (let i = 0; i < 3; i++) { low[i] = Math.min(low[i], p[i]); high[i] = Math.max(high[i], p[i]); }
    }
    return low[0] > high[0] ? [[0, 0, 0], [1, 1, 1]] : [low, high];
  }
  draw(scene, camera, look, target = null) {
    const gl = this.gl, [w, h] = target ? target.size : [this.canvas.width, this.canvas.height];
    const [low, high] = scene.box, middle = [0, 1, 2].map(i => (low[i] + high[i]) / 2), size = Math.max(.05, Math.hypot(...sub(high, low)) / 2);
    const turn = camera.turn + .75, sunWay = norm([Math.cos(turn) * .72, Math.sin(turn) * .72, .95]);
    const sun = mat.mul(mat.box(size * 1.5, .1, size * 6), mat.look(middle.map((v, i) => v + sunWay[i] * size * 3), middle, [0, 0, 1]));
    const skins = scene.bones && scene.back ? scene.bones.map((m, i) => mat.mul(m, scene.back[i])) : null;
    const bones = skins && new Float32Array(BONES * 16);
    if (bones) skins.slice(0, BONES).forEach((m, i) => bones.set(m, i * 16));
    // glassy: null all parts, false the solid ones, true the see-through ones
    const each = (prog, glassy, edges, set) => {
      for (const part of scene.parts) {
        const blend = [1, 2, 3].includes(part.flags >> 8 & 7) && !edges;      // 7 and 0 are solid
        if (!part.shape || !part.shape.corners || part.hidden || (glassy !== null && blend !== glassy)) continue;
        const skinned = part.rigged && !!bones, t = look.textured && part.image, cut = [0, 8, 136, 251][part.flags >> 12 & 3];
        gl.uniform1i(prog.at.uSkinned, skinned);
        gl.uniformMatrix4fv(prog.at.uModel, false, skinned ? mat.one() : this.place(scene, part));
        if (skinned) gl.uniformMatrix4fv(prog.at.uBones, false, bones);
        gl.uniform1i(prog.at.uTextured, !!t);
        gl.uniform1f(prog.at.uCut, blend ? .01 : (cut || (/flora|alpha|hair/.test(part.shader) ? 110 : 0)) / 255);
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t ? part.image.t : this.blank());
        if (set) set(part, blend);
        gl.bindVertexArray(part.shape.array);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, edges ? part.shape.edges : part.shape.solid);
        gl.drawElements(edges ? gl.LINES : gl.TRIANGLES, part.shape.corners * (edges ? 2 : 1), gl.UNSIGNED_INT, 0);
      }
    };
    gl.disable(gl.CULL_FACE); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.depthMask(true); gl.disable(gl.BLEND);
    // the sun's view first: what it sees is lit
    if (look.shadow) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.shadowBuffer); gl.viewport(0, 0, SHADOW, SHADOW); gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.useProgram(this.dark.p); gl.uniformMatrix4fv(this.dark.at.uView, false, sun); gl.uniform1i(this.dark.at.uTexture, 0);
      each(this.dark, null, false);
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, target ? target.buffer : null); gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const eye = camera.eye(), view = mat.mul(mat.perspective(camera.fov, w / h, camera.far * .004, camera.far * 20 + size * 8), mat.look(eye, camera.at, [0, 0, 1]));
    const at = this.main.at;
    gl.useProgram(this.main.p);
    gl.uniformMatrix4fv(at.uView, false, view); gl.uniformMatrix4fv(at.uSun, false, sun);
    gl.uniform3fv(at.uEye, eye); gl.uniform3fv(at.uSunWay, sunWay); gl.uniform1f(at.uShadowOn, look.shadow ? 1 : 0);
    gl.uniform1i(at.uTexture, 0); gl.uniform1i(at.uBump, 1); gl.uniform1i(at.uShadow, 2);
    gl.uniform1i(at.uFlat, look.flat ? 1 : 0); gl.uniform1f(at.uBright, look.bright || 1);
    gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, this.shadow);
    const set = (part, blend) => {
      const bump = look.textured && part.relief;
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, bump ? part.relief.t : this.blank());
      gl.uniform1i(at.uBumpKind, bump ? part.relief.kind === "DXT5" ? 2 : 1 : 0);
      gl.uniform3fv(at.uTint, look.textured && part.tint || [1, 1, 1]); gl.uniform3fv(at.uGloss, part.gloss || [0, 0, 0]); gl.uniform1f(at.uShine, part.shine || 16);
      gl.uniform1i(at.uBlend, blend ? 1 : 0); gl.uniform1i(at.uUnlit, part.flags & 2 ? 1 : 0);
      if (blend) { gl.blendFunc(gl.ONE, (part.flags >> 8 & 7) === 2 ? gl.ONE : gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(!(part.flags & 8)); }
    };
    each(this.main, look.wire ? null : false, !!look.wire, set);
    if (look.floor) {
      const f = this.floor.at, step = 10 ** Math.round(Math.log10(size * .5));
      gl.useProgram(this.floor.p); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
      gl.uniformMatrix4fv(f.uView, false, view); gl.uniformMatrix4fv(f.uSun, false, sun); gl.uniform1i(f.uShadow, 2);
      gl.uniform1f(f.uShadowOn, look.shadow ? 1 : 0); gl.uniform4f(f.uFloor, middle[0], middle[1], scene.ground, size * 5);
      gl.uniform1f(f.uStep, step); gl.uniform1f(f.uGrid, look.grid ? 1 : 0); gl.uniform3fv(f.uLine, look.line || [.85, .75, .55]);
      gl.bindVertexArray(this.quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    if (!look.wire) {       // glass, smoke and banners' edges last
      gl.useProgram(this.main.p); gl.enable(gl.BLEND); gl.depthMask(false);
      each(this.main, true, false, set);
    }
    gl.depthMask(true); gl.disable(gl.BLEND); gl.bindVertexArray(null); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }
  blank() {
    if (!this.white) {
      const gl = this.gl; this.white = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, this.white);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([255, 255, 255, 255]));
    }
    return this.white;
  }
  // a small picture for the list, as ImageData
  picture(scene, camera, look, side) {
    const gl = this.gl;
    if (!this.small || this.small.size[0] !== side) {
      const buffer = gl.createFramebuffer(), c = gl.createRenderbuffer(), d = gl.createRenderbuffer(), plain = gl.createFramebuffer(), p = gl.createRenderbuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, buffer);
      gl.bindRenderbuffer(gl.RENDERBUFFER, c); gl.renderbufferStorageMultisample(gl.RENDERBUFFER, 4, gl.RGBA8, side, side);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, c);
      gl.bindRenderbuffer(gl.RENDERBUFFER, d); gl.renderbufferStorageMultisample(gl.RENDERBUFFER, 4, gl.DEPTH_COMPONENT24, side, side);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, d);
      gl.bindFramebuffer(gl.FRAMEBUFFER, plain);
      gl.bindRenderbuffer(gl.RENDERBUFFER, p); gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA8, side, side);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, p);
      this.small = { buffer, plain, size: [side, side] };
    }
    this.draw(scene, camera, look, this.small);
    gl.bindFramebuffer(gl.READ_FRAMEBUFFER, this.small.buffer); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, this.small.plain);
    gl.blitFramebuffer(0, 0, side, side, 0, 0, side, side, gl.COLOR_BUFFER_BIT, gl.NEAREST);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.small.plain);
    const raw = new Uint8Array(side * side * 4), out = new ImageData(side, side);
    gl.readPixels(0, 0, side, side, gl.RGBA, gl.UNSIGNED_BYTE, raw); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    for (let y = 0; y < side; y++) for (let x = 0; x < side; x++) {
      const a = (y * side + x) * 4, b = ((side - 1 - y) * side + x) * 4, k = raw[a + 3] ? 255 / raw[a + 3] : 0;
      out.data[b] = raw[a] * k; out.data[b + 1] = raw[a + 1] * k; out.data[b + 2] = raw[a + 2] * k; out.data[b + 3] = raw[a + 3];
    }
    return out;
  }
}

export class Camera {
  constructor() { this.turn = 1.15; this.tilt = .22; this.far = 3; this.at = [0, 0, 1]; this.fov = .6; }
  eye() {
    const c = Math.cos(this.tilt);
    return [this.at[0] + Math.cos(this.turn) * c * this.far, this.at[1] + Math.sin(this.turn) * c * this.far, this.at[2] + Math.sin(this.tilt) * this.far];
  }
  fit([low, high], aspect = 1, room = 1.12) {
    this.at = [0, 1, 2].map(i => (low[i] + high[i]) / 2);
    const wide = Math.hypot(high[0] - low[0], high[1] - low[1]) / 2, tall = (high[2] - low[2]) / 2 + wide * Math.sin(Math.abs(this.tilt));
    const t = Math.tan(this.fov / 2);
    this.far = Math.max(.1, Math.max(tall / t, wide / (t * aspect)) * room + wide * .6);
  }
  slide(dx, dy) {
    const k = this.far * Math.tan(this.fov / 2) * 2, s = Math.sin(this.turn), c = Math.cos(this.turn), v = Math.sin(this.tilt);
    this.at[0] += (s * dx - c * v * dy) * k; this.at[1] += (-c * dx - s * v * dy) * k; this.at[2] += Math.cos(this.tilt) * dy * k;
  }
}
