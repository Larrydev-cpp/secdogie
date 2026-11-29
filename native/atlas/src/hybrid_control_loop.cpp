#include "hybrid_control_loop.h"
#include "utf.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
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
#include <objbase.h>
#include <UIAutomationClient.h>
#elif defined(__APPLE__)
#include <ApplicationServices/ApplicationServices.h>
#include <CoreGraphics/CoreGraphics.h>
#else
#include <unistd.h>
#endif

#if !defined(_WIN32)
#include <unistd.h>
#endif

#include "hybrid_tree.h"
#include "memory_inspector.h"
#include "shadow_tree.h"

namespace secdogie::atlas {
namespace {

using Clock = std::chrono::steady_clock;

std::uint32_t ElapsedMs(Clock::time_point start) {
  return static_cast<std::uint32_t>(
      std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - start)
          .count());
}

Rect Inflate(const Rect& r, int pad) {
  return {r.x - pad, r.y - pad, r.w + pad * 2, r.h + pad * 2};
}

void Nap(int ms) {
  if (ms <= 0) return;
#if defined(_WIN32)
  Sleep(static_cast<DWORD>(ms));
#else
  usleep(static_cast<useconds_t>(ms) * 1000);
#endif
}

#if defined(__APPLE__)
bool WIeq(const std::wstring& a, const std::wstring& b) {
  if (a.size() != b.size()) return false;
  for (std::size_t i = 0; i < a.size(); ++i) {
    wchar_t ca = a[i] >= L'A' && a[i] <= L'Z' ? static_cast<wchar_t>(a[i] + 32) : a[i];
    wchar_t cb = b[i] >= L'A' && b[i] <= L'Z' ? static_cast<wchar_t>(b[i] + 32) : b[i];
    if (ca != cb) return false;
  }
  return true;
}

bool WContains(const std::wstring& hay, const std::wstring& needle) {
  if (needle.size() < 2 || needle.size() > hay.size()) return false;
  std::wstring h = hay;
  std::wstring n = needle;
  for (auto& c : h) if (c >= L'A' && c <= L'Z') c = static_cast<wchar_t>(c + 32);
  for (auto& c : n) if (c >= L'A' && c <= L'Z') c = static_cast<wchar_t>(c + 32);
  return h.find(n) != std::wstring::npos;
}

std::wstring CfWide(CFTypeRef v) {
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
  return Utf8ToWide(buf);
}

bool AxNameHit(const std::wstring& id, const std::wstring& name, const std::wstring& desc,
               const ControlNode& target) {
  if (!target.automation_id.empty()) {
    return WIeq(id, target.automation_id) || WContains(id, target.automation_id);
  }
  if (target.name.empty()) return false;
  return WIeq(name, target.name) || WIeq(desc, target.name) || WIeq(id, target.name) ||
         WContains(name, target.name) || WContains(desc, target.name);
}

AXUIElementRef FindAx(AXUIElementRef el, const ControlNode& target, int depth);

AXUIElementRef FindAxInArray(CFTypeRef children, const ControlNode& target, int depth) {
  if (!children || CFGetTypeID(children) != CFArrayGetTypeID()) return nullptr;
  CFArrayRef arr = static_cast<CFArrayRef>(children);
  AXUIElementRef found = nullptr;
  const CFIndex n = CFArrayGetCount(arr);
  for (CFIndex i = 0; i < n && !found; ++i) {
    AXUIElementRef child = static_cast<AXUIElementRef>(
        const_cast<void*>(CFArrayGetValueAtIndex(arr, i)));
    found = FindAx(child, target, depth);
  }
  return found;
}

AXUIElementRef FindAx(AXUIElementRef el, const ControlNode& target, int depth) {
  if (!el || depth > ProcessPerception::kMaxTreeDepth) return nullptr;
  CFTypeRef ident = nullptr;
  CFTypeRef title = nullptr;
  CFTypeRef desc = nullptr;
  AXUIElementCopyAttributeValue(el, kAXIdentifierAttribute, &ident);
  AXUIElementCopyAttributeValue(el, kAXTitleAttribute, &title);
  AXUIElementCopyAttributeValue(el, kAXDescriptionAttribute, &desc);
  const std::wstring id = CfWide(ident);
  const std::wstring name = CfWide(title);
  const std::wstring d = CfWide(desc);
  if (ident) CFRelease(ident);
  if (title) CFRelease(title);
  if (desc) CFRelease(desc);

  if (AxNameHit(id, name, d, target)) {
    CFRetain(el);
    return el;
  }

  CFTypeRef kids = nullptr;
  AXUIElementCopyAttributeValue(el, kAXVisibleChildrenAttribute, &kids);
  AXUIElementRef found = FindAxInArray(kids, target, depth + 1);
  if (kids) CFRelease(kids);
  if (found) return found;
  kids = nullptr;
  AXUIElementCopyAttributeValue(el, kAXChildrenAttribute, &kids);
  found = FindAxInArray(kids, target, depth + 1);
  if (kids) CFRelease(kids);
  if (found) return found;
  kids = nullptr;
  AXUIElementCopyAttributeValue(el, kAXContentsAttribute, &kids);
  found = FindAxInArray(kids, target, depth + 1);
  if (kids) CFRelease(kids);
  if (found) return found;
  if (depth == 0) {
    kids = nullptr;
    AXUIElementCopyAttributeValue(el, kAXWindowsAttribute, &kids);
    found = FindAxInArray(kids, target, depth + 1);
    if (kids) CFRelease(kids);
  }
  return found;
}

bool AxGeom(AXUIElementRef el, Rect* out) {
  if (!el || !out) return false;
  CFTypeRef pos = nullptr;
  CFTypeRef size = nullptr;
  AXUIElementCopyAttributeValue(el, kAXPositionAttribute, &pos);
  AXUIElementCopyAttributeValue(el, kAXSizeAttribute, &size);
  CGPoint pt{};
  CGSize sz{};
  bool ok = false;
  if (pos && size && CFGetTypeID(pos) == AXValueGetTypeID() &&
      CFGetTypeID(size) == AXValueGetTypeID()) {
    AXValueRef pv = static_cast<AXValueRef>(pos);
    AXValueRef sv = static_cast<AXValueRef>(size);
    bool got_pt = false;
    bool got_sz = false;
#if defined(kAXValueTypeCGPoint)
    got_pt = AXValueGetValue(pv, kAXValueTypeCGPoint, &pt);
#endif
#if defined(kAXValueCGPointType)
    if (!got_pt) {
      got_pt = AXValueGetValue(pv, static_cast<AXValueType>(kAXValueCGPointType), &pt);
    }
#endif
#if defined(kAXValueTypeCGSize)
    got_sz = AXValueGetValue(sv, kAXValueTypeCGSize, &sz);
#endif
#if defined(kAXValueCGSizeType)
    if (!got_sz) {
      got_sz = AXValueGetValue(sv, static_cast<AXValueType>(kAXValueCGSizeType), &sz);
    }
#endif
    if (got_pt && got_sz && sz.width > 0 && sz.height > 0) {
      out->x = static_cast<std::int32_t>(pt.x);
      out->y = static_cast<std::int32_t>(pt.y);
      out->w = static_cast<std::int32_t>(sz.width);
      out->h = static_cast<std::int32_t>(sz.height);
      ok = RectValid(*out);
    }
  }
  if (pos) CFRelease(pos);
  if (size) CFRelease(size);
  return ok;
}

void WalkAxHit(AXUIElementRef el, std::int32_t x, std::int32_t y, int depth,
               AXUIElementRef* best, std::int64_t* best_area, int* best_depth) {
  if (!el || !best || !best_area || !best_depth || depth > ProcessPerception::kMaxTreeDepth) {
    return;
  }
  Rect r;
  if (AxGeom(el, &r) && RectContains(r, x, y)) {
    const std::int64_t area =
        static_cast<std::int64_t>(r.w) * static_cast<std::int64_t>(r.h);
    if (!*best || area < *best_area || (area == *best_area && depth > *best_depth)) {
      if (*best) CFRelease(*best);
      CFRetain(el);
      *best = el;
      *best_area = area;
      *best_depth = depth;
    }
  }
  const auto walk_arr = [&](CFTypeRef kids) {
    if (!kids || CFGetTypeID(kids) != CFArrayGetTypeID()) return;
    CFArrayRef arr = static_cast<CFArrayRef>(kids);
    const CFIndex n = CFArrayGetCount(arr);
    for (CFIndex i = 0; i < n; ++i) {
      AXUIElementRef child = static_cast<AXUIElementRef>(
          const_cast<void*>(CFArrayGetValueAtIndex(arr, i)));
      WalkAxHit(child, x, y, depth + 1, best, best_area, best_depth);
    }
  };
  CFTypeRef kids = nullptr;
  AXUIElementCopyAttributeValue(el, kAXVisibleChildrenAttribute, &kids);
  walk_arr(kids);
  if (kids) CFRelease(kids);
  kids = nullptr;
  AXUIElementCopyAttributeValue(el, kAXChildrenAttribute, &kids);
  walk_arr(kids);
  if (kids) CFRelease(kids);
  kids = nullptr;
  AXUIElementCopyAttributeValue(el, kAXContentsAttribute, &kids);
  walk_arr(kids);
  if (kids) CFRelease(kids);
  if (depth == 0) {
    kids = nullptr;
    AXUIElementCopyAttributeValue(el, kAXWindowsAttribute, &kids);
    walk_arr(kids);
    if (kids) CFRelease(kids);
  }
}

AXUIElementRef FindAxHitTest(AXUIElementRef root, std::int32_t x, std::int32_t y) {
  AXUIElementRef best = nullptr;
  std::int64_t best_area = 0;
  int best_depth = -1;
  WalkAxHit(root, x, y, 0, &best, &best_area, &best_depth);
  return best;
}

AXUIElementRef CopyAtPosition(AXUIElementRef app, std::int32_t x, std::int32_t y) {
  if (!app) return nullptr;
  AXUIElementRef el = nullptr;
  const AXError err =
      AXUIElementCopyElementAtPosition(app, static_cast<float>(x), static_cast<float>(y), &el);
  if (err == kAXErrorSuccess && el) return el;
  if (el) CFRelease(el);
  return nullptr;
}

PrivilegeError ExecuteAxSemanticOrHid(const ControlNode& target, const LoopAction& action,
                                      bool allow_hid_fallback, bool* hid_used) {
  if (hid_used) *hid_used = false;
  if (action.kind == ActionKind::Read) {
    return PrivilegeError{PrivilegeCode::Ok, "read — no mutation"};
  }
  // Mandatory entry check: macOS silently drops CGEventPost / AX mutations when
  // AXIsProcessTrusted() is false; refuse explicitly with input_blocked.
  if (!AXIsProcessTrusted()) {
    return PrivilegeError{
        PrivilegeCode::InputBlocked,
        "input_blocked: macOS Accessibility not granted (AXIsProcessTrusted() == false). "
        "Grant Accessibility in System Settings -> Privacy & Security -> Accessibility."};
  }
  if (target.pid == 0) {
    return PrivilegeError{PrivilegeCode::Failed, "macOS AX semantic control needs a pid."};
  }
  AXUIElementRef app = AXUIElementCreateApplication(static_cast<pid_t>(target.pid));
  if (!app) {
    return PrivilegeError{PrivilegeCode::Failed, "AXUIElementCreateApplication failed."};
  }
  AXUIElementSetMessagingTimeout(app, 1.5f);
  AXUIElementRef found = nullptr;
  if (action.has_point) {
    found = CopyAtPosition(app, action.x, action.y);
  }
  if (!found && RectValid(target.bounds)) {
    found = CopyAtPosition(app, target.bounds.x + target.bounds.w / 2,
                           target.bounds.y + target.bounds.h / 2);
  }
  if (!found && action.has_point) {
    AXUIElementRef sys = AXUIElementCreateSystemWide();
    if (sys) {
      AXUIElementSetMessagingTimeout(sys, 1.5f);
      found = CopyAtPosition(sys, action.x, action.y);
      CFRelease(sys);
    }
  }
  if (!found) found = FindAx(app, target, 0);
  if (!found && RectValid(target.bounds)) {
    const std::int32_t cx = target.bounds.x + target.bounds.w / 2;
    const std::int32_t cy = target.bounds.y + target.bounds.h / 2;
    found = FindAxHitTest(app, cx, cy);
  }
  if (!found && action.has_point) {
    found = FindAxHitTest(app, action.x, action.y);
  }
  AXError err = kAXErrorFailure;
  if (found) {
    if (action.kind == ActionKind::SetValue) {
      const std::string utf8 = WideToUtf8(action.value_text);
      CFStringRef cfv = CFStringCreateWithCString(
          kCFAllocatorDefault, utf8.c_str(), kCFStringEncodingUTF8);
      if (cfv) {
        err = AXUIElementSetAttributeValue(found, kAXValueAttribute, cfv);
        CFRelease(cfv);
      }
    } else {
      err = AXUIElementPerformAction(found, kAXPressAction);
      if (err != kAXErrorSuccess) {
        err = AXUIElementPerformAction(found, kAXConfirmAction);
      }
    }
    CFRelease(found);
  }
  CFRelease(app);
  if (err == kAXErrorSuccess) {
    return PrivilegeError{PrivilegeCode::Ok, "AX semantic action"};
  }

  // Kernel-free HID fallback via CGEventPost ONLY when semantic AX is unsupported
  // AND AXIsProcessTrusted() has already passed above.
  if (allow_hid_fallback && RectValid(target.bounds)) {
    const CGPoint pt = CGPointMake(
        static_cast<CGFloat>(target.bounds.x + target.bounds.w / 2),
        static_cast<CGFloat>(target.bounds.y + target.bounds.h / 2));
    CGEventRef down =
        CGEventCreateMouseEvent(nullptr, kCGEventLeftMouseDown, pt, kCGMouseButtonLeft);
    CGEventRef up =
        CGEventCreateMouseEvent(nullptr, kCGEventLeftMouseUp, pt, kCGMouseButtonLeft);
    if (down && up) {
      CGEventPost(kCGHIDEventTap, down);
      CGEventPost(kCGHIDEventTap, up);
      CFRelease(down);
      CFRelease(up);
      if (hid_used) *hid_used = true;
      return PrivilegeError{PrivilegeCode::Ok, "CGEventPost fallback (trusted AX)"};
    }
    if (down) CFRelease(down);
    if (up) CFRelease(up);
  }
  return PrivilegeError{PrivilegeCode::Failed, "AX semantic action failed"};
}
#endif

}  // namespace

