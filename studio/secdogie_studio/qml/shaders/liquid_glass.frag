#version 440

// SecDogie Studio — Physical Snell's Law Liquid Glass Fragment Shader (Qt 6 RHI).
// Exact optical port of site/liquid_glass_gl.js:
//   - Asymmetric 4-corner sdRoundedBox (+x right, +y down)
//   - Thick 22-35% curved meniscus bevel + secondary internal reflection lip
//   - Physical Snell refract(I, N, 1.0 / ior) with edge-weighted RGB dispersion
//   - Razor-clear interior optical disc (0.30-0.60 px card/pill softness)
//   - Adaptive luminance-aware water-film tinting for WCAG text legibility
//   - Schlick Fresnel rim glow, directional skylight specular & caustic bounce
//   - Soft tinted ambient + contact drop shadow with zero quad-boundary seam
// Outputs premultiplied alpha for Qt Quick scene graph compositing.

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 uResolution;   // backdrop logical size (w, h)
    vec4 uRect;         // (centerX, centerY, halfW, halfH) in backdrop coords (+y down)
    float uShadowPad;   // extra quad padding around glass rect in logical px
    vec4 uRadii;        // (topRight, bottomRight, topLeft, bottomLeft)
    float uVariant;     // 0=card, 1=pill, 2=user, 3=strong
    float uHover;       // 0..1
    float uWarmTint;    // 0..1
    float uTheme;       // 0.0=light, 1.0=dark
    float uTime;        // elapsed seconds
};

layout(binding = 1) uniform sampler2D uBackdrop;

