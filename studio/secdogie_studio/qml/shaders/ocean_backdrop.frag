#version 440

// SecDogie Studio — Living Abyssal / Sunlit Coral Reef Backdrop Shader (Qt 6 RHI).
// Matches site/liquid_glass_gl.js 1:1 across Metal, D3D11, Vulkan, and OpenGL.
// Premultiplied alpha output (opaque canvas, a = qt_Opacity).

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 uResolution;   // logical viewport (w, h)
    float uTime;        // elapsed seconds
    float uTheme;       // 0.0 = sunlit light reef, 1.0 = abyssal dark reef
    float uTexAspect;   // source portal art aspect ratio (1600/900 = 1.7778)
    float uSoften;      // 0.0 = crisp portal, 1.0 = workspace inner depth-of-field veil
    float uScrollY;     // subtle normalized scroll parallax
};

layout(binding = 1) uniform sampler2D uCaveTex;
layout(binding = 2) uniform sampler2D uFrameTex;

vec3 adjustSat(vec3 c, float sat) {
    float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
    return mix(vec3(luma), c, sat);
}

// Top-down cover UV ((0,0)=top-left, (1,1)=bottom-right) preserving source aspect ratio.
vec2 reefCoverUv(vec2 uvTop, float viewAspect, float texAspect, float zoom, vec2 drift) {
    vec2 centered = uvTop - 0.5;
    if (viewAspect > texAspect) {
        centered.y *= texAspect / max(viewAspect, 0.001);
    } else {
        centered.x *= viewAspect / max(texAspect, 0.001);
    }
    centered /= max(zoom, 0.01);
    centered += drift;
    return centered + 0.5;
}

vec4 sampleLayer(sampler2D tex, vec2 uv) {
    vec2 inside = step(vec2(0.0), uv) * step(uv, vec2(1.0));
    float mask = inside.x * inside.y;
    vec2 clamped = clamp(uv, vec2(0.001), vec2(0.999));
    return texture(tex, clamped) * mask;
}

// Soft 5-tap rotated depth-of-field sample so inner workspace glass refracts lush reef bokeh.
vec4 sampleLayerSoft(sampler2D tex, vec2 uv, vec2 radiusUv, float amt) {
    vec4 c0 = sampleLayer(tex, uv);
    if (amt <= 0.01) return c0;
    vec2 r = radiusUv * amt;
    vec4 acc = c0 * 0.36;
    acc += sampleLayer(tex, uv + r * vec2( 0.92,  0.38)) * 0.16;
    acc += sampleLayer(tex, uv + r * vec2(-0.38,  0.92)) * 0.16;
    acc += sampleLayer(tex, uv + r * vec2(-0.92, -0.38)) * 0.16;
    acc += sampleLayer(tex, uv + r * vec2( 0.38, -0.92)) * 0.16;
    return acc;
}

vec3 overGraded(vec3 base, vec4 premul, float opacity, float sat, float bright) {
    float a = clamp(premul.a * opacity, 0.0, 1.0);
    if (a < 0.001) return base;
    vec3 straight = premul.rgb / max(premul.a, 0.004);
    straight = clamp(adjustSat(straight, sat) * bright, 0.0, 1.0);
    return mix(base, straight, a);
}

// Dual-octave aquatic caustic ridge interference (identical math to site/liquid_glass_gl.js).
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

float bokehOrb(vec2 aspectUv, vec2 center, float radius, float softness) {
    float d = length(aspectUv - center);
    float core = 1.0 - smoothstep(radius * (1.0 - softness), radius, d);
    float rim = smoothstep(radius * 0.45, radius * 0.88, d) * core;
    return core * 0.72 + rim * 0.45;
}

