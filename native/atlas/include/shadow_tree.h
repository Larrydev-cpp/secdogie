#pragma once

// Event-driven local ShadowSemanticTree (zero-pixel, < 1ms read latency).
//
// Maintains an in-memory semantic control forest guarded by a std::shared_mutex
// plus O(1) hash indices (semantic_path -> ControlNode, automation_id -> paths)
// and a std::condition_variable_any for zero-sleep event-driven Post-verify.
//
// OS native event backends (ShadowTreeWatcher):
//   Windows : IUIAutomation FocusChanged / StructureChanged / PropertyChanged
//             event handlers bound directly to a reusable IUIAutomationCacheRequest
//             (ControlView + 6 core properties).
//   macOS   : AXObserver + batch AXUIElementCopyMultipleAttributeValues with
//             mandatory AXIsProcessTrusted() guard (never silent drop).
//   Linux   : AT-SPI2 ControlView incremental cache / event feed.

#include "privilege_error.h"
#include "process_perception.h"

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <memory>
#include <shared_mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

namespace secdogie::atlas {

class ShadowSemanticTree {
 public:
  using VerifyPred = std::function<bool(const PerceptionSnapshot&)>;

  ShadowSemanticTree() = default;

  // Replace an entire PID's semantic tree, rebuild O(1) indices, bump version,
  // and wake any waiting Post-verify condition variables.
  std::uint64_t ReplaceTree(std::uint32_t pid, PerceptionSnapshot snap);

  // Incrementally insert or update a single node (e.g. PropertyChanged /
  // StructureChanged). If `parent_path` is empty or not found, updates root or
  // appends as a top-level node for `pid`.
  std::uint64_t UpsertNode(std::uint32_t pid, const std::string& parent_path,
                           ControlNode node);

  // Incrementally remove a node and its subtree by semantic_path.
  std::uint64_t RemoveSubtree(std::uint32_t pid, const std::string& semantic_path);

  // Update the currently focused node path (FocusChanged).
  std::uint64_t SetFocusPath(std::uint32_t pid, const std::string& semantic_path);

  // Sub-millisecond shared-lock reads from local C++ RAM (zero IPC).
  PerceptionSnapshot ReadSnapshot(std::uint32_t pid = 0) const;

  // Read only nodes modified strictly after `since_version` (delta snapshot).
  std::vector<ControlNode> ReadDeltaNodes(std::uint32_t pid,
                                          std::uint64_t since_version,
                                          std::uint64_t* out_version = nullptr) const;

  // O(1) hash-table lookup by deterministic semantic_path (for UIMacroCache).
  bool FindByPath(const std::string& semantic_path, ControlNode* out) const;

  // Selector lookup: O(1) fast path on automation_id index, tree fallback.
  bool FindBySelector(const Selector& selector, ControlNode* out,
                      std::uint32_t pid = 0) const;

  std::uint64_t Version() const;
  std::string FocusedPath() const;
  std::uint32_t ActivePid() const;
  std::size_t NodeCount() const;

  // Event-driven Post-verify wait: wakes immediately via condition_variable_any
  // when `version_ > since_version` and `pred(snapshot)` becomes true.
  // Never uses fixed-sleep polling. Returns false on timeout.
  bool WaitForChange(std::uint64_t since_version, std::uint32_t timeout_ms,
                     const VerifyPred& pred, std::uint32_t pid = 0,
                     PerceptionSnapshot* out_snapshot = nullptr) const;

 private:
  void RebuildIndicesLocked();
  void IndexNodeRecursiveLocked(const ControlNode& node, std::uint64_t ver);
  static bool UpsertInVector(std::vector<ControlNode>& nodes,
                             const std::string& parent_path,
                             const ControlNode& node, bool* updated);
  static bool RemoveInVector(std::vector<ControlNode>& nodes,
                             const std::string& semantic_path);

  mutable std::shared_mutex mu_;
  mutable std::condition_variable_any cv_;
  std::uint64_t version_ = 0;
  std::uint32_t active_pid_ = 0;
  std::string focused_path_;
  std::unordered_map<std::uint32_t, PerceptionSnapshot> trees_;
  std::unordered_map<std::string, ControlNode> path_index_;
  std::unordered_map<std::string, std::vector<std::string>> auto_id_index_;
  std::unordered_map<std::string, std::uint64_t> path_version_;
};

// Cross-platform OS event subscription driver feeding ShadowSemanticTree.
class ShadowTreeWatcher {
 public:
  explicit ShadowTreeWatcher(ShadowSemanticTree* tree);
  ~ShadowTreeWatcher();

  ShadowTreeWatcher(const ShadowTreeWatcher&) = delete;
  ShadowTreeWatcher& operator=(const ShadowTreeWatcher&) = delete;

  PrivilegeError Start(std::uint32_t target_pid = 0);
  void Stop();
  bool Running() const noexcept { return running_.load(); }
  static const char* BackendName() noexcept;

 private:
  ShadowSemanticTree* tree_;
  std::atomic<bool> running_{false};
  std::atomic<bool> stop_requested_{false};
  std::thread worker_;
  struct PlatformState;
  std::unique_ptr<PlatformState> platform_;
};

}  // namespace secdogie::atlas
