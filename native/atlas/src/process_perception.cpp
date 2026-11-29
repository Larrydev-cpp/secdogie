#include "process_perception.h"

#include "unique_handle.h"
#include "utf.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <sstream>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <oleacc.h>
#include <oleauto.h>
#include <psapi.h>
#include <tlhelp32.h>
// UIAutomationClient.h only — do not also include UIAutomation.h /
// UIAutomationCore.h; that redefines IAnnotationProvider on MSVC.
#include <UIAutomationClient.h>
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "oleaut32.lib")
#pragma comment(lib, "oleacc.lib")
#pragma comment(lib, "psapi.lib")
#else
#include <cctype>
#include <cstdlib>
#include <dirent.h>
#include <fstream>
#include <iterator>
#include <unistd.h>
#if defined(__APPLE__)
#include <ApplicationServices/ApplicationServices.h>
#include <CoreServices/CoreServices.h>
#include <cstring>
#include <libproc.h>
#include <sys/sysctl.h>
#include <sys/syslimits.h>
#endif
#endif

namespace secdogie::atlas {
namespace {

#if defined(_WIN32)
std::string Narrow(const std::wstring& w) { return WideToUtf8(w); }
#endif

std::wstring FromUtf8(const std::string& s) { return Utf8ToWide(s); }

bool FoldEq(wchar_t a, wchar_t b) {
  if (a >= L'A' && a <= L'Z') a = static_cast<wchar_t>(a + 32);
  if (b >= L'A' && b <= L'Z') b = static_cast<wchar_t>(b + 32);
  return a == b;
}

bool Ieq(const std::wstring& a, const std::wstring& b) {
  if (a.size() != b.size()) return false;
  for (std::size_t i = 0; i < a.size(); ++i) {
    if (!FoldEq(a[i], b[i])) return false;
  }
  return true;
}

std::wstring FoldTrim(const std::wstring& s) {
  std::size_t a = 0;
  std::size_t b = s.size();
  while (a < b && (s[a] == L' ' || s[a] == L'\t' || s[a] == 0x3000)) ++a;
  while (b > a && (s[b - 1] == L' ' || s[b - 1] == L'\t' || s[b - 1] == 0x3000)) --b;
  std::wstring o;
  o.reserve(b - a);
  for (std::size_t i = a; i < b; ++i) {
    wchar_t c = s[i];
    if (c >= L'A' && c <= L'Z') c = static_cast<wchar_t>(c + 32);
    o.push_back(c);
  }
  return o;
}

bool ContainsI(const std::wstring& hay, const std::wstring& needle) {
  const std::wstring h = FoldTrim(hay);
  const std::wstring n = FoldTrim(needle);
  if (n.empty()) return false;
  if (n.size() == 1) return h == n;
  if (n.size() > h.size()) return false;
  return h.find(n) != std::wstring::npos;
}

bool NameHit(const ControlNode& n, const std::wstring& q) {
  return Ieq(n.name, q) || Ieq(n.automation_id, q) || ContainsI(n.name, q) ||
         ContainsI(n.automation_id, q);
}

bool NodeMatches(const ControlNode& n, const Selector& s) {
  if (s.automation_id.empty() && s.name.empty() && !s.has_role) return false;
  if (!s.automation_id.empty() && !Ieq(n.automation_id, s.automation_id) &&
      !ContainsI(n.automation_id, s.automation_id) && !ContainsI(n.name, s.automation_id)) {
    return false;
  }
  if (!s.name.empty() && !NameHit(n, s.name)) return false;
  if (s.has_role && n.role != s.role) return false;
  return true;
}

std::string SanitizePathToken(const std::string& raw) {
  std::string out;
  out.reserve(raw.size());
  for (unsigned char ch : raw) {
    if (ch == '/' || ch == '\r' || ch == '\n' || ch == '\t') {
      out.push_back('_');
    } else if (ch >= 32) {
      out.push_back(static_cast<char>(ch));
    }
  }
  if (out.size() > 64) out.resize(64);
  return out;
}

#if defined(_WIN32)
struct ComInit {
  ComInit() { CoInitializeEx(nullptr, COINIT_MULTITHREADED); }
  ~ComInit() { CoUninitialize(); }
};

Rect FromUiaRect(const RECT& r) {
  Rect o;
  o.x = r.left;
  o.y = r.top;
  o.w = r.right - r.left;
  o.h = r.bottom - r.top;
  return o;
}

std::wstring BstrToW(BSTR b) { return b ? std::wstring(b, SysStringLen(b)) : std::wstring(); }

ControlRole MapType(CONTROLTYPEID t) {
  switch (t) {
    case UIA_WindowControlTypeId: return ControlRole::Window;
    case UIA_PaneControlTypeId: return ControlRole::Pane;
    case UIA_ButtonControlTypeId: return ControlRole::Button;
    case UIA_TabItemControlTypeId: return ControlRole::TabItem;
    case UIA_TreeItemControlTypeId: return ControlRole::TreeItem;
    case UIA_EditControlTypeId: return ControlRole::Edit;
    case UIA_TextControlTypeId: return ControlRole::Text;
    case UIA_MenuItemControlTypeId: return ControlRole::MenuItem;
    case UIA_ToolBarControlTypeId: return ControlRole::ToolBar;
    default: return ControlRole::Custom;
  }
}

// Construct a reusable single-IPC batch cache request:
//   - TreeScope_Element | TreeScope_Subtree
//   - ControlViewCondition (skips purely decorative nodes)
//   - Only the 6 core semantic properties
//   - AutomationElementMode_None for pure perception reads (zero live COM proxies)
IUIAutomationCacheRequest* CreateBatchCacheRequest(IUIAutomation* uia, bool pure_read) {
  if (!uia) return nullptr;
  IUIAutomationCacheRequest* req = nullptr;
  if (FAILED(uia->CreateCacheRequest(&req)) || !req) return nullptr;

  req->put_TreeScope(static_cast<TreeScope>(TreeScope_Element | TreeScope_Subtree));
  IUIAutomationCondition* ctrl_cond = nullptr;
  if (SUCCEEDED(uia->get_ControlViewCondition(&ctrl_cond)) && ctrl_cond) {
    req->put_TreeFilter(ctrl_cond);
    ctrl_cond->Release();
  }
  req->AddProperty(UIA_NamePropertyId);
  req->AddProperty(UIA_ControlTypePropertyId);
  req->AddProperty(UIA_AutomationIdPropertyId);
  req->AddProperty(UIA_BoundingRectanglePropertyId);
  req->AddProperty(UIA_ValueValuePropertyId);
  req->AddProperty(UIA_IsEnabledPropertyId);
  if (pure_read) {
    req->put_AutomationElementMode(AutomationElementMode_None);
  }
  return req;
}

// Read properties purely from the already-cached COM snapshot (zero IPC!).
bool CachedElementOf(IUIAutomationElement* el, ControlNode* out, std::uint32_t pid,
                     std::uint64_t hwnd) {
  if (!el || !out) return false;
  CONTROLTYPEID type = 0;
  el->get_CachedControlType(&type);
  RECT r{};
  el->get_CachedBoundingRectangle(&r);
  const Rect bounds = FromUiaRect(r);

  BSTR name = nullptr;
  BSTR auto_id = nullptr;
  BOOL enabled = TRUE;
  el->get_CachedName(&name);
  el->get_CachedAutomationId(&auto_id);
  el->get_CachedIsEnabled(&enabled);

  VARIANT val{};
  VariantInit(&val);
  std::wstring value_str;
  if (SUCCEEDED(el->GetCachedPropertyValue(UIA_ValueValuePropertyId, &val))) {
    if (val.vt == VT_BSTR && val.bstrVal) {
      value_str = BstrToW(val.bstrVal);
    }
  }
  VariantClear(&val);

  out->role = MapType(type);
  out->name = BstrToW(name);
  out->automation_id = BstrToW(auto_id);
  out->value = std::move(value_str);
  out->bounds = bounds;
  out->pid = pid;
  out->hwnd = hwnd;
  out->enabled = enabled != FALSE;
  out->id = Narrow(out->automation_id.empty() ? out->name : out->automation_id);

  if (name) SysFreeString(name);
  if (auto_id) SysFreeString(auto_id);
  return RectValid(bounds) || !out->name.empty() || !out->automation_id.empty() ||
         !out->value.empty();
}

// Zero-IPC C++ in-memory traversal over GetCachedChildren().
void WalkCached(IUIAutomationElement* el, int depth, ControlNode* parent, std::uint32_t pid,
                std::uint64_t hwnd, std::size_t* remaining) {
  if (!el || !parent || !remaining || *remaining == 0) return;
  if (depth > ProcessPerception::kMaxTreeDepth) return;

  IUIAutomationElementArray* kids = nullptr;
  if (FAILED(el->GetCachedChildren(&kids)) || !kids) return;
  int n = 0;
  kids->get_Length(&n);
  for (int i = 0; i < n && *remaining > 0; ++i) {
    IUIAutomationElement* child = nullptr;
    if (FAILED(kids->GetElement(i, &child)) || !child) continue;
    ControlNode node;
    if (CachedElementOf(child, &node, pid, hwnd)) {
      --(*remaining);
      WalkCached(child, depth + 1, &node, pid, hwnd, remaining);
      parent->children.push_back(std::move(node));
    } else {
      WalkCached(child, depth + 1, parent, pid, hwnd, remaining);
    }
    child->Release();
  }
  kids->Release();
}

void FlattenCachedArray(IUIAutomationElementArray* arr, ControlNode* parent,
                        std::uint32_t pid, std::uint64_t hwnd, std::size_t* remaining) {
  if (!arr || !parent || !remaining || *remaining == 0) return;
  int n = 0;
  arr->get_Length(&n);
  for (int i = 0; i < n && *remaining > 0; ++i) {
    IUIAutomationElement* child = nullptr;
    if (FAILED(arr->GetElement(i, &child)) || !child) continue;
    ControlNode node;
    if (CachedElementOf(child, &node, pid, hwnd)) {
      --(*remaining);
      parent->children.push_back(std::move(node));
    }
    child->Release();
  }
}

// Wake lazy-loaded Chromium / Electron renderer accessibility trees via standard
// WM_GETOBJECT (OBJID_CLIENT + UiaRootObjectId == -25) — strictly read-only probe.
void WakeLazyAccessibilityTree(HWND hwnd) {
  if (!hwnd || !IsWindow(hwnd)) return;
  constexpr LPARAM kUiaRootObjectId = -25;
  DWORD_PTR res = 0;
  SendMessageTimeoutW(hwnd, WM_GETOBJECT, 0, static_cast<LPARAM>(OBJID_CLIENT),
                      SMTO_ABORTIFHUNG | SMTO_NORMAL, 80, &res);
  SendMessageTimeoutW(hwnd, WM_GETOBJECT, 0, kUiaRootObjectId,
                      SMTO_ABORTIFHUNG | SMTO_NORMAL, 80, &res);
}

// Optional read-only Java Access Bridge (WindowsAccessBridge-64.dll) adapter.
// Dynamically loaded on demand; zero writes, safe no-op if JAB is not installed.
bool TryJavaAccessBridgeReadOnly(HWND hwnd, ControlNode* window_node, std::uint32_t pid,
                                 std::size_t* remaining) {
  if (!hwnd || !window_node || !remaining || *remaining == 0) return false;
  HMODULE jab = LoadLibraryW(L"WindowsAccessBridge-64.dll");
  if (!jab) return false;
  using IsJavaWindowFn = BOOL(__cdecl*)(HWND);
  using GetCtxFn = BOOL(__cdecl*)(HWND, long*, std::int64_t*);
  using ReleaseCtxFn = void(__cdecl*)(long, std::int64_t);
  struct JabInfo {
    wchar_t name[1024];
    wchar_t description[1024];
    wchar_t role[256];
    wchar_t role_en_us[256];
    wchar_t states[256];
    wchar_t states_en_us[256];
    std::int32_t index_in_parent;
    std::int32_t children_count;
    std::int32_t x;
    std::int32_t y;
    std::int32_t width;
    std::int32_t height;
    BOOL accessible_component;
    BOOL accessible_action;
    BOOL accessible_selection;
    BOOL accessible_text;
    BOOL accessible_interfaces;
  };
  using GetInfoFn = BOOL(__cdecl*)(long, std::int64_t, JabInfo*);
  using GetChildFn = std::int64_t(__cdecl*)(long, std::int64_t, std::int32_t);

  auto is_java = reinterpret_cast<IsJavaWindowFn>(GetProcAddress(jab, "isJavaWindow"));
  auto get_ctx = reinterpret_cast<GetCtxFn>(GetProcAddress(jab, "getAccessibleContextFromHWND"));
  auto get_info = reinterpret_cast<GetInfoFn>(GetProcAddress(jab, "getAccessibleContextInfo"));
  auto get_child = reinterpret_cast<GetChildFn>(GetProcAddress(jab, "getAccessibleChildFromContext"));
  auto release_ctx = reinterpret_cast<ReleaseCtxFn>(GetProcAddress(jab, "releaseJavaObject"));
  if (!is_java || !get_ctx || !get_info || !get_child || !is_java(hwnd)) {
    FreeLibrary(jab);
    return false;
  }
  long vm_id = 0;
  std::int64_t root_ctx = 0;
  if (!get_ctx(hwnd, &vm_id, &root_ctx) || root_ctx == 0) {
    FreeLibrary(jab);
    return false;
  }
  JabInfo info{};
  bool populated = false;
  if (get_info(vm_id, root_ctx, &info)) {
    const int child_cap = (std::min)(info.children_count, 64);
    for (int i = 0; i < child_cap && *remaining > 0; ++i) {
      const std::int64_t child_ctx = get_child(vm_id, root_ctx, i);
      if (!child_ctx) continue;
      JabInfo ci{};
      if (get_info(vm_id, child_ctx, &ci)) {
        ControlNode n;
        n.name = ci.name;
        n.bounds = {ci.x, ci.y, ci.width, ci.height};
        n.pid = pid;
        n.hwnd = reinterpret_cast<std::uint64_t>(hwnd);
        n.role = ControlRole::Custom;
        if (ContainsI(ci.role_en_us, L"button")) n.role = ControlRole::Button;
        else if (ContainsI(ci.role_en_us, L"text")) n.role = ControlRole::Edit;
        else if (ContainsI(ci.role_en_us, L"menu")) n.role = ControlRole::MenuItem;
        n.id = Narrow(n.name);
        if (RectValid(n.bounds) || !n.name.empty()) {
          --(*remaining);
          window_node->children.push_back(std::move(n));
          populated = true;
        }
      }
      if (release_ctx) release_ctx(vm_id, child_ctx);
    }
  }
  if (release_ctx) release_ctx(vm_id, root_ctx);
  FreeLibrary(jab);
  return populated;
}

// Legacy Win32 MSAA / IAccessible read-only fallback when UIA yields 0 children.
bool FallbackMsaaReadOnly(HWND hwnd, ControlNode* window_node, std::uint32_t pid,
                          std::size_t* remaining) {
  if (!hwnd || !window_node || !remaining || *remaining == 0) return false;
  IAccessible* acc = nullptr;
  if (FAILED(AccessibleObjectFromWindow(hwnd, OBJID_CLIENT, IID_IAccessible,
                                        reinterpret_cast<void**>(&acc))) ||
      !acc) {
    return false;
  }
  LONG child_count = 0;
  if (FAILED(acc->get_accChildCount(&child_count)) || child_count <= 0) {
    acc->Release();
    return false;
  }
  const LONG want = (std::min)(child_count, static_cast<LONG>((std::min)(*remaining, std::size_t(128))));
  std::vector<VARIANT> children(static_cast<std::size_t>(want));
  for (auto& v : children) VariantInit(&v);
  LONG obtained = 0;
  bool populated = false;
  if (SUCCEEDED(AccessibleChildren(acc, 0, want, children.data(), &obtained)) && obtained > 0) {
    for (LONG i = 0; i < obtained && *remaining > 0; ++i) {
      ControlNode n;
      n.pid = pid;
      n.hwnd = reinterpret_cast<std::uint64_t>(hwnd);
      if (children[i].vt == VT_DISPATCH && children[i].pdispVal) {
        IAccessible* child_acc = nullptr;
        if (SUCCEEDED(children[i].pdispVal->QueryInterface(
                IID_IAccessible, reinterpret_cast<void**>(&child_acc))) &&
            child_acc) {
          VARIANT self_id{};
          self_id.vt = VT_I4;
          self_id.lVal = CHILDID_SELF;
          BSTR bname = nullptr;
          BSTR bval = nullptr;
          if (SUCCEEDED(child_acc->get_accName(self_id, &bname)) && bname) {
            n.name = BstrToW(bname);
            SysFreeString(bname);
          }
          if (SUCCEEDED(child_acc->get_accValue(self_id, &bval)) && bval) {
            n.value = BstrToW(bval);
            SysFreeString(bval);
          }
          long lx = 0, ly = 0, lw = 0, lh = 0;
          if (SUCCEEDED(child_acc->accLocation(&lx, &ly, &lw, &lh, self_id))) {
            n.bounds = {lx, ly, lw, lh};
          }
          n.id = Narrow(n.name);
          child_acc->Release();
        }
      } else if (children[i].vt == VT_I4) {
        BSTR bname = nullptr;
        if (SUCCEEDED(acc->get_accName(children[i], &bname)) && bname) {
          n.name = BstrToW(bname);
          SysFreeString(bname);
        }
        long lx = 0, ly = 0, lw = 0, lh = 0;
        if (SUCCEEDED(acc->accLocation(&lx, &ly, &lw, &lh, children[i]))) {
          n.bounds = {lx, ly, lw, lh};
        }
        n.id = Narrow(n.name);
      }
      if (RectValid(n.bounds) || !n.name.empty() || !n.value.empty()) {
        --(*remaining);
        window_node->children.push_back(std::move(n));
        populated = true;
      }
    }
  }
  for (auto& v : children) VariantClear(&v);
  acc->Release();
  return populated;
}

BOOL CALLBACK EnumProc(HWND hwnd, LPARAM lp) {
  auto* out = reinterpret_cast<std::vector<WindowInfo>*>(lp);
  if (!IsWindowVisible(hwnd)) return TRUE;
  wchar_t title[512];
  wchar_t cls[256];
  GetWindowTextW(hwnd, title, 512);
  GetClassNameW(hwnd, cls, 256);
  if (title[0] == 0) return TRUE;
  RECT r{};
  GetWindowRect(hwnd, &r);
  DWORD pid = 0;
  GetWindowThreadProcessId(hwnd, &pid);
  WindowInfo w;
  w.hwnd = reinterpret_cast<std::uint64_t>(hwnd);
  w.pid = pid;
  w.title = title;
  w.class_name = cls;
  w.bounds = {r.left, r.top, r.right - r.left, r.bottom - r.top};
  w.visible = true;
  out->push_back(std::move(w));
  return TRUE;
}
#endif

}  // namespace

const char* RoleName(ControlRole r) noexcept {
  switch (r) {
    case ControlRole::Window: return "Window";
    case ControlRole::Pane: return "Pane";
    case ControlRole::Button: return "Button";
    case ControlRole::TabItem: return "TabItem";
    case ControlRole::TreeItem: return "TreeItem";
    case ControlRole::Edit: return "Edit";
    case ControlRole::Text: return "Text";
    case ControlRole::MenuItem: return "MenuItem";
    case ControlRole::ToolBar: return "ToolBar";
    case ControlRole::Custom: return "Custom";
  }
  return "Custom";
}

ControlRole RoleFromUiaType(int control_type) noexcept {
#if defined(_WIN32)
  return MapType(static_cast<CONTROLTYPEID>(control_type));
#else
  (void)control_type;
  return ControlRole::Custom;
#endif
}

void ProcessPerception::Flatten(const std::vector<ControlNode>& roots,
                                std::vector<const ControlNode*>& out) {
  for (const auto& n : roots) {
    out.push_back(&n);
    Flatten(n.children, out);
  }
}

const ControlNode* ProcessPerception::Find(const std::vector<ControlNode>& roots,
                                           const Selector& selector) {
  std::vector<const ControlNode*> flat;
  Flatten(roots, flat);
  for (const ControlNode* n : flat) {
    if (NodeMatches(*n, selector)) return n;
  }
  return nullptr;
}

const ControlNode* ProcessPerception::HitTest(const std::vector<ControlNode>& roots,
                                              std::int32_t x, std::int32_t y) {
  const ControlNode* best = nullptr;
  std::int64_t best_area = 0;
  int best_depth = -1;
  const auto walk = [&](auto& self, const ControlNode& n, int depth) -> void {
    if (RectContains(n.bounds, x, y)) {
      const std::int64_t area =
          static_cast<std::int64_t>(n.bounds.w) * static_cast<std::int64_t>(n.bounds.h);
      if (!best || area < best_area || (area == best_area && depth > best_depth)) {
        best = &n;
        best_area = area;
        best_depth = depth;
      }
    }
    for (const auto& c : n.children) self(self, c, depth + 1);
  };
  for (const auto& r : roots) walk(walk, r, 0);
  return best;
}

std::vector<ControlNode> WindowPad(std::uint32_t pid) {
  std::vector<ControlNode> out;
  for (const auto& w : ProcessPerception::ListWindows()) {
    if (pid != 0 && w.pid != pid) continue;
    if (!RectValid(w.bounds)) continue;
    ControlNode n;
    n.role = ControlRole::Window;
    n.pid = w.pid;
    n.hwnd = w.hwnd;
    n.bounds = w.bounds;
    n.name = w.title.empty() ? w.class_name : w.title;
    n.id = WideToUtf8(n.name.empty() ? L"window" : n.name);
    n.enabled = w.visible;
    out.push_back(std::move(n));
  }
  return out;
}

std::string BuildSemanticSegment(const ControlNode& node, std::size_t sibling_index) {
  const std::string role = RoleName(node.role);
  std::string key;
  if (!node.automation_id.empty()) {
    key = SanitizePathToken(WideToUtf8(node.automation_id));
  } else if (!node.name.empty()) {
    key = SanitizePathToken(WideToUtf8(node.name));
  } else if (!node.id.empty()) {
    key = SanitizePathToken(node.id);
  } else {
    key = std::to_string(sibling_index);
  }
  return role + ":" + key + "#" + std::to_string(sibling_index);
}

void AssignSemanticPaths(std::vector<ControlNode>& roots, const std::string& prefix) {
  for (std::size_t i = 0; i < roots.size(); ++i) {
    const std::string seg = BuildSemanticSegment(roots[i], i);
    roots[i].semantic_path = prefix.empty() ? seg : (prefix + "/" + seg);
    if (!roots[i].children.empty()) {
      AssignSemanticPaths(roots[i].children, roots[i].semantic_path);
    }
  }
}

bool IsChromiumWindowClass(const std::wstring& class_name) noexcept {
  if (class_name.empty()) return false;
  return ContainsI(class_name, L"chrome_widgetwin") || ContainsI(class_name, L"chromium") ||
         ContainsI(class_name, L"electron") || ContainsI(class_name, L"cefbrowser") ||
         ContainsI(class_name, L"mozillawindowclass");
}

bool IsJavaWindowClass(const std::wstring& class_name) noexcept {
  if (class_name.empty()) return false;
  return ContainsI(class_name, L"sunawtframe") || ContainsI(class_name, L"sunawtdialog") ||
         ContainsI(class_name, L"sunawtcanvas") || ContainsI(class_name, L"javax.swing");
}

const ControlNode* ProcessPerception::FindByPath(const std::vector<ControlNode>& roots,
                                                 const std::string& semantic_path) {
  if (semantic_path.empty()) return nullptr;
  std::vector<const ControlNode*> flat;
  Flatten(roots, flat);
  for (const ControlNode* n : flat) {
    if (n->semantic_path == semantic_path) return n;
  }
  return nullptr;
}

PadGrants QueryPadGrants() noexcept {
  PadGrants g;
#if defined(_WIN32)
  g.accessibility = true;
  g.screen_recording = false;
  g.pad = "uia";
  g.detail = "Windows: UIA batch-cached semantic tree (zero-pixel).";
#elif defined(__APPLE__)
  g.accessibility = AXIsProcessTrusted();
  g.screen_recording = false;
  g.pad = g.accessibility ? "ax" : "cgwindow";
  if (g.accessibility) {
    g.detail =
        "macOS: AX batch-read semantic tree (AXUIElementCopyMultipleAttributeValues, zero-pixel).";
  } else {
    g.detail =
        "macOS: Accessibility not granted (AXIsProcessTrusted() == false). "
        "Grant Accessibility in System Settings -> Privacy & Security -> Accessibility. Zero-pixel.";
  }
#else
  g.accessibility = false;
  g.screen_recording = false;
  g.pad = "memory";
  g.detail = "Linux: AT-SPI2 / read-only process memory inspect (zero-pixel).";
#endif
  return g;
}

void RequestPadGrants() {
#if defined(__APPLE__)
  const void* keys[] = {kAXTrustedCheckOptionPrompt};
  const void* vals[] = {kCFBooleanTrue};
  CFDictionaryRef opts = CFDictionaryCreate(kCFAllocatorDefault, keys, vals, 1,
                                            &kCFTypeDictionaryKeyCallBacks,
                                            &kCFTypeDictionaryValueCallBacks);
  (void)AXIsProcessTrustedWithOptions(opts);
  if (opts) CFRelease(opts);
  if (!AXIsProcessTrusted()) {
    CFURLRef url = CFURLCreateWithString(
        kCFAllocatorDefault,
        CFSTR("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"),
        nullptr);
    if (url) {
      LSOpenCFURLRef(url, nullptr);
      CFRelease(url);
    }
  }
#else
  /* Windows UIA / Linux memory: nothing to prompt. */
#endif
}

std::vector<WindowInfo> ProcessPerception::ListWindows() {
  std::vector<WindowInfo> out;
#if defined(_WIN32)
  EnumWindows(EnumProc, reinterpret_cast<LPARAM>(&out));
#elif defined(__APPLE__)
  CFArrayRef arr = CGWindowListCopyWindowInfo(
      kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, kCGNullWindowID);
  if (!arr) return out;
  const CFIndex n = CFArrayGetCount(arr);
  for (CFIndex i = 0; i < n; ++i) {
    CFDictionaryRef d = static_cast<CFDictionaryRef>(CFArrayGetValueAtIndex(arr, i));
    if (!d) continue;
    int layer = 0;
    CFNumberRef lay = static_cast<CFNumberRef>(CFDictionaryGetValue(d, kCGWindowLayer));
    if (lay) CFNumberGetValue(lay, kCFNumberIntType, &layer);
    if (layer != 0) continue;
    WindowInfo w;
    CFNumberRef pidn = static_cast<CFNumberRef>(CFDictionaryGetValue(d, kCGWindowOwnerPID));
    int pid = 0;
    if (pidn) CFNumberGetValue(pidn, kCFNumberIntType, &pid);
    if (pid <= 0) continue;
    w.pid = static_cast<std::uint32_t>(pid);
    CFNumberRef num = static_cast<CFNumberRef>(CFDictionaryGetValue(d, kCGWindowNumber));
    int64_t hwnd = 0;
    if (num) CFNumberGetValue(num, kCFNumberSInt64Type, &hwnd);
    w.hwnd = static_cast<std::uint64_t>(hwnd);
    CFStringRef title = static_cast<CFStringRef>(CFDictionaryGetValue(d, kCGWindowName));
    if (title) {
      char buf[1024];
      if (CFStringGetCString(title, buf, sizeof(buf), kCFStringEncodingUTF8)) {
        w.title = FromUtf8(buf);
      }
    }
    CFStringRef owner = static_cast<CFStringRef>(CFDictionaryGetValue(d, kCGWindowOwnerName));
    if (owner) {
      char buf[512];
      if (CFStringGetCString(owner, buf, sizeof(buf), kCFStringEncodingUTF8)) {
        w.class_name = FromUtf8(buf);
      }
    }
    // Screen Recording is required for kCGWindowName. Without it the title is
    // empty — still list the window under the owner name so CAD/app windows
    // are identifiable.
    if (w.title.empty()) w.title = w.class_name;
    CFDictionaryRef b = static_cast<CFDictionaryRef>(CFDictionaryGetValue(d, kCGWindowBounds));
    if (b) {
      CGRect r{};
      CGRectMakeWithDictionaryRepresentation(b, &r);
      w.bounds = {static_cast<std::int32_t>(r.origin.x), static_cast<std::int32_t>(r.origin.y),
                  static_cast<std::int32_t>(r.size.width), static_cast<std::int32_t>(r.size.height)};
    }
    w.visible = true;
    if (w.pid != 0) out.push_back(std::move(w));
  }
  CFRelease(arr);
#endif
  return out;
}

std::vector<ListedProcess> ProcessPerception::ListProcesses() {
  std::vector<ListedProcess> out;
#if defined(_WIN32)
  HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
  if (snap == INVALID_HANDLE_VALUE) return out;
  UniqueHandle snap_h(snap);
  PROCESSENTRY32W pe{};
  pe.dwSize = sizeof(pe);
  if (Process32FirstW(snap_h.get(), &pe)) {
    do {
      ListedProcess p;
      p.pid = pe.th32ProcessID;
      p.ppid = pe.th32ParentProcessID;
      p.image = pe.szExeFile;
      DWORD sid = 0;
      ProcessIdToSessionId(pe.th32ProcessID, &sid);
      p.session_id = sid;
      p.readable = false;
      HANDLE ph = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pe.th32ProcessID);
      if (ph) {
        UniqueHandle h(ph);
        p.readable = true;
        PROCESS_MEMORY_COUNTERS pmc{};
        if (GetProcessMemoryInfo(h.get(), &pmc, sizeof(pmc))) {
          p.rss_kb = pmc.WorkingSetSize / 1024;
        }
        using NtQip = LONG(WINAPI*)(HANDLE, ULONG, PVOID, ULONG, PULONG);
        HMODULE ntdll = GetModuleHandleW(L"ntdll.dll");
        auto ntq = ntdll ? reinterpret_cast<NtQip>(
                               GetProcAddress(ntdll, "NtQueryInformationProcess"))
                         : nullptr;
        if (ntq) {
          ULONG need = 0;
          ntq(h.get(), 60, nullptr, 0, &need);
          if (need > 0 && need <= 65536) {
            std::vector<unsigned char> buf(need);
            if (ntq(h.get(), 60, buf.data(), need, &need) >= 0) {
              struct UStr {
                unsigned short length;
                unsigned short maximum_length;
                wchar_t* buffer;
              };
              auto* us = reinterpret_cast<UStr*>(buf.data());
              auto* begin = reinterpret_cast<unsigned char*>(buf.data());
              auto* pb = reinterpret_cast<unsigned char*>(us->buffer);
              const wchar_t* src = nullptr;
              if (us->buffer && us->length >= 2 && pb >= begin &&
                  pb + us->length <= begin + buf.size()) {
                src = us->buffer;
              } else if (us->length >= 2 && sizeof(UStr) + us->length <= buf.size()) {
                src = reinterpret_cast<const wchar_t*>(buf.data() + sizeof(UStr));
              }
              if (src) p.cmdline.assign(src, us->length / sizeof(wchar_t));
            }
          }
        }
      }
      out.push_back(std::move(p));
      if (out.size() >= 8192) break;
    } while (Process32NextW(snap_h.get(), &pe));
  }
#elif defined(__APPLE__)
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_ALL, 0};
  std::size_t len = 0;
  if (sysctl(mib, 4, nullptr, &len, nullptr, 0) != 0 || len == 0) return out;
  std::vector<char> buf(len);
  if (sysctl(mib, 4, buf.data(), &len, nullptr, 0) != 0) return out;
  const auto* kp = reinterpret_cast<kinfo_proc*>(buf.data());
  const std::size_t count = len / sizeof(kinfo_proc);
  for (std::size_t i = 0; i < count && out.size() < 8192; ++i) {
    ListedProcess p;
    p.pid = static_cast<std::uint32_t>(kp[i].kp_proc.p_pid);
    if (p.pid == 0) continue;
    p.ppid = static_cast<std::uint32_t>(kp[i].kp_eproc.e_ppid);
    char path[PROC_PIDPATHINFO_MAXSIZE]{};
    if (proc_pidpath(static_cast<int>(p.pid), path, sizeof(path)) > 0) {
      const std::string pth(path);
      p.readable = true;
      const auto slash = pth.find_last_of('/');
      p.image = FromUtf8(slash == std::string::npos ? pth : pth.substr(slash + 1));
      p.cmdline = FromUtf8(pth);
    } else {
      char nm[64]{};
      if (proc_name(static_cast<int>(p.pid), nm, sizeof(nm)) > 0) {
        p.image = FromUtf8(nm);
      } else {
        p.image = FromUtf8(kp[i].kp_proc.p_comm);
      }
      p.readable = false;
    }
    // KERN_PROCARGS2 is UTF-8 argv and does not need task_for_pid.
    int arg_mib[3] = {CTL_KERN, KERN_PROCARGS2, static_cast<int>(p.pid)};
    std::size_t alen = 0;
    if (sysctl(arg_mib, 3, nullptr, &alen, nullptr, 0) == 0 && alen >= sizeof(int) &&
        alen <= 65536) {
      std::vector<char> abuf(alen);
      if (sysctl(arg_mib, 3, abuf.data(), &alen, nullptr, 0) == 0) {
        int argc = 0;
        std::memcpy(&argc, abuf.data(), sizeof(argc));
        char* ap = abuf.data() + sizeof(int);
        char* aend = abuf.data() + static_cast<std::ptrdiff_t>(alen);
        while (ap < aend && *ap) ++ap;
        while (ap < aend && *ap == 0) ++ap;
        std::string raw;
        for (int ai = 0; ai < argc && ap < aend; ++ai) {
          if (!raw.empty()) raw.push_back(' ');
          raw.append(ap);
          ap += std::strlen(ap) + 1;
        }
        if (!raw.empty()) p.cmdline = FromUtf8(raw);
      }
    }
    proc_taskinfo ti{};
    if (proc_pidinfo(static_cast<int>(p.pid), PROC_PIDTASKINFO, 0, &ti, sizeof(ti)) ==
        static_cast<int>(sizeof(ti))) {
      p.rss_kb = static_cast<std::uint64_t>(ti.pti_resident_size / 1024);
    }
    out.push_back(std::move(p));
  }
