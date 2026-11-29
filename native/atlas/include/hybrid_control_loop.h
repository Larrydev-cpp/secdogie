#pragma once

// Zero-pixel, zero-MCP semantic control loop.
//
// Execution priority (semantic-first, kernel-free HID fallback):
//   Windows : UIA Control Patterns (Invoke / Toggle / Value / SelectionItem /
//             ExpandCollapse) -> optional SendInput HID fallback with explicit
//             UIPI `input_blocked` reporting (never silent fake success).
//   macOS   : Mandatory AXIsProcessTrusted() guard -> AXUIElementPerformAction /
//             AXUIElementSetAttributeValue -> optional CGEventPost fallback.
//   Linux   : AT-SPI2 Action / Session D-Bus -> Wayland RemoteDesktop Portal +
//             libei (legacy split /dev/uinput fallback).
//
// Verification: strictly structural via ShadowSemanticTree condition_variable
// (zero-sleep event wakeup) or PostVerifyFn, with automatic RollbackFn on
// timeout/assertion failure (StepStatus::RolledBack). Screen pixel capture is
// permanently disabled in Atlas (zero-pixel red line).

#include "privilege_error.h"
#include "process_perception.h"

#include <cstdint>
#include <functional>
#include <string>
#include <vector>

namespace secdogie::atlas {

class ShadowSemanticTree;

enum class ActionKind {
  Invoke,
  Toggle,
  Read,
  Confirm,
  SetValue,
  Select,
  Expand,
  Collapse,
};

enum class StepStatus {
  Pending,
  Perceiving,
  Targeting,
  SnapshotBefore,
  Executing,
  SnapshotAfter,
  Verifying,
  Confirmed,
  Retrying,
  Fallback,
  Blocked,
  Failed,
  Passed,
  RolledBack
};

struct LoopAction {
  std::string id;
  std::wstring label;
  ActionKind kind = ActionKind::Invoke;
  Selector selector;
  std::string semantic_path;  // Optional O(1) UIMacroCache deterministic path
  std::wstring value_text;    // Payload for ActionKind::SetValue
  bool high_risk = false;
  bool has_point = false;
  std::int32_t x = 0;
  std::int32_t y = 0;
};

struct Framebuffer {
  std::int32_t width = 0;
  std::int32_t height = 0;
  std::vector<std::uint8_t> bgra;  // pure in-memory buffer for legacy synthetic unit tests
};

struct LoopStep {
  std::string action_id;
  StepStatus status = StepStatus::Pending;
  PerceptionMode mode = PerceptionMode::Uia;
  std::wstring target_name;
  Rect target_bounds;
  std::string resolved_path;
  bool path_cache_hit = false;
  bool path_refreshed = false;
  bool input_blocked = false;
  double diff_ratio = 0;
  std::string detail;
  std::uint32_t elapsed_ms = 0;
};

struct LoopConfig {
  double diff_threshold = 0.012;
  int max_retries = 2;
  bool vision_fallback = true;
  bool memory_fallback = true;
  bool operator_confirmed = false;
  bool allow_hid_fallback = true;
  int capture_pad_px = 8;
  std::uint32_t post_verify_timeout_ms = 500;
  std::uint32_t target_pid = 0;  // 0 = active / foreground pid
};

class PixelDiff {
 public:
  static double ChangedRatio(const Framebuffer& a, const Framebuffer& b);
  static std::string Hash(const Framebuffer& fb);
};

// "uia+sendinput" | "ax-press" | "atspi2+libei"
const char* MutationBackendName() noexcept;
bool MutationUsesHid() noexcept;

class HybridControlLoop {
 public:
  using CaptureFn = std::function<Result<Framebuffer>(const Rect&)>;
  using ExecuteFn = std::function<PrivilegeError(const ControlNode&, const LoopAction&)>;
  using PostVerifyFn =
      std::function<bool(const PerceptionSnapshot&, const ControlNode&, const LoopAction&)>;
  using RollbackFn = std::function<PrivilegeError(const ControlNode&, const LoopAction&)>;
  using SinkFn = std::function<void(const LoopStep&)>;

  HybridControlLoop(ProcessPerception perception, LoopConfig config);

  void SetCapture(CaptureFn fn) { capture_ = std::move(fn); }
  void SetExecute(ExecuteFn fn) { execute_ = std::move(fn); }
  void SetPostVerify(PostVerifyFn fn) { post_verify_ = std::move(fn); }
  void SetRollback(RollbackFn fn) { rollback_ = std::move(fn); }
  void SetShadowTree(ShadowSemanticTree* tree) { shadow_tree_ = tree; }

  LoopStep Run(const LoopAction& action, SinkFn sink = {});

  const PerceptionSnapshot& last_snapshot() const { return last_; }
  void SetLastSnapshot(PerceptionSnapshot s) { last_ = std::move(s); }
  LoopConfig& config() { return config_; }

  // Zero-pixel policy: screen and window pixel capture are permanently disabled.
  static Result<Framebuffer> CaptureScreen(const Rect& r);
  static Result<Framebuffer> CaptureWindow(std::uint64_t hwnd);

  // Semantic-first default executor with optional kernel-free HID fallback.
  static PrivilegeError ExecuteDefault(const ControlNode& target,
                                       const LoopAction& action);
  static PrivilegeError ExecuteSemanticOrHid(const ControlNode& target,
                                             const LoopAction& action,
                                             bool allow_hid_fallback,
                                             bool* hid_used = nullptr);

 private:
  ProcessPerception perception_;
  LoopConfig config_;
  PerceptionSnapshot last_;
  ShadowSemanticTree* shadow_tree_ = nullptr;
  CaptureFn capture_;
  ExecuteFn execute_;
  PostVerifyFn post_verify_;
  RollbackFn rollback_;
};

const char* StepStatusName(StepStatus s) noexcept;

}  // namespace secdogie::atlas
