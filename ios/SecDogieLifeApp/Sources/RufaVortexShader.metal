#include <metal_stdlib>
using namespace metal;

struct RufaVortexUniforms {
    float2 resolution;
    float time;
    float theme;        // 1.0 = Dark Purple (default), 0.0 = Light Purple
    float energy;       // 0.0 calm -> 1.0 active reasoning / inward swirl
    float contraction;  // 0.0 open breathing eye -> 1.0 centripetal inward vortex
    float intensity;    // user-configurable motion intensity (0.25 ... 1.0)
    float _pad0;
};

struct VertexOut {
    float4 position [[position]];
    float2 uv;
};

vertex VertexOut rufaVortexVertex(uint vertexID [[vertex_id]]) {
    constexpr float2 positions[3] = {
        float2(-1.0, -1.0),
        float2( 3.0, -1.0),
        float2(-1.0,  3.0)
    };
    VertexOut out;
    out.position = float4(positions[vertexID], 0.0, 1.0);
    out.uv = positions[vertexID] * 0.5 + 0.5;
    return out;
}

static inline float hash21(float2 p) {
    p = fract(p * float2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

static inline float vnoise(float2 p) {
    float2 i = floor(p);
    float2 f = fract(p);
    float2 u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(hash21(i + float2(0.0, 0.0)), hash21(i + float2(1.0, 0.0)), u.x),
        mix(hash21(i + float2(0.0, 1.0)), hash21(i + float2(1.0, 1.0)), u.x),
        u.y
    );
}

static inline float fbmFluid(float2 p) {
    float acc = 0.0;
    float amp = 0.56;
    float2x2 m = float2x2(0.80, 0.60, -0.60, 0.80);
    for (int i = 0; i < 3; i++) {
        acc += amp * vnoise(p);
        p = m * p * 1.72 + float2(1.7, 3.1);
        amp *= 0.48;
    }
    return acc;
}

static inline float2 rot2(float2 v, float a) {
    float s = sin(a);
    float c = cos(a);
    return float2(c * v.x - s * v.y, s * v.x + c * v.y);
}

static inline float4 sampleVortex(float2 p, float phase, float energy, float contract) {
    float r = length(p);
    float rSafe = max(r, 0.0025);
    float eyeScale = mix(1.0, 0.68, clamp(contract, 0.0, 1.0));
    float rs = rSafe / eyeScale;

    float twist = (2.4 + 1.05 * energy) * log(rs + 0.22) - phase * (0.48 + 0.36 * energy);
    float2 q = rot2(p, twist);

    float2 warp = float2(
        fbmFluid(q * 1.18 + float2(phase * 0.09, -phase * 0.07)),
        fbmFluid(q * 1.18 + float2(-phase * 0.08 + 4.3, phase * 0.09 + 1.9))
    ) - 0.5;
    float2 q2 = q + warp * (0.28 + 0.12 * energy);

    float theta = atan2(q2.y, q2.x);
    float logR = log(max(length(q2), 0.006) + 0.16);

    float armMajor = sin(theta * 2.0 - logR * 3.15 - phase * 0.30 + warp.x * 1.30);
    float armMinor = sin(theta * 3.0 - logR * 4.45 + phase * 0.20 - warp.y * 1.10);
    float billow = smoothstep(-0.18, 0.86, armMajor * 0.70 + armMinor * 0.30);

    float sA = sin(theta * 2.0 - logR * 3.40 - phase * 0.28 + warp.x * 1.25);
    float sB = sin(theta * 3.0 - logR * 4.80 + phase * 0.18 + warp.y * 1.05);
    float ridge = pow(clamp(1.0 - abs(sA), 0.0, 1.0), 3.6) * 0.68
                + pow(clamp(1.0 - abs(sB), 0.0, 1.0), 5.2) * 0.44;

    float cPhase = sin(theta * 2.0 - logR * 2.75 - phase * 0.24 + 1.48 + warp.x * 0.90);
    float elecFil = pow(clamp(1.0 - abs(cPhase), 0.0, 1.0), 9.5)
        * smoothstep(0.12, 0.34, rs)
        * smoothstep(1.05, 0.36, rs);

    float env = smoothstep(0.08, 0.29, rs) * (1.0 - smoothstep(0.46, 1.46, r));
    float ridgeMask = smoothstep(0.11, 0.28, rs) * (1.0 - smoothstep(0.58, 1.52, r));
    return float4(
        clamp(billow * env, 0.0, 1.2),
        clamp(ridge * ridgeMask, 0.0, 1.2),
        clamp(elecFil, 0.0, 1.0),
        rs
    );
}

static inline float3 renderDarkPurple(float2 uv, float aspect, float t, float energy, float contract) {
    float2 p = (uv - float2(0.5, 0.5)) * float2(max(aspect, 0.56), 1.0);
    float r = length(p);

    float3 voidPurple = float3(0.047, 0.024, 0.094);  // #0C0618
    float3 royalNight = float3(0.106, 0.043, 0.212);  // #1B0B36
    float3 velvetIris = float3(0.176, 0.067, 0.349);  // #2D1159
    float3 trough     = float3(0.031, 0.014, 0.068);

    float horizon = exp(-pow((uv.y - 0.55) / 0.34, 2.0));
    float3 col = mix(voidPurple, royalNight, smoothstep(0.06, 0.94, uv.y));
    col = mix(col, velvetIris, horizon * 0.56);

    float inward = clamp(contract * 0.70 + energy * 0.55, 0.0, 1.2);
    float phase = t * (0.28 + 0.65 * inward);
    float4 vf = sampleVortex(p, phase, energy, contract);

    float3 deepAmethyst = float3(0.145, 0.068, 0.285);
    float3 orchidSilk   = float3(0.295, 0.165, 0.515);
    float3 lilacMist    = float3(0.675, 0.580, 0.925);
    float3 electricBlue = float3(0.000, 0.482, 1.000); // #007BFF
    float3 electricCyan = float3(0.000, 0.831, 1.000); // #00D4FF

    col = mix(col, trough, smoothstep(0.06, 0.54, 1.0 - vf.x) * smoothstep(0.98, 0.18, r) * 0.46);
    col = mix(col, deepAmethyst, smoothstep(0.10, 0.72, vf.x) * 0.76);
    col = mix(col, orchidSilk, smoothstep(0.42, 1.08, vf.x) * (0.42 + 0.18 * energy));
    col += mix(orchidSilk, lilacMist, 0.52) * vf.y * (0.14 + 0.16 * energy);

    float3 elecMix = mix(electricBlue, electricCyan, 0.38 + 0.34 * sin(phase * 0.5 + vf.w * 6.0));
    col += elecMix * vf.z * (0.10 + 0.42 * inward);

    float eyeRadius = mix(0.20, 0.10, clamp(contract, 0.0, 1.0));
    float eyeRing = exp(-pow((r - eyeRadius) / mix(0.038, 0.020, contract), 2.0));
    float innerVoid = 1.0 - smoothstep(eyeRadius * 0.16, eyeRadius * 1.04, r);
    col = mix(col, voidPurple * 0.85, innerVoid * (0.86 - 0.22 * energy));
    col += mix(lilacMist, elecMix, clamp(0.20 + 0.72 * inward, 0.0, 0.92)) * eyeRing * (0.08 + 0.28 * inward);
    col += elecMix * exp(-vf.w * vf.w * 46.0) * (0.015 + 0.26 * inward);

    float vig = smoothstep(1.30, 0.36, length((uv - 0.5) * float2(1.12, 1.04)));
    return clamp(mix(voidPurple, col, 0.48 + 0.52 * vig), 0.0, 1.0);
}

static inline float3 renderLightPurple(float2 uv, float aspect, float t, float energy, float contract) {
    float2 p = (uv - float2(0.5, 0.5)) * float2(max(aspect, 0.56), 1.0);
    float r = length(p);

    float3 lavenderAir = float3(0.949, 0.925, 1.000); // #F2ECFF
    float3 irisMist    = float3(0.851, 0.784, 1.000); // #D9C8FF
    float3 violetSilk  = float3(0.749, 0.643, 1.000); // #BFA4FF

    float3 col = mix(lavenderAir, irisMist, smoothstep(0.06, 0.56, r));
    col = mix(col, violetSilk, smoothstep(0.46, 1.08, r));

    float inward = clamp(contract * 0.70 + energy * 0.55, 0.0, 1.2);
    float phase = t * (0.28 + 0.60 * inward);
    float4 vf = sampleVortex(p, phase, energy, contract);

    col = mix(col, float3(0.555, 0.445, 0.895), smoothstep(0.18, 0.92, vf.x) * 0.34);
    col = mix(col, float3(0.992, 0.988, 1.000), clamp(vf.y * 0.58, 0.0, 0.56));
    col = mix(col, float3(0.000, 0.525, 1.000), clamp(vf.z * (0.18 + 0.40 * inward), 0.0, 0.48));

    float eyeRadius = mix(0.18, 0.095, clamp(contract, 0.0, 1.0));
    float eyeRing = exp(-pow((r - eyeRadius) / 0.028, 2.0));
    col = mix(col, float3(1.0, 1.0, 1.0), eyeRing * (0.34 + 0.28 * energy));
    col = mix(col, float3(0.0, 0.64, 1.0), eyeRing * 0.24 * inward);
    return clamp(col, 0.0, 1.0);
}

fragment float4 rufaVortexFragment(
    VertexOut in [[stage_in]],
    constant RufaVortexUniforms &u [[buffer(0)]]
) {
    float aspect = max(u.resolution.x, 1.0) / max(u.resolution.y, 1.0);
    float t = u.time * max(u.intensity, 0.15);
    float3 col;
    if (u.theme > 0.999) {
        col = renderDarkPurple(in.uv, aspect, t, u.energy, u.contraction);
    } else if (u.theme < 0.001) {
        col = renderLightPurple(in.uv, aspect, t, u.energy, u.contraction);
    } else {
        col = mix(
            renderLightPurple(in.uv, aspect, t, u.energy, u.contraction),
            renderDarkPurple(in.uv, aspect, t, u.energy, u.contraction),
            u.theme
        );
    }
    return float4(col, 1.0);
}
