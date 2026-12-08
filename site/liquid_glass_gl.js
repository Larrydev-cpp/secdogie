/**
 * SecDogie — Real-Time WebGL2 Liquid Glass Optical Compositor (GLSL ES 3.00).
 *
 * Single shared WebGL2RenderingContext + single offscreen RGBA8 FBO + single
 * reused unit quad VAO powering physical Snell's law lensing across all inner
 * workspace surfaces marked with `data-liquid-glass`.
 *
 * Architecture:
 *   Pass 1 (Offscreen FBO -> uBackdrop):
 *     Renders the living Abyssal (dark) / Sunlit (light) Coral Reef canvas from
 *     the already-mounted `portal-cave-{dark,light}.webp` and
 *     `portal-frame-{dark,light}.webp` assets, animated with gentle current
 *     drift/sway, volumetric Tyndall sunbeams (light), pelagic cyan & coral
 *     caustic interference waves, and floating depth-of-field bokeh orbs.
 *     Zero DOM-to-canvas rasterization overhead.
 *
 *   Pass 2 (Default Framebuffer):
 *     2a. Full-screen blit of `uBackdrop` with subtle radial cinema-lens bokeh
 *         so foreground editorial typography stays effortless to read.
 *     2b. Painter-sorted glass refraction quads synced to `[data-liquid-glass]`
 *         elements via `getBoundingClientRect()`. Each fragment computes an
 *         exact asymmetric 4-corner `sdRoundedBox`, curved meniscus bevel
 *         normal `N`, physical Snell `refract(I, N, 1.0 / ior)`, edge-weighted
 *         RGB chromatic dispersion, lightweight 9-tap rotated disc optical
 *         softness, adaptive luminance-aware tinting, Schlick Fresnel rim
 *         catchlights, opposite-edge internal caustic bounce, and soft tinted
 *         ambient drop shadows.
 *
 * Automatic graceful fallback to tuned CSS `.liquid-glass` if WebGL2 is absent,
 * shader compilation fails, `prefers-reduced-motion: reduce` matches, or the
 * GPU triggers `webglcontextlost`.
 */

export const BACKDROP_VERT_SRC = `#version 300 es
layout(location = 0) in vec2 aPos;
out vec2 vUv;

void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}
`;

