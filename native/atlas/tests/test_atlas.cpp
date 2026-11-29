// Self-contained unit tests. Build with the atlas static lib.
//
//   cmake -S . -B build && cmake --build build --target atlas_test
//   ./build/atlas_test
//
// Covers: read-only enforcement, TrustedInstaller refusal, allowlist exact
// match, SYSTEM plan refusals, pixel-diff, selector matching. Win32 calls
// that need a desktop are skipped off Windows (the decision core still runs).

#include "hybrid_control_loop.h"
#include "privilege_manager.h"
#include "process_perception.h"
#include "readonly_handle.h"
#include "token_wall.h"

#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

using namespace secdogie::atlas;

int g_failed = 0;
int g_passed = 0;

void Expect(bool cond, const char* name, const char* detail) {
  if (cond) {
    std::printf("  PASS  %s\n", name);
    ++g_passed;
  } else {
    std::printf("  FAIL  %s — %s\n", name, detail);
    ++g_failed;
  }
}

void RunMemoryInspectorTests();
void RunMctTests();
void RunChainTests();

int main() {
  std::printf("atlas_test\n");

  {
    const AccessDecision ok =
        EnforceReadOnly(kProcessQueryInformation | kProcessVmRead);
    Expect(!ok.refused && ok.granted == (kProcessQueryInformation | kProcessVmRead),
           "query+vm_read granted", PrivilegeCodeName(ok.code));
  }
  {
    const AccessDecision w = EnforceReadOnly(kProcessVmWrite);
    Expect(w.refused && w.code == PrivilegeCode::DeniedWrite && w.granted == 0,
           "PROCESS_VM_WRITE refused", PrivilegeCodeName(w.code));
  }
  {
    const AccessDecision all = EnforceReadOnly(kProcessAllAccess);
    Expect(all.refused && all.granted == 0,
           "PROCESS_ALL_ACCESS refused (not narrowed)", PrivilegeCodeName(all.code));
  }
  {
    PrivilegeManager pm;
    const PrivilegeError ti = pm.TryImpersonateTrustedInstaller();
    Expect(ti.code == PrivilegeCode::RefusedIdentity,
           "TrustedInstaller impersonation refused", PrivilegeCodeName(ti.code));
    const PrivilegeError edr = pm.TryEdrEvasion();
    Expect(edr.code == PrivilegeCode::RefusedIdentity, "anti-EDR refused",
           PrivilegeCodeName(edr.code));
  }
  {
    Expect(!PrivilegeManager::IsAllowlisted(L"sc stop spooler", {}),
           "empty allowlist permits nothing", "allowlist");
    std::vector<std::wstring> al{L"sc stop spooler"};
    Expect(PrivilegeManager::IsAllowlisted(L"sc stop spooler", al),
           "exact allowlist match", "allowlist");
    Expect(!PrivilegeManager::IsAllowlisted(L"sc stop spooler && calc", al),
           "allowlist is not a prefix match", "allowlist");
  }
  {
    PrivilegeManager pm({L"notepad.exe"});
    const LaunchDecision d = pm.PlanSystemLaunch(L"notepad.exe");
#if defined(_WIN32)
    // On Windows without elevation this is not-elevated; with elevation it
    // may proceed as far as session. Either way it is never RefusedIdentity.
    Expect(d.code != PrivilegeCode::RefusedIdentity,
           "SYSTEM plan is not TI impersonation", PrivilegeCodeName(d.code));
#else
    Expect(d.code == PrivilegeCode::Unsupported, "SYSTEM plan unsupported off Windows",
           PrivilegeCodeName(d.code));
#endif
  }
  {
    Framebuffer a, b, c;
    a.width = b.width = c.width = 16;
    a.height = b.height = c.height = 16;
    a.bgra.assign(16 * 16 * 4, 40);
    b.bgra = a.bgra;
    c.bgra.assign(16 * 16 * 4, 200);
    Expect(PixelDiff::ChangedRatio(a, b) < 0.001, "identical frames diff ~0",
           "pixel-diff");
    Expect(PixelDiff::ChangedRatio(a, c) > 0.012, "mutated frame exceeds threshold",
           "pixel-diff");
    Expect(PixelDiff::Hash(a) == PixelDiff::Hash(b) &&
               PixelDiff::Hash(a) != PixelDiff::Hash(c),
           "hash distinguishes mutation", "hash");
  }
  {
    ControlNode btn;
    btn.role = ControlRole::Button;
    btn.name = L"Zoom Extents";
    btn.automation_id = L"ID_ZOOM_EXTENTS";
    btn.bounds = {10, 10, 80, 24};
    std::vector<ControlNode> roots{btn};
    Selector s;
    s.automation_id = L"ID_ZOOM_EXTENTS";
    Expect(ProcessPerception::Find(roots, s) == &roots[0],
           "Find by automationId", "perception");
    Selector miss;
    miss.automation_id = L"NOPE";
    Expect(ProcessPerception::Find(roots, miss) == nullptr, "Find miss returns null",
           "perception");
    Selector by_name;
    by_name.name = L"zoom extents";
    Expect(ProcessPerception::Find(roots, by_name) == &roots[0],
           "Find name is case-insensitive", "perception");
    Selector empty;
    Expect(ProcessPerception::Find(roots, empty) == nullptr,
           "empty selector matches nothing", "perception");
    Selector part;
    part.name = L"zoom";
    Expect(ProcessPerception::Find(roots, part) == &roots[0],
           "Find name contains (Mac AX titles are often a prefix of the button)",
           "perception");
    Selector cjk;
    ControlNode layer;
    layer.role = ControlRole::Button;
    layer.name = L"图层尺寸";
    layer.automation_id = L"LAYER_DIMS";
    roots.push_back(layer);
    cjk.name = L"图层";
    Expect(ProcessPerception::Find(roots, cjk) == &roots[1],
           "Find CJK substring", "perception");
    Selector miss2;
    miss2.name = L"NO_SUCH_CONTROL";
    Expect(ProcessPerception::Find(roots, miss2) == nullptr,
           "contains does not invent a hit", "perception");
    ControlNode win;
    win.role = ControlRole::Window;
    win.name = L"App";
    win.bounds = {0, 0, 800, 600};
    ControlNode pane;
    pane.role = ControlRole::Pane;
    pane.name = L"Chrome";
    pane.bounds = {0, 40, 800, 560};
    pane.children.push_back(btn);
    win.children.push_back(std::move(pane));
    std::vector<ControlNode> pad{std::move(win)};
    const ControlNode* tap = ProcessPerception::HitTest(pad, 50, 22);
    Expect(tap == &pad[0].children[0].children[0],
           "HitTest picks the button under the finger, not the window",
           tap ? RoleName(tap->role) : "null");
    Expect(ProcessPerception::HitTest(pad, 2, 2) == &pad[0],
           "HitTest on window chrome (outside pane/button) is the window", "perception");
    Expect(ProcessPerception::HitTest(pad, 5000, 5000) == nullptr,
           "HitTest outside everything is null", "perception");
    Expect(ProcessPerception::HitTest(pad, 50, 50) == &pad[0].children[0],
           "HitTest on pane (outside button) is the pane", "perception");
    const PadGrants grants = QueryPadGrants();
#if defined(_WIN32)
    Expect(grants.pad == "uia" && grants.accessibility, "Windows pad is UIA", grants.pad.c_str());
#elif defined(__APPLE__)
    Expect(grants.pad == "ax" || grants.pad == "cgwindow", "macOS pad is ax or cgwindow",
           grants.pad.c_str());
#else
    Expect(grants.pad == "memory", "Linux pad is memory", grants.pad.c_str());
#endif
  }
  {
    Framebuffer a, d;
    a.width = a.height = 16;
    a.bgra.assign(16 * 16 * 4, 40);
    d = a;
    d.width = 8;
    Expect(PixelDiff::ChangedRatio(a, d) == 1.0, "size mismatch is fully changed",
           "pixel-diff");
  }
  {
    HybridControlLoop loop(ProcessPerception{}, LoopConfig{});
    PerceptionSnapshot prev;
    ControlNode btn;
    btn.role = ControlRole::Button;
    btn.name = L"Zoom Extents";
    btn.automation_id = L"ID_ZOOM_EXTENTS";
    btn.bounds = {10, 10, 80, 24};
    prev.controls.push_back(btn);
    loop.SetLastSnapshot(std::move(prev));

    Framebuffer dark, light;
    dark.width = light.width = 8;
    dark.height = light.height = 8;
    dark.bgra.assign(8 * 8 * 4, 10);
    light.bgra.assign(8 * 8 * 4, 200);
    int n = 0;
    loop.SetCapture([&](const Rect&) -> Result<Framebuffer> {
      ++n;
      return n == 1 ? dark : light;
    });
    loop.SetExecute([](const ControlNode&, const LoopAction&) {
      return PrivilegeError{PrivilegeCode::Ok, "ok"};
    });
    LoopAction act;
    act.id = "zoom";
    act.selector.automation_id = L"ID_ZOOM_EXTENTS";
    const LoopStep st = loop.Run(act);
    Expect(st.status == StepStatus::Passed,
           "fallback uses previous snapshot then pixel-diff",
           StepStatusName(st.status));
    Expect(st.mode == PerceptionMode::VisionFallback, "fallback mode is vision",
           st.mode == PerceptionMode::Uia ? "uia" : "vision");
    Expect(loop.last_snapshot().controls.size() == 1,
           "empty current snapshot does not wipe last-known",
           "last_ overwritten");
  }
  {
    HybridControlLoop loop(ProcessPerception{}, LoopConfig{});
    LoopAction save;
    save.id = "save";
    save.high_risk = true;
    const LoopStep st = loop.Run(save);
    Expect(st.status == StepStatus::Blocked,
           "high-risk blocked without operator confirm",
           StepStatusName(st.status));
  }
  {
    HybridControlLoop loop(ProcessPerception{}, LoopConfig{});
    PerceptionSnapshot prev;
    ControlNode btn;
    btn.role = ControlRole::Button;
    btn.name = L"Zoom Extents";
    btn.automation_id = L"ID_ZOOM_EXTENTS";
    btn.bounds = {10, 10, 80, 24};
    prev.controls.push_back(btn);
    loop.SetLastSnapshot(std::move(prev));
    Framebuffer flat;
    flat.width = flat.height = 8;
    flat.bgra.assign(8 * 8 * 4, 40);
    loop.SetCapture([&](const Rect&) -> Result<Framebuffer> { return flat; });
    loop.SetExecute([](const ControlNode&, const LoopAction&) {
      return PrivilegeError{PrivilegeCode::Ok, "ok"};
    });
    LoopAction act;
    act.id = "zoom";
    act.selector.automation_id = L"ID_ZOOM_EXTENTS";
    loop.config().max_retries = 0;
    const LoopStep st = loop.Run(act);
    Expect(st.status == StepStatus::Failed,
           "no-mutation is failed, not passed", StepStatusName(st.status));
  }
  {
    HybridControlLoop loop(ProcessPerception{}, LoopConfig{});
    PerceptionSnapshot prev;
    ControlNode btn;
    btn.role = ControlRole::Button;
    btn.name = L"Zoom Extents";
    btn.automation_id = L"ID_ZOOM_EXTENTS";
    btn.bounds = {10, 10, 80, 24};
    prev.controls.push_back(btn);
    loop.SetLastSnapshot(std::move(prev));
    Framebuffer flat;
    flat.width = flat.height = 8;
    flat.bgra.assign(8 * 8 * 4, 40);
    loop.SetCapture([&](const Rect&) -> Result<Framebuffer> { return flat; });
    loop.SetExecute([](const ControlNode&, const LoopAction&) {
      return PrivilegeError{PrivilegeCode::Failed, "invoke refused"};
    });
    LoopAction act;
    act.id = "zoom";
    act.selector.automation_id = L"ID_ZOOM_EXTENTS";
    const LoopStep st = loop.Run(act);
    Expect(st.status == StepStatus::Failed &&
               st.detail.find("execute failed") != std::string::npos,
           "execute failure is Failed, not retried as no-mutation",
           st.detail.c_str());
  }
  {
    // Handle open on a fake pid is access-denied or unsupported — never a
    // write handle.
    auto h = ReadOnlyProcessHandle::Open(1, kProcessVmWrite);
    Expect(!h.ok() && h.error().code == PrivilegeCode::DeniedWrite,
           "Open with VM_WRITE refused before syscall",
           h.ok() ? "ok" : PrivilegeCodeName(h.error().code));
  }
  {
#if defined(_WIN32)
    Expect(MutationUsesHid() && std::strcmp(MutationBackendName(), "uia+sendinput") == 0,
           "Windows mutation is UIA + SendInput HID fallback", MutationBackendName());
#elif defined(__APPLE__)
    Expect(!MutationUsesHid() && std::strcmp(MutationBackendName(), "ax-press") == 0,
           "macOS mutation is AXPress, never HID", MutationBackendName());
#else
    Expect(!MutationUsesHid() && std::strcmp(MutationBackendName(), "none") == 0,
           "Linux mutation is not HID", MutationBackendName());
#endif
  }
  {
    LoopAction act;
    act.kind = ActionKind::Invoke;
    ControlNode n;
    n.pid = 1;
    n.name = L"Zoom Extents";
    n.automation_id = L"ID_ZOOM_EXTENTS";
    n.bounds = {10, 10, 80, 24};
    const PrivilegeError e = HybridControlLoop::ExecuteDefault(n, act);
#if defined(__APPLE__)
    Expect(e.detail.find("SendInput") == std::string::npos,
           "macOS ExecuteDefault never uses SendInput", e.detail.c_str());
    Expect(e.detail.find("AX") != std::string::npos,
           "macOS execute is AX path", e.detail.c_str());
#elif defined(_WIN32)
    Expect(e.code != PrivilegeCode::Unsupported, "Windows execute is implemented",
           PrivilegeCodeName(e.code));
#else
    Expect(e.code == PrivilegeCode::Unsupported, "Linux execute is not HID",
           PrivilegeCodeName(e.code));
    Expect(e.detail.find("HID") != std::string::npos,
           "Linux execute names HID refusal", e.detail.c_str());
#endif
  }
  {
    const Result<Framebuffer> cap = HybridControlLoop::CaptureScreen({0, 0, 8, 8});
#if defined(__APPLE__)
    if (!cap) {
      Expect(cap.error().detail.find("HID") == std::string::npos ||
                 cap.error().detail.find("refused") != std::string::npos,
             "macOS capture is CGWindow, not HID", cap.error().detail.c_str());
    }
#elif !defined(_WIN32)
    Expect(!cap && cap.error().code == PrivilegeCode::Unsupported,
           "Linux capture is not HID",
           cap ? "ok" : PrivilegeCodeName(cap.error().code));
#endif
    (void)cap;
  }
  {
    const Result<Framebuffer> win = HybridControlLoop::CaptureWindow(1);
#if defined(__APPLE__)
    if (!win) {
      Expect(win.error().detail.find("HID") == std::string::npos ||
                 win.error().detail.find("refused") != std::string::npos,
             "macOS CaptureWindow is CGWindow, not HID", win.error().detail.c_str());
    }
#elif defined(_WIN32)
    Expect(!win, "Windows CaptureWindow is not the inspect graphics path",
           win ? "ok" : PrivilegeCodeName(win.error().code));
#else
    Expect(!win && win.error().code == PrivilegeCode::Unsupported,
           "Linux CaptureWindow is not HID",
           win ? "ok" : PrivilegeCodeName(win.error().code));
    Expect(win.error().detail.find("HID") != std::string::npos ||
               win.error().detail.find("DIB") != std::string::npos,
           "Linux CaptureWindow names DIB / not HID", win.error().detail.c_str());
#endif
    (void)win;
  }
  {
    TokenSnapshot self_tok;
    self_tok.pid = 5000;
    self_tok.integrity = Integrity::Medium;
    TokenSnapshot kernel_pid;
    kernel_pid.pid = 4;
    kernel_pid.image = L"System";
    kernel_pid.integrity = Integrity::Medium;
    const PrivilegeError kerr = AllowInspect(self_tok, kernel_pid);
    Expect(kerr.code == PrivilegeCode::DeniedProtected,
           "kernel PID 4 / System hard-refused", PrivilegeCodeName(kerr.code));

    TokenSnapshot ntos;
    ntos.pid = 900;
    ntos.image = L"ntoskrnl.exe";
    ntos.integrity = Integrity::Medium;
    const PrivilegeError nerr = AllowInspect(self_tok, ntos);
    Expect(nerr.code == PrivilegeCode::DeniedProtected,
           "ntoskrnl.exe hard-refused", PrivilegeCodeName(nerr.code));
  }
  {
    LoopConfig cfg;
    cfg.max_retries = 1;
    cfg.vision_fallback = true;
    cfg.memory_fallback = false;
    HybridControlLoop loop(ProcessPerception(), cfg);
    ControlNode btn;
    btn.role = ControlRole::Button;
    btn.name = L"Save";
    btn.automation_id = L"BTN_SAVE";
    btn.bounds = {10, 10, 60, 24};
    PerceptionSnapshot seed;
    seed.controls.push_back(btn);
    loop.SetLastSnapshot(seed);

    bool rolled_back = false;
    loop.SetExecute([](const ControlNode&, const LoopAction&) {
      return PrivilegeError{PrivilegeCode::Ok, "simulated act"};
    });
    loop.SetPostVerify([](const PerceptionSnapshot&, const ControlNode&, const LoopAction&) {
      return false;  // force structural post-verify assertion failure
    });
    loop.SetRollback([&](const ControlNode&, const LoopAction&) {
      rolled_back = true;
      return PrivilegeError{PrivilegeCode::Ok, "reverted"};
    });

    LoopAction act;
    act.id = "act-save";
    act.kind = ActionKind::Invoke;
    act.selector.automation_id = L"BTN_SAVE";
    const LoopStep res = loop.Run(act);
    Expect(res.status == StepStatus::RolledBack && rolled_back,
           "structural PostVerify failure triggers automatic rollback",
           StepStatusName(res.status));
  }

  RunMemoryInspectorTests();
  RunMctTests();
  RunChainTests();

  std::printf("\n%d passed, %d failed\n", g_passed, g_failed);
  return g_failed ? 1 : 0;
}