#elif defined(__linux__)
  DIR* dir = opendir("/proc");
  if (!dir) return out;
  while (dirent* ent = readdir(dir)) {
    if (!ent->d_name[0] || !std::isdigit(static_cast<unsigned char>(ent->d_name[0]))) continue;
    char* end = nullptr;
    const unsigned long pid = std::strtoul(ent->d_name, &end, 10);
    if (!end || *end || pid == 0) continue;
    ListedProcess p;
    p.pid = static_cast<std::uint32_t>(pid);
    const std::string base = std::string("/proc/") + ent->d_name;
    std::string comm;
    {
      std::ifstream in(base + "/comm");
      if (in) std::getline(in, comm);
    }
    std::string cmdline;
    {
      std::ifstream cmd(base + "/cmdline", std::ios::binary);
      std::string raw((std::istreambuf_iterator<char>(cmd)),
                      std::istreambuf_iterator<char>());
      for (char& c : raw) {
        if (c == '\0') c = ' ';
      }
      while (!raw.empty() && raw.back() == ' ') raw.pop_back();
      cmdline = std::move(raw);
    }
    unsigned dumpable = 1;
    {
      std::ifstream st(base + "/status");
      std::string line;
      while (st && std::getline(st, line)) {
        if (line.rfind("VmRSS:", 0) == 0) {
          unsigned long kb = 0;
          if (std::sscanf(line.c_str() + 6, "%lu", &kb) == 1) {
            p.rss_kb = kb;
          }
        } else if (line.rfind("Dumpable:", 0) == 0) {
          unsigned d = 1;
          if (std::sscanf(line.c_str() + 9, "%u", &d) == 1) dumpable = d;
        } else if (line.rfind("PPid:", 0) == 0) {
          unsigned long pp = 0;
          if (std::sscanf(line.c_str() + 5, "%lu", &pp) == 1) {
            p.ppid = static_cast<std::uint32_t>(pp);
          }
        }
      }
    }
    char exe[4096];
    const ssize_t nexe = readlink((base + "/exe").c_str(), exe, sizeof(exe) - 1);
    if (nexe > 0) {
      exe[nexe] = 0;
      const std::string full(exe, static_cast<std::size_t>(nexe));
      const auto slash = full.find_last_of('/');
      p.image = FromUtf8(slash == std::string::npos ? full : full.substr(slash + 1));
      if (cmdline.empty()) cmdline = full;
    } else if (!comm.empty()) {
      p.image = FromUtf8(comm);
    } else if (!cmdline.empty()) {
      const auto sp = cmdline.find(' ');
      p.image = FromUtf8(sp == std::string::npos ? cmdline : cmdline.substr(0, sp));
    }
    if (!cmdline.empty()) p.cmdline = FromUtf8(cmdline);
    {
      std::ifstream maps(base + "/maps");
      p.readable = dumpable != 0 && maps.good() && maps.peek() != std::char_traits<char>::eof();
    }
    // Kernel threads: no exe, no cmdline, zero RSS.
    if (!p.readable && cmdline.empty() && p.rss_kb == 0 &&
        (comm.empty() || comm[0] == '[')) {
      continue;
    }
    out.push_back(std::move(p));
    if (out.size() >= 8192) break;
  }
  closedir(dir);