export const BACKDROP_FRAG_SRC = `#version 300 es
precision highp float;

in vec2 vUv;
out vec4 fragColor;

uniform sampler2D uCaveLight;
uniform sampler2D uFrameLight;
uniform sampler2D uCaveDark;
uniform sampler2D uFrameDark;
uniform vec4 uTexReady;      // (caveLight, frameLight, caveDark, frameDark)
uniform vec4 uTexAspects;    // (caveLight, frameLight, caveDark, frameDark)
uniform vec2 uResolution;    // CSS viewport (w, h)
uniform float uTime;
uniform float uTheme;        // 0.0 = sunlit crystal ocean, 1.0 = deep abyssal dark (default)
uniform float uScrollY;      // normalized subtle scroll offset
uniform float uVortexSpeed;  // live angular speed multiplier (sleep ~0.18, dmn ~0.34, task ~1.35)
uniform float uVortexEnergy; // 0.0 calm -> 1.0 active reasoning / intake burst
uniform float uCoreContract; // 0.0 open eye -> 1.0 luminous contracted reasoning core
uniform float uActiveNodes;  // count of live connected nodes & ACTIVE_BRAIN Workers
uniform float uIndexNodes;   // count of EXTERNAL_SEARCH_INDEX morphed Workers (outer ring)

const float TAU = 6.28318530718;

vec3 adjustSat(vec3 c, float sat) {
  float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
  return mix(vec3(luma), c, sat);
}

mat2 rot2(float a) {
  float s = sin(a);
  float c = cos(a);
  return mat2(c, -s, s, c);
}

vec2 reefCoverUv(vec2 uv, float viewAspect, float texAspect, float zoom, vec2 drift) {
  vec2 centered = uv - 0.5;
  if (viewAspect > texAspect) {
    centered.y *= texAspect / viewAspect;
  } else {
    centered.x *= viewAspect / texAspect;
  }
  centered /= zoom;
  centered += drift;
  return clamp(centered + 0.5, vec2(0.002), vec2(0.998));
}

// Smooth value noise for organic silk-like cobalt fluid folds (zero harsh pixel noise)
float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float vnoise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash21(i + vec2(0.0, 0.0)), hash21(i + vec2(1.0, 0.0)), u.x),
    mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
    u.y
  );
}

float fbmFluid(vec2 p) {
  float acc = 0.0;
  float amp = 0.56;
  mat2 m = mat2(0.80, -0.60, 0.60, 0.80);
  for (int i = 0; i < 3; i++) {
    acc += amp * vnoise(p);
    p = m * p * 1.72 + vec2(1.7, 3.1);
    amp *= 0.48;
  }
  return acc;
}

// Smooth circular pinpoint micro-plankton starfield (zero square grid artifacts!)
float pinpointStars(vec2 uv, float viewAspect, float t) {
  vec2 grid = vec2(38.0 * max(viewAspect, 0.65), 38.0);
  vec2 gv = uv * grid;
  vec2 id = floor(gv);
  vec2 f = fract(gv) - 0.5;
  float rnd = hash21(id);
  if (rnd < 0.968) return 0.0;
  vec2 jitter = (vec2(hash21(id + 11.3), hash21(id + 27.9)) - 0.5) * 0.56;
  float d2 = dot(f - jitter, f - jitter);
  float twinkle = 0.55 + 0.45 * sin(t * (1.1 + rnd * 2.2) + rnd * 43.0);
  return exp(-d2 * 140.0) * twinkle;
}

// Evaluate silky domain-warped logarithmic fluid vortex field (zero harsh kinks)
vec4 sampleVortexField(vec2 p, float phase, float energy, float contract) {
  float r = length(p);
  float rSafe = max(r, 0.0025);
  float eyeScale = mix(1.0, 0.70, clamp(contract, 0.0, 1.0));
  float rs = rSafe / eyeScale;

  // Silky differential logarithmic swirl — tightens organically when reasoning
  float twist = (2.35 + 0.85 * energy) * log(rs + 0.22) - phase * (0.48 + 0.28 * energy);
  vec2 q = rot2(twist) * p;

  // Low-frequency smooth fluid drape warp (sculpted liquid-silk folds like cobalt Pro glass ref)
  vec2 warpA = vec2(
    fbmFluid(q * 1.18 + vec2(phase * 0.09, -phase * 0.07)),
    fbmFluid(q * 1.18 + vec2(-phase * 0.08 + 4.3, phase * 0.09 + 1.9))
  ) - 0.5;
  vec2 q2 = q + warpA * (0.28 + 0.10 * energy);

  float theta = atan(q2.y, q2.x);
  float logR = log(max(length(q2), 0.006) + 0.16);

  // Broad sculptural 2-arm + 3-arm dark-cobalt liquid billows (smooth high contrast)
  float armMajor = sin(theta * 2.0 - logR * 3.10 - phase * 0.28 + warpA.x * 1.35);
  float armMinor = sin(theta * 3.0 - logR * 4.40 + phase * 0.18 - warpA.y * 1.15);
  float billow = smoothstep(-0.18, 0.86, armMajor * 0.70 + armMinor * 0.30);

  // Smooth luminous hydrodynamic ridge crests wrapping right behind monolith & bottom pill bevels
  float sA = sin(theta * 2.0 - logR * 3.35 - phase * 0.26 + warpA.x * 1.25);
  float sB = sin(theta * 3.0 - logR * 4.80 + phase * 0.16 + warpA.y * 1.05);
  float ridgeA = pow(clamp(1.0 - abs(sA), 0.0, 1.0), 3.6);
  float ridgeB = pow(clamp(1.0 - abs(sB), 0.0, 1.0), 5.2);

  // Co-flowing restrained coral bioluminescent silk hairline (zero jagged zig-zags!)
  float cPhase = sin(theta * 2.0 - logR * 2.75 - phase * 0.22 + 1.48 + warpA.x * 0.90);
  float coralFilament = pow(clamp(1.0 - abs(cPhase), 0.0, 1.0), 10.5)
    * smoothstep(0.14, 0.34, rs)
    * smoothstep(1.02, 0.36, rs);

  // Keep deep center eye serene & dark so foreground Pro glass typography reads effortlessly
  float env = smoothstep(0.08, 0.29, rs) * (1.0 - smoothstep(0.46, 1.46, r));
  float ridgeMask = smoothstep(0.11, 0.28, rs) * (1.0 - smoothstep(0.58, 1.52, r));

  // Broad sculpted cobalt silk drape framing left/right of the focal monolith & behind bottom pill
  float silk = 0.5 + 0.5 * sin((p.x * 2.55 - p.y * 1.45) + warpA.x * 2.0 - phase * 0.14);
  silk = pow(smoothstep(0.36, 0.96, silk), 1.9) * smoothstep(0.10, 0.30, r) * (1.0 - smoothstep(0.35, 1.25, r));

  return vec4(
    clamp(billow * env + silk * 0.42, 0.0, 1.25),
    clamp((ridgeA * 0.68 + ridgeB * 0.44) * ridgeMask, 0.0, 1.20),
    clamp(coralFilament, 0.0, 1.0),
    rs
  );
}

// Orbiting luminous comet filaments representing live nodes & federated Workers (restrained nocturnal sheen)
vec3 renderOrbitFilaments(vec2 p, float phase, float activeCount, float indexCount, float energy, float isDark) {
  float r = length(p);
  float ang = atan(p.y, p.x);
  vec3 outGlow = vec3(0.0);

  // Inner ring: live connected nodes & ACTIVE_BRAIN Workers (up to 6 whisper-quiet arcs)
  int nActive = int(clamp(floor(activeCount + 0.5), 1.0, 6.0));
  float innerR = mix(0.34, 0.27, clamp(energy, 0.0, 1.0));
  for (int i = 0; i < 6; i++) {
    if (i >= nActive) break;
    float fi = float(i);
    float ringOff = innerR + 0.034 * sin(fi * 2.1 + phase * 0.28);
    float speed = (0.26 + 0.045 * fi) * (1.0 + 0.45 * energy);
    float targetAng = mod(phase * speed + fi * (TAU / float(nActive)), TAU) - 3.14159265;
    float da = mod(ang - targetAng + 3.14159265, TAU) - 3.14159265;
    float wake = smoothstep(-0.68, 0.0, da) * step(da, 0.025);
    float radialHair = exp(-pow((r - ringOff) / 0.0038, 2.0));
    vec2 headPos = vec2(cos(targetAng), sin(targetAng)) * ringOff;
    float head = exp(-dot(p - headPos, p - headPos) * 5800.0);
    vec3 nodeCol = mix(
      vec3(0.54, 0.45, 0.86),  // soft amethyst-lilac filament
      vec3(0.00, 0.68, 1.00),  // high-clarity electric blue accent (#00AEFF)
      mod(fi, 2.0) == 0.0 ? 0.62 : 0.14
    );
    float inten = mix(0.18, 0.24, isDark) * (0.65 + 0.50 * energy);
    outGlow += nodeCol * (radialHair * pow(wake, 2.4) * inten + head * (inten * 1.45));
  }

  // Outer ring: EXTERNAL_SEARCH_INDEX morphed Workers (whisper hairline orbital track)
  int nIdx = int(clamp(floor(indexCount + 0.5), 0.0, 6.0));
  if (nIdx > 0) {
    float outerR = 0.56;
    float track = exp(-pow((r - outerR) / 0.0016, 2.0)) * mix(0.045, 0.065, isDark);
    outGlow += vec3(0.42, 0.58, 0.96) * track;
    for (int j = 0; j < 6; j++) {
      if (j >= nIdx) break;
      float fj = float(j);
      float targetAng = mod(-phase * 0.16 + fj * (TAU / float(nIdx)) + 0.9, TAU) - 3.14159265;
      float da = mod(targetAng - ang + 3.14159265, TAU) - 3.14159265;
      float wake = smoothstep(-0.48, 0.0, da) * step(da, 0.022);
      float radialHair = exp(-pow((r - outerR) / 0.0032, 2.0));
      vec2 headPos = vec2(cos(targetAng), sin(targetAng)) * outerR;
      float head = exp(-dot(p - headPos, p - headPos) * 6600.0);
      outGlow += vec3(0.00, 0.83, 1.00) * (radialHair * pow(wake, 2.5) * 0.20 + head * 0.34);
    }
  }

  return outGlow;
}

vec3 renderDarkVortex(vec2 uv, float viewAspect, float t, float scrollOff) {
  // rufa v1.1 Dark Purple Fluid (#0c0618 -> #1b0b36 -> #2d1159) — calm breathing void + Electric Blue inward pulse
  vec2 center = vec2(0.50, 0.49 - scrollOff * 0.04);
  vec2 p = (uv - center) * vec2(max(viewAspect, 0.56), 1.0);
  p *= mix(1.12, 0.88, clamp((viewAspect - 0.6) / 1.2, 0.0, 1.0));

  float r = length(p);
  vec3 voidPurple = vec3(0.047, 0.024, 0.094);    // #0c0618 deep cosmic plum void
  vec3 royalNight = vec3(0.106, 0.043, 0.212);    // #1b0b36 dark purple zenith
  vec3 velvetIris = vec3(0.176, 0.067, 0.349);    // #2d1159 silky violet mid-band
  vec3 obsidianTrough = vec3(0.031, 0.014, 0.068);// #080411 dark trough for crisp glass contrast

  // Soft vertical atmospheric plum-to-indigo wash
  float horizonBand = exp(-pow((uv.y - 0.56) / 0.32, 2.0));
  vec3 col = mix(voidPurple, royalNight, smoothstep(0.06, 0.94, uv.y));
  col = mix(col, velvetIris, horizonBand * 0.56);

  // Preserve texture uniform bindings with whisper-low desaturated depth
  vec2 drift = vec2(sin(t * 0.032) * 0.008, cos(t * 0.028) * 0.006);
  if (uTexReady.z > 0.5) {
    vec4 cave = texture(uCaveDark, reefCoverUv(uv, viewAspect, uTexAspects.z, 1.08, drift));
    col = mix(col, adjustSat(cave.rgb, 0.20) * vec3(0.16, 0.10, 0.24), cave.a * 0.05);
  }
  if (uTexReady.w > 0.5) {
    vec4 frame = texture(uFrameDark, reefCoverUv(uv, viewAspect, uTexAspects.w, 1.06, -drift));
    col = mix(col, adjustSat(frame.rgb, 0.18) * vec3(0.14, 0.09, 0.22), frame.a * 0.04);
  }

  float phase = t * max(uVortexSpeed, 0.10);
  // Centripetal inward vortex pull intensifies smoothly as uVortexEnergy / uCoreContract engage
  float inwardPull = clamp(uCoreContract * 0.65 + uVortexEnergy * 0.55, 0.0, 1.2);
  vec4 vf = sampleVortexField(p, phase * (1.0 + 0.45 * inwardPull), uVortexEnergy, uCoreContract);
  float billow = vf.x;
  float ridge = vf.y;
  float accentFil = vf.z;
  float rs = vf.w;

  // Deep amethyst silk folds + cool lilac ridges + Electric Blue centripetal energy hairlines
  vec3 deepAmethyst = vec3(0.145, 0.068, 0.285);   // #251149 velvety current
  vec3 orchidSilk = vec3(0.295, 0.165, 0.515);     // #4b2a83 luminous violet fold
  vec3 lilacMist = vec3(0.675, 0.580, 0.925);      // #ac94ec soft lavender ridge
  vec3 electricBlue = vec3(0.000, 0.565, 1.000);   // #0090ff Electric Blue core accent
  vec3 electricCyan = vec3(0.000, 0.831, 1.000);   // #00d4ff Electric Cyan rim shimmer

  // Sculpt velvet shadow troughs between fluid arms so bottom pill glass bends rich contrast
  col = mix(col, obsidianTrough, smoothstep(0.06, 0.54, 1.0 - billow) * smoothstep(0.98, 0.18, r) * 0.46);
  col = mix(col, deepAmethyst, smoothstep(0.10, 0.72, billow) * 0.76);
  col = mix(col, orchidSilk, smoothstep(0.42, 1.08, billow) * (0.42 + 0.18 * uVortexEnergy));

  // Silky lilac hydrodynamic ridges (brighter behind glass bevels, never glaring)
  col += mix(orchidSilk, lilacMist, 0.52) * ridge * (0.14 + 0.16 * uVortexEnergy);

  // Subtle broad violet currents framing left & right edges for effortless breathing balance
  float waveL = exp(-pow((p.x + 0.34 + sin(phase * 0.15 + p.y * 1.8) * 0.07) / 0.18, 2.0)) * smoothstep(0.76, 0.06, abs(p.y));
  float waveR = exp(-pow((p.x - 0.34 + cos(phase * 0.13 - p.y * 1.7) * 0.07) / 0.19, 2.0)) * smoothstep(0.76, 0.06, abs(p.y + 0.04));
  col += vec3(0.24, 0.12, 0.44) * (waveL * 0.22 + waveR * 0.18);

  // Electric Blue vortex spiral filament wakes up dynamically as dialogue/vortex converges
  vec3 elecMix = mix(electricBlue, electricCyan, 0.35 + 0.35 * sin(phase * 0.5 + rs * 6.0));
  col += elecMix * accentFil * (0.08 + 0.38 * inwardPull);

  // Calm obsidian-plum vortex eye ringed by a whisper lilac -> Electric Blue contraction halo
  float eyeRadius = mix(0.205, 0.105, clamp(uCoreContract, 0.0, 1.0));
  float eyeRing = exp(-pow((r - eyeRadius) / mix(0.038, 0.020, uCoreContract), 2.0));
  float innerVoid = 1.0 - smoothstep(eyeRadius * 0.16, eyeRadius * 1.04, r);
  col = mix(col, voidPurple * 0.85, innerVoid * (0.86 - 0.20 * uVortexEnergy));
  vec3 ringCol = mix(lilacMist, elecMix, clamp(0.18 + 0.72 * inwardPull, 0.0, 0.92));
  col += ringCol * eyeRing * (0.07 + 0.26 * inwardPull);

  // Tight centripetal Electric Blue pinch when emerging a new rufa response
  col += elecMix * exp(-rs * rs * 46.0) * (0.012 + 0.24 * inwardPull);

  // Orbiting live nodes (inner ring) + EXTERNAL_SEARCH_INDEX morphed Workers (outer ring)
  col += renderOrbitFilaments(p, phase, uActiveNodes, uIndexNodes, uVortexEnergy, 1.0);

  // Delicate pinpoint starlight motes
  float stars = pinpointStars(uv, viewAspect, t) * smoothstep(0.20, 0.90, uv.y) * smoothstep(0.16, 0.55, r);
  col += vec3(0.84, 0.82, 0.98) * stars * 0.26;

  // Deep cosmic plum edge vignette
  float vig = smoothstep(1.28, 0.36, length((uv - 0.5) * vec2(1.14, 1.04)));
  col = mix(voidPurple, col, 0.48 + 0.52 * vig);

  return clamp(col, 0.0, 1.0);
}

vec3 renderLightVortex(vec2 uv, float viewAspect, float t, float scrollOff) {
  // rufa v1.1 Light Purple Fluid (#ede7ff -> #d9c8ff -> #c8b6ff) — crystalline lavender silk
  vec2 center = vec2(0.50, 0.50 - scrollOff * 0.04);
  vec2 p = (uv - center) * vec2(max(viewAspect, 0.56), 1.0);
  p *= mix(1.10, 0.86, clamp((viewAspect - 0.6) / 1.2, 0.0, 1.0));

  float r = length(p);
  vec3 lavenderAir = vec3(0.945, 0.922, 1.000);   // #f1ebff luminous lavender zenith
  vec3 irisMist = vec3(0.855, 0.788, 1.000);      // #dac9ff airy lilac midtone
  vec3 periwinkleSilk = vec3(0.765, 0.694, 0.988);// #c3b1fc crystalline violet outer drape
  vec3 col = mix(lavenderAir, irisMist, smoothstep(0.06, 0.56, r));
  col = mix(col, periwinkleSilk, smoothstep(0.46, 1.08, r));

  vec2 drift = vec2(sin(t * 0.036) * 0.008, cos(t * 0.030) * 0.006);
  if (uTexReady.x > 0.5) {
    vec4 cave = texture(uCaveLight, reefCoverUv(uv, viewAspect, uTexAspects.x, 1.08, drift));
    col = mix(col, mix(lavenderAir, adjustSat(cave.rgb, 0.25), 0.35), cave.a * 0.06);
  }
  if (uTexReady.y > 0.5) {
    vec4 frame = texture(uFrameLight, reefCoverUv(uv, viewAspect, uTexAspects.y, 1.06, -drift));
    col = mix(col, mix(irisMist, adjustSat(frame.rgb, 0.25), 0.30), frame.a * 0.05);
  }

  float phase = t * max(uVortexSpeed, 0.12);
  float inwardPull = clamp(uCoreContract * 0.65 + uVortexEnergy * 0.55, 0.0, 1.2);
  vec4 vf = sampleVortexField(p, phase * (1.0 + 0.40 * inwardPull), uVortexEnergy, uCoreContract);
  col = mix(col, vec3(0.555, 0.445, 0.895), smoothstep(0.18, 0.92, vf.x) * 0.34);
  col = mix(col, vec3(0.992, 0.988, 1.000), clamp(vf.y * 0.58, 0.0, 0.56));
  col = mix(col, vec3(0.000, 0.525, 1.000), clamp(vf.z * (0.18 + 0.38 * inwardPull), 0.0, 0.44));

  float eyeRadius = mix(0.180, 0.095, clamp(uCoreContract, 0.0, 1.0));
  float eyeRing = exp(-pow((r - eyeRadius) / 0.028, 2.0));
  col = mix(col, vec3(1.0, 1.0, 1.0), eyeRing * (0.34 + 0.28 * uVortexEnergy));
  col = mix(col, vec3(0.00, 0.64, 1.00), eyeRing * 0.22 * inwardPull);
  col += renderOrbitFilaments(p, phase, uActiveNodes, uIndexNodes, uVortexEnergy, 0.0) * 0.55;

  return clamp(col, 0.0, 1.0);
}

void main() {
  float viewAspect = max(uResolution.x, 1.0) / max(uResolution.y, 1.0);
  vec3 col;
  if (uTheme < 0.001) {
    col = renderLightVortex(vUv, viewAspect, uTime, uScrollY);
  } else if (uTheme > 0.999) {
    col = renderDarkVortex(vUv, viewAspect, uTime, uScrollY);
  } else {
    vec3 lightC = renderLightVortex(vUv, viewAspect, uTime, uScrollY);
    vec3 darkC = renderDarkVortex(vUv, viewAspect, uTime, uScrollY);
    col = mix(lightC, darkC, uTheme);
  }
  fragColor = vec4(col, 1.0);
}
`;

