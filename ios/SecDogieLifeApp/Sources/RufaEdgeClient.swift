import Foundation

/// Normalized Cloudflare Edge Brain API responses matching ``site/worker.js`` & ``site/edge_brain_do.js``.
struct RufaEdgeAuthResponse: Decodable, Sendable {
    let authenticated: Bool
    let brand: String?
    let version: String?
    let scope: String?
    let token: String?
}

struct RufaEdgeMorphPayload: Decodable, Sendable {
    let state: String?
    let acceptsHeavyReasoning: Bool?

    enum CodingKeys: String, CodingKey {
        case state
        case acceptsHeavyReasoning = "accepts_heavy_reasoning"
    }
}

struct RufaEdgeR2Payload: Decodable, Sendable {
    let bound: Bool?
    let sourceMode: String?
    let peakMemoryBytes: Int?
    let rangeRequests: Int?

    enum CodingKeys: String, CodingKey {
        case bound
        case sourceMode = "source_mode"
        case peakMemoryBytes = "peak_memory_bytes"
        case rangeRequests = "range_requests"
    }
}

struct RufaEdgeCrawlerPayload: Decodable, Sendable {
    let enabled: Bool?
    let pagesDigested: Int?
    let blockedAttempts: Int?
    let lastHost: String?

    enum CodingKeys: String, CodingKey {
        case enabled
        case pagesDigested = "pages_digested"
        case blockedAttempts = "blocked_attempts"
        case lastHost = "last_host"
    }
}

struct RufaEdgeMemory15BPayload: Decodable, Sendable {
    let activeCount: Int?
    let slabBytes: Int?
    let legacy30BEquivalentBytes: Int?
    let prunedSlots: Int?

    enum CodingKeys: String, CodingKey {
        case activeCount = "active_count"
        case slabBytes = "slab_bytes"
        case legacy30BEquivalentBytes = "legacy_30b_equivalent_bytes"
        case prunedSlots = "pruned_slots"
    }
}

struct RufaSocraticAuditItem: Decodable, Identifiable, Equatable, Sendable {
    let actionId: String?
    let targetHost: String?
    let targetPath: String?
    let httpMethod: String?
    let allowed: Bool?
    let decision: String?
    let reasonCode: String?
    let violations: [String]?
    let hlcTs: Int?

    var id: String {
        actionId ?? "\(targetHost ?? "edge")-\(hlcTs ?? 0)-\(reasonCode ?? "audit")"
    }

    var isAllowed: Bool {
        if let decision { return decision.lowercased() == "allow" }
        return allowed ?? false
    }

    var summaryReason: String {
        if let reasonCode, !reasonCode.isEmpty { return reasonCode }
        if let first = violations?.first, !first.isEmpty { return first }
        return isAllowed ? "compliant_readonly_public" : "counterfactual_socratic_blocked"
    }

    enum CodingKeys: String, CodingKey {
        case actionId = "action_id"
        case targetHost = "target_host"
        case targetPath = "target_path"
        case httpMethod = "http_method"
        case allowed
        case decision
        case reasonCode = "reason_code"
        case violations
        case hlcTs = "hlc_ts"
    }
}

struct RufaEdgeStateResponse: Decodable, Sendable {
    let ok: Bool?
    let brand: String?
    let version: String?
    let hlc: Int?
    let alarmCount: Int?
    let morph: RufaEdgeMorphPayload?
    let r2Plates: RufaEdgeR2Payload?
    let crawler: RufaEdgeCrawlerPayload?
    let memory15b: RufaEdgeMemory15BPayload?
    let socraticAuditLog: [RufaSocraticAuditItem]?
    let federationPeers: [String]?

    enum CodingKeys: String, CodingKey {
        case ok, brand, version, hlc, morph, crawler
        case alarmCount = "alarm_count"
        case r2Plates = "r2_plates"
        case memory15b = "memory_15b"
        case socraticAuditLog = "socratic_audit_log"
        case federationPeers = "federation_peers"
    }
}

struct RufaEdgeMessageResponse: Decodable, Sendable {
    let ok: Bool?
    let brand: String?
    let reply: String?
    let outcome: String?
    let anchor15bHex: String?
    let morphState: String?
    let delegateToLocalHost: Bool?

