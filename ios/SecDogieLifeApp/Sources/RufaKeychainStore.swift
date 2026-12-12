import Foundation
import Security

/// Strict Apple Security Keychain credential store for ``ADMIN_KEY`` and session token.
/// Credentials are NEVER written to ``UserDefaults`` or plaintext sandbox files.
final class RufaKeychainStore: Sendable {
    static let shared = RufaKeychainStore()

    private let service = "com.secdogie.life.rufa.edge"
    private let adminKeyAccount = "edge_admin_key"
    private let sessionTokenAccount = "edge_session_token"

    private init() {}

    func saveAdminKey(_ key: String) -> Bool {
        saveString(key, account: adminKeyAccount)
    }

    func loadAdminKey() -> String? {
        loadString(account: adminKeyAccount)
    }

    func deleteAdminKey() {
        deleteItem(account: adminKeyAccount)
    }

    func saveSessionToken(_ token: String) -> Bool {
        saveString(token, account: sessionTokenAccount)
    }

    func loadSessionToken() -> String? {
        loadString(account: sessionTokenAccount)
    }

    func deleteSessionToken() {
        deleteItem(account: sessionTokenAccount)
    }

    func clearAllCredentials() {
        deleteAdminKey()
        deleteSessionToken()
    }

    private func saveString(_ value: String, account: String) -> Bool {
        guard let data = value.data(using: .utf8) else { return false }
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(query as CFDictionary)

        var attrs = query
        attrs[kSecValueData as String] = data
        attrs[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        let status = SecItemAdd(attrs as CFDictionary, nil)
        return status == errSecSuccess
    }

    private func loadString(account: String) -> String? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        guard status == errSecSuccess, let data = result as? Data else {
            return nil
        }
        return String(data: data, encoding: .utf8)
    }

    private func deleteItem(account: String) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(query as CFDictionary)
    }
}
