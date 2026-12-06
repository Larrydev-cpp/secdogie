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
uniform float uTheme;        // 0.0 = sunlit light reef, 1.0 = abyssal dark reef
uniform float uScrollY;      // normalized subtle scroll offset

vec3 adjustSat(vec3 c, float sat) {
  float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
  return mix(vec3(luma), c, sat);
}

// Aspect-preserving cover UV with gentle portrait adaptation so branching
// corals frame narrow mobile screens naturally instead of cropping completely.
vec2 reefCoverUv(vec2 uv, float viewAspect, float texAspect, float zoom, vec2 drift, float portraitSoft) {
  float effAspect = mix(viewAspect, max(viewAspect, texAspect * 0.62), portraitSoft);
  vec2 centered = uv - 0.5;
  if (effAspect > texAspect) {
    centered.y *= texAspect / effAspect;
  } else {
    centered.x *= effAspect / texAspect;
  }
  centered /= zoom;
  centered += drift;
  return centered + 0.5;
}

// Smooth bilinear sample from premultiplied RGBA texture with safe edge fade
vec4 sampleLayerPremul(sampler2D tex, vec2 uv) {
  vec2 inside = step(vec2(0.0), uv) * step(uv, vec2(1.0));
  float mask = inside.x * inside.y;
  vec2 clamped = clamp(uv, vec2(0.001), vec2(0.999));
  return texture(tex, clamped) * mask;
}

vec3 overGraded(vec3 base, vec4 premul, float opacity, float sat, float bright) {
  float a = clamp(premul.a * opacity, 0.0, 1.0);
  if (a < 0.001) return base;
  vec3 straight = premul.rgb / max(premul.a, 0.004);
  straight = clamp(adjustSat(straight, sat) * bright, 0.0, 1.0);
  return mix(base, straight, a);
}

// Lightweight dual-octave aquatic caustic ridge interference
float causticField(vec2 p, float t) {
  vec2 p1 = p * 3.1 + vec2(t * 0.14, -t * 0.09);
  vec2 p2 = vec2(p.x * 2.4 - p.y * 2.1, p.x * 1.9 + p.y * 2.6) + vec2(-t * 0.11, t * 0.13);
  float w1 = sin(p1.x + sin(p1.y * 1.3 + t * 0.28) * 1.15);
  float w2 = cos(p1.y * 1.15 - cos(p1.x * 0.95 - t * 0.22) * 1.05);
  float w3 = sin(p2.x * 1.2 + cos(p2.y * 1.1 + t * 0.24) * 1.2);
  float w4 = cos(p2.y * 1.35 + sin(p2.x * 1.05 - t * 0.19) * 1.1);
  float ridgeA = 1.0 - abs(w1 + w2) * 0.5;
  float ridgeB = 1.0 - abs(w3 + w4) * 0.5;
  float c = pow(clamp(ridgeA, 0.0, 1.0), 3.4) * 0.62 + pow(clamp(ridgeB, 0.0, 1.0), 3.8) * 0.52;
  return clamp(c, 0.0, 1.35);
}

// Crisp-edged soft bokeh circle in aspect-corrected space
float bokehOrb(vec2 aspectUv, vec2 center, float radius, float softness) {
  float d = length(aspectUv - center);
  float core = 1.0 - smoothstep(radius * (1.0 - softness), radius, d);
  float rim = smoothstep(radius * 0.45, radius * 0.88, d) * core;
  return core * 0.72 + rim * 0.45;
}