export const BLIT_FRAG_SRC = `#version 300 es
precision highp float;

in vec2 vUv;
out vec4 fragColor;

uniform sampler2D uBackdrop;
uniform vec2 uResolution;
uniform float uTheme;

// Ultra-clean 5-tap optical anti-alias blit — keeps purple fluid vortex streamlines razor crisp
void main() {
  vec2 texel = 1.0 / max(uResolution, vec2(1.0));
  float radial = length((vUv - vec2(0.5, 0.5)) * vec2(1.05, 0.95));
  float blurPx = mix(0.42, 1.28, smoothstep(0.28, 0.92, radial));
  vec2 stepUv = texel * blurPx;

  vec3 acc = texture(uBackdrop, vUv).rgb * 0.56;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2( 1.0,  0.0), 0.001, 0.999)).rgb * 0.11;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2(-1.0,  0.0), 0.001, 0.999)).rgb * 0.11;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2( 0.0,  1.0), 0.001, 0.999)).rgb * 0.11;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2( 0.0, -1.0), 0.001, 0.999)).rgb * 0.11;

  // Whisper vignette at extreme top/bottom safe areas only
  float topEdge = smoothstep(0.84, 1.0, vUv.y);
  float botEdge = smoothstep(0.16, 0.0, vUv.y);
  vec3 darkVeil = vec3(0.047, 0.024, 0.094);   // #0c0618
  vec3 lightVeil = vec3(0.929, 0.906, 1.000);  // #ede7ff
  vec3 col = mix(
    mix(acc, lightVeil, topEdge * 0.08 + botEdge * 0.06),
    mix(acc, darkVeil, topEdge * 0.22 + botEdge * 0.22),
    uTheme
  );
  fragColor = vec4(col, 1.0);
}
`;

export const GLASS_VERT_SRC = `#version 300 es
layout(location = 0) in vec2 aPos;

uniform vec2 uResolution;   // viewport CSS (w, h)
uniform vec4 uRect;         // (centerX, centerY, halfW, halfH) in CSS px (+y down)
uniform float uShadowPad;   // extra quad padding in CSS px for ambient shadow

out vec2 vLocalPos;         // CSS px relative to rect center (+x right, +y down)
out vec2 vScreenPx;         // CSS px from top-left (+x right, +y down)

void main() {
  vec2 expandedHalf = uRect.zw + vec2(uShadowPad);
  vec2 localPx = aPos * expandedHalf;
  vec2 screenPx = uRect.xy + localPx;

  vec2 ndc = vec2(
    (screenPx.x / max(uResolution.x, 1.0)) * 2.0 - 1.0,
    1.0 - (screenPx.y / max(uResolution.y, 1.0)) * 2.0
  );

  vLocalPos = localPx;
  vScreenPx = screenPx;
  gl_Position = vec4(ndc, 0.0, 1.0);
}
`;