#endif
  return out;
}

PerceptionSnapshot ProcessPerception::SnapshotLinux() {
  PerceptionSnapshot s;
  s.mode = PerceptionMode::Memory;
#if defined(__linux__)
  s.process.pid = static_cast<std::uint32_t>(getpid());
  char buf[4096];
  const ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
  if (n > 0) {
    buf[n] = 0;
    s.process.image = FromUtf8(std::string(buf, static_cast<std::size_t>(n)));
  }
  s.detail =
      "Linux: window tree needs a compositor (AT-SPI not linked). "
      "Memory inspect of this pid uses process_vm_readv.";
#else
  s.detail = "SnapshotLinux is Linux-only";
#endif
  return s;
}

#if defined(__APPLE__)
std::wstring CfToWide(CFTypeRef v) {
  if (!v || CFGetTypeID(v) != CFStringGetTypeID()) return {};
  CFStringRef s = static_cast<CFStringRef>(v);
  const CFIndex n =
      CFStringGetMaximumSizeForEncoding(CFStringGetLength(s), kCFStringEncodingUTF8) + 1;
  if (n <= 1) return {};
  std::string buf(static_cast<std::size_t>(n), '\0');
  if (!CFStringGetCString(s, buf.data(), static_cast<CFIndex>(buf.size()),
                          kCFStringEncodingUTF8)) {
    return {};
  }
  buf.resize(std::strlen(buf.c_str()));
  return FromUtf8(buf);
}

