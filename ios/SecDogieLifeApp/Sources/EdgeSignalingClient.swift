import Foundation
import SecDogieLife

/// Wire-compatible compact StatePulse payload (strictly <= 256 UTF-8 bytes, zero plaintext).
public struct CompactStatePulse: Codable, Sendable, Equatable {
    public let node_id: String
    public let cognitive_mode: String
    public let world_model_ver: Int
    public let additive_pct: Double
    public let anchor_head_hex: String
    public let hlc_ms: Int64

    public init(
        nodeId: String,
        mode: CognitiveMode,
        worldModelVer: Int,
        additivePct: Double,
        anchorCount: Int,
        anchorHeadHex: String,
        hlcMs: Int64
    ) {
        _ = anchorCount
        self.node_id = String(nodeId.prefix(24))
        switch mode {
        case .taskPositive: self.cognitive_mode = "task_positive"
        case .dmn: self.cognitive_mode = "dmn"
        case .syntheticSleep: self.cognitive_mode = "synthetic_sleep"
        }
        self.world_model_ver = worldModelVer
        self.additive_pct = (additivePct * 10).rounded() / 10
        self.anchor_head_hex = String(anchorHeadHex.prefix(16))
        self.hlc_ms = hlcMs
    }

    public func encodedData() throws -> Data {
        let data = try JSONEncoder().encode(self)
        guard data.count <= 256 else {
            throw SignalingError.pulseExceeds256Bytes(data.count)
        }
        return data
    }
}

public struct RemoteTopologyNode: Sendable, Equatable {
    public let nodeId: String
    public let did: String
    public let role: String
    public let mode: String
    public let online: Bool
    public let anchorCount: Int
}

public enum SignalingError: Error, LocalizedError, Sendable {
    case invalidEndpoint(String)
    case pulseExceeds256Bytes(Int)
    case httpStatus(Int, String)
    case invalidResponse

    public var errorDescription: String? {
        switch self {
        case .invalidEndpoint(let raw): return "无效信令地址：\(raw)"
        case .pulseExceeds256Bytes(let n): return "StatePulse 超过 256 字节上限（\(n) B）"
        case .httpStatus(let code, let detail): return detail.isEmpty ? "边缘节点返回 HTTP \(code)" : "HTTP \(code)：\(detail)"
        case .invalidResponse: return "边缘节点响应格式异常"
        }
    }
}

public enum SignalingLinkState: Sendable, Equatable {
    case idle
    case connecting
    case reachable(latencyMs: Int)
    case authenticated(latencyMs: Int)
    case websocketConnected
    case offline(reason: String)

    var shortLabel: String {
        switch self {
        case .idle: return "本机离线就绪"
        case .connecting: return "连接中…"
        case .reachable(let ms): return "边缘可达 · \(ms) ms"
        case .authenticated(let ms): return "DID 已认证 · \(ms) ms"
        case .websocketConnected: return "WebSocket 已握手"
        case .offline(let r): return "本机离线 · \(r)"
        }
    }
}

