#pragma once

// Process + window + UI semantic tree perception (strictly zero-pixel, zero-MCP).
//
// Three first-class operator OSes, same source:
//   Windows : Single-IPC IUIAutomationCacheRequest (TreeScope_Element |
//             TreeScope_Subtree, ControlViewCondition, AutomationElementMode_None)
//             with zero-IPC GetCachedChildren() traversal, Chromium/Electron
//             WM_GETOBJECT wakeup, optional read-only Java Access Bridge, and
//             MSAA fallback.
//   macOS   : Batch AXUIElementCopyMultipleAttributeValues (single Mach IPC)
//             with strict AXIsProcessTrusted() verification. Zero screen capture.
//   Linux   : AT-SPI2 ControlView / /proc process list + read-only memory
//             inspect via process_vm_readv.
//
// PROCESS_VM_READ / mach_vm_read / process_vm_readv is used strictly read-only
// in memory_inspector.cpp — never to write, never to capture pixels.

#include "privilege_error.h"

#include <cstdint>
#include <string>
#include <vector>

namespace secdogie::atlas {

enum class PerceptionMode { Uia, VisionFallback, Memory };

enum class ControlRole {
  Window,
  Pane,
  Button,
  TabItem,
  TreeItem,
  Edit,
  Text,
  MenuItem,
  ToolBar,
  Custom
};

struct Rect {
  std::int32_t x = 0;
  std::int32_t y = 0;
  std::int32_t w = 0;
  std::int32_t h = 0;
};

inline bool RectValid(const Rect& r) noexcept { return r.w > 0 && r.h > 0; }

inline bool RectContains(const Rect& r, std::int32_t x, std::int32_t y) noexcept {
  return RectValid(r) && x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;
}

struct ProcessInfo {
  std::uint32_t pid = 0;
  std::wstring image;
  std::uint32_t session_id = 0;
};

struct WindowInfo {
  std::uint64_t hwnd = 0;
  std::uint32_t pid = 0;
  std::wstring title;
  std::wstring class_name;
  Rect bounds;
  bool visible = false;
};

struct ControlNode {
  std::string id;
  ControlRole role = ControlRole::Custom;
  std::wstring name;
  std::wstring automation_id;
  std::wstring value;
  std::string semantic_path;
  Rect bounds;
  std::uint32_t pid = 0;
  std::uint64_t hwnd = 0;
  bool enabled = true;
  std::vector<ControlNode> children;
};

struct Selector {
  std::wstring automation_id;
  std::wstring name;
  ControlRole role = ControlRole::Custom;
  bool has_role = false;
};

struct PerceptionSnapshot {
  PerceptionMode mode = PerceptionMode::Uia;
  ProcessInfo process;
  WindowInfo window;
  std::vector<ControlNode> controls;
  std::string detail;
};

struct ListedProcess {
  std::uint32_t pid = 0;
  std::uint32_t ppid = 0;
  std::wstring image;
  std::wstring cmdline;
  std::uint32_t session_id = 0;
  std::uint64_t rss_kb = 0;
  bool readable = true;
};

// Accessibility grants for the semantic pad. Strictly zero-pixel (never prompts
// for screen recording).
// pad: "ax" | "cgwindow" | "uia" | "atspi2" | "memory"
struct PadGrants {
  bool accessibility = false;
  bool screen_recording = false;
  std::string pad;
  std::string detail;
};

PadGrants QueryPadGrants() noexcept;
// macOS: AXIsProcessTrustedWithOptions(prompt) only (zero screen capture grant).
// Opens System Settings Accessibility pane if still untrusted. No-op elsewhere.
void RequestPadGrants();
// Window-level semantic pad (metadata bounds only — zero pixels).
std::vector<ControlNode> WindowPad(std::uint32_t pid);

// Deterministic semantic path helpers for O(1) ShadowSemanticTree / UIMacroCache lookup.
std::string BuildSemanticSegment(const ControlNode& node, std::size_t sibling_index = 0);
void AssignSemanticPaths(std::vector<ControlNode>& roots, const std::string& prefix = "");
bool IsChromiumWindowClass(const std::wstring& class_name) noexcept;
bool IsJavaWindowClass(const std::wstring& class_name) noexcept;

class ProcessPerception {
 public:
  static constexpr int kMaxTreeDepth = 40;
  static constexpr std::size_t kMaxTreeNodes = 4000;

  PerceptionSnapshot Snapshot();
  PerceptionSnapshot SnapshotPid(std::uint32_t pid);

  static std::vector<WindowInfo> ListWindows();

  static std::vector<ListedProcess> ListProcesses();

  static const ControlNode* Find(const std::vector<ControlNode>& roots,
                                 const Selector& selector);
  static const ControlNode* FindByPath(const std::vector<ControlNode>& roots,
                                       const std::string& semantic_path);
  static void Flatten(const std::vector<ControlNode>& roots,
                      std::vector<const ControlNode*>& out);
  // Deepest / smallest box containing (x, y).
  static const ControlNode* HitTest(const std::vector<ControlNode>& roots,
                                    std::int32_t x, std::int32_t y);

 private:
  PerceptionSnapshot SnapshotWindows();
  PerceptionSnapshot SnapshotLinux();
  PerceptionSnapshot SnapshotDarwin();
};

const char* RoleName(ControlRole r) noexcept;
ControlRole RoleFromUiaType(int control_type) noexcept;

}  // namespace secdogie::atlas