void EnsureAxPrompt() {
  static bool once = false;
  if (once) return;
  once = true;
  const void* keys[] = {kAXTrustedCheckOptionPrompt};
  const void* vals[] = {kCFBooleanTrue};
  CFDictionaryRef opts = CFDictionaryCreate(kCFAllocatorDefault, keys, vals, 1,
                                            &kCFTypeDictionaryKeyCallBacks,
                                            &kCFTypeDictionaryValueCallBacks);
  (void)AXIsProcessTrustedWithOptions(opts);
  if (opts) CFRelease(opts);
}

bool AxPoint(CFTypeRef v, CGPoint* out) {
  if (!v || !out || CFGetTypeID(v) != AXValueGetTypeID()) return false;
  AXValueRef av = static_cast<AXValueRef>(v);
  // Xcode 26 SDK: AXValueGetValue takes AXValueType (CF_ENUM), not the old
  // `const UInt32` kAXValueCGPointType aliases. Try the new name first.
#if defined(kAXValueTypeCGPoint)
  if (AXValueGetValue(av, kAXValueTypeCGPoint, out)) return true;
#endif
#if defined(kAXValueCGPointType)
  return AXValueGetValue(av, static_cast<AXValueType>(kAXValueCGPointType), out);
#else
  return false;
#endif
}