vec3 renderLightReef(vec2 uv, vec2 aspectUv, float viewAspect, float t, float scrollOff) {
  // 1. Vibrant sunlit shallow-sea aquamarine-turquoise lagoon aperture (rich contrast for crisp light-mode refraction)
  vec2 sunCenter = vec2(0.50 + sin(t * 0.09) * 0.025, 0.72 - scrollOff * 0.08);
  float sunDist = length((uv - sunCenter) * vec2(1.06, 0.90));
  vec3 zenith = vec3(0.58, 0.89, 0.88);
  vec3 aquaMid = vec3(0.28, 0.71, 0.77);
  vec3 aquaDeep = vec3(0.13, 0.48, 0.58);
  vec3 col = mix(zenith, aquaMid, smoothstep(0.0, 0.48, sunDist));
  col = mix(col, aquaDeep, smoothstep(0.38, 1.02, sunDist));

  // Warm shallow coral & golden sand bounce glows inside open water
  float warmL = exp(-dot(uv - vec2(0.18, 0.24), uv - vec2(0.18, 0.24)) * 4.5);
  float warmR = exp(-dot(uv - vec2(0.84, 0.74), uv - vec2(0.84, 0.74)) * 4.2);
  float warmMid = exp(-dot(uv - vec2(0.36, 0.56), uv - vec2(0.36, 0.56)) * 6.5);
  col = mix(col, vec3(0.92, 0.54, 0.43), warmL * 0.28);
  col = mix(col, vec3(0.96, 0.68, 0.48), warmR * 0.24);
  col += vec3(0.14, 0.22, 0.18) * warmMid * 0.28;

  // Sculpted caustic interference filaments & deeper turquoise wave troughs across the open lagoon
  float caustBack = causticField(aspectUv * 1.25 + vec2(0.0, scrollOff * 0.55), t);
  float caustSub = causticField(aspectUv * 2.15 + vec2(1.9, -scrollOff * 0.35), t * 0.82 + 2.3);
  float waveTrough = sin(aspectUv.x * 6.8 - aspectUv.y * 3.4 + t * 0.22) * cos(aspectUv.y * 5.2 + aspectUv.x * 2.4 - t * 0.16);
  col = mix(col, vec3(0.08, 0.38, 0.49), max(waveTrough, 0.0) * 0.28);
  col = mix(col, vec3(0.96, 0.995, 0.94), clamp(caustBack * 0.42 + caustSub * 0.18, 0.0, 0.56) * smoothstep(0.98, 0.06, sunDist));

  // 2. Limestone Reef Cavern Aperture (portal-cave-light.webp)
  float portraitFactor = clamp((1.0 - viewAspect) * 1.25, 0.0, 1.0);
  vec2 caveDrift = vec2(sin(t * 0.075) * 0.014, cos(t * 0.062) * 0.011 + scrollOff * 0.032);
  if (uTexReady.x > 0.5) {
    vec2 caveUv = reefCoverUv(uv, viewAspect, uTexAspects.x, 1.05 + sin(t * 0.05) * 0.015, caveDrift, portraitFactor * 0.18);
    vec4 caveTex = sampleLayerPremul(uCaveLight, caveUv);
    col = overGraded(col, caveTex, 0.92, 1.30, 0.93);
  }

  // 3. Macro Branching Coral Reef Frame (portal-frame-light.webp)
  vec2 coralDrift = vec2(-sin(t * 0.088 + 0.7) * 0.016, -cos(t * 0.071 + 0.4) * 0.012 + scrollOff * 0.062);
  if (uTexReady.y > 0.5) {
    float frameZoom = mix(1.03, 0.96, portraitFactor) + cos(t * 0.055) * 0.014;
    vec2 frameUv = reefCoverUv(uv, viewAspect, uTexAspects.y, frameZoom, coralDrift, portraitFactor * 0.28);
    vec4 frameTex = sampleLayerPremul(uFrameLight, frameUv);
    col = overGraded(col, frameTex, 0.90, 1.34, 0.95);

    // On narrow mobile screens, let upper-left & lower-right coral fronds frame margins softly
    if (portraitFactor > 0.15) {
      vec2 sideUvL = reefCoverUv(uv + vec2(0.18, -0.02), viewAspect, uTexAspects.y, 1.08, coralDrift * 1.15, 0.0);
      vec2 sideUvR = reefCoverUv(uv - vec2(0.18, 0.04), viewAspect, uTexAspects.y, 1.08, -coralDrift * 0.9, 0.0);
      float edgeL = smoothstep(0.46, 0.02, uv.x);
      float edgeR = smoothstep(0.54, 0.98, uv.x);
      col = overGraded(col, sampleLayerPremul(uFrameLight, sideUvL), 0.58 * portraitFactor * edgeL, 1.32, 0.94);
      col = overGraded(col, sampleLayerPremul(uFrameLight, sideUvR), 0.58 * portraitFactor * edgeR, 1.32, 0.94);
    }
  }

  // 4. Diagonal Volumetric Tyndall Sunbeams (soft roll-off so highlights never clip flat white)
  float beamCoord = uv.x * 1.12 + (1.0 - uv.y) * 0.48;
  float beamFade = smoothstep(0.02, 0.88, uv.y) * 0.86 + 0.14;
  float b1 = exp(-pow((beamCoord - (0.30 + sin(t * 0.11) * 0.025)) * 7.6, 2.0));
  float b2 = exp(-pow((beamCoord - (0.58 + cos(t * 0.09) * 0.030)) * 6.2, 2.0));
  float b3 = exp(-pow((beamCoord - (0.86 + sin(t * 0.13 + 1.4) * 0.024)) * 8.0, 2.0));
  float b4 = exp(-pow((beamCoord - (1.12 + cos(t * 0.08 + 2.1) * 0.020)) * 8.6, 2.0));
  float beams = (b1 * 0.24 + b2 * 0.30 + b3 * 0.22 + b4 * 0.15) * beamFade;
  col = mix(col, vec3(1.0, 0.985, 0.91), clamp(beams, 0.0, 0.34));

  // Crisp shimmering foreground aquatic caustic filaments across sunlit water (vivid Snell refraction cues)
  float caustFore = causticField(aspectUv * 1.95 + vec2(1.4, scrollOff * 0.9), t * 1.15);
  float caustFine = causticField(aspectUv * 3.15 + vec2(-0.8, scrollOff * 1.15), t * 0.88 + 1.7);
  col = mix(col, vec3(0.06, 0.34, 0.45), clamp((1.0 - caustFore) * 0.065 * smoothstep(0.95, 0.08, sunDist), 0.0, 0.09));
  col = mix(col, vec3(0.985, 1.0, 0.95), clamp((caustFore * 0.26 + caustFine * 0.14) * (0.42 + 0.58 * uv.y), 0.0, 0.36));

  // Delicate sunlit floating pearls & soft warm-coral bokeh orbs for glistening edge lensing
  float spanX = max(viewAspect, 0.52);
  float orbs = 0.0;
  orbs += bokehOrb(aspectUv, vec2(0.18 * spanX, fract(0.24 + t * 0.008 + scrollOff * 0.12)), 0.026, 0.50) * 0.30;
  orbs += bokehOrb(aspectUv, vec2(0.79 * spanX, fract(0.68 + t * 0.006 + scrollOff * 0.09)), 0.034, 0.54) * 0.26;
  orbs += bokehOrb(aspectUv, vec2(0.46 * spanX, fract(0.82 + t * 0.009 + scrollOff * 0.15)), 0.020, 0.44) * 0.30;
  orbs += bokehOrb(aspectUv, vec2(0.64 * spanX, fract(0.42 + t * 0.007 + scrollOff * 0.11)), 0.028, 0.50) * 0.28;
  orbs += bokehOrb(aspectUv, vec2(0.29 * spanX, fract(0.58 + t * 0.010 + scrollOff * 0.13)), 0.019, 0.44) * 0.30;
  orbs += bokehOrb(aspectUv, vec2(0.86 * spanX, fract(0.28 + t * 0.008 + scrollOff * 0.10)), 0.022, 0.48) * 0.28;
  col = mix(col, vec3(1.0, 0.99, 0.94), clamp(orbs, 0.0, 0.42));

  float coralBokeh = bokehOrb(aspectUv, vec2(0.24 * spanX, fract(0.48 + t * 0.006)), 0.032, 0.55) * 0.22
                   + bokehOrb(aspectUv, vec2(0.74 * spanX, fract(0.56 + t * 0.005)), 0.036, 0.56) * 0.20;
  col = mix(col, vec3(0.95, 0.56, 0.46), clamp(coralBokeh, 0.0, 0.30));

  return clamp(col, 0.0, 1.0);
}