void main() {
    vec2 uvTop = qt_TexCoord0;
    vec2 uv = vec2(uvTop.x, 1.0 - uvTop.y); // +y up for optical gradient coordinates
    vec2 res = max(uResolution, vec2(1.0));
    float viewAspect = res.x / res.y;
    float texAspect = max(uTexAspect, 0.1);
    vec2 aspectUv = vec2(uv.x * viewAspect, uv.y);
    vec2 invRes = 1.0 / res;

    float t = uTime;
    float scrollOff = clamp(uScrollY, -1.0, 1.0);
    float radial = length((uv - vec2(0.5, 0.52)) * vec2(1.05, 0.92));
    float dofAmt = uSoften * mix(1.0, 2.2, smoothstep(0.18, 0.82, radial));
    vec2 dofRadius = invRes * 2.2;

    vec2 caveDrift = vec2(sin(t * 0.074) * 0.014, -cos(t * 0.061) * 0.011 - scrollOff * 0.024);
    vec2 coralDrift = vec2(-sin(t * 0.086 + 0.75) * 0.016, cos(t * 0.069 + 0.35) * 0.012 - scrollOff * 0.048);
    vec2 caveUv = reefCoverUv(uvTop, viewAspect, texAspect, 1.05 + sin(t * 0.05) * 0.014, caveDrift);
    vec2 frameUv = reefCoverUv(uvTop, viewAspect, texAspect, 1.03 + cos(t * 0.054) * 0.013, coralDrift);

    vec4 caveTex = sampleLayerSoft(uCaveTex, caveUv, dofRadius, dofAmt * 0.85);
    vec4 frameTex = sampleLayerSoft(uFrameTex, frameUv, dofRadius, dofAmt * 1.15);

    vec3 col;
    float spanX = max(viewAspect, 0.52);

    if (uTheme < 0.5) {
        // ---- Sunlit Shallow-Sea Coral Lagoon (Light / Morning Tide) ----
        vec2 sunCenter = vec2(0.50 + sin(t * 0.09) * 0.025, 0.72 - scrollOff * 0.06);
        float sunDist = length((uv - sunCenter) * vec2(1.06, 0.90));
        vec3 zenith = vec3(0.58, 0.89, 0.88);
        vec3 aquaMid = vec3(0.28, 0.71, 0.77);
        vec3 aquaDeep = vec3(0.13, 0.48, 0.58);
        col = mix(zenith, aquaMid, smoothstep(0.0, 0.48, sunDist));
        col = mix(col, aquaDeep, smoothstep(0.38, 1.02, sunDist));

        float warmL = exp(-dot(uv - vec2(0.18, 0.24), uv - vec2(0.18, 0.24)) * 4.5);
        float warmR = exp(-dot(uv - vec2(0.84, 0.74), uv - vec2(0.84, 0.74)) * 4.2);
        float warmMid = exp(-dot(uv - vec2(0.36, 0.56), uv - vec2(0.36, 0.56)) * 6.5);
        col = mix(col, vec3(0.92, 0.54, 0.43), warmL * 0.28);
        col = mix(col, vec3(0.96, 0.68, 0.48), warmR * 0.24);
        col += vec3(0.14, 0.22, 0.18) * warmMid * 0.28;

        float caustBack = causticField(aspectUv * 1.25 + vec2(0.0, scrollOff * 0.45), t);
        float caustSub = causticField(aspectUv * 2.15 + vec2(1.9, -scrollOff * 0.30), t * 0.82 + 2.3);
        float waveTrough = sin(aspectUv.x * 6.8 - aspectUv.y * 3.4 + t * 0.22) * cos(aspectUv.y * 5.2 + aspectUv.x * 2.4 - t * 0.16);
        col = mix(col, vec3(0.08, 0.38, 0.49), max(waveTrough, 0.0) * 0.28);
        col = mix(col, vec3(0.96, 0.995, 0.94), clamp(caustBack * 0.42 + caustSub * 0.18, 0.0, 0.56) * smoothstep(0.98, 0.06, sunDist));

        col = overGraded(col, caveTex, 0.92, 1.28, 0.94);
        col = overGraded(col, frameTex, 0.90, 1.32, 0.95);

        // Diagonal Volumetric Tyndall Sunbeams
        float beamCoord = uv.x * 1.12 + (1.0 - uv.y) * 0.48;
        float beamFade = smoothstep(0.02, 0.88, uv.y) * 0.86 + 0.14;
        float b1 = exp(-pow((beamCoord - (0.30 + sin(t * 0.11) * 0.025)) * 7.6, 2.0));
        float b2 = exp(-pow((beamCoord - (0.58 + cos(t * 0.09) * 0.030)) * 6.2, 2.0));
        float b3 = exp(-pow((beamCoord - (0.86 + sin(t * 0.13 + 1.4) * 0.024)) * 8.0, 2.0));
        float b4 = exp(-pow((beamCoord - (1.12 + cos(t * 0.08 + 2.1) * 0.020)) * 8.6, 2.0));
        float beams = (b1 * 0.24 + b2 * 0.30 + b3 * 0.22 + b4 * 0.15) * beamFade;
        col = mix(col, vec3(1.0, 0.985, 0.91), clamp(beams, 0.0, 0.34));

        // Foreground sunlit aquatic caustic filaments
        float caustFore = causticField(aspectUv * 1.95 + vec2(1.4, scrollOff * 0.75), t * 1.15);
        float caustFine = causticField(aspectUv * 3.15 + vec2(-0.8, scrollOff * 0.95), t * 0.88 + 1.7);
        col = mix(col, vec3(0.06, 0.34, 0.45), clamp((1.0 - caustFore) * 0.065 * smoothstep(0.95, 0.08, sunDist), 0.0, 0.09));
        col = mix(col, vec3(0.985, 1.0, 0.95), clamp((caustFore * 0.26 + caustFine * 0.14) * (0.42 + 0.58 * uv.y), 0.0, 0.36));

        // Floating sunlit pearls & soft warm-coral bokeh orbs
        float orbs = 0.0;
        orbs += bokehOrb(aspectUv, vec2(0.18 * spanX, fract(0.24 + t * 0.008)), 0.026, 0.50) * 0.30;
        orbs += bokehOrb(aspectUv, vec2(0.79 * spanX, fract(0.68 + t * 0.006)), 0.034, 0.54) * 0.26;
        orbs += bokehOrb(aspectUv, vec2(0.46 * spanX, fract(0.82 + t * 0.009)), 0.020, 0.44) * 0.30;
        orbs += bokehOrb(aspectUv, vec2(0.64 * spanX, fract(0.42 + t * 0.007)), 0.028, 0.50) * 0.28;
        orbs += bokehOrb(aspectUv, vec2(0.29 * spanX, fract(0.58 + t * 0.010)), 0.019, 0.44) * 0.30;
        orbs += bokehOrb(aspectUv, vec2(0.86 * spanX, fract(0.28 + t * 0.008)), 0.022, 0.48) * 0.28;
        col = mix(col, vec3(1.0, 0.99, 0.94), clamp(orbs, 0.0, 0.40));

        float coralBokeh = bokehOrb(aspectUv, vec2(0.24 * spanX, fract(0.48 + t * 0.006)), 0.032, 0.55) * 0.22
                         + bokehOrb(aspectUv, vec2(0.74 * spanX, fract(0.56 + t * 0.005)), 0.036, 0.56) * 0.20;
        col = mix(col, vec3(0.95, 0.56, 0.46), clamp(coralBokeh, 0.0, 0.28));

        // Delicate reading-comfort veil at top/bottom margins
        float topEdge = smoothstep(0.78, 1.0, uv.y);
        float botEdge = smoothstep(0.20, 0.0, uv.y);
        vec3 lightVeil = mix(vec3(0.90, 0.975, 0.97), vec3(0.80, 0.935, 0.94), botEdge);
        float lightAlpha = uSoften * (0.025 + topEdge * 0.085 + botEdge * 0.05);
        col = mix(col, lightVeil, lightAlpha);
    } else {
        // ---- Deep Abyssal Pelagic Coral Reef (Dark / Night Tide) ----
        vec2 glowCenter = vec2(0.50 + sin(t * 0.08) * 0.022, 0.64 - scrollOff * 0.05);
        float glowDist = length((uv - glowCenter) * vec2(1.05, 0.92));
        vec3 pelagicCore = vec3(0.11, 0.42, 0.50);
        vec3 pelagicMid = vec3(0.035, 0.15, 0.22);
        vec3 abyssEdge = vec3(0.012, 0.045, 0.082);
        col = mix(pelagicCore, pelagicMid, smoothstep(0.0, 0.48, glowDist));
        col = mix(col, abyssEdge, smoothstep(0.40, 1.02, glowDist));

        float caustA = causticField(aspectUv * 1.25 + vec2(0.0, scrollOff * 0.50), t * 0.95);
        float caustB = causticField(aspectUv * 2.05 + vec2(2.7, -scrollOff * 0.35), t * 0.72 + 4.1);
        float apertureMask = smoothstep(0.88, 0.04, glowDist);
        col += vec3(0.24, 0.84, 0.92) * caustA * 0.34 * (0.28 + 0.72 * apertureMask);
        col += vec3(0.42, 0.94, 0.96) * caustB * 0.18 * (0.20 + 0.80 * apertureMask);

        float rayCoord = uv.x * 1.06 + (1.0 - uv.y) * 0.42;
        float r1 = exp(-pow((rayCoord - (0.44 + sin(t * 0.09) * 0.03)) * 6.4, 2.0));
        float r2 = exp(-pow((rayCoord - (0.72 + cos(t * 0.07) * 0.028)) * 5.6, 2.0));
        col += vec3(0.18, 0.68, 0.78) * (r1 * 0.18 + r2 * 0.22) * smoothstep(0.05, 0.92, uv.y);

        col = overGraded(col, caveTex, 0.95, 1.32, 1.08);
        col = overGraded(col, frameTex, 0.88, 1.30, 0.94);

        // Bioluminescent cyan & warm coral ambient blooms behind card margins
        float bloomCyanTop = exp(-dot(uv - vec2(0.50, 0.84), uv - vec2(0.50, 0.84)) * 4.5);
        float bloomCoralBL = exp(-dot(uv - vec2(0.14, 0.24), uv - vec2(0.14, 0.24)) * 5.2);
        float bloomCoralTR = exp(-dot(uv - vec2(0.86, 0.74), uv - vec2(0.86, 0.74)) * 5.2);
        float bloomTealBR  = exp(-dot(uv - vec2(0.80, 0.18), uv - vec2(0.80, 0.18)) * 4.4);
        col += vec3(0.14, 0.56, 0.68) * bloomCyanTop * 0.22;
        col += vec3(0.86, 0.38, 0.30) * (bloomCoralBL * 0.16 + bloomCoralTR * 0.13);
        col += vec3(0.10, 0.48, 0.56) * bloomTealBR * 0.18;

        // Subtle drifting bioluminescent bokeh orbs
        float bioCyan = bokehOrb(aspectUv, vec2(0.22 * spanX, fract(0.66 + t * 0.007)), 0.024, 0.55) * 0.28
                      + bokehOrb(aspectUv, vec2(0.76 * spanX, fract(0.32 + t * 0.006)), 0.028, 0.56) * 0.24
                      + bokehOrb(aspectUv, vec2(0.52 * spanX, fract(0.78 + t * 0.008)), 0.018, 0.48) * 0.24;
        float bioCoral = bokehOrb(aspectUv, vec2(0.21 * spanX, fract(0.34 + t * 0.005)), 0.026, 0.58) * 0.26
                       + bokehOrb(aspectUv, vec2(0.43 * spanX, fract(0.54 + t * 0.006)), 0.020, 0.54) * 0.22;
        col += vec3(0.26, 0.84, 0.94) * clamp(bioCyan, 0.0, 0.34);
        col += vec3(0.94, 0.46, 0.38) * clamp(bioCoral, 0.0, 0.30);

        float topEdge = smoothstep(0.78, 1.0, uv.y);
        float botEdge = smoothstep(0.20, 0.0, uv.y);
        vec3 darkVeil = mix(vec3(0.015, 0.055, 0.088), vec3(0.010, 0.036, 0.062), botEdge);
        float darkAlpha = uSoften * (0.12 + topEdge * 0.16 + botEdge * 0.16);
        col = mix(col, darkVeil, darkAlpha);
    }

    col = clamp(col, 0.0, 1.0);
    fragColor = vec4(col * qt_Opacity, qt_Opacity);
}