bool AxSize(CFTypeRef v, CGSize* out) {
  if (!v || !out || CFGetTypeID(v) != AXValueGetTypeID()) return false;
  AXValueRef av = static_cast<AXValueRef>(v);
#if defined(kAXValueTypeCGSize)
  if (AXValueGetValue(av, kAXValueTypeCGSize, out)) return true;
#endif
#if defined(kAXValueCGSizeType)
  return AXValueGetValue(av, static_cast<AXValueType>(kAXValueCGSizeType), out);
#else
  return false;
#endif
}

ControlRole AxRole(CFStringRef role) {
  if (!role) return ControlRole::Custom;
  char buf[128];
  if (!CFStringGetCString(role, buf, sizeof(buf), kCFStringEncodingUTF8)) {
    return ControlRole::Custom;
  }
  if (std::strstr(buf, "TextField") || std::strstr(buf, "Combo") ||
      std::strstr(buf, "SearchField")) {
    return ControlRole::Edit;
  }
  if (std::strstr(buf, "StaticText") || std::strstr(buf, "Text")) return ControlRole::Text;
  if (std::strstr(buf, "Button") || std::strstr(buf, "CheckBox") ||
      std::strstr(buf, "Radio") || std::strstr(buf, "Link")) {
    return ControlRole::Button;
  }
  if (std::strstr(buf, "Window") || std::strstr(buf, "Sheet") || std::strstr(buf, "Dialog")) {
    return ControlRole::Window;
  }
  if (std::strstr(buf, "Menu")) return ControlRole::MenuItem;
  if (std::strstr(buf, "Toolbar")) return ControlRole::ToolBar;
  if (std::strstr(buf, "Tab")) return ControlRole::TabItem;
  if (std::strstr(buf, "Outline") || std::strstr(buf, "Tree")) return ControlRole::TreeItem;
  if (std::strstr(buf, "Split") || std::strstr(buf, "Scroll") || std::strstr(buf, "Group") ||
      std::strstr(buf, "Layout")) {
    return ControlRole::Pane;
  }
  return ControlRole::Custom;
}