vec3 renderDarkReef(vec2 uv, vec2 aspectUv, float viewAspect, float t, float scrollOff) {
  // 1. Deep Abyssal Pelagic Aperture Gradient
  vec2 glowCenter = vec2(0.50 + sin(t * 0.08) * 0.022, 0.66 - scrollOff * 0.07);
  float glowDist = length((uv - glowCenter) * vec2(1.05, 0.92));
  vec3 pelagicCore = vec3(0.11, 0.42, 0.50);
  vec3 pelagicMid = vec3(0.035, 0.15, 0.22);
  vec3 abyssEdge = vec3(0.012, 0.045, 0.082);
  vec3 col = mix(pelagicCore, pelagicMid, smoothstep(0.0, 0.48, glowDist));
  col = mix(col, abyssEdge, smoothstep(0.40, 1.02, glowDist));

  // Luminous bioluminescent pelagic caustic ribbons inside open aperture
  float caustA = causticField(aspectUv * 1.25 + vec2(0.0, scrollOff * 0.6), t * 0.95);
  float caustB = causticField(aspectUv * 2.05 + vec2(2.7, -scrollOff * 0.4), t * 0.72 + 4.1);
  float apertureMask = smoothstep(0.88, 0.04, glowDist);
  col += vec3(0.24, 0.84, 0.92) * caustA * 0.34 * (0.28 + 0.72 * apertureMask);
  col += vec3(0.42, 0.94, 0.96) * caustB * 0.18 * (0.20 + 0.80 * apertureMask);

  // Subtle descending pelagic skylight shafts
  float rayCoord = uv.x * 1.06 + (1.0 - uv.y) * 0.42;
  float r1 = exp(-pow((rayCoord - (0.44 + sin(t * 0.09) * 0.03)) * 6.4, 2.0));
  float r2 = exp(-pow((rayCoord - (0.72 + cos(t * 0.07) * 0.028)) * 5.6, 2.0));
  col += vec3(0.18, 0.68, 0.78) * (r1 * 0.18 + r2 * 0.22) * smoothstep(0.05, 0.92, uv.y);

  // 2. Abyssal Limestone Cave Aperture (portal-cave-dark.webp)
  float portraitFactor = clamp((1.0 - viewAspect) * 1.25, 0.0, 1.0);
  vec2 caveDrift = vec2(sin(t * 0.072) * 0.014, cos(t * 0.060) * 0.011 + scrollOff * 0.032);
  if (uTexReady.z > 0.5) {
    vec2 caveUv = reefCoverUv(uv, viewAspect, uTexAspects.z, 1.05 + sin(t * 0.048) * 0.015, caveDrift, portraitFactor * 0.18);
    vec4 caveTex = sampleLayerPremul(uCaveDark, caveUv);
    col = overGraded(col, caveTex, 0.95, 1.32, 1.08);
  }

  // 3. Macro Branching Coral Reef Frame (portal-frame-dark.webp)
  vec2 coralDrift = vec2(-sin(t * 0.085 + 0.8) * 0.016, -cos(t * 0.068 + 0.3) * 0.012 + scrollOff * 0.064);
  if (uTexReady.w > 0.5) {
    float frameZoom = mix(1.03, 0.96, portraitFactor) + cos(t * 0.052) * 0.014;
    vec2 frameUv = reefCoverUv(uv, viewAspect, uTexAspects.w, frameZoom, coralDrift, portraitFactor * 0.28);
    vec4 frameTex = sampleLayerPremul(uFrameDark, frameUv);
    col = overGraded(col, frameTex, 0.88, 1.30, 0.94);

    if (portraitFactor > 0.15) {
      vec2 sideUvL = reefCoverUv(uv + vec2(0.18, -0.02), viewAspect, uTexAspects.w, 1.08, coralDrift * 1.15, 0.0);
      vec2 sideUvR = reefCoverUv(uv - vec2(0.18, 0.04), viewAspect, uTexAspects.w, 1.08, -coralDrift * 0.9, 0.0);
      float edgeL = smoothstep(0.44, 0.02, uv.x);
      float edgeR = smoothstep(0.56, 0.98, uv.x);
      col = overGraded(col, sampleLayerPremul(uFrameDark, sideUvL), 0.54 * portraitFactor * edgeL, 1.28, 0.92);
      col = overGraded(col, sampleLayerPremul(uFrameDark, sideUvR), 0.54 * portraitFactor * edgeR, 1.28, 0.92);
    }
  }

  // 4. Bioluminescent cyan & warm coral ambient blooms behind card margins
  float bloomCyanTop = exp(-dot(uv - vec2(0.50, 0.84), uv - vec2(0.50, 0.84)) * 4.5);
  float bloomCoralBL = exp(-dot(uv - vec2(0.14, 0.24), uv - vec2(0.14, 0.24)) * 5.2);
  float bloomCoralTR = exp(-dot(uv - vec2(0.86, 0.74), uv - vec2(0.86, 0.74)) * 5.2);
  float bloomTealBR  = exp(-dot(uv - vec2(0.80, 0.18), uv - vec2(0.80, 0.18)) * 4.4);
  col += vec3(0.20, 0.78, 0.86) * bloomCyanTop * 0.22;
  col += vec3(0.95, 0.44, 0.34) * bloomCoralBL * 0.22;
  col += vec3(0.94, 0.48, 0.38) * bloomCoralTR * 0.20;
  col += vec3(0.18, 0.66, 0.74) * bloomTealBR  * 0.18;

  // Crisp foreground pelagic caustic ribbons grazing rock & coral relief (vivid dark-mode Snell bending)
  float caustDarkFine = causticField(aspectUv * 3.05 + vec2(-1.3, scrollOff * 1.1), t * 0.86 + 2.6);
  col += vec3(0.28, 0.89, 0.97) * clamp(caustA * 0.19 + caustDarkFine * 0.11, 0.0, 0.30);

  // 5. Floating Bioluminescent Bokeh Orbs (bend dramatically into arcs across glass rims!)
  float spanX = max(viewAspect, 0.52);
  vec3 bokeh = vec3(0.0);
  bokeh += vec3(0.45, 0.95, 1.00) * bokehOrb(aspectUv, vec2((0.15 + sin(t * 0.14) * 0.02) * spanX, fract(0.76 + t * 0.009 + scrollOff * 0.12)), 0.024, 0.48) * 0.50;
  bokeh += vec3(0.98, 0.58, 0.48) * bokehOrb(aspectUv, vec2((0.83 + cos(t * 0.12) * 0.02) * spanX, fract(0.62 + t * 0.007 + scrollOff * 0.10)), 0.030, 0.52) * 0.48;
  bokeh += vec3(0.60, 0.96, 0.98) * bokehOrb(aspectUv, vec2((0.32 + sin(t * 0.16 + 1.0) * 0.015) * spanX, fract(0.48 + t * 0.011 + scrollOff * 0.14)), 0.018, 0.42) * 0.54;
  bokeh += vec3(1.00, 0.92, 0.82) * bokehOrb(aspectUv, vec2((0.68 + cos(t * 0.13 + 2.0) * 0.018) * spanX, fract(0.82 + t * 0.008 + scrollOff * 0.11)), 0.016, 0.40) * 0.50;
  bokeh += vec3(0.98, 0.56, 0.45) * bokehOrb(aspectUv, vec2((0.22 + cos(t * 0.11 + 0.5) * 0.02) * spanX, fract(0.22 + t * 0.006 + scrollOff * 0.09)), 0.034, 0.56) * 0.44;
  bokeh += vec3(0.38, 0.90, 0.98) * bokehOrb(aspectUv, vec2((0.76 + sin(t * 0.15 + 3.1) * 0.018) * spanX, fract(0.26 + t * 0.010 + scrollOff * 0.13)), 0.026, 0.50) * 0.46;
  bokeh += vec3(0.95, 0.98, 1.00) * bokehOrb(aspectUv, vec2((0.52 + sin(t * 0.18 + 2.2) * 0.02) * spanX, fract(0.68 + t * 0.012 + scrollOff * 0.16)), 0.013, 0.36) * 0.48;
  bokeh += vec3(0.96, 0.64, 0.54) * bokehOrb(aspectUv, vec2((0.42 + cos(t * 0.14 + 1.8) * 0.016) * spanX, fract(0.30 + t * 0.008 + scrollOff * 0.12)), 0.020, 0.46) * 0.40;
  bokeh += vec3(0.46, 0.94, 0.98) * bokehOrb(aspectUv, vec2((0.89 + sin(t * 0.10 + 4.0) * 0.014) * spanX, fract(0.44 + t * 0.007 + scrollOff * 0.10)), 0.015, 0.40) * 0.46;
  bokeh += vec3(0.55, 0.96, 0.96) * bokehOrb(aspectUv, vec2((0.09 + cos(t * 0.13 + 0.9) * 0.015) * spanX, fract(0.56 + t * 0.009 + scrollOff * 0.11)), 0.022, 0.48) * 0.44;
  col += bokeh;

  return clamp(col, 0.0, 1.0);
}