/// Zero-plaintext HTTP / WebSocket signaling client targeting Cloudflare Edge (``ai.am000.dpdns.org`` / ``secdogie.com``).
/// Supports passwordless Ed25519 DID challenge/verify login and 6-digit pairing code claiming.
/// Never transmits user prompts, replies, or external API keys (fail-closed HTTP 400 on edge).
public actor EdgeSignalingClient {
    public static let defaultEndpoint = "https://ai.am000.dpdns.org"

    private var baseURLString: String
    private var sessionCookieHeader: String?
    private var wsTask: URLSessionWebSocketTask?
    private let session: URLSession

    public init(baseURLString: String = EdgeSignalingClient.defaultEndpoint) {
        self.baseURLString = baseURLString
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 6
        config.timeoutIntervalForResource = 12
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

    private func captureCookie(from response: HTTPURLResponse) {
        for (k, v) in response.allHeaderFields {
            if String(describing: k).lowercased() == "set-cookie" {
                let raw = String(describing: v)
                if let range = raw.range(of: "sd_session=") {
                    let tail = raw[range.lowerBound...]
                    let token = tail.split(separator: ";").first.map(String.init)
                    if let token, !token.isEmpty {
                        sessionCookieHeader = token
                    }
                }
            }
        }
    }

    /// Lightweight read-only HTTP probe against ``/api/auth/providers`` (or ``/api/downloads``).
    public func probeEdge() async -> SignalingLinkState {
        guard let url = URL(string: "\(baseURLString)/api/auth/providers") else {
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
                return sessionCookieHeader != nil ? .authenticated(latencyMs: ms) : .reachable(latencyMs: ms)
            }
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            return .offline(reason: "HTTP \(code)")
        } catch {
            return .offline(reason: "未联网")
        }
    }

    /// Passwordless Ed25519 DID login (zero OAuth dependency).
    public func authenticateDID(
        did: String,
        displayName: String,
        sign: @Sendable (Data) throws -> Data
    ) async throws -> SignalingLinkState {
        guard let chalURL = URL(string: "\(baseURLString)/api/auth/did/challenge"),
              let verURL = URL(string: "\(baseURLString)/api/auth/did/verify") else {
            throw SignalingError.invalidEndpoint(baseURLString)
        }
        let t0 = Date()
        var cReq = URLRequest(url: chalURL)
        cReq.httpMethod = "POST"
        cReq.setValue("application/json", forHTTPHeaderField: "Content-Type")
        cReq.httpBody = try JSONSerialization.data(withJSONObject: ["did": did])
        let (cData, cResp) = try await session.data(for: cReq)
        guard let cHttp = cResp as? HTTPURLResponse, (200..<300).contains(cHttp.statusCode) else {
            throw SignalingError.httpStatus((cResp as? HTTPURLResponse)?.statusCode ?? 0, "challenge failed")
        }
        guard let cObj = try JSONSerialization.jsonObject(with: cData) as? [String: Any],
              let challenge = cObj["challenge"] as? String,
              let challengeToken = cObj["challenge_token"] as? String else {
            throw SignalingError.invalidResponse
        }

        let sig = try sign(Data(challenge.utf8))
        let sigB64 = sig.base64EncodedString()

        var vReq = URLRequest(url: verURL)
        vReq.httpMethod = "POST"
        vReq.setValue("application/json", forHTTPHeaderField: "Content-Type")
        vReq.httpBody = try JSONSerialization.data(withJSONObject: [
            "did": did,
            "challenge": challenge,
            "challenge_token": challengeToken,
            "signature_b64": sigB64,
            "name": String(displayName.prefix(40)),
        ])
        let (_, vResp) = try await session.data(for: vReq)
        guard let vHttp = vResp as? HTTPURLResponse else {
            throw SignalingError.invalidResponse
        }
        guard (200..<300).contains(vHttp.statusCode) else {
            throw SignalingError.httpStatus(vHttp.statusCode, "verify failed")
        }
        captureCookie(from: vHttp)
        let ms = max(1, Int(Date().timeIntervalSince(t0) * 1000))
        return .authenticated(latencyMs: ms)
    }

    /// Claim a single-use 6-digit pairing code issued by a desktop ``secdogie-life`` node.
    public func claimPairCode(code: String, did: String, displayName: String) async throws -> String {
        guard let url = URL(string: "\(baseURLString)/api/auth/pair/claim") else {
            throw SignalingError.invalidEndpoint(baseURLString)
        }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "code": code.trimmingCharacters(in: .whitespacesAndNewlines),
            "did": did,
            "name": String(displayName.prefix(40)),
        ])
        let (data, resp) = try await session.data(for: req)
        guard let http = resp as? HTTPURLResponse else { throw SignalingError.invalidResponse }
        guard (200..<300).contains(http.statusCode) else {
            let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["error"] as? String ?? ""
            throw SignalingError.httpStatus(http.statusCode, msg)
        }
        captureCookie(from: http)
        let obj = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let paired = obj["paired_node"] as? [String: Any]
        return (paired?["label"] as? String) ?? (paired?["node_id"] as? String) ?? "已绑定"
    }

    /// Push a strictly <=256 B compact StatePulse to UserEdgeHub (zero plaintext).
    @discardableResult
    public func pushStatePulse(_ pulse: CompactStatePulse) async throws -> Int {
        let body = try pulse.encodedData()
        guard let url = URL(string: "\(baseURLString)/api/hub/pulse") else {
            throw SignalingError.invalidEndpoint(baseURLString)
        }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.httpBody = body
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let cookie = sessionCookieHeader {
            req.setValue(cookie, forHTTPHeaderField: "Cookie")
        }
        let (_, response) = try await session.data(for: req)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else {
            throw SignalingError.httpStatus(status, "pulse rejected")
        }
        return body.count
    }

    /// Fetch authenticated owned-node topology from ``/api/hub/topology``.
    public func fetchTopology() async -> [RemoteTopologyNode] {
        guard let url = URL(string: "\(baseURLString)/api/hub/topology") else { return [] }
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        if let cookie = sessionCookieHeader {
            req.setValue(cookie, forHTTPHeaderField: "Cookie")
        }
        do {
            let (data, resp) = try await session.data(for: req)
            guard let http = resp as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
                return []
            }
            guard let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let arr = obj["nodes"] as? [[String: Any]] else {
                return []
            }
            return arr.compactMap { item in
                guard let id = (item["node_id"] as? String) ?? (item["id"] as? String) else { return nil }
                return RemoteTopologyNode(
                    nodeId: id,
                    did: (item["did"] as? String) ?? id,
                    role: (item["role"] as? String) ?? "spoke",
                    mode: (item["mode"] as? String) ?? "dmn",
                    online: (item["online"] as? Bool) ?? true,
                    anchorCount: (item["anchor_count"] as? Int) ?? (item["anc"] as? Int) ?? 0
                )
            }
        } catch {
            return []
        }
    }

    /// Push base64-encoded 30-byte binary anchor slab envelope via zero-plaintext ``/api/hub/signal``.
    public func pushAnchorSlab(_ slab: Data, nodeId: String, merkleRoot: String) async {
        guard !slab.isEmpty, let cookie = sessionCookieHeader,
              let url = URL(string: "\(baseURLString)/api/hub/signal") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(cookie, forHTTPHeaderField: "Cookie")
        let payload: [String: Any] = [
            "from_node": nodeId,
            "to_node": "broadcast",
            "signal_type": "anchor_slab",
            "payload_e2ee": slab.base64EncodedString(),
            "did_signature": merkleRoot,
        ]
        req.httpBody = try? JSONSerialization.data(withJSONObject: payload)
        _ = try? await session.data(for: req)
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
        var req = URLRequest(url: url)
        if let cookie = sessionCookieHeader {
            req.setValue(cookie, forHTTPHeaderField: "Cookie")
        }
        let task = session.webSocketTask(with: req)
        wsTask = task
        task.resume()
        return .websocketConnected
    }

    public func disconnectSocket() {
        wsTask?.cancel(with: .normalClosure, reason: nil)
        wsTask = nil
    }
}