bool FillAxNode(AXUIElementRef el, ControlNode* node, std::uint32_t pid, std::uint64_t hwnd) {
  if (!el || !node) return false;
  // Single Mach IPC batch fetch via AXUIElementCopyMultipleAttributeValues.
  const CFStringRef raw_keys[] = {
      kAXRoleAttribute,
      kAXTitleAttribute,
      kAXIdentifierAttribute,
      kAXDescriptionAttribute,
      kAXRoleDescriptionAttribute,
      kAXValueAttribute,
      kAXPositionAttribute,
      kAXSizeAttribute,
      kAXEnabledAttribute,
  };
  CFArrayRef keys = CFArrayCreate(
      kCFAllocatorDefault,
      reinterpret_cast<const void**>(const_cast<CFStringRef*>(raw_keys)),
      9,
      &kCFTypeArrayCallBacks);
  CFArrayRef values = nullptr;
  const AXError err =
      keys ? AXUIElementCopyMultipleAttributeValues(
                 el, keys, static_cast<AXCopyMultipleAttributeOptions>(0), &values)
           : kAXErrorFailure;
  if (keys) CFRelease(keys);
  if (err != kAXErrorSuccess || !values || CFArrayGetCount(values) < 9) {
    if (values) CFRelease(values);
    return false;
  }

  auto attr_at = [&](CFIndex idx) -> CFTypeRef {
    CFTypeRef v = CFArrayGetValueAtIndex(values, idx);
    if (!v || v == kCFNull) return nullptr;
    if (CFGetTypeID(v) == AXValueGetTypeID()) {
      const AXValueType vt = AXValueGetType(static_cast<AXValueRef>(v));
#if defined(kAXValueTypeAXError)
      if (vt == kAXValueTypeAXError) return nullptr;
#elif defined(kAXValueAXErrorType)
      if (vt == static_cast<AXValueType>(kAXValueAXErrorType)) return nullptr;
#else
      if (static_cast<int>(vt) == 5) return nullptr;
#endif
    }
    return v;
  };

  CFTypeRef role = attr_at(0);
  CFTypeRef title = attr_at(1);
  CFTypeRef ident = attr_at(2);
  CFTypeRef desc = attr_at(3);
  CFTypeRef role_desc = attr_at(4);
  CFTypeRef value = attr_at(5);
  CFTypeRef pos = attr_at(6);
  CFTypeRef size = attr_at(7);
  CFTypeRef enabled = attr_at(8);

  node->role = role && CFGetTypeID(role) == CFStringGetTypeID()
                   ? AxRole(static_cast<CFStringRef>(role))
                   : ControlRole::Custom;
  node->automation_id = CfToWide(ident);
  const std::wstring t = CfToWide(title);
  const std::wstring d = CfToWide(desc);
  const std::wstring rd = CfToWide(role_desc);
  std::wstring val;
  if (value && CFGetTypeID(value) == CFStringGetTypeID()) val = CfToWide(value);
  node->value = val;
  if (!t.empty()) node->name = t;
  else if (!d.empty()) node->name = d;
  else if (!val.empty() && val.size() <= 80) node->name = val;
  else if (!rd.empty()) node->name = rd;
  node->pid = pid;
  node->hwnd = hwnd;
  if (enabled && CFGetTypeID(enabled) == CFBooleanGetTypeID()) {
    node->enabled = CFBooleanGetValue(static_cast<CFBooleanRef>(enabled));
  }
  CGPoint pt{};
  CGSize sz{};
  if (AxPoint(pos, &pt) && AxSize(size, &sz)) {
    node->bounds = {static_cast<std::int32_t>(pt.x), static_cast<std::int32_t>(pt.y),
                    static_cast<std::int32_t>(sz.width), static_cast<std::int32_t>(sz.height)};
  }
  const std::wstring& src = node->automation_id.empty() ? node->name : node->automation_id;
  node->id = WideToUtf8(src);
  CFRelease(values);
  return true;
}

