import MetalKit
import QuartzCore
import SwiftUI

/// Exact CPU-side uniform block mirrored 1:1 with ``RufaVortexShader.metal``.
struct RufaVortexUniforms {
    var resolution: SIMD2<Float>
    var time: Float
    var theme: Float
    var energy: Float
    var contraction: Float
    var intensity: Float
    var pad0: Float = 0
}

/// Full-bleed 60fps Metal Purple Fluid Vortex with automatic SwiftUI fallback
/// when Reduce Motion is enabled or Metal GPU is unavailable.
struct RufaVortexBackgroundView: View {
    let theme: RufaThemeMode
    let vortexEnergy: Double
    let vortexContraction: Double
    let intensity: Double
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Group {
            if reduceMotion || MTLCreateSystemDefaultDevice() == nil {
                staticFluidFallback
            } else {
                RufaVortexMetalRepresentable(
                    themeValue: theme == .darkPurple ? 1.0 : 0.0,
                    energy: Float(vortexEnergy),
                    contraction: Float(vortexContraction),
                    intensity: Float(intensity)
                )
            }
        }
        .ignoresSafeArea()
    }

    private var staticFluidFallback: some View {
        ZStack {
            LinearGradient(
                colors: theme == .darkPurple
                    ? [RufaPalette.darkVoid, RufaPalette.darkMid, RufaPalette.darkGlow]
                    : [RufaPalette.lightZenith, RufaPalette.lightMid, RufaPalette.lightDeep],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            RadialGradient(
                colors: [
                    RufaPalette.electricCyan.opacity(0.14 + 0.16 * vortexContraction),
                    Color.clear,
                ],
                center: .center,
                startRadius: 12,
                endRadius: 260
            )
        }
    }
}

private struct RufaVortexMetalRepresentable: UIViewRepresentable {
    let themeValue: Float
    let energy: Float
    let contraction: Float
    let intensity: Float

    func makeCoordinator() -> Coordinator {
        Coordinator()
    }

    func makeUIView(context: Context) -> MTKView {
        let view = MTKView()
        view.device = MTLCreateSystemDefaultDevice()
        view.framebufferOnly = true
        view.preferredFramesPerSecond = 60
        view.isPaused = false
        view.enableSetNeedsDisplay = false
        view.colorPixelFormat = .bgra8Unorm
        view.clearColor = MTLClearColor(red: 0.047, green: 0.024, blue: 0.094, alpha: 1.0)
        view.delegate = context.coordinator
        context.coordinator.configure(device: view.device, pixelFormat: view.colorPixelFormat)
        return view
    }

    func updateUIView(_ uiView: MTKView, context: Context) {
        context.coordinator.targetTheme = themeValue
        context.coordinator.targetEnergy = energy
        context.coordinator.targetContraction = contraction
        context.coordinator.intensity = intensity
    }

    final class Coordinator: NSObject, MTKViewDelegate {
        private var commandQueue: MTLCommandQueue?
        private var pipelineState: MTLRenderPipelineState?
        private let startTime = CACurrentMediaTime()

        var targetTheme: Float = 1.0
        var targetEnergy: Float = 0.22
        var targetContraction: Float = 0.16
        var intensity: Float = 0.85

        private var currentTheme: Float = 1.0
        private var currentEnergy: Float = 0.22
        private var currentContraction: Float = 0.16

        func configure(device: MTLDevice?, pixelFormat: MTLPixelFormat) {
            guard let device else { return }
            commandQueue = device.makeCommandQueue()

            let library: MTLLibrary?
            if let defaultLib = device.makeDefaultLibrary(),
               defaultLib.makeFunction(name: "rufaVortexVertex") != nil,
               defaultLib.makeFunction(name: "rufaVortexFragment") != nil {
                library = defaultLib
            } else {
                library = try? device.makeLibrary(source: Self.embeddedFallbackMSL, options: nil)
            }

            guard let lib = library,
                  let vert = lib.makeFunction(name: "rufaVortexVertex"),
                  let frag = lib.makeFunction(name: "rufaVortexFragment") else {
                return
            }

            let desc = MTLRenderPipelineDescriptor()
            desc.vertexFunction = vert
            desc.fragmentFunction = frag
            desc.colorAttachments[0].pixelFormat = pixelFormat
            pipelineState = try? device.makeRenderPipelineState(descriptor: desc)
        }