export const GLASS_FRAG_SRC = `#version 300 es
precision highp float;

in vec2 vLocalPos;
in vec2 vScreenPx;
out vec4 fragColor;

uniform sampler2D uBackdrop;
uniform vec2 uResolution;   // viewport CSS (w, h)
uniform vec4 uRect;         // (centerX, centerY, halfW, halfH) in CSS px (+y down)
uniform float uShadowPad;   // extra quad padding in CSS px for smooth shadow fade
uniform vec4 uRadii;        // (topRight, bottomRight, topLeft, bottomLeft)
uniform vec4 uClipRect;     // (minX, minY, maxX, maxY) ancestor clip bounds in CSS px
uniform float uVariant;     // 0=card/monolith, 1=pill/orb, 2=user, 3=strong sheet
uniform float uOpacity;
uniform float uHover;
uniform float uWarmTint;
uniform float uTheme;       // 0.0=light, 1.0=dark
uniform float uTime;

// Continuous-curvature superellipse / rounded-box SDF (+x right, +y down)
float sdRoundedBox(vec2 p, vec2 b, vec4 r) {
  vec2 rr = (p.x > 0.0) ? r.xy : r.zw;
  float rad = (p.y > 0.0) ? rr.y : rr.x;
  float minSide = min(b.x, b.y);
  rad = clamp(rad, 0.0, minSide);
  vec2 q = abs(p) - b + vec2(rad);
  // Subtle G2 squircle corner exponent (p=2.35) on larger card radii while keeping true circular pills/orbs
  float isCircular = smoothstep(minSide * 0.85, minSide * 0.99, rad);
  vec2 m = max(q, 0.0);
  float expN = mix(2.38, 2.0, isCircular);
  float lSq = (m.x > 0.0 || m.y > 0.0)
    ? pow(pow(m.x, expN) + pow(m.y, expN), 1.0 / expN)
    : 0.0;
  return min(max(q.x, q.y), 0.0) + lSq - rad;
}

// Mirror-clamped UV sampling so refracted orbs/pills near edges never smear
vec2 safeBackdropUv(vec2 uv) {
  vec2 m = abs(uv);
  m = vec2(
    m.x > 1.0 ? 2.0 - m.x : m.x,
    m.y > 1.0 ? 2.0 - m.y : m.y
  );
  return clamp(m, vec2(0.0015), vec2(0.9985));
}

vec3 adjustSat(vec3 c, float sat) {
  float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
  return mix(vec3(luma), c, sat);
}

// Tight 7-tap hexagonal optical soften (2-4px clarity, zero milky frosted haze)
vec3 sampleCrystalDisc(vec2 uv, vec2 radiusUv) {
  if (dot(radiusUv, radiusUv) < 1e-10) {
    return texture(uBackdrop, safeBackdropUv(uv)).rgb;
  }
  vec3 c = texture(uBackdrop, safeBackdropUv(uv)).rgb * 0.34;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2( 0.966,  0.259))).rgb * 0.11;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2( 0.259,  0.966))).rgb * 0.11;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2(-0.707,  0.707))).rgb * 0.11;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2(-0.966, -0.259))).rgb * 0.11;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2(-0.259, -0.966))).rgb * 0.11;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2( 0.707, -0.707))).rgb * 0.11;
  return c;
}

void main() {
  if (
    vScreenPx.x < uClipRect.x ||
    vScreenPx.x > uClipRect.z ||
    vScreenPx.y < uClipRect.y ||
    vScreenPx.y > uClipRect.w
  ) {
    discard;
  }

  vec2 b = max(uRect.zw, vec2(1.0));
  vec2 p = vLocalPos;
  float minDim = min(b.x, b.y) * 2.0;

  float isPill   = 1.0 - step(0.5, abs(uVariant - 1.0));
  float isUser   = 1.0 - step(0.5, abs(uVariant - 2.0));
  float isStrong = step(2.5, uVariant);

  float d = sdRoundedBox(p, b, uRadii);
  float aa = max(fwidth(d), 0.7);

  // Deep floating drop shadow + crisp dark contact halo outside the glass slab
  vec2 outerDist = max(abs(p) - b, vec2(0.0));
  float quadEdge = max(outerDist.x, outerDist.y);
  float padSafe = max(uShadowPad, 4.0);
  float quadFade = 1.0 - smoothstep(padSafe * 0.30, padSafe - 1.0, quadEdge);

  float elevY = mix(12.0, 10.0, isPill);
  elevY = mix(elevY, 16.0, isStrong);
  float dShadow = sdRoundedBox(p - vec2(0.0, elevY), b - vec2(1.0), max(uRadii - vec4(1.0), vec4(0.0)));
  float dContact = sdRoundedBox(p - vec2(0.0, 2.0), b + vec2(0.5), uRadii);

  float ambSpread = mix(20.0, 14.0, isPill);
  ambSpread = mix(ambSpread, 24.0, isStrong);
  float ambShadow = exp(-max(dShadow, 0.0) / ambSpread) * smoothstep(-3.0, 4.0, d + 2.0) * quadFade;
  float contactShadow = exp(-max(dContact, 0.0) / 3.8) * quadFade;

  float shadowAlpha = mix(
    ambShadow * mix(0.18, 0.24, isStrong) + contactShadow * 0.12,
    ambShadow * mix(0.54, 0.66, isStrong) + contactShadow * 0.34,
    uTheme
  );
  vec3 shadowCol = mix(vec3(0.02, 0.14, 0.22), vec3(0.002, 0.006, 0.018), uTheme);

  if (d > aa && shadowAlpha < 0.002) {
    discard;
  }

  float insideMask = 1.0 - smoothstep(-aa * 0.55, aa * 0.55, d);
  if (insideMask <= 0.001) {
    fragColor = vec4(shadowCol, shadowAlpha * uOpacity);
    return;
  }

  // Analytic finite-difference outward SDF normal
  float eps = 0.72;
  vec2 gradRaw = vec2(
    sdRoundedBox(p + vec2(eps, 0.0), b, uRadii) - sdRoundedBox(p - vec2(eps, 0.0), b, uRadii),
    sdRoundedBox(p + vec2(0.0, eps), b, uRadii) - sdRoundedBox(p - vec2(0.0, eps), b, uRadii)
  );
  float gLen = length(gradRaw);
  vec2 grad = gLen > 1e-4 ? (gradRaw / gLen) : vec2(0.0, -1.0);

  // Pronounced curved lens bevel strictly along outer 16-22% rim (true Pro Liquid Glass profile)
  float bevelPx = clamp(minDim * 0.20, 18.0, 44.0);
  bevelPx = mix(bevelPx, clamp(minDim * 0.38, 11.5, 22.0), isPill);
  bevelPx = mix(bevelPx, clamp(minDim * 0.24, 14.0, 28.0), isUser);
  bevelPx = mix(bevelPx, clamp(minDim * 0.18, 16.0, 32.0), isStrong);

  float edgeDist = max(-d, 0.0);
  float t = clamp(edgeDist / bevelPx, 0.0, 1.0); // 0 at outer rim -> 1 inside flat crystal core
  float u = 1.0 - t;                              // 0 inside -> 1 at outer rim
  float domeH = sqrt(max(1.0 - u * u, 0.0));
  float bevelMask = smoothstep(1.0, 0.0, t);

  // Steep optical meniscus slope bending vortex streamlines strongly around the outer 18% bevel
  float curvedSlope = (pow(u, 1.35) * smoothstep(0.0, 1.0, u)) / max(sqrt(max(1.0 - u * u * 0.93, 0.036)), 0.17);
  float lipWave = sin(u * 3.14159265) * pow(u, 1.8) * 0.26;
  float rimSlope = curvedSlope + lipWave;

  float bevelStrength = mix(1.02, 1.18, isPill);
  bevelStrength = mix(bevelStrength, 0.96, isUser);
  bevelStrength = mix(bevelStrength, 0.62, isStrong);

  // Gentle convex interior curvature so even the flat crystal center breathes subtly like solid glass
  vec2 normP = p / max(b, vec2(1.0));
  float domeTiltAmt = mix(0.055, 0.095, isPill) * (1.0 - isStrong * 0.65);
  vec3 N = normalize(vec3(grad * (rimSlope * bevelStrength) + normP * domeTiltAmt, 1.0));

  // Physical Snell's law refraction with restrained, razor-clean RGB chromatic dispersion at the curved edge
  vec3 I = vec3(0.0, 0.0, -1.0);
  float ior = mix(1.52, 1.56, isPill);
  ior = mix(ior, 1.51, isUser);
  ior = mix(ior, 1.46, isStrong);

  float dispMask = pow(bevelMask, 1.85);
  float disp = mix(0.052, 0.078, isPill) * dispMask * (1.0 - isStrong * 0.55);

  vec3 refrR = refract(I, N, 1.0 / max(ior - disp, 1.10));
  vec3 refrG = refract(I, N, 1.0 / ior);
  vec3 refrB = refract(I, N, 1.0 / (ior + disp));

  float thicknessPx = mix(86.0, 70.0, isPill);
  thicknessPx = mix(thicknessPx, 64.0, isUser);
  thicknessPx = mix(thicknessPx, 42.0, isStrong);
  float opticalDepth = thicknessPx * (0.72 + 0.28 * domeH);

  vec2 invRes = 1.0 / max(uResolution, vec2(1.0));
  vec2 baseUv = vec2(vScreenPx.x * invRes.x, 1.0 - vScreenPx.y * invRes.y);
  // Subtle interior convex magnification toward rect center
  vec2 centerUv = vec2(uRect.x * invRes.x, 1.0 - uRect.y * invRes.y);
  vec2 magUv = baseUv - (baseUv - centerUv) * mix(0.026, 0.038, isPill) * (1.0 - isStrong);

  vec2 shiftR = (refrR.xy / max(-refrR.z, 0.22)) * opticalDepth * vec2(invRes.x, -invRes.y);
  vec2 shiftG = (refrG.xy / max(-refrG.z, 0.22)) * opticalDepth * vec2(invRes.x, -invRes.y);
  vec2 shiftB = (refrB.xy / max(-refrB.z, 0.22)) * opticalDepth * vec2(invRes.x, -invRes.y);

  vec2 uvR = magUv + shiftR;
  vec2 uvG = magUv + shiftG;
  vec2 uvB = magUv + shiftB;

  // Apple-style optical softness inside text interior (~4px on monolith card, ~1.25px on pill, razor-sharp 0.5px along outer bevel!)
  float baseBlurPx = mix(4.2, 1.25, isPill);
  baseBlurPx = mix(baseBlurPx, 2.4, isUser);
  baseBlurPx = mix(baseBlurPx, 5.4, isStrong);
  float blurPx = mix(baseBlurPx, 0.50, pow(bevelMask, 1.35));
  vec2 radiusUv = invRes * blurPx;

  vec3 refrCenter = sampleCrystalDisc(uvG, radiusUv);
  float rChan = texture(uBackdrop, safeBackdropUv(uvR)).r;
  float bChan = texture(uBackdrop, safeBackdropUv(uvB)).b;
  vec3 refrCol = vec3(
    mix(refrCenter.r, rChan, dispMask * 0.78),
    refrCenter.g,
    mix(refrCenter.b, bChan, dispMask * 0.78)
  );

  // Subtle low-iron crystal clarity without oversaturating muted nocturnal slate blues
  refrCol = clamp(adjustSat(refrCol, mix(1.08, 1.18, bevelMask)), 0.0, 1.0);

  // Opposite internal meniscus reflection band (thick solid glass double-contour lensing!)
  vec2 reflUv = baseUv - shiftG * 0.52;
  vec3 reflCol = adjustSat(texture(uBackdrop, safeBackdropUv(reflUv)).rgb, 1.16);
  float causticBand = exp(-pow((t - 0.16) / 0.11, 2.0));
  refrCol = mix(refrCol, clamp(reflCol * 1.18, 0.0, 1.0), causticBand * (1.0 - isStrong * 0.65) * 0.30);

  // Neutral midnight-slate crystal absorption (NO opaque milky frosted wash!)
  float bgLuma = dot(refrCol, vec3(0.2126, 0.7152, 0.0722));
  float cardCenterTint = mix(0.23, 0.035, bevelMask);
  float darkTintAmt = mix(cardCenterTint, 0.04, isPill);
  darkTintAmt = mix(darkTintAmt, mix(0.20, 0.04, bevelMask), isUser);
  darkTintAmt = mix(darkTintAmt, mix(0.48, 0.14, bevelMask), isStrong);
  // Slight legibility darkening strictly in the flat text interior if brighter ridge passes behind
  darkTintAmt += smoothstep(0.26, 0.70, bgLuma) * 0.24 * (1.0 - bevelMask * 0.88);
  vec3 darkTintCol = vec3(0.022, 0.038, 0.068);

  float lightCardTint = mix(0.18, 0.035, bevelMask);
  float lightTintAmt = mix(lightCardTint, 0.045, isPill);
  lightTintAmt = mix(lightTintAmt, 0.14, isUser);
  lightTintAmt = mix(lightTintAmt, mix(0.46, 0.16, bevelMask), isStrong);
  lightTintAmt += smoothstep(0.45, 0.12, bgLuma) * 0.22 * (1.0 - bevelMask * 0.85);
  vec3 lightTintCol = vec3(0.95, 0.99, 1.0);

  vec3 glassCol = mix(
    mix(refrCol, lightTintCol, clamp(lightTintAmt, 0.0, 0.68)),
    mix(refrCol, darkTintCol, clamp(darkTintAmt, 0.0, 0.68)),
    uTheme
  );

  // Dark Total-Internal-Reflection (TIR) bevel recess crease separating outer silver rim from flat core
  float innerCrease = exp(-pow((t - 0.34) / 0.15, 2.0)) * (1.0 - isStrong * 0.55);
  glassCol *= 1.0 - innerCrease * mix(0.14, 0.28, uTheme);

  // Gentle interactive hover lift & subtle muted coral accent for risk/active send states
  glassCol += mix(vec3(0.05, 0.07, 0.08), vec3(0.05, 0.08, 0.12), uTheme) * uHover;
  vec3 coralWash = mix(vec3(0.98, 0.72, 0.66), vec3(0.87, 0.42, 0.36), uTheme);
  glassCol = mix(glassCol, coralWash, clamp(uWarmTint, 0.0, 1.0) * 0.12);

  // Physical Schlick Fresnel + double-rim directional specular highlights (pure Apple silver-white catchlight)
  vec3 V = vec3(0.0, 0.0, 1.0);
  float NdotV = clamp(dot(N, V), 0.0, 1.0);
  float fresnel = 0.04 + 0.96 * pow(1.0 - NdotV, 3.8);

  float shimmer = sin(uTime * 0.32) * 0.035;
  vec3 L1 = normalize(vec3(-0.64 + shimmer, -0.72, 0.27)); // crisp top-left key specular (+y down)
  vec3 L2 = normalize(vec3( 0.58 - shimmer,  0.74, 0.34)); // subtle bottom-right internal bounce
  vec3 H1 = normalize(L1 + V);
  vec3 H2 = normalize(L2 + V);

  float specTop = pow(max(dot(N, H1), 0.0), mix(38.0, 46.0, isPill)) * bevelMask;
  float specTopWide = pow(max(dot(N, H1), 0.0), 11.0) * pow(bevelMask, 1.45);
  float specBot = pow(max(dot(N, H2), 0.0), 26.0) * bevelMask;

  float rimAngle = dot(grad, normalize(vec2(-0.66, -0.75)));
  float topArc = smoothstep(-0.20, 0.92, rimAngle);
  float botArc = smoothstep(-0.14, 0.90, -rimAngle);

  // Delicate broad diagonal glass reflection across upper-left corner
  float diag = clamp(1.0 - ((normP.x * 0.5 + 0.5) * 0.56 + (normP.y * 0.5 + 0.5) * 0.44), 0.0, 1.0);
  glassCol += vec3(0.88, 0.93, 0.99) * pow(diag, 3.4) * mix(0.06, 0.065, uTheme) * (1.0 - isStrong * 0.5);

  // Crisp neutral silver-white Fresnel rim luminescence (matches signature Apple liquid glass edge)
  vec3 fresnelCol = mix(vec3(0.95, 0.97, 1.0), vec3(0.74, 0.83, 0.93), botArc * 0.65);
  glassCol += fresnelCol * fresnel * mix(0.28, 0.38, uTheme) * (0.22 + 0.78 * max(topArc, botArc * 0.64));
  glassCol += vec3(0.99, 0.995, 1.0) * specTop * mix(0.86, 0.92, uTheme);
  glassCol += vec3(0.82, 0.88, 0.96) * specTopWide * mix(0.16, 0.19, uTheme);

  // Soft bottom-right cool moonlit internal bounce light
  vec3 bounceCol = mix(vec3(0.88, 0.96, 1.0), vec3(0.68, 0.79, 0.92), uTheme);
  bounceCol = mix(bounceCol, vec3(0.92, 0.54, 0.46), uWarmTint * 0.48);
  glassCol += bounceCol * specBot * mix(0.40, 0.38, uTheme);

  // DOUBLE-RIM CAUSTIC HAIRLINES (razor-sharp pure-white top-left corner gleam fading around squircle)
  float outerRim = exp(-pow((edgeDist - 0.62) / 0.74, 2.0));
  float innerRim = exp(-pow((edgeDist - mix(4.0, 2.8, isPill)) / 1.35, 2.0));
  float outerDir = 0.16 + topArc * 1.02 + botArc * 0.48;
  float innerDir = 0.06 + topArc * 0.48 + botArc * 0.34;
  vec3 outerCol = mix(vec3(1.0, 1.0, 1.0), vec3(0.94, 0.965, 1.0), uTheme * 0.30);
  outerCol = mix(outerCol, vec3(0.96, 0.58, 0.50), uWarmTint * 0.46);
  glassCol += outerCol * outerRim * outerDir * mix(0.82, 0.90, uTheme);
  glassCol += vec3(0.78, 0.86, 0.96) * innerRim * innerDir * mix(0.24, 0.32, uTheme) * (1.0 - isStrong * 0.5);

  // Whisper spectral dispersion glint tucked subtly inside curved corners (never neon)
  float prismBand = exp(-pow((edgeDist - 1.9) / 1.0, 2.0));
  vec3 prismCol = mix(vec3(0.62, 0.78, 0.95), vec3(0.90, 0.62, 0.56), smoothstep(-0.65, 0.65, grad.x - grad.y));
  glassCol += prismCol * prismBand * (topArc * 0.36 + botArc * 0.28) * mix(0.08, 0.10, uTheme) * (1.0 - isStrong * 0.6);

  vec3 outCol = mix(shadowCol, clamp(glassCol, 0.0, 1.0), insideMask);
  float outAlpha = mix(shadowAlpha, 1.0, insideMask) * uOpacity;
  fragColor = vec4(outCol, clamp(outAlpha, 0.0, 1.0));
}
`;

const VARIANT_MAP = {
  card: 0,
  pill: 1,
  user: 2,
  strong: 3,
};

const ASSET_FALLBACK_PATHS = {
  caveLight: "./assets/portal-cave-light.webp",
  frameLight: "./assets/portal-frame-light.webp",
  caveDark: "./assets/portal-cave-dark.webp",
  frameDark: "./assets/portal-frame-dark.webp",
};

/**
 * Static validator for GLSL ES 3.00 shader sources (used at runtime & in tests).
 * Strips line and block comments before checking balanced delimiters.
 */
export function validateGLSLSource(src, stage = "fragment") {
  const errors = [];
  if (typeof src !== "string" || !src.trim()) {
    return { valid: false, errors: ["Shader source must be a non-empty string"] };
  }
  if (!src.startsWith("#version 300 es")) {
    errors.push("Shader source must begin with '#version 300 es' on line 1");
  }
  // Strip block comments and line comments
  const stripped = src
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\/\/[^\n]*/g, "");

  if (!/\bvoid\s+main\s*\(\s*\)/.test(stripped)) {
    errors.push("Missing 'void main()' entry point");
  }
  if (stage === "fragment") {
    if (!/\bprecision\s+(?:highp|mediump|lowp)\s+float\s*;/.test(stripped)) {
      errors.push("Fragment shader missing float precision qualifier");
    }
    if (!/\bout\s+vec4\s+\w+\s*;/.test(stripped)) {
      errors.push("Fragment shader missing 'out vec4' color output");
    }
  } else if (stage === "vertex") {
    if (!/\bgl_Position\b/.test(stripped)) {
      errors.push("Vertex shader missing gl_Position assignment");
    }
  }

  const stack = [];
  const pairs = { "{": "}", "(": ")", "[": "]" };
  const closing = new Set(["}", ")", "]"]);
  for (let i = 0; i < stripped.length; i++) {
    const ch = stripped[i];
    if (pairs[ch]) {
      stack.push(pairs[ch]);
    } else if (closing.has(ch)) {
      const expected = stack.pop();
      if (expected !== ch) {
        errors.push(`Unbalanced delimiter '${ch}' at offset ${i}`);
        break;
      }
    }
  }
  if (stack.length > 0) {
    errors.push(`Unclosed delimiter(s): expected ${stack.reverse().join(", ")}`);
  }

  return { valid: errors.length === 0, errors };
}