void WalkAx(AXUIElementRef el, int depth, ControlNode* parent, std::uint32_t pid,
            std::uint64_t hwnd, std::size_t* remaining);

void WalkAxAttr(AXUIElementRef el, CFStringRef attr, int depth, ControlNode* parent,
                std::uint32_t pid, std::uint64_t hwnd, std::size_t* remaining) {
  if (!el || !parent || !remaining || *remaining == 0) return;
  CFTypeRef children = nullptr;
  if (AXUIElementCopyAttributeValue(el, attr, &children) != kAXErrorSuccess || !children) {
    return;
  }
  if (CFGetTypeID(children) != CFArrayGetTypeID()) {
    CFRelease(children);
    return;
  }
  CFArrayRef arr = static_cast<CFArrayRef>(children);
  const CFIndex n = CFArrayGetCount(arr);
  for (CFIndex i = 0; i < n && *remaining > 0; ++i) {
    AXUIElementRef child = static_cast<AXUIElementRef>(
        const_cast<void*>(CFArrayGetValueAtIndex(arr, i)));
    if (!child) continue;
    ControlNode node;
    FillAxNode(child, &node, pid, hwnd);
    --(*remaining);
    WalkAx(child, depth + 1, &node, pid, hwnd, remaining);
    parent->children.push_back(std::move(node));
  }
  CFRelease(children);
}

void WalkAx(AXUIElementRef el, int depth, ControlNode* parent, std::uint32_t pid,
            std::uint64_t hwnd, std::size_t* remaining) {
  if (!el || !parent || !remaining || *remaining == 0) return;
  if (depth > ProcessPerception::kMaxTreeDepth) return;
  const std::size_t before = parent->children.size();
  WalkAxAttr(el, kAXVisibleChildrenAttribute, depth, parent, pid, hwnd, remaining);
  if (parent->children.size() == before) {
    WalkAxAttr(el, kAXChildrenAttribute, depth, parent, pid, hwnd, remaining);
  }
  if (parent->children.size() == before) {
    WalkAxAttr(el, kAXContentsAttribute, depth, parent, pid, hwnd, remaining);
  }
}

void AttachCgWindows(PerceptionSnapshot& snap, std::uint32_t pid) {
  std::int64_t best_area = -1;
  for (auto& w : ProcessPerception::ListWindows()) {
    if (w.pid != pid) continue;
    ControlNode n;
    n.role = ControlRole::Window;
    n.pid = pid;
    n.hwnd = w.hwnd;
    n.bounds = w.bounds;
    n.name = w.title.empty() ? w.class_name : w.title;
    n.id = WideToUtf8(n.name);
    if (static_cast<std::int64_t>(w.bounds.w) * w.bounds.h > best_area) {
      best_area = static_cast<std::int64_t>(w.bounds.w) * w.bounds.h;
      snap.window = w;
    }
    snap.controls.push_back(std::move(n));
  }
}

std::uint32_t FrontmostPidMac() {
  if (AXIsProcessTrusted()) {
    AXUIElementRef sys = AXUIElementCreateSystemWide();
    CFTypeRef app = nullptr;
    if (sys &&
        AXUIElementCopyAttributeValue(sys, kAXFocusedApplicationAttribute, &app) ==
            kAXErrorSuccess &&
        app) {
      pid_t focused = 0;
      // kAXPIDAttribute was dropped from the public HIServices headers on
      // recent SDKs. AXUIElementGetPid is the documented call.
      if (AXUIElementGetPid(static_cast<AXUIElementRef>(app), &focused) == kAXErrorSuccess &&
          focused > 0) {
        CFRelease(app);
        CFRelease(sys);
        return static_cast<std::uint32_t>(focused);
      }
      CFTypeRef pidv = nullptr;
      if (AXUIElementCopyAttributeValue(static_cast<AXUIElementRef>(app), CFSTR("AXPID"),
                                        &pidv) == kAXErrorSuccess &&
          pidv && CFGetTypeID(pidv) == CFNumberGetTypeID()) {
        CFNumberGetValue(static_cast<CFNumberRef>(pidv), kCFNumberSInt32Type, &focused);
      }
      if (pidv) CFRelease(pidv);
      CFRelease(app);
      CFRelease(sys);
      if (focused > 0) return static_cast<std::uint32_t>(focused);
    } else {
      if (app) CFRelease(app);
      if (sys) CFRelease(sys);
    }
  }
  const auto wins = ProcessPerception::ListWindows();
  const auto self = static_cast<std::uint32_t>(getpid());
  std::uint32_t fallback = 0;
  for (const auto& w : wins) {
    if (w.pid == 0) continue;
    if (w.pid == self) {
      if (fallback == 0) fallback = w.pid;
      continue;
    }
    return w.pid;
  }
  if (fallback) return fallback;
  return self;
}

void WalkOneAxWindow(PerceptionSnapshot& snap, AXUIElementRef win, std::uint32_t pid,
                     std::size_t* remaining) {
  if (!win || !remaining || *remaining == 0) return;
  ControlNode window_node;
  FillAxNode(win, &window_node, pid, 0);
  window_node.role = ControlRole::Window;
  --(*remaining);
  WalkAx(win, 0, &window_node, pid, window_node.hwnd, remaining);
  snap.controls.push_back(std::move(window_node));
}
#endif

PerceptionSnapshot ProcessPerception::SnapshotDarwin() {
  PerceptionSnapshot s;
  s.mode = PerceptionMode::Memory;
#if defined(__APPLE__)
  return SnapshotPid(FrontmostPidMac());
#else
  s.detail = "SnapshotDarwin is macOS-only";
  return s;
#endif
}

PerceptionSnapshot ProcessPerception::Snapshot() {
#if defined(_WIN32)
  HWND fg = GetForegroundWindow();
  DWORD pid = 0;
  if (fg) GetWindowThreadProcessId(fg, &pid);
  if (pid == 0) pid = GetCurrentProcessId();
  return SnapshotPid(static_cast<std::uint32_t>(pid));
#elif defined(__APPLE__)
  return SnapshotPid(FrontmostPidMac());
#else
  return SnapshotLinux();
#endif
}