void main() {
  float viewAspect = max(uResolution.x, 1.0) / max(uResolution.y, 1.0);
  vec2 aspectUv = vec2(vUv.x * max(viewAspect, 0.52), vUv.y);
  vec3 col;
  if (uTheme < 0.001) {
    col = renderLightReef(vUv, aspectUv, viewAspect, uTime, uScrollY);
  } else if (uTheme > 0.999) {
    col = renderDarkReef(vUv, aspectUv, viewAspect, uTime, uScrollY);
  } else {
    vec3 lightC = renderLightReef(vUv, aspectUv, viewAspect, uTime, uScrollY);
    vec3 darkC = renderDarkReef(vUv, aspectUv, viewAspect, uTime, uScrollY);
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

// 9-tap soft cinema-lens depth-of-field bokeh (preserves crisp reef color & form)
void main() {
  vec2 texel = 1.0 / max(uResolution, vec2(1.0));
  float radial = length((vUv - vec2(0.5, 0.52)) * vec2(1.05, 0.92));
  // Gentle radial depth-of-field: subtly softer on foreground outer reef, crisp luminous heart
  float blurPx = mix(2.2, 4.6, smoothstep(0.18, 0.82, radial));
  vec2 stepUv = texel * blurPx;

  vec3 acc = texture(uBackdrop, vUv).rgb * 0.24;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2( 1.000,  0.000), 0.001, 0.999)).rgb * 0.095;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2(-1.000,  0.000), 0.001, 0.999)).rgb * 0.095;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2( 0.000,  1.000), 0.001, 0.999)).rgb * 0.095;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2( 0.000, -1.000), 0.001, 0.999)).rgb * 0.095;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2( 0.707,  0.707) * 0.85, 0.001, 0.999)).rgb * 0.095;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2(-0.707,  0.707) * 0.85, 0.001, 0.999)).rgb * 0.095;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2( 0.707, -0.707) * 0.85, 0.001, 0.999)).rgb * 0.095;
  acc += texture(uBackdrop, clamp(vUv + stepUv * vec2(-0.707, -0.707) * 0.85, 0.001, 0.999)).rgb * 0.095;

  // Delicate vertical reading-comfort veil (keeps top/bottom headers legible without washing out sunlit reef)
  float topEdge = smoothstep(0.78, 1.0, vUv.y);
  float botEdge = smoothstep(0.20, 0.0, vUv.y);
  vec3 lightVeil = mix(vec3(0.90, 0.975, 0.97), vec3(0.80, 0.935, 0.94), botEdge);
  vec3 darkVeil = mix(vec3(0.015, 0.055, 0.088), vec3(0.010, 0.036, 0.062), botEdge);
  float lightAlpha = 0.025 + topEdge * 0.085 + botEdge * 0.05;
  float darkAlpha = 0.12 + topEdge * 0.16 + botEdge * 0.16;

  vec3 col = mix(
    mix(acc, lightVeil, lightAlpha),
    mix(acc, darkVeil, darkAlpha),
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
uniform vec4 uRect;         // (centerX, centerY, halfW, halfH)
uniform float uShadowPad;   // extra quad padding in CSS px for smooth shadow fade
uniform vec4 uRadii;        // (topRight, bottomRight, topLeft, bottomLeft)
uniform vec4 uClipRect;     // (minX, minY, maxX, maxY) ancestor clip bounds in CSS px
uniform float uVariant;     // 0=card, 1=pill, 2=user, 3=strong
uniform float uOpacity;
uniform float uHover;
uniform float uWarmTint;
uniform float uTheme;       // 0.0=light, 1.0=dark
uniform float uTime;

// Exact 4-corner asymmetric rounded-rectangle SDF (+x right, +y down)
float sdRoundedBox(vec2 p, vec2 b, vec4 r) {
  vec2 rr = (p.x > 0.0) ? r.xy : r.zw;
  float rad = (p.y > 0.0) ? rr.y : rr.x;
  vec2 q = abs(p) - b + vec2(rad);
  return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - rad;
}

// Mirror-clamped UV sampling so refracted pills near screen edges never streak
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

// Lightweight 7-tap rotated hexagonal optical disc filter (clear water-film softness, never muddy)
vec3 sampleSoftDisc(vec2 uv, vec2 radiusUv) {
  if (dot(radiusUv, radiusUv) < 1e-10) {
    return texture(uBackdrop, safeBackdropUv(uv)).rgb;
  }
  vec3 c = texture(uBackdrop, safeBackdropUv(uv)).rgb * 0.28;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2( 0.966,  0.259))).rgb * 0.12;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2( 0.259,  0.966))).rgb * 0.12;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2(-0.707,  0.707))).rgb * 0.12;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2(-0.966, -0.259))).rgb * 0.12;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2(-0.259, -0.966))).rgb * 0.12;
  c += texture(uBackdrop, safeBackdropUv(uv + radiusUv * vec2( 0.707, -0.707))).rgb * 0.12;
  return c;
}