        func mtkView(_ view: MTKView, drawableSizeWillChange size: CGSize) {}

        func draw(in view: MTKView) {
            guard let pipelineState,
                  let commandQueue,
                  let passDesc = view.currentRenderPassDescriptor,
                  let drawable = view.currentDrawable,
                  let cmdBuf = commandQueue.makeCommandBuffer(),
                  let encoder = cmdBuf.makeRenderCommandEncoder(descriptor: passDesc) else {
                return
            }

            // Smooth spring-damped interpolation between idle and inward-vortex states
            currentTheme += (targetTheme - currentTheme) * 0.10
            currentEnergy += (targetEnergy - currentEnergy) * 0.12
            currentContraction += (targetContraction - currentContraction) * 0.12

            var uniforms = RufaVortexUniforms(
                resolution: SIMD2<Float>(Float(max(1, view.drawableSize.width)), Float(max(1, view.drawableSize.height))),
                time: Float(CACurrentMediaTime() - startTime),
                theme: currentTheme,
                energy: currentEnergy,
                contraction: currentContraction,
                intensity: max(0.15, min(1.0, intensity))
            )

            encoder.setRenderPipelineState(pipelineState)
            encoder.setFragmentBytes(&uniforms, length: MemoryLayout<RufaVortexUniforms>.stride, index: 0)
            encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
            encoder.endEncoding()
            cmdBuf.present(drawable)
            cmdBuf.commit()
        }

        /// Minimal fallback MSL source guaranteeing runtime pipeline creation even if default.metallib is absent.
        private static let embeddedFallbackMSL = """
        #include <metal_stdlib>
        using namespace metal;
        struct RufaVortexUniforms {
            float2 resolution; float time; float theme; float energy; float contraction; float intensity; float _pad0;
        };
        struct VertexOut { float4 position [[position]]; float2 uv; };
        vertex VertexOut rufaVortexVertex(uint id [[vertex_id]]) {
            constexpr float2 pos[3] = { float2(-1,-1), float2(3,-1), float2(-1,3) };
            VertexOut o; o.position = float4(pos[id], 0, 1); o.uv = pos[id] * 0.5 + 0.5; return o;
        }
        fragment float4 rufaVortexFragment(VertexOut in [[stage_in]], constant RufaVortexUniforms &u [[buffer(0)]]) {
            float2 p = (in.uv - 0.5) * float2(max(u.resolution.x / max(u.resolution.y, 1.0), 0.56), 1.0);
            float r = length(p);
            float ang = atan2(p.y, p.x);
            float swirl = sin(ang * 2.0 - log(r + 0.18) * 3.4 - u.time * (0.35 + u.contraction * 0.9) * u.intensity);
            float3 darkCol = mix(float3(0.047, 0.024, 0.094), float3(0.24, 0.11, 0.44), smoothstep(-0.2, 0.9, swirl) * (1.0 - smoothstep(0.2, 1.1, r)));
            darkCol += float3(0.0, 0.65, 1.0) * pow(clamp(1.0 - abs(swirl), 0.0, 1.0), 8.0) * (0.14 + 0.40 * u.contraction);
            float3 lightCol = mix(float3(0.949, 0.925, 1.0), float3(0.749, 0.643, 1.0), smoothstep(0.05, 0.95, r));
            lightCol += float3(0.0, 0.55, 1.0) * pow(clamp(1.0 - abs(swirl), 0.0, 1.0), 8.0) * (0.12 + 0.30 * u.contraction);
            return float4(mix(lightCol, darkCol, u.theme), 1.0);
        }
        """
    }
}