PerceptionSnapshot ProcessPerception::SnapshotPid(std::uint32_t pid) {
#if defined(__linux__)
  PerceptionSnapshot s = SnapshotLinux();
  s.process.pid = pid;
  s.detail =
      "Linux: memory inspect of the requested pid uses process_vm_readv. "
      "Window tree is compositor-dependent (AT-SPI not linked).";
  return s;
#elif defined(__APPLE__)
  PerceptionSnapshot snap;
  snap.mode = PerceptionMode::Memory;
  snap.process.pid = pid;
  EnsureAxPrompt();
  char path[PROC_PIDPATHINFO_MAXSIZE]{};
  if (proc_pidpath(static_cast<int>(pid), path, sizeof(path)) > 0) {
    snap.process.image = FromUtf8(path);
  }
  const bool trusted = AXIsProcessTrusted();
  snap.detail = trusted ? "macOS: AX tree of the target pid"
                        : "macOS: Accessibility not granted — CGWindow fallback. "
                          "System Settings → Privacy & Security → Accessibility.";

  AXUIElementRef app = AXUIElementCreateApplication(static_cast<pid_t>(pid));
  std::size_t remaining = ProcessPerception::kMaxTreeNodes;
  if (app) {
    AXUIElementSetMessagingTimeout(app, 1.5f);
    CFTypeRef wins = nullptr;
    const AXError err = AXUIElementCopyAttributeValue(app, kAXWindowsAttribute, &wins);
    if (err == kAXErrorSuccess && wins && CFGetTypeID(wins) == CFArrayGetTypeID()) {
      CFArrayRef arr = static_cast<CFArrayRef>(wins);
      const CFIndex n = CFArrayGetCount(arr);
      for (CFIndex i = 0; i < n && remaining > 0; ++i) {
        AXUIElementRef win = static_cast<AXUIElementRef>(
            const_cast<void*>(CFArrayGetValueAtIndex(arr, i)));
        WalkOneAxWindow(snap, win, pid, &remaining);
      }
    }
    if (wins) CFRelease(wins);
    if (snap.controls.empty()) {
      CFTypeRef mainw = nullptr;
      CFTypeRef focw = nullptr;
      AXUIElementCopyAttributeValue(app, kAXMainWindowAttribute, &mainw);
      AXUIElementCopyAttributeValue(app, kAXFocusedWindowAttribute, &focw);
      if (mainw) WalkOneAxWindow(snap, static_cast<AXUIElementRef>(mainw), pid, &remaining);
      if (focw && focw != mainw) {
        WalkOneAxWindow(snap, static_cast<AXUIElementRef>(focw), pid, &remaining);
      }
      if (mainw) CFRelease(mainw);
      if (focw) CFRelease(focw);
    }
    CFRelease(app);
  }
  bool any_box = false;
  for (const auto& c : snap.controls) {
    if (RectValid(c.bounds)) {
      any_box = true;
      break;
    }
  }
  if (any_box) {
    snap.mode = PerceptionMode::Uia;
    snap.window.pid = pid;
    snap.window.title = snap.controls.front().name;
    snap.window.bounds = snap.controls.front().bounds;
    snap.window.hwnd = snap.controls.front().hwnd;
    snap.detail = trusted
                      ? "macOS: AX tree (fine pad) + bounds. HitTest / "
                        "CopyElementAtPosition then AXPress. HID refused."
                      : "macOS: AX tree partial (Accessibility not granted for full chrome). "
                        "Window bounds still form a coarse pad.";
  } else {
    AttachCgWindows(snap, pid);
    if (!snap.controls.empty()) {
      snap.mode = PerceptionMode::VisionFallback;
      snap.detail =
          trusted ? "macOS: AX windows empty; CGWindow bounds of this pid are the coarse pad "
                    "(Screen Recording fills titles)."
                  : "macOS: Accessibility not granted. Coarse pad is CGWindow bounds — grant "
                    "Accessibility on the host app (Terminal / atlas_mct) for the fine AX "
                    "tree. Screen Recording only fills titles. Never HID. Run: grant";
    } else {
      snap.detail =
          "macOS: no AX windows and no CGWindow for pid. Grant Accessibility "
          "(System Settings → Privacy & Security → Accessibility) on the host. "
          "Memory inspect is separate (SIP may block task_for_pid). Run: grant";
    }
  }
  AssignSemanticPaths(snap.controls);
  return snap;
#else
  PerceptionSnapshot snap;
  snap.mode = PerceptionMode::Memory;
  snap.process.pid = pid;
  snap.detail = "no visible hwnd for pid — UIA miss, memory-primary";

  HANDLE proc = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
  if (proc) {
    UniqueHandle ph(proc);
    wchar_t image[MAX_PATH]{};
    DWORD n = MAX_PATH;
    if (QueryFullProcessImageNameW(ph.get(), 0, image, &n)) {
      snap.process.image.assign(image, n);
    }
  }
  DWORD sid = 0;
  ProcessIdToSessionId(pid, &sid);
  snap.process.session_id = sid;

  std::vector<WindowInfo> all = ListWindows();
  std::vector<WindowInfo> wins;
  for (auto& w : all) {
    if (w.pid == pid) wins.push_back(std::move(w));
  }
  if (wins.empty()) return snap;

  std::size_t best = 0;
  std::int64_t best_area = 0;
  for (std::size_t i = 0; i < wins.size(); ++i) {
    const std::int64_t area =
        static_cast<std::int64_t>(wins[i].bounds.w) * wins[i].bounds.h;
    if (area > best_area) {
      best_area = area;
      best = i;
    }
  }
  snap.window = wins[best];

  ComInit com;
  IUIAutomation* uia = nullptr;
  HRESULT hr = CoCreateInstance(CLSID_CUIAutomation, nullptr, CLSCTX_INPROC_SERVER,
                                IID_IUIAutomation, reinterpret_cast<void**>(&uia));
  if (FAILED(hr) || !uia) {
    snap.detail = "CoCreateInstance(CUIAutomation) failed — memory fallback";
    return snap;
  }

  // Single reusable batch cache request: ControlView + 6 core properties + Mode_None (zero proxies).
  IUIAutomationCacheRequest* cache_req = CreateBatchCacheRequest(uia, /*pure_read=*/true);
  IUIAutomationCondition* ctrl_cond = nullptr;
  uia->get_ControlViewCondition(&ctrl_cond);

  std::size_t remaining = ProcessPerception::kMaxTreeNodes;
  for (const auto& w : wins) {
    if (remaining == 0) break;
    HWND hwnd = reinterpret_cast<HWND>(static_cast<uintptr_t>(w.hwnd));
    IUIAutomationElement* root = nullptr;
    hr = uia->ElementFromHandle(hwnd, &root);
    if (FAILED(hr) || !root) continue;

    ControlNode window_node;
    auto pull_cached = [&](IUIAutomationElement* el) -> bool {
      window_node = ControlNode{};
      if (!cache_req) return false;
      IUIAutomationElement* cached = nullptr;
      if (FAILED(el->BuildUpdatedCache(cache_req, &cached)) || !cached) return false;
      const bool ok = CachedElementOf(cached, &window_node, pid, w.hwnd);
      if (ok) {
        WalkCached(cached, 0, &window_node, pid, w.hwnd, &remaining);
      }
      cached->Release();
      if (ok && window_node.children.empty() && ctrl_cond) {
        IUIAutomationElementArray* arr = nullptr;
        if (SUCCEEDED(el->FindAllBuildCache(TreeScope_Subtree, ctrl_cond, cache_req, &arr)) && arr) {
          FlattenCachedArray(arr, &window_node, pid, w.hwnd, &remaining);
          arr->Release();
        }
      }
      return ok;
    };

    bool usable = pull_cached(root);
    // Lazy accessibility tree wakeup for Chromium / Electron or empty UIA shells.
    if (usable && window_node.children.empty() &&
        (IsChromiumWindowClass(w.class_name) || window_node.role == ControlRole::Window)) {
      WakeLazyAccessibilityTree(hwnd);
      pull_cached(root);
    }
    // Optional read-only Java Access Bridge adapter for Swing / AWT windows.
    if (usable && window_node.children.empty() && IsJavaWindowClass(w.class_name)) {
      TryJavaAccessBridgeReadOnly(hwnd, &window_node, pid, &remaining);
    }
    // Legacy Win32 MSAA / IAccessible read-only fallback when UIA still returns 0 children.
    if (usable && window_node.children.empty()) {
      FallbackMsaaReadOnly(hwnd, &window_node, pid, &remaining);
    }
    if (usable) {
      snap.controls.push_back(std::move(window_node));
    }
    root->Release();
  }
  if (ctrl_cond) ctrl_cond->Release();
  if (cache_req) cache_req->Release();
  uia->Release();
  AssignSemanticPaths(snap.controls);
  if (!snap.controls.empty()) {
    snap.mode = PerceptionMode::Uia;
    snap.detail = "UIA batch-cached snapshot ok (BuildUpdatedCache + ControlView + Mode_None)";
  }
  return snap;
#endif
}

PerceptionSnapshot ProcessPerception::SnapshotWindows() {
  return Snapshot();
}

}  // namespace secdogie::atlas