    enum CodingKeys: String, CodingKey {
        case ok, brand, reply, outcome
        case anchor15bHex = "anchor_15b_hex"
        case morphState = "morph_state"
        case delegateToLocalHost = "delegate_to_local_host"
    }
}

struct RufaProactiveEdgeEvent: Decodable, Identifiable, Equatable, Sendable {
    let id: String
    let kind: String?
    let dimension: String?
    let reasonCode: String?
    let anchor15bHex: String?

    enum CodingKeys: String, CodingKey {
        case id, kind, dimension
        case reasonCode = "reason_code"
        case anchor15bHex = "anchor_15b_hex"
    }
}

struct RufaStreamPollResponse: Decodable, Sendable {
    let ok: Bool?
    let events: [RufaProactiveEdgeEvent]?
    let state: RufaEdgeStateResponse?
}

enum RufaEdgeClientError: LocalizedError {
    case invalidDomain
    case unauthorized
    case httpStatus(Int, String)
    case network(String)

    var errorDescription: String? {
        switch self {
        case .invalidDomain:
            return "请输入有效的 HTTPS 部署域名（例如 https://ai.am000.dpdns.org）。"
        case .unauthorized:
            return "ADMIN_KEY 校验未通过，请检查 Cloudflare Worker Secret 配置。"
        case let .httpStatus(code, detail):
            return "边缘节点返回 HTTP \(code)：\(detail)"
        case let .network(msg):
            return "无法连接到边缘域名：\(msg)"
        }
    }
}