void main() {
  // Respect ancestor overflow clipping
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

  // Variant classification
  float isPill   = 1.0 - step(0.5, abs(uVariant - 1.0));
  float isUser   = 1.0 - step(0.5, abs(uVariant - 2.0));
  float isStrong = step(2.5, uVariant);

  float d = sdRoundedBox(p, b, uRadii);
  float aa = max(fwidth(d), 0.75);

  // Soft floating ambient + contact drop shadow outside the SDF (d > 0)
  // Smooth quad-boundary fade guarantees zero rectangular seam on elevated popovers/cards.
  vec2 outerDist = max(abs(p) - b, vec2(0.0));
  float quadEdge = max(outerDist.x, outerDist.y);
  float padSafe = max(uShadowPad, 4.0);
  float quadFade = 1.0 - smoothstep(padSafe * 0.34, padSafe - 1.0, quadEdge);

  float elevY = mix(8.0, 12.0, max(isPill * 0.35, isStrong));
  elevY = mix(elevY, 5.5, isUser);
  float dShadow = sdRoundedBox(p - vec2(0.0, elevY), b - vec2(1.0), max(uRadii - vec4(1.0), vec4(0.0)));
  float dContact = sdRoundedBox(p - vec2(0.0, 2.2), b, uRadii);

  float ambSpread = mix(15.0, 20.0, isStrong);
  ambSpread = mix(ambSpread, 11.5, isPill * step(minDim, 42.0));
  float ambShadow = exp(-max(dShadow, 0.0) / ambSpread) * smoothstep(-4.0, 4.0, d + 2.5) * quadFade;
  float contactShadow = exp(-max(dContact, 0.0) / 4.2) * quadFade;

  float shadowAlphaLight = ambShadow * mix(0.16, 0.22, isStrong) + contactShadow * 0.085;
  float shadowAlphaDark  = ambShadow * mix(0.38, 0.50, isStrong) + contactShadow * 0.22;
  float shadowAlpha = mix(shadowAlphaLight, shadowAlphaDark, uTheme);
  vec3 shadowCol = mix(vec3(0.02, 0.19, 0.24), vec3(0.004, 0.018, 0.036), uTheme);

  // Early exit if completely beyond shadow reach
  if (d > aa && shadowAlpha < 0.002) {
    discard;
  }

  float insideMask = 1.0 - smoothstep(-aa * 0.55, aa * 0.55, d);

  if (insideMask <= 0.001) {
    fragColor = vec4(shadowCol, shadowAlpha * uOpacity);
    return;
  }

  // Analytic finite-difference outward SDF gradient
  float eps = 0.75;
  vec2 gradRaw = vec2(
    sdRoundedBox(p + vec2(eps, 0.0), b, uRadii) - sdRoundedBox(p - vec2(eps, 0.0), b, uRadii),
    sdRoundedBox(p + vec2(0.0, eps), b, uRadii) - sdRoundedBox(p - vec2(0.0, eps), b, uRadii)
  );
  float gLen = length(gradRaw);
  vec2 grad = gLen > 1e-4 ? (gradRaw / gLen) : vec2(0.0, -1.0);

  // Physical curved meniscus bevel profile along outer 20-28% rim:
  // circular dome height h(u) = sqrt(1 - u^2), u = 1 - t (0 interior -> 1 rim)
  float bevelPx = clamp(minDim * 0.24, 16.0, 38.0);
  bevelPx = mix(bevelPx, clamp(minDim * 0.35, 9.5, 20.0), isPill);
  bevelPx = mix(bevelPx, clamp(minDim * 0.28, 12.0, 24.0), isUser);
  bevelPx = mix(bevelPx, clamp(minDim * 0.22, 16.0, 32.0), isStrong);

  float edgeDist = max(-d, 0.0);
  float t = clamp(edgeDist / bevelPx, 0.0, 1.0);
  float u = 1.0 - t;
  float domeH = sqrt(max(1.0 - u * u, 0.0));
  float bevelMask = smoothstep(1.0, 0.0, t);

  // Smooth physical slope dh/du of thick optical meniscus bezel + subtle secondary fold near rim
  float primarySlope = (u * smoothstep(0.0, 1.0, u)) / max(sqrt(max(1.0 - u * u * 0.89, 0.052)), 0.21);
  float meniscusLip = sin(u * 3.14159265) * pow(u, 1.65) * 0.20;
  float rimSlope = primarySlope + meniscusLip;
  float bevelStrength = mix(0.76, 0.88, isPill);
  bevelStrength = mix(bevelStrength, 0.80, isUser);
  bevelStrength = mix(bevelStrength, 0.58, isStrong);

  vec2 normP = p / max(b, vec2(1.0));
  float domeStrength = mix(0.135, 0.175, isPill);
  domeStrength = mix(domeStrength, 0.130, isUser);
  domeStrength = mix(domeStrength, 0.068, isStrong);
  vec2 domeTilt = normP * domeStrength;

  vec3 N = normalize(vec3(grad * (rimSlope * bevelStrength) + domeTilt, 1.0));

  // Physical Snell's law refraction with edge-weighted RGB chromatic dispersion
  vec3 I = vec3(0.0, 0.0, -1.0);
  float ior = mix(1.49, 1.53, isPill);
  ior = mix(ior, 1.50, isUser);
  ior = mix(ior, 1.46, isStrong);

  float dispMask = pow(bevelMask, 1.32);
  float disp = mix(0.118, 0.145, isPill) * dispMask;
  disp = mix(disp, 0.128 * dispMask, isUser);
  disp = mix(disp, 0.062 * dispMask, isStrong);

  float etaR = 1.0 / max(ior - disp, 1.08);
  float etaG = 1.0 / ior;
  float etaB = 1.0 / (ior + disp);

  vec3 refrR = refract(I, N, etaR);
  vec3 refrG = refract(I, N, etaG);
  vec3 refrB = refract(I, N, etaB);

  float thicknessPx = mix(64.0, 50.0, isPill);
  thicknessPx = mix(thicknessPx, 54.0, isUser);
  thicknessPx = mix(thicknessPx, 40.0, isStrong);
  // Modulate by slab height while preserving dramatic thick-crystal rim lens wrap
  float opticalDepth = thicknessPx * (0.76 + 0.24 * domeH);

  vec2 invRes = 1.0 / max(uResolution, vec2(1.0));
  vec2 baseUv = vec2(vScreenPx.x * invRes.x, 1.0 - vScreenPx.y * invRes.y);

  // Flip Y when converting CSS pixel lateral shift (+y down) to GL texture UV (+y up)
  vec2 shiftR = (refrR.xy / max(-refrR.z, 0.24)) * opticalDepth * vec2(invRes.x, -invRes.y);
  vec2 shiftG = (refrG.xy / max(-refrG.z, 0.24)) * opticalDepth * vec2(invRes.x, -invRes.y);
  vec2 shiftB = (refrB.xy / max(-refrB.z, 0.24)) * opticalDepth * vec2(invRes.x, -invRes.y);

  vec2 uvR = baseUv + shiftR;
  vec2 uvG = baseUv + shiftG;
  vec2 uvB = baseUv + shiftB;

  // Razor-clear crystal optical interior (NO muddy blur); tiny anti-alias disc on steep rim bends
  float baseBlurPx = mix(0.60, 0.30, isPill);
  baseBlurPx = mix(baseBlurPx, 0.45, isUser);
  baseBlurPx = mix(baseBlurPx, 2.40, isStrong);
  float blurPx = baseBlurPx + pow(bevelMask, 1.6) * mix(1.05, 0.45, isPill);
  vec2 radiusUv = invRes * blurPx;

  vec3 refrCenter = sampleSoftDisc(uvG, radiusUv);
  float rChan = texture(uBackdrop, safeBackdropUv(uvR)).r;
  float bChan = texture(uBackdrop, safeBackdropUv(uvB)).b;
  // Blend crisp chromatic channels smoothly at bevel edge while keeping interior text zone fringe-free
  vec3 refrCol = vec3(
    mix(refrCenter.r, rChan, dispMask * 0.90),
    refrCenter.g,
    mix(refrCenter.b, bChan, dispMask * 0.90)
  );

  // Enrich refracted underwater saturation & clarity (real water-clear glass intensifies light, never dull grey)
  float satBoost = mix(1.32, 1.40, isPill);
  refrCol = clamp(adjustSat(refrCol, satBoost), 0.0, 1.0);

  // Secondary internal meniscus reflection band (thick solid glass double-contour optical signature)
  float innerWallBand = smoothstep(0.04, 0.26, t) * (1.0 - smoothstep(0.26, 0.78, t));
  float outerCausticRing = exp(-pow((t - 0.14) / 0.11, 2.0));
  vec2 reflUv = baseUv - shiftG * 0.42;
  vec3 reflCol = texture(uBackdrop, safeBackdropUv(reflUv)).rgb;
  refrCol = mix(refrCol, clamp(adjustSat(reflCol, 1.25) * 1.12, 0.0, 1.0), outerCausticRing * (1.0 - isStrong * 0.65) * 0.22);
  refrCol *= 1.0 + innerWallBand * mix(0.06, 0.18, uTheme);

  // Adaptive luminance-aware crystal tint: ultra-clear optical water film + crisp WCAG text contrast
  float bgLuma = dot(refrCol, vec3(0.2126, 0.7152, 0.0722));

  // Light shallow-sea crystal tint (low base opacity so bent coral & caustics stay crisp; lifts softly over dark coral)
  float lightBaseTint = mix(0.12, 0.10, isPill);
  lightBaseTint = mix(lightBaseTint, 0.16, isUser);
  lightBaseTint = mix(lightBaseTint, 0.56, isStrong);
  float lightAdapt = smoothstep(0.50, 0.14, bgLuma) * mix(0.32, 0.16, isStrong) * (1.0 - bevelMask * 0.45);
  float lightTintAmt = clamp(lightBaseTint + lightAdapt + uHover * 0.08, 0.0, 0.84);
  vec3 lightTintCol = mix(vec3(0.955, 0.994, 0.990), vec3(0.99, 0.998, 0.995), isUser * 0.5 + uHover * 0.35);

  // Dark abyssal crystal tint (keeps rim completely transparent while cushioning bright cyan caustics behind text)
  float darkBaseTint = mix(0.15, 0.13, isPill);
  darkBaseTint = mix(darkBaseTint, 0.17, isUser);
  darkBaseTint = mix(darkBaseTint, 0.58, isStrong);
  float darkAdapt = smoothstep(0.24, 0.62, bgLuma) * mix(0.32, 0.18, isStrong) * (1.0 - bevelMask * 0.45);
  float darkTintAmt = clamp(darkBaseTint + darkAdapt - uHover * 0.03, 0.0, 0.84);
  vec3 darkTintCol = mix(vec3(0.014, 0.062, 0.098), vec3(0.036, 0.108, 0.156), isUser * 0.65);

  vec3 glassCol = mix(
    mix(refrCol, lightTintCol, lightTintAmt),
    mix(refrCol, darkTintCol, darkTintAmt),
    uTheme
  );

  // Keep user capsules slightly brighter with crisp pearl lift in dark mode
  glassCol += vec3(0.055, 0.095, 0.115) * isUser * uTheme * (1.0 - isStrong);
  // Subtle interactive hover brightening
  glassCol += mix(vec3(0.05, 0.06, 0.06), vec3(0.07, 0.11, 0.13), uTheme) * uHover;

  // Optional warm coral micro-tint (risk cards, hovered send/coral buttons)
  vec3 coralWash = mix(vec3(0.98, 0.78, 0.72), vec3(0.92, 0.42, 0.33), uTheme);
  glassCol = mix(glassCol, coralWash, clamp(uWarmTint, 0.0, 1.0) * mix(0.22, 0.18, uTheme));

  // Physical Schlick Fresnel + directional specular lighting
  vec3 V = vec3(0.0, 0.0, 1.0);
  float NdotV = clamp(dot(N, V), 0.0, 1.0);
  float fresnel = 0.04 + 0.96 * pow(1.0 - NdotV, 3.2);

  // Gentle breathing light angle drift for living liquid glass shimmer
  float shimmer = sin(uTime * 0.45) * 0.035;
  vec3 L1 = normalize(vec3(-0.62 + shimmer, -0.72, 0.34)); // top-left primary skylight (+y down)
  vec3 L2 = normalize(vec3( 0.60 - shimmer,  0.72, 0.36)); // bottom-right internal caustic exit

  vec3 H1 = normalize(L1 + V);
  vec3 H2 = normalize(L2 + V);
  float specTop = pow(max(dot(N, H1), 0.0), mix(26.0, 34.0, isPill)) * bevelMask;
  float specBroad = pow(max(dot(N, H1), 0.0), 6.5) * (0.28 + 0.72 * bevelMask);
  float specBot = pow(max(dot(N, H2), 0.0), 18.0) * bevelMask;

  // Soft diagonal surface sheen across interior dome
  float diag = clamp(1.0 - ((normP.x * 0.5 + 0.5) * 0.52 + (normP.y * 0.5 + 0.5) * 0.48), 0.0, 1.0);
  float domeSheen = pow(diag, 2.4) * mix(0.08, 0.075, uTheme) * (1.0 - isStrong * 0.35);
  glassCol += vec3(0.96, 1.0, 1.0) * domeSheen;

  // Fresnel rim glow with delicate prismatic split (cool cyan vs warm pearl/coral edge)
  float rimAngle = dot(grad, normalize(vec2(-0.66, -0.75)));
  float topArc = smoothstep(-0.25, 0.92, rimAngle);
  float botArc = smoothstep(-0.20, 0.90, -rimAngle);

  // Sculpted cool sea-teal internal meniscus tint in Light mode so bright sunlit glass has tangible 3D bevel depth
  float lightRimDepth = smoothstep(0.0, 0.26, t) * (1.0 - smoothstep(0.26, 0.88, t));
  glassCol = mix(
    glassCol,
    vec3(0.07, 0.38, 0.46),
    lightRimDepth * (1.0 - uTheme) * (1.0 - isStrong * 0.5) * (0.14 + (1.0 - topArc) * 0.16)
  );

  vec3 fresnelTint = mix(
    vec3(0.86, 0.98, 1.00),
    vec3(1.00, 0.96, 0.92),
    botArc * 0.55 + uWarmTint * 0.45
  );
  glassCol += fresnelTint * fresnel * mix(0.28, 0.28, uTheme) * (0.35 + 0.65 * max(topArc, botArc * 0.75));
  glassCol += vec3(1.0, 0.998, 0.99) * specTop * mix(0.72, 0.56, uTheme);
  glassCol += vec3(0.92, 0.99, 1.0) * specBroad * mix(0.12, 0.11, uTheme);

  // Opposite bottom-right soft underwater caustic bounce
  vec3 bounceCol = mix(vec3(0.82, 0.99, 0.97), vec3(0.42, 0.92, 0.96), uTheme);
  bounceCol = mix(bounceCol, vec3(1.0, 0.72, 0.62), uWarmTint * 0.55);
  glassCol += bounceCol * specBot * mix(0.44, 0.36, uTheme);

  // Thin inner refraction shadow along bottom meniscus for tactile slab thickness
  float innerBotShadow = exp(-pow((edgeDist - 2.6) / 2.2, 2.0)) * smoothstep(0.05, 0.95, grad.y);
  glassCol *= 1.0 - innerBotShadow * mix(0.14, 0.22, uTheme);

  // Razor-crisp asymmetric 1.25px specular hairline right on the outer meniscus edge
  float outerLine = exp(-pow((edgeDist - 0.65) / 0.82, 2.0));
  float prismOuter = exp(-pow((edgeDist - 2.1) / 1.25, 2.0));
  float lineDir = 0.22 + topArc * 0.78 + botArc * 0.46;
  vec3 hairlineCol = mix(vec3(1.0, 1.0, 1.0), vec3(0.92, 0.98, 1.0), uTheme * 0.45);
  hairlineCol = mix(hairlineCol, vec3(1.0, 0.68, 0.58), uWarmTint * 0.55);
  glassCol += hairlineCol * outerLine * lineDir * mix(0.74, 0.50, uTheme);

  // Subtle chromatic prism glint tucked just inside the hairline on sharp corners
  vec3 prismCol = mix(vec3(0.32, 0.92, 0.98), vec3(1.0, 0.56, 0.44), smoothstep(-0.6, 0.6, grad.x - grad.y));
  glassCol += prismCol * prismOuter * (topArc * 0.58 + botArc * 0.48) * mix(0.16, 0.18, uTheme);

  // Composite anti-aliased interior glass smoothly over exterior drop shadow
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

    this.themeTarget = 0;
    this.themeCurrent = 0;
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

    const initialTheme = doc.documentElement?.dataset?.theme === "dark" ? "dark" : "light";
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
    gl.uniform1f(this.backdropLoc.uScrollY, normScroll);

    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

    // --- PASS 2a: Screen blit of gently defocused living ocean backdrop ---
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

  setTheme(theme) {
    const isDark = theme === "dark" || (theme !== "light" && this.doc?.documentElement?.dataset?.theme === "dark");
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
    };
  }

  createPublicHandle() {
    const self = this;
    const handle = {
      setTheme: (theme) => self.setTheme(theme),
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