function evaluateWebGL2Support(options = {}) {
  const win = options.window ?? (typeof window !== "undefined" ? window : null);
  const doc = options.document ?? (typeof document !== "undefined" ? document : null);

  if (options.reducedMotion === true) {
    return { enabled: false, reason: "reduced-motion" };
  }
  if (options.hasWebGL2 === false) {
    return { enabled: false, reason: "no-webgl2" };
  }
  if (!win || !doc) {
    return { enabled: false, reason: "no-dom" };
  }

  const mm = options.matchMedia ?? (typeof win.matchMedia === "function" ? win.matchMedia.bind(win) : null);
  if (mm) {
    try {
      const mq = mm("(prefers-reduced-motion: reduce)");
      if (mq && mq.matches) {
        return { enabled: false, reason: "reduced-motion" };
      }
    } catch {
      // Ignore matchMedia errors on exotic environments
    }
  }

  if (typeof win.WebGL2RenderingContext !== "function" && options.hasWebGL2 !== true) {
    return { enabled: false, reason: "no-webgl2" };
  }

  // Only probe a temporary canvas when explicitly requested (or testing with injected mock doc)
  if (options.probeContext === true && typeof doc.createElement === "function") {
    try {
      const testCanvas = doc.createElement("canvas");
      const ctx = testCanvas && typeof testCanvas.getContext === "function"
        ? testCanvas.getContext("webgl2", { alpha: true, antialias: false, depth: false, stencil: false })
        : null;
      if (!ctx) {
        return { enabled: false, reason: "no-webgl2" };
      }
    } catch {
      return { enabled: false, reason: "no-webgl2" };
    }
  }

  return { enabled: true, reason: null };
}

/**
 * Returns true if the current browser/environment should enable the real-time
 * WebGL2 Liquid Glass shader, or false when falling back to CSS backdrop-filter
 * (missing WebGL2, non-DOM env, or `prefers-reduced-motion: reduce`).
 */
export function shouldEnableWebGL2Glass(options = {}) {
  const probeDefault = options.probeContext !== undefined
    ? options.probeContext
    : Boolean(options.document && options.hasWebGL2 !== true);
  return evaluateWebGL2Support({ ...options, probeContext: probeDefault }).enabled;
}

function parseRadiusPx(raw, refSize) {
  if (!raw || raw === "0px") return 0;
  const first = String(raw).trim().split(/\s+/)[0];
  if (first.endsWith("%")) {
    const pct = parseFloat(first);
    return Number.isFinite(pct) ? (pct / 100) * refSize : 0;
  }
  const px = parseFloat(first);
  return Number.isFinite(px) && px > 0 ? px : 0;
}

function computeCornerRadii(style, width, height) {
  const minSide = Math.min(width, height);
  let tl = parseRadiusPx(style.borderTopLeftRadius, minSide);
  let tr = parseRadiusPx(style.borderTopRightRadius, minSide);
  let br = parseRadiusPx(style.borderBottomRightRadius, minSide);
  let bl = parseRadiusPx(style.borderBottomLeftRadius, minSide);

  // CSS Backgrounds Level 3 proportional corner clamping
  const ratios = [];
  if (tl + tr > 0) ratios.push(width / (tl + tr));
  if (bl + br > 0) ratios.push(width / (bl + br));
  if (tl + bl > 0) ratios.push(height / (tl + bl));
  if (tr + br > 0) ratios.push(height / (tr + br));
  const f = ratios.length ? Math.min(1, ...ratios) : 1;
  if (f < 1) {
    tl *= f;
    tr *= f;
    br *= f;
    bl *= f;
  }
  // Return ordered for sdRoundedBox: (topRight, bottomRight, topLeft, bottomLeft)
  return [tr, br, tl, bl];
}

function computeLayerTier(el) {
  if (el.closest(".modal-backdrop")) return 60;
  if (el.closest(".trace-drawer-backdrop")) return 50;
  if (el.closest(".control-sheet-backdrop")) return 45;
  if (el.id === "workspaceMenuPopover" || el.closest(".workspace-popover")) return 40;
  if (el.closest(".nb-header")) return 30;
  if (el.closest(".composer-dock")) return 20;
  if (el.id === "standaloneBanner" || el.closest(".connect-glass-sheet")) return 12;
  if (el.classList.contains("glass-action-chip")) return 6;
  return 0;
}

function compileShader(gl, type, source) {
  const shader = gl.createShader(type);
  if (!shader) return { shader: null, error: "createShader returned null" };
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const log = gl.getShaderInfoLog(shader) || "unknown compile error";
    gl.deleteShader(shader);
    return { shader: null, error: log };
  }
  return { shader, error: null };
}

function linkProgram(gl, vertSrc, fragSrc) {
  const vRes = compileShader(gl, gl.VERTEX_SHADER, vertSrc);
  if (!vRes.shader) return { program: null, error: `VS: ${vRes.error}` };
  const fRes = compileShader(gl, gl.FRAGMENT_SHADER, fragSrc);
  if (!fRes.shader) {
    gl.deleteShader(vRes.shader);
    return { program: null, error: `FS: ${fRes.error}` };
  }
  const program = gl.createProgram();
  if (!program) {
    gl.deleteShader(vRes.shader);
    gl.deleteShader(fRes.shader);
    return { program: null, error: "createProgram returned null" };
  }
  gl.attachShader(program, vRes.shader);
  gl.attachShader(program, fRes.shader);
  gl.linkProgram(program);
  gl.deleteShader(vRes.shader);
  gl.deleteShader(fRes.shader);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    const log = gl.getProgramInfoLog(program) || "unknown link error";
    gl.deleteProgram(program);
    return { program: null, error: `LINK: ${log}` };
  }
  return { program, error: null };
}

export class LiquidGlassCompositor {
  constructor(options = {}) {
    this.win = options.window ?? (typeof window !== "undefined" ? window : null);
    this.doc = options.document ?? (typeof document !== "undefined" ? document : null);
    this.canvasId = options.canvasId || "liquidGlassCanvas";
    this.maxDpr = options.maxDpr || 2;

    this.active = false;
    this.mode = "css-fallback";
    this.fallbackReason = null;
    this.shadersCompiled = false;
    this.paused = true;
    this.dpr = 1;
    this.rectCount = 0;

    this.canvas = null;
    this.gl = null;
    this.vao = null;
    this.vbo = null;
    this.fbo = null;
    this.fboTex = null;
    this.fboW = 0;
    this.fboH = 0;
    this.viewW = 0;
    this.viewH = 0;

    this.backdropProg = null;
    this.backdropLoc = null;
    this.blitProg = null;
    this.blitLoc = null;
    this.glassProg = null;
    this.glassLoc = null;

    this.textures = {
      caveLight: null,
      frameLight: null,
      caveDark: null,
      frameDark: null,
    };
    this.texReady = [0, 0, 0, 0];
    this.texAspects = [16 / 9, 16 / 9, 16 / 9, 16 / 9];
    this.loadedImgs = [];

    this.themeTarget = 1;
    this.themeCurrent = 1;
    this.vortexSpeedTarget = 0.42;
    this.vortexSpeedCurrent = 0.42;
    this.vortexEnergyTarget = 0.16;
    this.vortexEnergyCurrent = 0.16;
    this.coreContractTarget = 0.12;
    this.coreContractCurrent = 0.12;
    this.vortexPulseBoost = 0.0;
    this.activeNodeCount = 1;
    this.indexNodeCount = 0;
    this.startTimeMs = 0;
    this.rafId = null;
    this.rafTimerId = null;
    this.avgFrameMs = 8;
    this.manualPaused = false;
    this.destroyed = false;

    this.trackedElements = [];
    this.elementsDirty = true;
    this.hoverMap = new WeakMap();
    this.styleCache = new WeakMap();
    this.styleCacheGen = 1;
    this.lastRenderMs = 0;
    this.scrollY = 0;

    this._mutationObserver = null;
    this._reducedMotionMq = null;
    this._boundListeners = [];
    this._onFrame = this._onFrame.bind(this);
  }

  init() {
    if (this.destroyed) return this;
    const doc = this.doc;
    const win = this.win;

    const support = evaluateWebGL2Support({ window: win, document: doc, probeContext: false });
    if (!support.enabled) {
      this._enterFallback(support.reason);
      this._installReducedMotionListener();
      return this;
    }

    // Mount canvas inside #appViewport right after .paper-washes so Coral Vortex warp includes it
    let canvas = doc.getElementById(this.canvasId);
    if (!canvas) {
      canvas = doc.createElement("canvas");
      canvas.id = this.canvasId;
      canvas.className = "liquid-glass-gl-canvas";
      canvas.setAttribute("aria-hidden", "true");
      const viewport = doc.getElementById("appViewport") || doc.body;
      const washes = viewport?.querySelector?.(".paper-washes");
      if (washes && washes.parentNode) {
        washes.parentNode.insertBefore(canvas, washes.nextSibling);
      } else if (viewport) {
        viewport.insertBefore(canvas, viewport.firstChild);
      }
    }
    this.canvas = canvas;

    let gl = null;
    try {
      gl = canvas.getContext("webgl2", {
        alpha: true,
        antialias: false,
        depth: false,
        stencil: false,
        premultipliedAlpha: false,
        preserveDrawingBuffer: false,
        powerPreference: "default",
      });
    } catch {
      gl = null;
    }

    if (!gl) {
      this._enterFallback("no-webgl2");
      return this;
    }
    this.gl = gl;

    if (!this._initGLResources()) {
      this._disposeGLResources();
      this._enterFallback(this.fallbackReason || "shader-compile-error");
      return this;
    }

    this.active = true;
    this.mode = "webgl2";
    this.fallbackReason = null;
    this.shadersCompiled = true;
    this.startTimeMs = typeof performance !== "undefined" ? performance.now() : Date.now();

    const initialTheme = doc.documentElement?.dataset?.theme === "light" ? "light" : "dark";
    this.themeTarget = initialTheme === "dark" ? 1 : 0;
    this.themeCurrent = this.themeTarget;

    doc.documentElement?.classList?.add("lg-webgl-active");

    this._loadReefTextures();
    this._installListeners();
    this._installReducedMotionListener();
    this._resizeIfNeeded(true);
    this.elementsDirty = true;
    this._updatePauseState();

    if (!this.paused) {
      this.renderFrame(this.startTimeMs);
      this._scheduleNextFrame();
    }

    return this;
  }

