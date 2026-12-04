import Foundation
import SecDogieLife

/// Wire-compatible compact StatePulse payload (strictly <= 256 UTF-8 bytes, zero plaintext).
public struct CompactStatePulse: Codable, Sendable, Equatable {
    public let v: Int
    public let n: String
    public let m: String
    public let wm: Int
    public let cap: Double
    public let anc: Int
    public let head: String
    public let hlc: Int64

    public init(
        nodeId: String,
        mode: CognitiveMode,
        worldModelVer: Int,
        additivePct: Double,
        anchorCount: Int,
        anchorHeadHex: String,
        hlcMs: Int64
    ) {
        self.v = 1
        self.n = String(nodeId.prefix(24))
        switch mode {
        case .taskPositive: self.m = "task_positive"
        case .dmn: self.m = "dmn"
        case .syntheticSleep: self.m = "synthetic_sleep"
        }
        self.wm = worldModelVer
        self.cap = (additivePct * 10).rounded() / 10
        self.anc = anchorCount
        self.head = String(anchorHeadHex.prefix(16))
        self.hlc = hlcMs
    }

    public func encodedData() throws -> Data {
        let data = try JSONEncoder().encode(self)
        guard data.count <= 256 else {
            throw SignalingError.pulseExceeds256Bytes(data.count)
        }
        return data
    }
}

public enum SignalingError: Error, LocalizedError, Sendable {
    case invalidEndpoint(String)
    case pulseExceeds256Bytes(Int)
    case httpStatus(Int)

    public var errorDescription: String? {
        switch self {
        case .invalidEndpoint(let raw): return "无效信令地址：\(raw)"
        case .pulseExceeds256Bytes(let n): return "StatePulse 超过 256 字节上限（\(n) B）"
        case .httpStatus(let code): return "边缘节点返回 HTTP \(code)"
        }
    }
}

public enum SignalingLinkState: Sendable, Equatable {
    case idle
    case connecting
    case reachable(latencyMs: Int)
    case websocketConnected
    case offline(reason: String)

    var shortLabel: String {
        switch self {
        case .idle: return "待连接"
        case .connecting: return "连接中…"
        case .reachable(let ms): return "HTTPS 正常 · \(ms) ms"
        case .websocketConnected: return "WebSocket 已握手"
        case .offline(let r): return "离线本机 · \(r)"
        }
    }
}

/// Zero-plaintext HTTP / WebSocket signaling client targeting secdogie.com Cloudflare Edge.
/// Never transmits user prompts, replies, or external API keys (fail-closed HTTP 400 on edge).
public actor EdgeSignalingClient {
    private var baseURLString: String = "https://secdogie.com"
    private var wsTask: URLSessionWebSocketTask?
    private let session: URLSession

    public init(baseURLString: String = "https://secdogie.com") {
        self.baseURLString = baseURLString
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 8
        config.timeoutIntervalForResource = 15
        config.waitsForConnectivity = false
        self.session = URLSession(configuration: config)
    }

    public func updateEndpoint(_ raw: String) {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        if !trimmed.isEmpty {
            baseURLString = trimmed
        }
    }

    public func currentEndpoint() -> String {
        baseURLString
    }

    /// Lightweight read-only HTTP probe against ``/api/downloads`` (no credentials or plaintext sent).
    public func probeEdge() async -> SignalingLinkState {
        guard let url = URL(string: "\(baseURLString)/api/downloads") else {
            return .offline(reason: "地址格式错误")
        }
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        let t0 = Date()
        do {
            let (_, response) = try await session.data(for: req)
            let ms = max(1, Int(Date().timeIntervalSince(t0) * 1000))
            if let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) {
                return .reachable(latencyMs: ms)
            }
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            return .offline(reason: "HTTP \(code)")
        } catch {
            return .offline(reason: "未联网")
        }
    }

    /// Push a strictly <=256 B compact StatePulse to UserEdgeHub (zero plaintext).
    public func pushStatePulse(_ pulse: CompactStatePulse, sessionCookie: String? = nil) async throws -> Int {
        let body = try pulse.encodedData()
        guard let url = URL(string: "\(baseURLString)/api/hub/pulse") else {
            throw SignalingError.invalidEndpoint(baseURLString)
        }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.httpBody = body
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let cookie = sessionCookie, !cookie.isEmpty {
            req.setValue("sd_session=\(cookie)", forHTTPHeaderField: "Cookie")
        }
        let (_, response) = try await session.data(for: req)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else {
            throw SignalingError.httpStatus(status)
        }
        return body.count
    }

    /// Open a zero-plaintext WebRTC signaling WebSocket channel (``wss://.../api/hub/ws``).
    public func connectSignalingSocket(roomPath: String = "/api/hub/ws") -> SignalingLinkState {
        disconnectSocket()
        let wsBase = baseURLString
            .replacingOccurrences(of: "https://", with: "wss://")
            .replacingOccurrences(of: "http://", with: "ws://")
        guard let url = URL(string: "\(wsBase)\(roomPath)") else {
            return .offline(reason: "无效 WS 地址")
        }
        let task = session.webSocketTask(with: url)
        wsTask = task
        task.resume()
        return .websocketConnected
    }

    public func disconnectSocket() {
        wsTask?.cancel(with: .normalClosure, reason: nil)
        wsTask = nil
    }
}