const char* MutationBackendName() noexcept {
#if defined(_WIN32)
  return "uia+sendinput";
#elif defined(__APPLE__)
  return "ax-press";
#else
  return "none";
#endif
}

bool MutationUsesHid() noexcept {
#if defined(_WIN32)
  return true;
#else
  return false;
#endif
}

const char* StepStatusName(StepStatus s) noexcept {
  switch (s) {
    case StepStatus::Pending: return "pending";
    case StepStatus::Perceiving: return "perceiving";
    case StepStatus::Targeting: return "targeting";
    case StepStatus::SnapshotBefore: return "snapshot-before";
    case StepStatus::Executing: return "executing";
    case StepStatus::SnapshotAfter: return "snapshot-after";
    case StepStatus::Verifying: return "verifying";
    case StepStatus::Confirmed: return "confirmed";
    case StepStatus::Retrying: return "retrying";
    case StepStatus::Fallback: return "fallback";
    case StepStatus::Blocked: return "blocked";
    case StepStatus::Failed: return "failed";
    case StepStatus::Passed: return "passed";
    case StepStatus::RolledBack: return "rolled-back";
  }
  return "pending";
}

double PixelDiff::ChangedRatio(const Framebuffer& a, const Framebuffer& b) {
  if (a.width != b.width || a.height != b.height || a.bgra.size() != b.bgra.size()) {
    return 1.0;
  }
  const std::size_t n = a.bgra.size();
  if (n < 4) return 1.0;
  double acc = 0;
  std::size_t count = 0;
  for (std::size_t i = 0; i + 3 < n; i += 4) {
    const int alpha = (std::max)(a.bgra[i + 3], b.bgra[i + 3]);
    if (alpha < 8) continue;
    const double dr = std::abs(int(a.bgra[i + 2]) - int(b.bgra[i + 2]));
    const double dg = std::abs(int(a.bgra[i + 1]) - int(b.bgra[i + 1]));
    const double db = std::abs(int(a.bgra[i + 0]) - int(b.bgra[i + 0]));
    acc += (dr + dg + db) / (3.0 * 255.0);
    ++count;
  }
  return count ? acc / static_cast<double>(count) : 0.0;
}