  _initGLResources() {
    const gl = this.gl;
    if (!gl) return false;

    const pBack = linkProgram(gl, BACKDROP_VERT_SRC, BACKDROP_FRAG_SRC);
    if (!pBack.program) {
      this.fallbackReason = "shader-compile-error";
      return false;
    }
    const pBlit = linkProgram(gl, BACKDROP_VERT_SRC, BLIT_FRAG_SRC);
    if (!pBlit.program) {
      gl.deleteProgram(pBack.program);
      this.fallbackReason = "shader-compile-error";
      return false;
    }
    const pGlass = linkProgram(gl, GLASS_VERT_SRC, GLASS_FRAG_SRC);
    if (!pGlass.program) {
      gl.deleteProgram(pBack.program);
      gl.deleteProgram(pBlit.program);
      this.fallbackReason = "shader-compile-error";
      return false;
    }

    this.backdropProg = pBack.program;
    this.backdropLoc = {
      uCaveLight: gl.getUniformLocation(pBack.program, "uCaveLight"),
      uFrameLight: gl.getUniformLocation(pBack.program, "uFrameLight"),
      uCaveDark: gl.getUniformLocation(pBack.program, "uCaveDark"),
      uFrameDark: gl.getUniformLocation(pBack.program, "uFrameDark"),
      uTexReady: gl.getUniformLocation(pBack.program, "uTexReady"),
      uTexAspects: gl.getUniformLocation(pBack.program, "uTexAspects"),
      uResolution: gl.getUniformLocation(pBack.program, "uResolution"),
      uTime: gl.getUniformLocation(pBack.program, "uTime"),
      uTheme: gl.getUniformLocation(pBack.program, "uTheme"),
      uScrollY: gl.getUniformLocation(pBack.program, "uScrollY"),
      uVortexSpeed: gl.getUniformLocation(pBack.program, "uVortexSpeed"),
      uVortexEnergy: gl.getUniformLocation(pBack.program, "uVortexEnergy"),
      uCoreContract: gl.getUniformLocation(pBack.program, "uCoreContract"),
      uActiveNodes: gl.getUniformLocation(pBack.program, "uActiveNodes"),
      uIndexNodes: gl.getUniformLocation(pBack.program, "uIndexNodes"),
    };

    this.blitProg = pBlit.program;
    this.blitLoc = {
      uBackdrop: gl.getUniformLocation(pBlit.program, "uBackdrop"),
      uResolution: gl.getUniformLocation(pBlit.program, "uResolution"),
      uTheme: gl.getUniformLocation(pBlit.program, "uTheme"),
    };

    this.glassProg = pGlass.program;
    this.glassLoc = {
      uBackdrop: gl.getUniformLocation(pGlass.program, "uBackdrop"),
      uResolution: gl.getUniformLocation(pGlass.program, "uResolution"),
      uRect: gl.getUniformLocation(pGlass.program, "uRect"),
      uShadowPad: gl.getUniformLocation(pGlass.program, "uShadowPad"),
      uRadii: gl.getUniformLocation(pGlass.program, "uRadii"),
      uClipRect: gl.getUniformLocation(pGlass.program, "uClipRect"),
      uVariant: gl.getUniformLocation(pGlass.program, "uVariant"),
      uOpacity: gl.getUniformLocation(pGlass.program, "uOpacity"),
      uHover: gl.getUniformLocation(pGlass.program, "uHover"),
      uWarmTint: gl.getUniformLocation(pGlass.program, "uWarmTint"),
      uTheme: gl.getUniformLocation(pGlass.program, "uTheme"),
      uTime: gl.getUniformLocation(pGlass.program, "uTime"),
    };

    // Single shared unit quad VAO reused across Pass 1, Pass 2a blit, and all glass rects
    const vao = gl.createVertexArray();
    const vbo = gl.createBuffer();
    if (!vao || !vbo) {
      this.fallbackReason = "buffer-init-error";
      return false;
    }
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
      gl.STATIC_DRAW,
    );
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.bindVertexArray(null);
    gl.bindBuffer(gl.ARRAY_BUFFER, null);
    this.vao = vao;
    this.vbo = vbo;

    // 1x1 transparent placeholder textures so all 4 samplers are immediately complete
    for (const key of ["caveLight", "frameLight", "caveDark", "frameDark"]) {
      this.textures[key] = this._createPlaceholderTexture();
    }

    // Create offscreen FBO texture (sized lazily on first resize)
    this.fbo = gl.createFramebuffer();
    this.fboTex = gl.createTexture();
    if (!this.fbo || !this.fboTex) {
      this.fallbackReason = "fbo-incomplete";
      return false;
    }
    gl.bindTexture(gl.TEXTURE_2D, this.fboTex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 4, 4, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);

    gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, this.fboTex, 0);
    const status = gl.checkFramebufferStatus(gl.FRAMEBUFFER);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.bindTexture(gl.TEXTURE_2D, null);
    if (status !== gl.FRAMEBUFFER_COMPLETE) {
      this.fallbackReason = "fbo-incomplete";
      return false;
    }

    gl.disable(gl.DEPTH_TEST);
    gl.disable(gl.CULL_FACE);
    return true;
  }

  _createPlaceholderTexture() {
    const gl = this.gl;
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA,
      1,
      1,
      0,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      new Uint8Array([0, 0, 0, 0]),
    );
    gl.bindTexture(gl.TEXTURE_2D, null);
    return tex;
  }

  _uploadTextureFromImage(slotIndex, key, img) {
    const gl = this.gl;
    if (!gl || this.destroyed || !this.active || !this.textures[key]) return;
    const w = img.naturalWidth || img.width || 0;
    const h = img.naturalHeight || img.height || 0;
    if (w < 2 || h < 2) return;

    try {
      gl.bindTexture(gl.TEXTURE_2D, this.textures[key]);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      gl.bindTexture(gl.TEXTURE_2D, null);
      this.texReady[slotIndex] = 1;
      this.texAspects[slotIndex] = w / h;
    } catch {
      // SecurityError on tainted cross-origin images: keep procedural reef gradient cleanly
    }
  }

  _findAssetSource(selectors, fallbackPath) {
    const doc = this.doc;
    if (doc) {
      for (const sel of selectors) {
        const el = doc.querySelector(sel);
        if (el) {
          if (el.complete && (el.naturalWidth || 0) > 1) {
            return { el, src: el.currentSrc || el.getAttribute("src") || fallbackPath };
          }
          const src = el.currentSrc || el.getAttribute("src");
          if (src) return { el, src };
        }
      }
    }
    return { el: null, src: fallbackPath };
  }

  _loadReefTextures() {
    const specs = [
      {
        idx: 0,
        key: "caveLight",
        selectors: [".ocean-canvas-cave.ocean-img-light", "#portalLayerCave .portal-art-light"],
        fallback: ASSET_FALLBACK_PATHS.caveLight,
      },
      {
        idx: 1,
        key: "frameLight",
        selectors: [".ocean-canvas-corals.ocean-img-light", "#portalLayerCorals .portal-art-light"],
        fallback: ASSET_FALLBACK_PATHS.frameLight,
      },
      {
        idx: 2,
        key: "caveDark",
        selectors: [".ocean-canvas-cave.ocean-img-dark", "#portalLayerCave .portal-art-dark"],
        fallback: ASSET_FALLBACK_PATHS.caveDark,
      },
      {
        idx: 3,
        key: "frameDark",
        selectors: [".ocean-canvas-corals.ocean-img-dark", "#portalLayerCorals .portal-art-dark"],
        fallback: ASSET_FALLBACK_PATHS.frameDark,
      },
    ];

    const ImageCtor = this.win?.Image || (typeof Image !== "undefined" ? Image : null);

    for (const spec of specs) {
      const found = this._findAssetSource(spec.selectors, spec.fallback);
      if (found.el && found.el.complete && (found.el.naturalWidth || 0) > 1) {
        this._uploadTextureFromImage(spec.idx, spec.key, found.el);
        continue;
      }
      // Hidden theme <img> tags can defer decoding on some browsers; attach a loader
      if (found.el) {
        const onDomLoad = () => this._uploadTextureFromImage(spec.idx, spec.key, found.el);
        found.el.addEventListener("load", onDomLoad, { once: true });
      }
      if (ImageCtor && found.src) {
        const loader = new ImageCtor();
        loader.decoding = "async";
        loader.onload = () => {
          if (!this.texReady[spec.idx]) {
            this._uploadTextureFromImage(spec.idx, spec.key, loader);
          }
        };
        loader.src = found.src;
        this.loadedImgs.push(loader);
      }
    }
  }

  _addListener(target, type, handler, opts) {
    if (!target || typeof target.addEventListener !== "function") return;
    target.addEventListener(type, handler, opts);
    this._boundListeners.push({ target, type, handler, opts });
  }

  _installListeners() {
    const win = this.win;
    const doc = this.doc;
    if (!win || !doc) return;

    this._addListener(win, "resize", () => {
      this.styleCacheGen++;
      this._resizeIfNeeded(false);
      this.elementsDirty = true;
    }, { passive: true });

    this._addListener(win, "scroll", () => {
      this.scrollY = win.scrollY || doc.documentElement?.scrollTop || 0;
    }, { passive: true, capture: true });

    this._addListener(doc, "visibilitychange", () => {
      this._updatePauseState();
    });

    if (this.canvas) {
      this._addListener(this.canvas, "webglcontextlost", (ev) => {
        if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
        this._stopRaf();
        this.active = false;
        this.mode = "css-fallback";
        this.fallbackReason = "context-lost";
        this.paused = true;
        this.rectCount = 0;
        this.doc?.documentElement?.classList?.remove("lg-webgl-active");
        this.doc?.documentElement?.classList?.add("lg-webgl-paused");
      });

      this._addListener(this.canvas, "webglcontextrestored", () => {
        if (this.destroyed) return;
        const support = evaluateWebGL2Support({ window: this.win, document: this.doc, probeContext: false });
        if (!support.enabled) {
          this._enterFallback(support.reason);
          return;
        }
        this.texReady = [0, 0, 0, 0];
        if (this._initGLResources()) {
          this.active = true;
          this.mode = "webgl2";
          this.fallbackReason = null;
          this.shadersCompiled = true;
          this.doc?.documentElement?.classList?.add("lg-webgl-active");
          this._loadReefTextures();
          this._resizeIfNeeded(true);
          this.elementsDirty = true;
          this._updatePauseState();
        } else {
          this._enterFallback("shader-compile-error");
        }
      });
    }

    if (typeof win.MutationObserver === "function" && doc.body) {
      this._mutationObserver = new win.MutationObserver((mutations) => {
        let shouldRescan = false;
        let checkThemeOrVis = false;
        for (const m of mutations) {
          if (m.type === "childList") {
            shouldRescan = true;
          } else if (m.type === "attributes") {
            if (m.attributeName === "data-theme") {
              checkThemeOrVis = true;
            } else if (m.attributeName === "class" || m.attributeName === "style") {
              const t = m.target;
              if (t && (t.id === "workspaceShell" || t.id === "gardenScreen")) {
                checkThemeOrVis = true;
              }
              shouldRescan = true;
            } else if (m.attributeName === "data-liquid-glass") {
              shouldRescan = true;
            }
          }
        }
        if (shouldRescan) {
          this.elementsDirty = true;
          this.styleCacheGen++;
        }
        if (checkThemeOrVis) {
          const nextTheme = doc.documentElement?.dataset?.theme === "dark" ? "dark" : "light";
          this.setTheme(nextTheme);
          this._updatePauseState();
        }
      });

      this._mutationObserver.observe(doc.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
      });
      this._mutationObserver.observe(doc.body, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["class", "data-liquid-glass", "hidden"],
      });
    }
  }

  _installReducedMotionListener() {
    if (this._reducedMotionMq || !this.win || typeof this.win.matchMedia !== "function") return;
    try {
      const mq = this.win.matchMedia("(prefers-reduced-motion: reduce)");
      this._reducedMotionMq = mq;
      const onChange = (ev) => {
        if (this.destroyed) return;
        if (ev.matches) {
          this._stopRaf();
          this._enterFallback("reduced-motion");
        } else if (!this.active && this.fallbackReason === "reduced-motion") {
          this.fallbackReason = null;
          if (this.gl && this.shadersCompiled) {
            this.active = true;
            this.mode = "webgl2";
            this.doc?.documentElement?.classList?.add("lg-webgl-active");
            this._resizeIfNeeded(true);
            this.elementsDirty = true;
            this._updatePauseState();
          } else {
            this.init();
          }
        }
      };
      if (typeof mq.addEventListener === "function") {
        mq.addEventListener("change", onChange);
        this._boundListeners.push({ target: mq, type: "change", handler: onChange, opts: undefined });
      }
    } catch {
      // Ignore matchMedia listener errors
    }
  }

  _enterFallback(reason) {
    this._stopRaf();
    this.active = false;
    this.mode = "css-fallback";
    this.fallbackReason = reason || "no-webgl2";
    this.paused = true;
    this.rectCount = 0;
    const root = this.doc?.documentElement;
    if (root?.classList) {
      root.classList.remove("lg-webgl-active");
      root.classList.add("lg-webgl-paused");
    }
    this._clearTransparent();
  }

  _clearTransparent() {
    const gl = this.gl;
    if (!gl) return;
    try {
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, this.canvas?.width || 1, this.canvas?.height || 1);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
    } catch {
      // Ignore during lost context
    }
  }

  _isWorkspaceVisible() {
    const doc = this.doc;
    if (!doc) return false;
    const ws = doc.getElementById("workspaceShell");
    const cover = doc.getElementById("gardenScreen");
    if (ws && ws.classList.contains("hidden")) return false;
    if (cover && !cover.classList.contains("hidden")) return false;
    return true;
  }

  _updatePauseState() {
    if (!this.active || this.destroyed) {
      this.paused = true;
      this._stopRaf();
      this.doc?.documentElement?.classList?.add("lg-webgl-paused");
      return;
    }
    const shouldPause =
      this.manualPaused ||
      Boolean(this.doc?.hidden) ||
      !this._isWorkspaceVisible();

    if (shouldPause) {
      this.paused = true;
      this._stopRaf();
      this.doc?.documentElement?.classList?.add("lg-webgl-paused");
      this._clearTransparent();
    } else {
      const wasPaused = this.paused;
      this.paused = false;
      this.doc?.documentElement?.classList?.remove("lg-webgl-paused");
      if (wasPaused) {
        this._resizeIfNeeded(false);
        this.elementsDirty = true;
        const now = typeof performance !== "undefined" ? performance.now() : Date.now();
        this.renderFrame(now);
      }
      this._scheduleNextFrame();
    }
  }

  _scheduleNextFrame(delayMs = 0) {
    if (this.rafId !== null || this.rafTimerId !== null || this.paused || !this.active || this.destroyed) return;
    const raf = this.win?.requestAnimationFrame;
    if (typeof raf !== "function") return;
    if (delayMs > 0 && typeof this.win?.setTimeout === "function") {
      this.rafTimerId = this.win.setTimeout(() => {
        this.rafTimerId = null;
        if (this.paused || !this.active || this.destroyed || this.rafId !== null) return;
        this.rafId = raf(this._onFrame);
      }, delayMs);
      return;
    }
    this.rafId = raf(this._onFrame);
  }

  _stopRaf() {
    if (this.rafTimerId !== null) {
      const ct = this.win?.clearTimeout;
      if (typeof ct === "function") ct(this.rafTimerId);
      this.rafTimerId = null;
    }
    if (this.rafId !== null) {
      const caf = this.win?.cancelAnimationFrame;
      if (typeof caf === "function") caf(this.rafId);
      this.rafId = null;
    }
  }

  _onFrame(nowMs) {
    this.rafId = null;
    if (this.paused || !this.active || this.destroyed) return;
    const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
    this.renderFrame(nowMs);
    const costMs = (typeof performance !== "undefined" ? performance.now() : Date.now()) - t0;
    this.avgFrameMs = this.avgFrameMs * 0.7 + costMs * 0.3;
    // Full 60fps on hardware GPUs (mobile Safari / desktop); yield between idle frames on slow software renderers
    const delayMs = this.avgFrameMs > 38 ? Math.min(220, Math.round(this.avgFrameMs * 2)) : 0;
    this._scheduleNextFrame(delayMs);
  }

  _resizeIfNeeded(force = false) {
    const gl = this.gl;
    const win = this.win;
    const canvas = this.canvas;
    if (!gl || !win || !canvas) return;

    const dpr = Math.min(Math.max(win.devicePixelRatio || 1, 1), this.maxDpr);
    const cssW = Math.max(1, Math.round(win.innerWidth || this.doc?.documentElement?.clientWidth || 1));
    const cssH = Math.max(1, Math.round(win.innerHeight || this.doc?.documentElement?.clientHeight || 1));
    const backW = Math.max(1, Math.round(cssW * dpr));
    const backH = Math.max(1, Math.round(cssH * dpr));

    if (!force && cssW === this.viewW && cssH === this.viewH && backW === canvas.width && backH === canvas.height && dpr === this.dpr) {
      return;
    }

    this.dpr = dpr;
    this.viewW = cssW;
    this.viewH = cssH;
    canvas.width = backW;
    canvas.height = backH;

    // Slightly downscale offscreen backdrop FBO on high-DPR mobile Safari for smooth 60fps fill rate
    const fboScale = dpr > 1.5 ? 0.78 : 1.0;
    const nextFboW = Math.max(2, Math.round(backW * fboScale));
    const nextFboH = Math.max(2, Math.round(backH * fboScale));
    if (force || nextFboW !== this.fboW || nextFboH !== this.fboH) {
      this.fboW = nextFboW;
      this.fboH = nextFboH;
      gl.bindTexture(gl.TEXTURE_2D, this.fboTex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, nextFboW, nextFboH, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.bindTexture(gl.TEXTURE_2D, null);
    }
  }

  _scanElements() {
    this.elementsDirty = false;
    if (!this.doc) {
      this.trackedElements = [];
      return;
    }
    const list = Array.from(this.doc.querySelectorAll("[data-liquid-glass]"));
    list.sort((a, b) => computeLayerTier(a) - computeLayerTier(b));
    this.trackedElements = list;
  }

  _collectVisibleRects(dtSec) {
    if (this.elementsDirty) {
      this._scanElements();
    }
    const win = this.win;
    const doc = this.doc;
    if (!win || !doc || !this.trackedElements.length) return [];

    const vw = this.viewW;
    const vh = this.viewH;
    const visible = [];
    const body = doc.body;
    const smoothK = 1 - Math.exp(-Math.min(Math.max(dtSec, 0.008), 0.1) * 14);

    for (let i = 0; i < this.trackedElements.length; i++) {
      const el = this.trackedElements[i];
      if (!el.isConnected || el.hidden || el.classList.contains("hidden")) continue;
      if (el.closest(".hidden")) continue;

      const rect = el.getBoundingClientRect();
      if (rect.width < 2 || rect.height < 2) continue;

      const rawVariant = (el.getAttribute("data-liquid-glass") || "card").trim().toLowerCase();
      const variant = VARIANT_MAP[rawVariant] ?? 0;
      const isChip = el.classList.contains("glass-action-chip");
      const shadowPad = variant === 3 ? 64 : isChip ? 26 : variant === 1 ? 40 : 46;

      if (
        rect.right + shadowPad < 0 ||
        rect.left - shadowPad > vw ||
        rect.bottom + shadowPad < 0 ||
        rect.top - shadowPad > vh
      ) {
        continue;
      }

      const style = win.getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse") {
        continue;
      }
      let effOpacity = parseFloat(style.opacity);
      if (!Number.isFinite(effOpacity)) effOpacity = 1;
      if (effOpacity <= 0.01) continue;

      // Ancestor opacity + overflow clip bounds (starting from parent so self overflow:hidden never clips own shadow)
      let clipMinX = 0;
      let clipMinY = 0;
      let clipMaxX = vw;
      let clipMaxY = vh;
      let anc = el.parentElement;
      while (anc && anc !== body) {
        const aStyle = win.getComputedStyle(anc);
        if (aStyle.visibility === "hidden" || aStyle.display === "none") {
          effOpacity = 0;
          break;
        }
        const aOp = parseFloat(aStyle.opacity);
        if (Number.isFinite(aOp) && aOp < 0.999) {
          effOpacity *= aOp;
          if (effOpacity <= 0.01) break;
        }
        const ovX = aStyle.overflowX;
        const ovY = aStyle.overflowY;
        if (
          ovX === "hidden" || ovX === "clip" || ovX === "scroll" || ovX === "auto" ||
          ovY === "hidden" || ovY === "clip" || ovY === "scroll" || ovY === "auto"
        ) {
          const ar = anc.getBoundingClientRect();
          if (ovX !== "visible") {
            clipMinX = Math.max(clipMinX, ar.left);
            clipMaxX = Math.min(clipMaxX, ar.right);
          }
          if (ovY !== "visible") {
            clipMinY = Math.max(clipMinY, ar.top);
            clipMaxY = Math.min(clipMaxY, ar.bottom);
          }
        }
        anc = anc.parentElement;
      }

      if (effOpacity <= 0.01 || clipMinX >= clipMaxX || clipMinY >= clipMaxY) continue;

      let cached = this.styleCache.get(el);
      if (
        !cached ||
        cached.gen !== this.styleCacheGen ||
        Math.abs(cached.w - rect.width) > 0.5 ||
        Math.abs(cached.h - rect.height) > 0.5
      ) {
        cached = {
          gen: this.styleCacheGen,
          w: rect.width,
          h: rect.height,
          radii: computeCornerRadii(style, rect.width, rect.height),
        };
        this.styleCache.set(el, cached);
      }

      let targetHover = 0;
      try {
        if (el.matches(":hover")) targetHover = 1;
        else if (el.classList.contains("composer-pill") && el.matches(":focus-within")) targetHover = 0.85;
        else if (el.id === "btnWorkspaceMenu" && el.getAttribute("aria-expanded") === "true") targetHover = 0.9;
      } catch {
        // Ignore selector errors
      }
      const prevHover = this.hoverMap.get(el) || 0;
      const hover = prevHover + (targetHover - prevHover) * smoothK;
      this.hoverMap.set(el, hover < 0.002 ? 0 : hover);

      let warmTint = 0;
      if (el.classList.contains("is-risk")) {
        warmTint = 0.92;
      } else if (el.classList.contains("send-circle-btn") || el.id === "btnSignOut") {
        warmTint = hover * 0.42;
      } else if (isChip) {
        warmTint = hover * 0.30;
      }

      visible.push({
        cx: rect.left + rect.width * 0.5,
        cy: rect.top + rect.height * 0.5,
        hw: rect.width * 0.5,
        hh: rect.height * 0.5,
        shadowPad,
        radii: cached.radii,
        clipMinX,
        clipMinY,
        clipMaxX,
        clipMaxY,
        variant,
        opacity: effOpacity,
        hover,
        warmTint,
      });
    }

    return visible;
  }

  renderFrame(nowMs = 0) {
    const gl = this.gl;
    if (!gl || !this.active || this.paused || this.destroyed) return;

    this._resizeIfNeeded(false);
    const dtSec = this.lastRenderMs > 0 ? (nowMs - this.lastRenderMs) / 1000 : 0.016;
    this.lastRenderMs = nowMs;
    const elapsedSec = Math.max(0, (nowMs - this.startTimeMs) / 1000);

    // Sync scroll offset & theme cleanly
    this.scrollY = this.win?.scrollY || this.doc?.documentElement?.scrollTop || 0;
    const normScroll = this.scrollY / Math.max(this.viewH, 1);

    // Snap immediately if theme transitioned under the Ocean Wave curtain
    this.themeCurrent = this.themeTarget;

    // Single DOM read pass before GPU commands (zero layout thrashing)
    const rects = this._collectVisibleRects(dtSec);
    this.rectCount = rects.length;

    gl.bindVertexArray(this.vao);

    // --- PASS 1: Render live Abyssal / Sunlit Coral Reef into offscreen FBO -> uBackdrop ---
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo);
    gl.viewport(0, 0, this.fboW, this.fboH);
    gl.disable(gl.BLEND);
    gl.useProgram(this.backdropProg);

    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.textures.caveLight);
    gl.uniform1i(this.backdropLoc.uCaveLight, 0);

    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.textures.frameLight);
    gl.uniform1i(this.backdropLoc.uFrameLight, 1);

    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, this.textures.caveDark);
    gl.uniform1i(this.backdropLoc.uCaveDark, 2);

    gl.activeTexture(gl.TEXTURE3);
    gl.bindTexture(gl.TEXTURE_2D, this.textures.frameDark);
    gl.uniform1i(this.backdropLoc.uFrameDark, 3);

    gl.uniform4f(
      this.backdropLoc.uTexReady,
      this.texReady[0],
      this.texReady[1],
      this.texReady[2],
      this.texReady[3],
    );
    gl.uniform4f(
      this.backdropLoc.uTexAspects,
      this.texAspects[0],
      this.texAspects[1],
      this.texAspects[2],
      this.texAspects[3],
    );
    gl.uniform2f(this.backdropLoc.uResolution, this.viewW, this.viewH);
    gl.uniform1f(this.backdropLoc.uTime, elapsedSec);
    gl.uniform1f(this.backdropLoc.uTheme, this.themeCurrent);
    const damp = 1.0 - Math.exp(-Math.min(Math.max(dtSec, 0.001), 0.1) * 4.2);
    this.vortexSpeedCurrent += (this.vortexSpeedTarget - this.vortexSpeedCurrent) * damp;
    this.vortexEnergyCurrent += (this.vortexEnergyTarget - this.vortexEnergyCurrent) * damp;
    this.coreContractCurrent += (this.coreContractTarget - this.coreContractCurrent) * damp;
    if (this.vortexPulseBoost > 0.001) {
      this.vortexPulseBoost *= Math.exp(-Math.min(Math.max(dtSec, 0.001), 0.1) * 1.45);
    } else {
      this.vortexPulseBoost = 0;
    }
    const effEnergy = Math.min(1.0, Math.max(0.0, this.vortexEnergyCurrent + this.vortexPulseBoost));
    const effContract = Math.min(1.0, Math.max(0.0, this.coreContractCurrent + this.vortexPulseBoost * 0.72));
    gl.uniform1f(this.backdropLoc.uScrollY, normScroll);
    if (this.backdropLoc.uVortexSpeed) {
      gl.uniform1f(this.backdropLoc.uVortexSpeed, this.vortexSpeedCurrent + this.vortexPulseBoost * 0.85);
    }
    if (this.backdropLoc.uVortexEnergy) {
      gl.uniform1f(this.backdropLoc.uVortexEnergy, effEnergy);
    }
    if (this.backdropLoc.uCoreContract) {
      gl.uniform1f(this.backdropLoc.uCoreContract, effContract);
    }
    if (this.backdropLoc.uActiveNodes) {
      gl.uniform1f(this.backdropLoc.uActiveNodes, this.activeNodeCount);
    }
    if (this.backdropLoc.uIndexNodes) {
      gl.uniform1f(this.backdropLoc.uIndexNodes, this.indexNodeCount);
    }

    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

    // --- PASS 2a: Screen blit of crisp living consciousness vortex ---
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.disable(gl.BLEND);
    gl.useProgram(this.blitProg);

    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.fboTex);
    gl.uniform1i(this.blitLoc.uBackdrop, 0);
    gl.uniform2f(this.blitLoc.uResolution, this.viewW, this.viewH);
    gl.uniform1f(this.blitLoc.uTheme, this.themeCurrent);

    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

    // --- PASS 2b: Physical Snell's law optical refraction quads for each visible element ---
    if (rects.length > 0) {
      gl.enable(gl.BLEND);
      gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.useProgram(this.glassProg);

      gl.uniform1i(this.glassLoc.uBackdrop, 0);
      gl.uniform2f(this.glassLoc.uResolution, this.viewW, this.viewH);
      gl.uniform1f(this.glassLoc.uTheme, this.themeCurrent);
      gl.uniform1f(this.glassLoc.uTime, elapsedSec);

      for (let i = 0; i < rects.length; i++) {
        const r = rects[i];
        gl.uniform4f(this.glassLoc.uRect, r.cx, r.cy, r.hw, r.hh);
        gl.uniform1f(this.glassLoc.uShadowPad, r.shadowPad);
        gl.uniform4f(this.glassLoc.uRadii, r.radii[0], r.radii[1], r.radii[2], r.radii[3]);
        gl.uniform4f(this.glassLoc.uClipRect, r.clipMinX, r.clipMinY, r.clipMaxX, r.clipMaxY);
        gl.uniform1f(this.glassLoc.uVariant, r.variant);
        gl.uniform1f(this.glassLoc.uOpacity, r.opacity);
        gl.uniform1f(this.glassLoc.uHover, r.hover);
        gl.uniform1f(this.glassLoc.uWarmTint, r.warmTint);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
      gl.disable(gl.BLEND);
    }

    gl.bindVertexArray(null);
  }

  setVortexState(next = {}) {
    if (!next || typeof next !== "object") return;
    if (typeof next.mode === "string") {
      const m = next.mode.toLowerCase();
      if (m === "task" || m === "task_positive") {
        this.vortexSpeedTarget = 1.05;
        this.vortexEnergyTarget = 0.38;
        this.coreContractTarget = 0.44;
      } else if (m === "sleep" || m === "synthetic_sleep") {
        this.vortexSpeedTarget = 0.18;
        this.vortexEnergyTarget = 0.06;
        this.coreContractTarget = 0.04;
      } else {
        this.vortexSpeedTarget = 0.32;
        this.vortexEnergyTarget = 0.11;
        this.coreContractTarget = 0.09;
      }
    }
    if (Number.isFinite(Number(next.energy))) {
      this.vortexEnergyTarget = Math.min(1.0, Math.max(0.0, Number(next.energy)));
    }
    if (Number.isFinite(Number(next.contract))) {
      this.coreContractTarget = Math.min(1.0, Math.max(0.0, Number(next.contract)));
    }
    if (Number.isFinite(Number(next.activeNodes))) {
      this.activeNodeCount = Math.min(6, Math.max(1, Math.round(Number(next.activeNodes))));
    }
    if (Number.isFinite(Number(next.indexNodes))) {
      this.indexNodeCount = Math.min(6, Math.max(0, Math.round(Number(next.indexNodes))));
    }
    if (next.pulse) {
      this.vortexPulseBoost = Math.min(1.0, Math.max(this.vortexPulseBoost, Number(next.pulse) || 0.78));
    }
  }

  setTheme(theme) {
    const isDark = theme === "dark" || (theme !== "light" && this.doc?.documentElement?.dataset?.theme !== "light");
    this.themeTarget = isDark ? 1 : 0;
    this.themeCurrent = this.themeTarget;
    if (this.active && !this.paused) {
      const now = typeof performance !== "undefined" ? performance.now() : Date.now();
      this.renderFrame(now);
    }
  }

  pause() {
    this.manualPaused = true;
    this._updatePauseState();
  }

  resume() {
    this.manualPaused = false;
    this.elementsDirty = true;
    this.styleCacheGen++;
    this._updatePauseState();
  }

  forceSync() {
    this.elementsDirty = true;
    this.styleCacheGen++;
    this._updatePauseState();
    if (this.active && !this.paused) {
      this._resizeIfNeeded(false);
      const now = typeof performance !== "undefined" ? performance.now() : Date.now();
      this.renderFrame(now);
    }
    return this.rectCount;
  }

  getSnapshot() {
    return {
      active: this.active,
      mode: this.mode,
      rectCount: this.rectCount,
      dpr: this.dpr,
      paused: this.paused,
      shadersCompiled: this.shadersCompiled,
      fallbackReason: this.fallbackReason,
      activeNodeCount: this.activeNodeCount,
      indexNodeCount: this.indexNodeCount,
    };
  }

  createPublicHandle() {
    const self = this;
    const handle = {
      setTheme: (theme) => self.setTheme(theme),
      setVortexState: (next) => self.setVortexState(next),
      forceSync: () => self.forceSync(),
      pause: () => self.pause(),
      resume: () => self.resume(),
      destroy: () => self.destroy(),
      getSnapshot: () => self.getSnapshot(),
    };
    Object.defineProperties(handle, {
      active: { enumerable: true, get: () => self.active },
      mode: { enumerable: true, get: () => self.mode },
      rectCount: { enumerable: true, get: () => self.rectCount },
      dpr: { enumerable: true, get: () => self.dpr },
      paused: { enumerable: true, get: () => self.paused },
      shadersCompiled: { enumerable: true, get: () => self.shadersCompiled },
      fallbackReason: { enumerable: true, get: () => self.fallbackReason },
    });
    return handle;
  }

  _disposeGLResources() {
    const gl = this.gl;
    if (!gl) return;
    try {
      if (this.backdropProg) gl.deleteProgram(this.backdropProg);
      if (this.blitProg) gl.deleteProgram(this.blitProg);
      if (this.glassProg) gl.deleteProgram(this.glassProg);
      if (this.vao) gl.deleteVertexArray(this.vao);
      if (this.vbo) gl.deleteBuffer(this.vbo);
      if (this.fbo) gl.deleteFramebuffer(this.fbo);
      if (this.fboTex) gl.deleteTexture(this.fboTex);
      for (const key of Object.keys(this.textures)) {
        if (this.textures[key]) gl.deleteTexture(this.textures[key]);
        this.textures[key] = null;
      }
    } catch {
      // Ignore WebGL cleanup errors on lost contexts
    }
    this.backdropProg = null;
    this.blitProg = null;
    this.glassProg = null;
    this.vao = null;
    this.vbo = null;
    this.fbo = null;
    this.fboTex = null;
  }

  destroy() {
    this.destroyed = true;
    this._stopRaf();
    if (this._mutationObserver) {
      this._mutationObserver.disconnect();
      this._mutationObserver = null;
    }
    for (const { target, type, handler, opts } of this._boundListeners) {
      try {
        target.removeEventListener(type, handler, opts);
      } catch {
        // ignore
      }
    }
    this._boundListeners = [];
    this.loadedImgs = [];
    this._disposeGLResources();
    this.active = false;
    this.paused = true;
    this.mode = "css-fallback";
    this.doc?.documentElement?.classList?.remove("lg-webgl-active", "lg-webgl-paused");
    if (this.canvas && this.canvas.parentNode) {
      this.canvas.parentNode.removeChild(this.canvas);
    }
    this.canvas = null;
    this.gl = null;
  }
}

let activeInstance = null;

/**
 * Boot the shared WebGL2 Liquid Glass compositor and expose `window.__secdogieGlass`.
 * Safe in headless/Node/non-WebGL2 environments — always falls back gracefully without throwing.
 */
export function initLiquidGlassCompositor(options = {}) {
  const isDefaultEnv = !options.window && !options.document;
  if (isDefaultEnv && activeInstance && !activeInstance.destroyed) {
    activeInstance.forceSync();
    return activeInstance.createPublicHandle();
  }

  const compositor = new LiquidGlassCompositor(options);
  try {
    compositor.init();
  } catch {
    compositor._enterFallback("init-error");
  }

  const handle = compositor.createPublicHandle();
  const win = compositor.win;
  if (win) {
    try {
      win.__secdogieGlass = handle;
    } catch {
      // Ignore read-only mock window
    }
  }
  if (isDefaultEnv) {
    activeInstance = compositor;
  }
  return handle;
}