float sdRoundedBox(vec2 p, vec2 b, vec4 r) {
    vec2 rr = (p.x > 0.0) ? r.xy : r.zw;
    float rad = (p.y > 0.0) ? rr.y : rr.x;
    vec2 q = abs(p) - b + vec2(rad);
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - rad;
}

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
    vec2 b = max(uRect.zw, vec2(1.0));
    vec2 expandedHalf = b + vec2(max(uShadowPad, 0.0));
    vec2 p = (qt_TexCoord0 * 2.0 - 1.0) * expandedHalf; // (+x right, +y down)
    vec2 screenPx = uRect.xy + p;
    float minDim = min(b.x, b.y) * 2.0;

    float isPill   = 1.0 - step(0.5, abs(uVariant - 1.0));
    float isUser   = 1.0 - step(0.5, abs(uVariant - 2.0));
    float isStrong = step(2.5, uVariant);

    vec4 maxR = vec4(min(b.x, b.y));
    vec4 radii = clamp(uRadii, vec4(0.0), maxR);

    float d = sdRoundedBox(p, b, radii);
    float aa = max(fwidth(d), 0.75);

    // Soft floating ambient + contact drop shadow outside SDF
    vec2 outerDist = max(abs(p) - b, vec2(0.0));
    float quadEdge = max(outerDist.x, outerDist.y);
    float padSafe = max(uShadowPad, 4.0);
    float quadFade = 1.0 - smoothstep(padSafe * 0.34, padSafe - 1.0, quadEdge);

    float elevY = mix(8.0, 12.0, max(isPill * 0.35, isStrong));
    elevY = mix(elevY, 5.5, isUser);
    float dShadow = sdRoundedBox(p - vec2(0.0, elevY), max(b - vec2(1.0), vec2(0.5)), max(radii - vec4(1.0), vec4(0.0)));
    float dContact = sdRoundedBox(p - vec2(0.0, 2.2), b, radii);

    float ambSpread = mix(15.0, 20.0, isStrong);
    ambSpread = mix(ambSpread, 11.5, isPill * step(minDim, 42.0));
    float ambShadow = exp(-max(dShadow, 0.0) / ambSpread) * smoothstep(-4.0, 4.0, d + 2.5) * quadFade;
    float contactShadow = exp(-max(dContact, 0.0) / 4.2) * quadFade;

    float shadowAlphaLight = ambShadow * mix(0.16, 0.22, isStrong) + contactShadow * 0.085;
    float shadowAlphaDark  = ambShadow * mix(0.38, 0.50, isStrong) + contactShadow * 0.22;
    float shadowAlpha = mix(shadowAlphaLight, shadowAlphaDark, uTheme);
    vec3 shadowCol = mix(vec3(0.02, 0.19, 0.24), vec3(0.004, 0.018, 0.036), uTheme);

    if (d > aa && shadowAlpha < 0.002) {
        fragColor = vec4(0.0);
        return;
    }

    float insideMask = 1.0 - smoothstep(-aa * 0.55, aa * 0.55, d);
    if (insideMask <= 0.001) {
        float sa = shadowAlpha * qt_Opacity;
        fragColor = vec4(shadowCol * sa, sa);
        return;
    }

    // Analytic finite-difference outward SDF gradient
    float eps = 0.75;
    vec2 gradRaw = vec2(
        sdRoundedBox(p + vec2(eps, 0.0), b, radii) - sdRoundedBox(p - vec2(eps, 0.0), b, radii),
        sdRoundedBox(p + vec2(0.0, eps), b, radii) - sdRoundedBox(p - vec2(0.0, eps), b, radii)
    );
    float gLen = length(gradRaw);
    vec2 grad = gLen > 1e-4 ? (gradRaw / gLen) : vec2(0.0, -1.0);

    // Physical curved meniscus bevel profile along outer 22-35% rim
    float bevelPx = clamp(minDim * 0.24, 16.0, 38.0);
    bevelPx = mix(bevelPx, clamp(minDim * 0.35, 9.5, 20.0), isPill);
    bevelPx = mix(bevelPx, clamp(minDim * 0.28, 12.0, 24.0), isUser);
    bevelPx = mix(bevelPx, clamp(minDim * 0.22, 16.0, 32.0), isStrong);

    float edgeDist = max(-d, 0.0);
    float t = clamp(edgeDist / bevelPx, 0.0, 1.0);
    float u = 1.0 - t;
    float domeH = sqrt(max(1.0 - u * u, 0.0));
    float bevelMask = smoothstep(1.0, 0.0, t);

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
    float opticalDepth = thicknessPx * (0.76 + 0.24 * domeH);

    // Qt 6 ShaderEffectSource uses top-left (0,0) -> bottom-right (1,1) (+y down)
    vec2 invRes = 1.0 / max(uResolution, vec2(1.0));
    vec2 baseUv = screenPx * invRes;

    vec2 shiftR = (refrR.xy / max(-refrR.z, 0.24)) * opticalDepth * invRes;
    vec2 shiftG = (refrG.xy / max(-refrG.z, 0.24)) * opticalDepth * invRes;
    vec2 shiftB = (refrB.xy / max(-refrB.z, 0.24)) * opticalDepth * invRes;

    vec2 uvR = baseUv + shiftR;
    vec2 uvG = baseUv + shiftG;
    vec2 uvB = baseUv + shiftB;

    float baseBlurPx = mix(0.60, 0.30, isPill);
    baseBlurPx = mix(baseBlurPx, 0.45, isUser);
    baseBlurPx = mix(baseBlurPx, 2.40, isStrong);
    float blurPx = baseBlurPx + pow(bevelMask, 1.6) * mix(1.05, 0.45, isPill);
    vec2 radiusUv = invRes * blurPx;

    vec3 refrCenter = sampleSoftDisc(uvG, radiusUv);
    float rChan = texture(uBackdrop, safeBackdropUv(uvR)).r;
    float bChan = texture(uBackdrop, safeBackdropUv(uvB)).b;
    vec3 refrCol = vec3(
        mix(refrCenter.r, rChan, dispMask * 0.90),
        refrCenter.g,
        mix(refrCenter.b, bChan, dispMask * 0.90)
    );

    float satBoost = mix(1.32, 1.40, isPill);
    refrCol = clamp(adjustSat(refrCol, satBoost), 0.0, 1.0);

    // Secondary internal meniscus reflection band (thick crystal double-contour)
    float innerWallBand = smoothstep(0.04, 0.26, t) * (1.0 - smoothstep(0.26, 0.78, t));
    float outerCausticRing = exp(-pow((t - 0.14) / 0.11, 2.0));
    vec2 reflUv = baseUv - shiftG * 0.42;
    vec3 reflCol = texture(uBackdrop, safeBackdropUv(reflUv)).rgb;
    refrCol = mix(refrCol, clamp(adjustSat(reflCol, 1.25) * 1.12, 0.0, 1.0), outerCausticRing * (1.0 - isStrong * 0.65) * 0.22);
    refrCol *= 1.0 + innerWallBand * mix(0.06, 0.18, uTheme);

    // Adaptive luminance-aware crystal water-film tint for crisp WCAG text contrast
    float bgLuma = dot(refrCol, vec3(0.2126, 0.7152, 0.0722));

    float lightBaseTint = mix(0.16, 0.12, isPill);
    lightBaseTint = mix(lightBaseTint, 0.20, isUser);
    lightBaseTint = mix(lightBaseTint, 0.58, isStrong);
    float lightAdapt = smoothstep(0.54, 0.16, bgLuma) * mix(0.36, 0.18, isStrong) * (1.0 - bevelMask * 0.45);
    float lightTintAmt = clamp(lightBaseTint + lightAdapt + uHover * 0.08, 0.0, 0.86);
    vec3 lightTintCol = mix(vec3(0.955, 0.994, 0.990), vec3(0.99, 0.998, 0.995), isUser * 0.5 + uHover * 0.35);

    float darkBaseTint = mix(0.18, 0.14, isPill);
    darkBaseTint = mix(darkBaseTint, 0.19, isUser);
    darkBaseTint = mix(darkBaseTint, 0.62, isStrong);
    float darkAdapt = smoothstep(0.24, 0.62, bgLuma) * mix(0.36, 0.18, isStrong) * (1.0 - bevelMask * 0.45);
    float darkTintAmt = clamp(darkBaseTint + darkAdapt - uHover * 0.03, 0.0, 0.86);
    vec3 darkTintCol = mix(vec3(0.014, 0.062, 0.098), vec3(0.036, 0.108, 0.156), isUser * 0.65);

    vec3 glassCol = mix(
        mix(refrCol, lightTintCol, lightTintAmt),
        mix(refrCol, darkTintCol, darkTintAmt),
        uTheme
    );

    glassCol += vec3(0.055, 0.095, 0.115) * isUser * uTheme * (1.0 - isStrong);
    glassCol += mix(vec3(0.05, 0.06, 0.06), vec3(0.07, 0.11, 0.13), uTheme) * uHover;

    vec3 coralWash = mix(vec3(0.98, 0.78, 0.72), vec3(0.92, 0.42, 0.33), uTheme);
    glassCol = mix(glassCol, coralWash, clamp(uWarmTint, 0.0, 1.0) * mix(0.22, 0.18, uTheme));

    // Schlick Fresnel + directional specular lighting
    vec3 V = vec3(0.0, 0.0, 1.0);
    float NdotV = clamp(dot(N, V), 0.0, 1.0);
    float fresnel = 0.04 + 0.96 * pow(1.0 - NdotV, 3.2);

    float shimmer = sin(uTime * 0.45) * 0.035;
    vec3 L1 = normalize(vec3(-0.62 + shimmer, -0.72, 0.34));
    vec3 L2 = normalize(vec3( 0.60 - shimmer,  0.72, 0.36));

    vec3 H1 = normalize(L1 + V);
    vec3 H2 = normalize(L2 + V);
    float specTop = pow(max(dot(N, H1), 0.0), mix(26.0, 34.0, isPill)) * bevelMask;
    float specBroad = pow(max(dot(N, H1), 0.0), 6.5) * (0.28 + 0.72 * bevelMask);
    float specBot = pow(max(dot(N, H2), 0.0), 18.0) * bevelMask;

    float diag = clamp(1.0 - ((normP.x * 0.5 + 0.5) * 0.52 + (normP.y * 0.5 + 0.5) * 0.48), 0.0, 1.0);
    float domeSheen = pow(diag, 2.4) * mix(0.08, 0.075, uTheme) * (1.0 - isStrong * 0.35);
    glassCol += vec3(0.96, 1.0, 1.0) * domeSheen;

    float rimAngle = dot(grad, normalize(vec2(-0.66, -0.75)));
    float topArc = smoothstep(-0.25, 0.92, rimAngle);
    float botArc = smoothstep(-0.20, 0.90, -rimAngle);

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
    glassCol += fresnelTint * fresnel * 0.28 * (0.35 + 0.65 * max(topArc, botArc * 0.75));
    glassCol += vec3(1.0, 0.998, 0.99) * specTop * mix(0.72, 0.56, uTheme);
    glassCol += vec3(0.92, 0.99, 1.0) * specBroad * mix(0.12, 0.11, uTheme);

    vec3 bounceCol = mix(vec3(0.82, 0.99, 0.97), vec3(0.42, 0.92, 0.96), uTheme);
    bounceCol = mix(bounceCol, vec3(1.0, 0.72, 0.62), uWarmTint * 0.55);
    glassCol += bounceCol * specBot * mix(0.44, 0.36, uTheme);

    float innerBotShadow = exp(-pow((edgeDist - 2.6) / 2.2, 2.0)) * smoothstep(0.05, 0.95, grad.y);
    glassCol *= 1.0 - innerBotShadow * mix(0.14, 0.22, uTheme);

    float outerLine = exp(-pow((edgeDist - 0.65) / 0.82, 2.0));
    float prismOuter = exp(-pow((edgeDist - 2.1) / 1.25, 2.0));
    float lineDir = 0.22 + topArc * 0.78 + botArc * 0.46;
    vec3 hairlineCol = mix(vec3(1.0, 1.0, 1.0), vec3(0.92, 0.98, 1.0), uTheme * 0.45);
    hairlineCol = mix(hairlineCol, vec3(1.0, 0.68, 0.58), uWarmTint * 0.55);
    glassCol += hairlineCol * outerLine * lineDir * mix(0.74, 0.50, uTheme);

    vec3 prismCol = mix(vec3(0.32, 0.92, 0.98), vec3(1.0, 0.56, 0.44), smoothstep(-0.6, 0.6, grad.x - grad.y));
    glassCol += prismCol * prismOuter * (topArc * 0.58 + botArc * 0.48) * mix(0.16, 0.18, uTheme);

    // Premultiplied alpha compositing for Qt Quick scene graph
    float outAlpha = clamp(mix(shadowAlpha, 1.0, insideMask) * qt_Opacity, 0.0, 1.0);
    vec3 outCol = mix(shadowCol * shadowAlpha, clamp(glassCol, 0.0, 1.0), insideMask) * qt_Opacity;
    fragColor = vec4(outCol, outAlpha);
}