std::string PixelDiff::Hash(const Framebuffer& fb) {
  std::uint32_t h = 5381;
  for (std::size_t i = 0; i < fb.bgra.size(); ++i) {
    h = ((h << 5) + h) ^ fb.bgra[i];
  }
  char buf[9];
  std::snprintf(buf, sizeof(buf), "%08x", h);
  return buf;
}

HybridControlLoop::HybridControlLoop(ProcessPerception perception, LoopConfig config)
    : perception_(std::move(perception)), config_(config) {
  capture_ = &HybridControlLoop::CaptureScreen;
  execute_ = &HybridControlLoop::ExecuteDefault;
}

Result<Framebuffer> HybridControlLoop::CaptureScreen(const Rect& r) {
  (void)r;
  return PrivilegeError{
      PrivilegeCode::Unsupported,
      "Zero-pixel policy: screen pixel capture is permanently disabled in Atlas; "
      "use ShadowSemanticTree structural verification."};
}

Result<Framebuffer> HybridControlLoop::CaptureWindow(std::uint64_t hwnd) {
  (void)hwnd;
  return PrivilegeError{
      PrivilegeCode::Unsupported,
      "Zero-pixel policy: window pixel capture is permanently disabled in Atlas; "
      "use ShadowSemanticTree structural verification."};
}