/// Async/await client speaking the rufa v1.1 Edge Brain protocol (`X-Rufa-Client: ios/1.1`).
actor RufaEdgeClient {
    static let clientHeaderValue = "ios/1.1"
    private let session: URLSession

    init(session: URLSession? = nil) {
        if let session {
            self.session = session
        } else {
            let cfg = URLSessionConfiguration.ephemeral
            cfg.timeoutIntervalForRequest = 12
            cfg.timeoutIntervalForResource = 25
            self.session = URLSession(configuration: cfg)
        }
    }

    static func normalizeOrigin(_ raw: String) -> String? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let withScheme = trimmed.contains("://") ? trimmed : "https://\(trimmed)"
        guard let comps = URLComponents(string: withScheme),
              let scheme = comps.scheme?.lowercased(),
              (scheme == "https" || scheme == "http"),
              let host = comps.host, !host.isEmpty else {
            return nil
        }
        var out = "\(scheme)://\(host)"
        if let port = comps.port {
            out += ":\(port)"
        }
        return out
    }

    private func makeRequest(
        origin: String,
        path: String,
        method: String = "GET",
        bearer: String?,
        body: [String: Any]? = nil,
        accept: String = "application/json"
    ) throws -> URLRequest {
        guard let base = Self.normalizeOrigin(origin),
              let url = URL(string: "\(base)\(path)") else {
            throw RufaEdgeClientError.invalidDomain
        }
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.setValue(Self.clientHeaderValue, forHTTPHeaderField: "X-Rufa-Client")
        req.setValue(accept, forHTTPHeaderField: "Accept")
        if let bearer, !bearer.isEmpty {
            req.setValue("Bearer \(bearer)", forHTTPHeaderField: "Authorization")
        }
        if let body {
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try JSONSerialization.data(withJSONObject: body, options: [])
        }
        return req
    }

    /// Authenticate with `POST https://<domain>/api/edge/auth` (`Authorization: Bearer <ADMIN_KEY>`).
    func authenticate(origin: String, adminKey: String) async throws -> RufaEdgeAuthResponse {
        let key = adminKey.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !key.isEmpty else { throw RufaEdgeClientError.unauthorized }
        let req = try makeRequest(
            origin: origin,
            path: "/api/edge/auth",
            method: "POST",
            bearer: key,
            body: ["admin_key": key]
        )
        let (data, resp) = try await perform(req)
        if resp.statusCode == 401 { throw RufaEdgeClientError.unauthorized }
        guard (200..<300).contains(resp.statusCode) else {
            throw RufaEdgeClientError.httpStatus(resp.statusCode, String(data: data, encoding: .utf8) ?? "")
        }
        return try JSONDecoder().decode(RufaEdgeAuthResponse.self, from: data)
    }

    /// Fetch full W&P Edge Brain state via `GET /api/edge/state`.
    func fetchState(origin: String, bearer: String) async throws -> RufaEdgeStateResponse {
        let req = try makeRequest(origin: origin, path: "/api/edge/state", method: "GET", bearer: bearer)
        let (data, resp) = try await perform(req)
        if resp.statusCode == 401 { throw RufaEdgeClientError.unauthorized }
        guard (200..<300).contains(resp.statusCode) else {
            throw RufaEdgeClientError.httpStatus(resp.statusCode, "")
        }
        return try JSONDecoder().decode(RufaEdgeStateResponse.self, from: data)
    }

    /// Send a user message via `POST /api/edge/message` with automatic multi-domain failover.
    func sendMessage(
        domains: [String],
        bearer: String,
        message: String,
        locale: String = "zh"
    ) async throws -> (domain: String, response: RufaEdgeMessageResponse) {
        var lastError: Error = RufaEdgeClientError.invalidDomain
        for origin in domains {
            do {
                let req = try makeRequest(
                    origin: origin,
                    path: "/api/edge/message",
                    method: "POST",
                    bearer: bearer,
                    body: ["message": message, "locale": locale]
                )
                let (data, resp) = try await perform(req)
                if resp.statusCode == 401 { throw RufaEdgeClientError.unauthorized }
                if resp.statusCode == 503 {
                    // Worker morphed to EXTERNAL_SEARCH_INDEX -> automatically fail over to next domain!
                    lastError = RufaEdgeClientError.httpStatus(503, "morphed_offload")
                    continue
                }
                guard (200..<300).contains(resp.statusCode) else {
                    lastError = RufaEdgeClientError.httpStatus(resp.statusCode, "")
                    continue
                }
                let decoded = try JSONDecoder().decode(RufaEdgeMessageResponse.self, from: data)
                return (origin, decoded)
            } catch {
                lastError = error
            }
        }
        throw lastError
    }

    /// Poll `GET /api/edge/stream` (supports both SSE `text/event-stream` and JSON fallback).
    func pollStreamSnapshot(origin: String, bearer: String) async throws -> RufaStreamPollResponse {
        let req = try makeRequest(
            origin: origin,
            path: "/api/edge/stream?format=json",
            method: "GET",
            bearer: bearer
        )
        let (data, resp) = try await perform(req)
        if resp.statusCode == 401 { throw RufaEdgeClientError.unauthorized }
        guard (200..<300).contains(resp.statusCode) else {
            throw RufaEdgeClientError.httpStatus(resp.statusCode, "")
        }
        return try JSONDecoder().decode(RufaStreamPollResponse.self, from: data)
    }

    func updateCrawler(origin: String, bearer: String, enabled: Bool) async {
        guard let req = try? makeRequest(
            origin: origin,
            path: "/api/edge/crawler/config",
            method: "POST",
            bearer: bearer,
            body: ["enabled": enabled]
        ) else { return }
        _ = try? await perform(req)
    }

    func runDecaySweep(origin: String, bearer: String) async {
        guard let req = try? makeRequest(
            origin: origin,
            path: "/api/edge/decay/run",
            method: "POST",
            bearer: bearer,
            body: [:]
        ) else { return }
        _ = try? await perform(req)
    }

    func syncFederationPeers(origin: String, bearer: String, peers: [String]) async {
        guard let req = try? makeRequest(
            origin: origin,
            path: "/api/edge/federation",
            method: "POST",
            bearer: bearer,
            body: ["peers": peers]
        ) else { return }
        _ = try? await perform(req)
    }

    private func perform(_ req: URLRequest) async throws -> (Data, HTTPURLResponse) {
        do {
            let (data, rawResp) = try await session.data(for: req)
            guard let http = rawResp as? HTTPURLResponse else {
                throw RufaEdgeClientError.network("invalid_http_response")
            }
            return (data, http)
        } catch let err as RufaEdgeClientError {
            throw err
        } catch {
            throw RufaEdgeClientError.network(error.localizedDescription)
        }
    }
}