PrivilegeError HybridControlLoop::ExecuteDefault(const ControlNode& target,
                                                 const LoopAction& action) {
  return ExecuteSemanticOrHid(target, action, /*allow_hid_fallback=*/true, nullptr);
}

PrivilegeError HybridControlLoop::ExecuteSemanticOrHid(const ControlNode& target,
                                                       const LoopAction& action,
                                                       bool allow_hid_fallback,
                                                       bool* hid_used) {
  if (hid_used) *hid_used = false;
#if defined(_WIN32)
  if (action.kind == ActionKind::Read) {
    return PrivilegeError{PrivilegeCode::Ok, "read — no mutation"};
  }
  IUIAutomation* uia = nullptr;
  HRESULT hr = CoCreateInstance(CLSID_CUIAutomation, nullptr, CLSCTX_INPROC_SERVER,
                                IID_IUIAutomation, reinterpret_cast<void**>(&uia));
  if (FAILED(hr) || !uia) {
    return PrivilegeError{PrivilegeCode::Failed, "CUIAutomation unavailable"};
  }
  HWND hwnd = reinterpret_cast<HWND>(static_cast<uintptr_t>(target.hwnd));
  IUIAutomationElement* root = nullptr;
  hr = uia->ElementFromHandle(hwnd, &root);
  bool semantic_ok = false;
  const char* semantic_desc = "UIA semantic pattern";
  if (SUCCEEDED(hr) && root) {
    IUIAutomationCondition* cond = nullptr;
    if (!target.automation_id.empty()) {
      VARIANT v;
      VariantInit(&v);
      v.vt = VT_BSTR;
      v.bstrVal = SysAllocString(target.automation_id.c_str());
      uia->CreatePropertyCondition(UIA_AutomationIdPropertyId, v, &cond);
      VariantClear(&v);
    } else if (!target.name.empty()) {
      VARIANT v;
      VariantInit(&v);
      v.vt = VT_BSTR;
      v.bstrVal = SysAllocString(target.name.c_str());
      uia->CreatePropertyCondition(UIA_NamePropertyId, v, &cond);
      VariantClear(&v);
    }
    IUIAutomationElement* el = nullptr;
    if (cond) {
      root->FindFirst(TreeScope_Subtree, cond, &el);
      cond->Release();
    }
    if (el) {
      IUnknown* pattern = nullptr;
      if (action.kind == ActionKind::SetValue) {
        if (SUCCEEDED(el->GetCurrentPattern(UIA_ValuePatternId, &pattern)) && pattern) {
          BSTR bval = SysAllocString(action.value_text.c_str());
          if (SUCCEEDED(static_cast<IUIAutomationValuePattern*>(pattern)->SetValue(bval))) {
            semantic_ok = true;
            semantic_desc = "UIA ValuePattern::SetValue";
          }
          if (bval) SysFreeString(bval);
          pattern->Release();
        }
      } else if (action.kind == ActionKind::Select) {
        if (SUCCEEDED(el->GetCurrentPattern(UIA_SelectionItemPatternId, &pattern)) && pattern) {
          if (SUCCEEDED(static_cast<IUIAutomationSelectionItemPattern*>(pattern)->Select())) {
            semantic_ok = true;
            semantic_desc = "UIA SelectionItemPattern::Select";
          }
          pattern->Release();
        }
      } else if (action.kind == ActionKind::Expand || action.kind == ActionKind::Collapse) {
        if (SUCCEEDED(el->GetCurrentPattern(UIA_ExpandCollapsePatternId, &pattern)) && pattern) {
          auto* ep = static_cast<IUIAutomationExpandCollapsePattern*>(pattern);
          const HRESULT ehr = (action.kind == ActionKind::Expand) ? ep->Expand() : ep->Collapse();
          if (SUCCEEDED(ehr)) {
            semantic_ok = true;
            semantic_desc = (action.kind == ActionKind::Expand)
                                ? "UIA ExpandCollapsePattern::Expand"
                                : "UIA ExpandCollapsePattern::Collapse";
          }
          pattern->Release();
        }
      } else if (action.kind == ActionKind::Toggle) {
        if (SUCCEEDED(el->GetCurrentPattern(UIA_TogglePatternId, &pattern)) && pattern) {
          if (SUCCEEDED(static_cast<IUIAutomationTogglePattern*>(pattern)->Toggle())) {
            semantic_ok = true;
            semantic_desc = "UIA TogglePattern::Toggle";
          }
          pattern->Release();
        }
      }
      if (!semantic_ok && action.kind != ActionKind::SetValue) {
        if (SUCCEEDED(el->GetCurrentPattern(UIA_InvokePatternId, &pattern)) && pattern) {
          if (SUCCEEDED(static_cast<IUIAutomationInvokePattern*>(pattern)->Invoke())) {
            semantic_ok = true;
            semantic_desc = "UIA InvokePattern::Invoke";
          }
          pattern->Release();
        } else if (SUCCEEDED(el->GetCurrentPattern(UIA_TogglePatternId, &pattern)) && pattern) {
          if (SUCCEEDED(static_cast<IUIAutomationTogglePattern*>(pattern)->Toggle())) {
            semantic_ok = true;
            semantic_desc = "UIA TogglePattern::Toggle";
          }
          pattern->Release();
        }
      }
      el->Release();
    }
    root->Release();
  }
  uia->Release();
  if (semantic_ok) return PrivilegeError{PrivilegeCode::Ok, semantic_desc};

  if (!allow_hid_fallback) {
    return PrivilegeError{
        PrivilegeCode::Failed,
        "UIA semantic Control Pattern unavailable and HID fallback disabled"};
  }
  if (!RectValid(target.bounds)) {
    return PrivilegeError{PrivilegeCode::Failed, "invalid bounds for SendInput fallback"};
  }
  // Kernel-free HID fallback via SendInput (works across UIPI when packaged with
  // signed uiAccess="true" manifest in %ProgramFiles%; explicitly reports
  // input_blocked when UIPI blocks injection — never silently fakes success).
  INPUT in[2]{};
  in[0].type = INPUT_MOUSE;
  in[0].mi.dwFlags = MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_MOVE | MOUSEEVENTF_LEFTDOWN;
  in[1] = in[0];
  in[1].mi.dwFlags = MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_MOVE | MOUSEEVENTF_LEFTUP;
  const int cx = target.bounds.x + target.bounds.w / 2;
  const int cy = target.bounds.y + target.bounds.h / 2;
  const int sx = GetSystemMetrics(SM_CXSCREEN);
  const int sy = GetSystemMetrics(SM_CYSCREEN);
  if (sx <= 0 || sy <= 0) {
    return PrivilegeError{PrivilegeCode::Failed, "GetSystemMetrics screen size is 0"};
  }
  const int nx = cx * 65535 / sx;
  const int ny = cy * 65535 / sy;
  in[0].mi.dx = in[1].mi.dx = nx;
  in[0].mi.dy = in[1].mi.dy = ny;
  SetLastError(0);
  const UINT sent = SendInput(2, in, sizeof(INPUT));
  const DWORD err = GetLastError();
  if (sent != 2 || err == ERROR_ACCESS_DENIED) {
    return PrivilegeError{
        PrivilegeCode::InputBlocked,
        "input_blocked: SendInput rejected (likely UIPI boundary; requires signed "
        "uiAccess=\"true\" manifest in secure location)"};
  }
  if (hid_used) *hid_used = true;
  return PrivilegeError{PrivilegeCode::Ok, "SendInput HID fallback"};
#elif defined(__APPLE__)
  return ExecuteAxSemanticOrHid(target, action, allow_hid_fallback, hid_used);
#else
  (void)target;
  (void)action;
  (void)allow_hid_fallback;
  return PrivilegeError{
      PrivilegeCode::Unsupported,
      "Linux: semantic AT-SPI2 / Wayland libei RemoteDesktop Portal session not attached "
      "(kernel-free, zero-pixel read-only mode)."};
#endif
}

LoopStep HybridControlLoop::Run(const LoopAction& action, SinkFn sink) {
  const auto t0 = Clock::now();
  LoopStep step;
  step.action_id = action.id;
  auto emit = [&](StepStatus st, const std::string& detail) {
    step.status = st;
    step.detail = detail;
    step.elapsed_ms = ElapsedMs(t0);
    if (sink) sink(step);
  };

  emit(StepStatus::Perceiving, "Reading ShadowSemanticTree / semantic accessibility handles.");

  if (action.high_risk && !config_.operator_confirmed) {
    step.mode = PerceptionMode::Uia;
    emit(StepStatus::Blocked,
         "High-risk action is gated. Operator confirmation is required even "
         "under --auto. The model cannot confirm itself.");
    return step;
  }

  // Fast path (< 1ms): when a local event-driven ShadowSemanticTree is attached,
  // first try O(1) deterministic semantic_path direct hit (UIMacroCache), then
  // fall back to ShadowSemanticTree selector lookup and flag path refresh.
  ControlNode shadow_node;
  bool have_shadow_target = false;
  PerceptionSnapshot current;
  const ControlNode* found = nullptr;
  PerceptionMode mode = PerceptionMode::Uia;

  if (shadow_tree_ != nullptr) {
    if (!action.semantic_path.empty() &&
        shadow_tree_->FindByPath(action.semantic_path, &shadow_node)) {
      have_shadow_target = true;
      step.path_cache_hit = true;
      step.resolved_path = shadow_node.semantic_path;
      found = &shadow_node;
      mode = PerceptionMode::Uia;
    } else if (shadow_tree_->FindBySelector(action.selector, &shadow_node, config_.target_pid)) {
      have_shadow_target = true;
      step.path_cache_hit = false;
      step.path_refreshed = !action.semantic_path.empty();
      step.resolved_path = shadow_node.semantic_path;
      found = &shadow_node;
      mode = PerceptionMode::Uia;
    }
  }

  if (!have_shadow_target) {
    current = config_.target_pid ? perception_.SnapshotPid(config_.target_pid)
                                 : perception_.Snapshot();
    if (!action.semantic_path.empty()) {
      found = ProcessPerception::FindByPath(current.controls, action.semantic_path);
      if (found) {
        step.path_cache_hit = true;
        step.resolved_path = found->semantic_path;
      }
    }
    if (!found) {
      found = ProcessPerception::Find(current.controls, action.selector);
      if (found) {
        step.path_refreshed = !action.semantic_path.empty();
        step.resolved_path = found->semantic_path;
      }
    }
    mode = current.mode;
  }

  if (!found && action.has_point) {
    found = ProcessPerception::HitTest(current.controls, action.x, action.y);
    if (found) {
      emit(StepStatus::Targeting, "hit-test current tree");
    }
  }

  if (!found) {
    emit(StepStatus::Fallback, "Semantic miss — falling back to last-known tree.");
    if (!config_.vision_fallback) {
      emit(StepStatus::Failed, "No semantic hit and fallback is disarmed.");
      return step;
    }
    found = ProcessPerception::Find(last_.controls, action.selector);
    if (!found && action.has_point) {
      found = ProcessPerception::HitTest(last_.controls, action.x, action.y);
    }
    mode = PerceptionMode::VisionFallback;
    step.mode = mode;
  }

  std::vector<ControlNode> memory_controls;
  if (!found && config_.memory_fallback) {
    emit(StepStatus::Fallback, "last-known miss — read-only process memory inspect.");
    std::uint32_t pid = current.process.pid;
    if (pid == 0) pid = last_.process.pid;
    if (pid == 0) {
      emit(StepStatus::Failed, "No semantic hit and no PID to inspect.");
      return step;
    }
    InspectConfig ic;
    ic.max_strings = 2048;
    ic.max_bytes = 8ull * 1024ull * 1024ull;
    Result<InspectSnapshot> mem{PrivilegeError{PrivilegeCode::Failed, "pending"}};
    for (int i = 0; i < 3; ++i) {
      mem = InspectPid(pid, ic);
      if (mem) break;
      const PrivilegeCode code = mem.error().code;
      if (code == PrivilegeCode::AccessDenied || code == PrivilegeCode::DeniedProtected ||
          code == PrivilegeCode::Unsupported || code == PrivilegeCode::DeniedEmpty ||
          code == PrivilegeCode::NoSession) {
        break;
      }
      emit(StepStatus::Retrying, "memory inspect jitter, retry " + std::to_string(i + 1));
      Nap(40 << i);
    }
    if (!mem) {
      found = ProcessPerception::Find(last_.controls, action.selector);
      if (found) {
        emit(StepStatus::Fallback, "inspect refused after retries — last-known tree (isolated)");
        memory_controls = last_.controls;
        mode = PerceptionMode::Memory;
        step.mode = mode;
      } else {
        emit(StepStatus::Failed, "memory inspect refused: " + mem.error().detail);
        return step;
      }
    } else {
      const std::vector<ControlNode>& seed =
          !current.controls.empty() ? current.controls : last_.controls;
      const std::vector<HybridNode> hybrid =
          FuseTree(seed, mem.value().strings, mem.value().strings.size());
      memory_controls = HybridAsControls(hybrid);
      found = ProcessPerception::Find(memory_controls, action.selector);
      if (!found) {
        for (const auto& hit : mem.value().strings) {
          ControlNode n = MemoryHitAsControl(hit);
          memory_controls.push_back(std::move(n));
        }
        found = ProcessPerception::Find(memory_controls, action.selector);
      }
      mode = PerceptionMode::Memory;
      step.mode = mode;
    }
  }

  if (!found) {
    emit(StepStatus::Failed,
         "No semantic hit, last-known miss, memory inspect did not resolve the selector.");
    return step;
  }

  ControlNode target = *found;
  if (!have_shadow_target) {
    if (!current.controls.empty()) {
      last_ = std::move(current);
    } else if (current.process.pid != 0) {
      last_.process = current.process;
    }
  }

  step.mode = mode;
  step.target_name = target.name;
  step.target_bounds = target.bounds;
  if (step.resolved_path.empty()) step.resolved_path = target.semantic_path;
  emit(StepStatus::Targeting,
       step.path_cache_hit
           ? "ShadowSemanticTree O(1) path cache hit"
           : (mode == PerceptionMode::Uia
                  ? "Semantic target"
                  : (mode == PerceptionMode::Memory ? "Memory target" : "Fallback target")));

  if (action.kind == ActionKind::Read) {
    emit(StepStatus::Passed, "Read-only: no mutation required.");
    return step;
  }

  // Event-driven / structural Post-verify path (zero-pixel, condition_variable wakeup,
  // automatic RollbackFn on failure or timeout).
  if (post_verify_) {
    for (int attempt = 0; attempt <= config_.max_retries; ++attempt) {
      const std::uint64_t ver_before = shadow_tree_ ? shadow_tree_->Version() : 0;
      emit(attempt == 0 ? StepStatus::Executing : StepStatus::Retrying,
           attempt == 0 ? (std::string("mutate via ") + MutationBackendName())
                        : "Retry after structural post-verify failure");
      if (execute_) {
        const PrivilegeError ex = execute_(target, action);
        if (ex.code == PrivilegeCode::InputBlocked) {
          step.input_blocked = true;
          emit(StepStatus::Blocked, "input_blocked: " + ex.detail);
          return step;
        }
        if (ex.code != PrivilegeCode::Ok && ex.code != PrivilegeCode::Stripped) {
          emit(StepStatus::Failed, "execute failed: " + ex.detail);
          return step;
        }
      }
      emit(StepStatus::Verifying,
           shadow_tree_
               ? "Waiting on ShadowSemanticTree condition_variable for event-driven Post-verify."
               : "Evaluating structural AX/process post-verify assertion.");
      bool verified = false;
      PerceptionSnapshot post;
      if (shadow_tree_) {
        verified = shadow_tree_->WaitForChange(
            ver_before, config_.post_verify_timeout_ms,
            [&](const PerceptionSnapshot& snap) { return post_verify_(snap, target, action); },
            config_.target_pid, &post);
      } else {
        post = config_.target_pid ? perception_.SnapshotPid(config_.target_pid)
                                  : perception_.Snapshot();
        verified = post_verify_(post, target, action);
      }
      if (verified) {
        if (!post.controls.empty()) {
          last_ = std::move(post);
        }
        emit(StepStatus::Passed,
             shadow_tree_ ? "Event-driven ShadowSemanticTree Post-verify passed."
                          : "Structural post-verify passed.");
        return step;
      }
    }
    if (rollback_) {
      const PrivilegeError rb = rollback_(target, action);
      if (rb.code == PrivilegeCode::Ok || rb.code == PrivilegeCode::Stripped) {
        emit(StepStatus::RolledBack, "Post-verify failed; automatic rollback succeeded.");
        return step;
      }
      emit(StepStatus::Failed, "Post-verify failed and rollback failed: " + rb.detail);
      return step;
    }
    emit(StepStatus::Failed, "Structural post-verify failed; aborted without committing success.");
    return step;
  }

  if (!capture_) {
    emit(StepStatus::Failed, "No verification function wired.");
    return step;
  }

  emit(StepStatus::SnapshotBefore, "Capturing pre-action verification state.");
  const Rect cap = Inflate(target.bounds, config_.capture_pad_px);
  Result<Framebuffer> before{PrivilegeError{PrivilegeCode::Failed, "pending"}};
  for (int i = 0; i < 3; ++i) {
    before = capture_(cap);
    if (before) break;
    if (before.error().code == PrivilegeCode::Unsupported) break;
    Nap(40 << i);
  }
  if (!before) {
    emit(StepStatus::Failed, "pre-capture failed: " + before.error().detail);
    return step;
  }

  double last_diff = 0;
  for (int attempt = 0; attempt <= config_.max_retries; ++attempt) {
    emit(attempt == 0 ? StepStatus::Executing : StepStatus::Retrying,
         attempt == 0 ? (std::string("mutate via ") + MutationBackendName())
                      : "Retry after insufficient state change");
    if (execute_) {
      const PrivilegeError ex = execute_(target, action);
      if (ex.code == PrivilegeCode::InputBlocked) {
        step.input_blocked = true;
        emit(StepStatus::Blocked, "input_blocked: " + ex.detail);
        return step;
      }
      if (ex.code != PrivilegeCode::Ok && ex.code != PrivilegeCode::Stripped) {
        emit(StepStatus::Failed, "execute failed: " + ex.detail);
        return step;
      }
    }
    emit(StepStatus::SnapshotAfter, "Capturing post-action verification state.");
    Result<Framebuffer> after{PrivilegeError{PrivilegeCode::Failed, "pending"}};
    for (int i = 0; i < 3; ++i) {
      after = capture_(cap);
      if (after) break;
      Nap(20 << i);
    }
    if (!after) {
      emit(StepStatus::Retrying, "post-capture jitter: " + after.error().detail);
      continue;
    }
    last_diff = PixelDiff::ChangedRatio(before.value(), after.value());
    step.diff_ratio = last_diff;
    std::ostringstream oss;
    oss.setf(std::ios::fixed);
    oss.precision(2);
    oss << "State-diff " << (last_diff * 100.0) << "%";
    emit(StepStatus::Verifying, oss.str());
    if (last_diff >= config_.diff_threshold) {
      emit(StepStatus::Passed, "UI mutation verified.");
      return step;
    }
  }

  if (rollback_) {
    const PrivilegeError rb = rollback_(target, action);
    if (rb.code == PrivilegeCode::Ok || rb.code == PrivilegeCode::Stripped) {
      emit(StepStatus::RolledBack, "Verification failed; automatic rollback succeeded.");
      return step;
    }
  }
  emit(StepStatus::Failed,
       "No verified mutation after retries. Action not committed as success.");
  return step;
}

}  // namespace secdogie::atlas
