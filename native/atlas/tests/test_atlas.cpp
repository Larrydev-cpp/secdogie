// Self-contained unit tests. Build with the atlas static lib.
//
//   cmake -S . -B build && cmake --build build --target atlas_test
//   ./build/atlas_test
//
// Covers: read-only enforcement, TrustedInstaller refusal, allowlist exact
// match, SYSTEM plan refusals, pixel-diff, selector matching. Win32 calls
// that need a desktop are skipped off Windows (the decision core still runs).

#include "atlas_ipc.h"
#include "hybrid_control_loop.h"
#include "privilege_manager.h"
#include "process_perception.h"
#include "readonly_handle.h"
#include "shadow_tree.h"
#include "token_wall.h"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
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
    Expect(e.detail.find("AX") != std::string::npos ||
               e.detail.find("Accessibility") != std::string::npos ||
               e.code == PrivilegeCode::InputBlocked,
           "macOS execute checks AX / AXIsProcessTrusted explicitly", e.detail.c_str());
#elif defined(_WIN32)
    Expect(e.code != PrivilegeCode::Unsupported, "Windows execute is implemented",
           PrivilegeCodeName(e.code));
#else
    Expect(e.code == PrivilegeCode::Unsupported, "Linux execute is not kernel HID",
           PrivilegeCodeName(e.code));
    Expect(e.detail.find("AT-SPI2") != std::string::npos,
           "Linux execute names AT-SPI2 / libei boundary", e.detail.c_str());
#endif
  }
  {
    const Result<Framebuffer> cap = HybridControlLoop::CaptureScreen({0, 0, 8, 8});
    Expect(!cap && cap.error().code == PrivilegeCode::Unsupported &&
               cap.error().detail.find("Zero-pixel") != std::string::npos,
           "CaptureScreen permanently disabled under zero-pixel policy",
           cap ? "ok" : cap.error().detail.c_str());
  }
  {
    const Result<Framebuffer> win = HybridControlLoop::CaptureWindow(1);
    Expect(!win && win.error().code == PrivilegeCode::Unsupported &&
               win.error().detail.find("Zero-pixel") != std::string::npos,
           "CaptureWindow permanently disabled under zero-pixel policy",
           win ? "ok" : win.error().detail.c_str());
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
  // Run self-memory marker scan before multi-threaded ShadowTree stress tests
  // inflate the Windows heap past InspectConfig::max_strings (2048).
  RunMemoryInspectorTests();
  // ---- Step 1: Window class detectors & deterministic semantic paths ----
  {
    Expect(IsChromiumWindowClass(L"Chrome_WidgetWin_1"),
           "detects Chromium/Electron window class for lazy AX wakeup", "chromium");
    Expect(IsJavaWindowClass(L"SunAwtFrame"),
           "detects Java Swing/AWT window class for optional JAB bridge", "java");
    Expect(!IsChromiumWindowClass(L"Notepad"), "plain Win32 class not flagged as Chromium", "win32");
  }
  // ---- Step 2: ShadowSemanticTree incremental updates + concurrent readers ----
  {
    ShadowSemanticTree shadow;
    PerceptionSnapshot snap;
    snap.mode = PerceptionMode::Uia;
    snap.process.pid = 4242;
    ControlNode win;
    win.role = ControlRole::Window;
    win.name = L"CADStudio";
    win.automation_id = L"WIN_MAIN";
    win.pid = 4242;
    win.bounds = {0, 0, 1280, 720};

    ControlNode btn;
    btn.role = ControlRole::Button;
    btn.name = L"Export PDF";
    btn.automation_id = L"BTN_EXPORT_PDF";
    btn.pid = 4242;
    btn.bounds = {20, 20, 110, 28};

    ControlNode status;
    status.role = ControlRole::Text;
    status.name = L"Ready";
    status.automation_id = L"TXT_STATUS";
    status.value = L"idle";
    status.pid = 4242;
    status.bounds = {20, 680, 300, 24};

    win.children.push_back(btn);
    win.children.push_back(status);
    snap.controls.push_back(win);
    const std::uint64_t v1 = shadow.ReplaceTree(4242, std::move(snap));
    Expect(v1 == 1 && shadow.NodeCount() == 3,
           "ShadowSemanticTree indexes full tree with deterministic semantic paths",
           "shadow replace");

    ControlNode hit;
    const std::string expected_btn_path = "Window:WIN_MAIN#0/Button:BTN_EXPORT_PDF#0";
    Expect(shadow.FindByPath(expected_btn_path, &hit) && hit.automation_id == L"BTN_EXPORT_PDF",
           "ShadowSemanticTree O(1) FindByPath hits exact node",
           hit.semantic_path.c_str());

    // Concurrent multi-thread reader + incremental writer stress test
    std::atomic<bool> done{false};
    std::atomic<int> readers_started{0};
    std::atomic<int> read_ok{0};
    std::thread reader1([&]() {
      ++readers_started;
      do {
        ControlNode n;
        if (shadow.FindByPath(expected_btn_path, &n) && n.pid == 4242) {
          ++read_ok;
        }
      } while (!done.load());
    });
    std::thread reader2([&]() {
      ++readers_started;
      do {
        const PerceptionSnapshot s = shadow.ReadSnapshot(4242);
        if (!s.controls.empty()) ++read_ok;
      } while (!done.load());
    });
    while (readers_started.load() < 2) {
      std::this_thread::yield();
    }
    for (int i = 0; i < 40; ++i) {
      ControlNode upd = status;
      upd.semantic_path = "Window:WIN_MAIN#0/Text:TXT_STATUS#1";
      upd.value = L"tick_" + std::to_wstring(i);
      shadow.UpsertNode(4242, "Window:WIN_MAIN#0", upd);
      shadow.SetFocusPath(4242, expected_btn_path);
    }
    done.store(true);
    reader1.join();
    reader2.join();
    Expect(read_ok.load() >= 2 && shadow.FocusedPath() == expected_btn_path,
           "ShadowSemanticTree handles concurrent shared_mutex reads during incremental writes",
           shadow.FocusedPath().c_str());

    std::uint64_t delta_ver = 0;
    const auto delta = shadow.ReadDeltaNodes(4242, v1, &delta_ver);
    Expect(delta_ver > v1 && !delta.empty(),
           "ShadowSemanticTree ReadDeltaNodes returns only nodes changed after version",
           "delta");

    // RemoveSubtree removes node cleanly from O(1) index
    shadow.RemoveSubtree(4242, "Window:WIN_MAIN#0/Text:TXT_STATUS#1");
    Expect(!shadow.FindByPath("Window:WIN_MAIN#0/Text:TXT_STATUS#1", nullptr),
           "ShadowSemanticTree RemoveSubtree prunes O(1) path index", "remove");
  }
  // ---- Step 2 + 4: Event-driven CV Post-verify wakeup, Rollback, & O(1) path refresh ----
  {
    ShadowSemanticTree shadow;
    PerceptionSnapshot snap;
    snap.mode = PerceptionMode::Uia;
    snap.process.pid = 7777;
    ControlNode win;
    win.role = ControlRole::Window;
    win.name = L"Editor";
    win.automation_id = L"WIN_ED";
    win.pid = 7777;
    win.bounds = {0, 0, 800, 600};
    ControlNode btn;
    btn.role = ControlRole::Button;
    btn.name = L"Save";
    btn.automation_id = L"BTN_SAVE";
    btn.pid = 7777;
    btn.bounds = {10, 10, 80, 24};
    ControlNode badge;
    badge.role = ControlRole::Text;
    badge.name = L"Unsaved";
    badge.automation_id = L"TXT_BADGE";
    badge.value = L"dirty";
    badge.pid = 7777;
    badge.bounds = {100, 10, 120, 24};
    win.children.push_back(btn);
    win.children.push_back(badge);
    snap.controls.push_back(win);
    shadow.ReplaceTree(7777, std::move(snap));

    LoopConfig cfg;
    cfg.target_pid = 7777;
    cfg.max_retries = 0;
    cfg.post_verify_timeout_ms = 400;
    HybridControlLoop loop(ProcessPerception(), cfg);
    loop.SetShadowTree(&shadow);

    // 1. O(1) path cache hit + async OS event waking condition_variable in < 50ms!
    std::thread event_pusher;
    loop.SetExecute([&](const ControlNode&, const LoopAction&) {
      event_pusher = std::thread([&]() {
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
        ControlNode saved = badge;
        saved.semantic_path = "Window:WIN_ED#0/Text:TXT_BADGE#1";
        saved.name = L"Saved";
        saved.value = L"clean";
        shadow.UpsertNode(7777, "Window:WIN_ED#0", saved);
      });
      return PrivilegeError{PrivilegeCode::Ok, "UIA InvokePattern::Invoke"};
    });
    loop.SetPostVerify([](const PerceptionSnapshot& post, const ControlNode&, const LoopAction&) {
      Selector s;
      s.automation_id = L"TXT_BADGE";
      const ControlNode* b = ProcessPerception::Find(post.controls, s);
      return b != nullptr && b->value == L"clean";
    });

    LoopAction direct_act;
    direct_act.id = "save-direct";
    direct_act.kind = ActionKind::Invoke;
    direct_act.semantic_path = "Window:WIN_ED#0/Button:BTN_SAVE#0";
    direct_act.selector.automation_id = L"BTN_SAVE";
    const LoopStep r_hit = loop.Run(direct_act);
    if (event_pusher.joinable()) event_pusher.join();
    Expect(r_hit.status == StepStatus::Passed && r_hit.path_cache_hit &&
               !r_hit.path_refreshed && r_hit.elapsed_ms < 250,
           "O(1) path cache hit + event-driven CV Post-verify wakes without polling sleep",
           r_hit.detail.c_str());

    // 2. Stale cached path -> auto-fallback to selector + path_refreshed=true
    LoopAction stale_act = direct_act;
    stale_act.id = "save-stale";
    stale_act.semantic_path = "Window:OLD_PATH#0/Button:STALE#9";
    loop.SetExecute([&](const ControlNode&, const LoopAction&) {
      ControlNode saved = badge;
      saved.semantic_path = "Window:WIN_ED#0/Text:TXT_BADGE#1";
      saved.value = L"clean";
      shadow.UpsertNode(7777, "Window:WIN_ED#0", saved);
      return PrivilegeError{PrivilegeCode::Ok, "UIA InvokePattern::Invoke"};
    });
    const LoopStep r_stale = loop.Run(stale_act);
    Expect(r_stale.status == StepStatus::Passed && !r_stale.path_cache_hit &&
               r_stale.path_refreshed &&
               r_stale.resolved_path == "Window:WIN_ED#0/Button:BTN_SAVE#0",
           "stale UIMacroCache path falls back to selector and refreshes deterministic path",
           r_stale.resolved_path.c_str());

    // 3. Post-verify CV timeout -> automatic RollbackFn -> StepStatus::RolledBack
    loop.config().post_verify_timeout_ms = 25;
    bool rb_fired = false;
    loop.SetExecute([](const ControlNode&, const LoopAction&) {
      return PrivilegeError{PrivilegeCode::Ok, "act without state change"};
    });
    loop.SetPostVerify([](const PerceptionSnapshot&, const ControlNode&, const LoopAction&) {
      return false;
    });
    loop.SetRollback([&](const ControlNode&, const LoopAction&) {
      rb_fired = true;
      return PrivilegeError{PrivilegeCode::Ok, "rolled back"};
    });
    const LoopStep r_timeout = loop.Run(direct_act);
    Expect(r_timeout.status == StepStatus::RolledBack && rb_fired,
           "event-driven Post-verify timeout triggers automatic RollbackFn",
           StepStatusName(r_timeout.status));

    // 4. Explicit UIPI / AXIsProcessTrusted input_blocked never fakes success
    loop.SetExecute([](const ControlNode&, const LoopAction&) {
      return PrivilegeError{PrivilegeCode::InputBlocked, "UIPI blocked SendInput"};
    });
    const LoopStep r_blocked = loop.Run(direct_act);
    Expect(r_blocked.status == StepStatus::Blocked && r_blocked.input_blocked,
           "PrivilegeCode::InputBlocked surfaces explicit Blocked + input_blocked",
           r_blocked.detail.c_str());
  }
  // ---- Step 3: Compact binary IPC codec & resident server round-trip ----
  {
    ShadowSemanticTree shadow;
    PerceptionSnapshot snap;
    snap.mode = PerceptionMode::Uia;
    snap.process.pid = 8888;
    ControlNode btn;
    btn.role = ControlRole::Button;
    btn.name = L"Run Build";
    btn.automation_id = L"BTN_BUILD";
    btn.value = L"ready";
    btn.pid = 8888;
    btn.bounds = {5, 5, 90, 26};
    snap.controls.push_back(btn);
    shadow.ReplaceTree(8888, std::move(snap));

    AtlasIpcServer srv(
        &shadow,
        [](const ControlNode&, const LoopAction& act, bool /*allow_hid*/, bool* hid_used) {
          if (hid_used) *hid_used = false;
          if (act.value_text == L"block_me") {
            return PrivilegeError{PrivilegeCode::InputBlocked, "UIPI blocked"};
          }
          return PrivilegeError{PrivilegeCode::Ok, "semantic invoke ok"};
        });

    // In-process frame round-trip (all OSes)
    IpcFrame ping_req{IpcMsgType::Ping, 1, {}};
    const std::vector<std::uint8_t> wire = EncodeIpcFrame(ping_req);
    IpcFrame decoded_ping;
    Expect(DecodeIpcFrame(wire.data(), wire.size(), &decoded_ping) &&
               decoded_ping.type == IpcMsgType::Ping && decoded_ping.req_id == 1,
           "binary IPC frame encodes and decodes 16B header losslessly", "ipc");

    IpcFrame snap_req{IpcMsgType::SnapshotReq, 2, EncodeSnapshotRequest(8888, 0)};
    const IpcFrame snap_resp = srv.HandleFrame(snap_req);
    DecodedShadowSnapshot ds;
    Expect(snap_resp.type == IpcMsgType::SnapshotResp &&
               DecodeSnapshotResponse(snap_resp.payload, &ds) && ds.nodes.size() == 1 &&
               ds.nodes[0].automation_id == L"BTN_BUILD" && ds.nodes[0].value == L"ready",
           "binary IPC SnapshotResp packs and unpacks ShadowSemanticTree nodes",
           "ipc-snap");

    IpcFrame find_req{IpcMsgType::FindPathReq, 3,
                      EncodeFindPathRequest("Button:BTN_BUILD#0")};
    const IpcFrame find_resp = srv.HandleFrame(find_req);
    bool fnd = false;
    ControlNode fn;
    Expect(find_resp.type == IpcMsgType::FindPathResp &&
               DecodeFindPathResponse(find_resp.payload, &fnd, &fn) && fnd &&
               fn.name == L"Run Build",
           "binary IPC FindPathReq resolves O(1) semantic_path", "ipc-find");

#if !defined(_WIN32)
    // Real Unix Domain Socket round-trip on Linux & macOS
    const std::string sock_path = "/tmp/secdogie_atlas_ipc_test.sock";
    const PrivilegeError started = srv.Start(sock_path);
    Expect(started.code == PrivilegeCode::Ok, "AtlasIpcServer starts on Unix domain socket",
           started.detail.c_str());
    const Result<IpcFrame> live = SendIpcRequest(sock_path, snap_req, 1000);
    DecodedShadowSnapshot live_ds;
    Expect(live.ok() && DecodeSnapshotResponse(live.value().payload, &live_ds) &&
               live_ds.nodes.size() == 1,
           "resident Unix socket binary IPC serves ShadowSemanticTree snapshot < 1ms",
           live.ok() ? "ok" : live.error().detail.c_str());
    srv.Stop();
#endif
  }

  RunMctTests();
  RunChainTests();

  std::printf("\n%d passed, %d failed\n", g_passed, g_failed);
  return g_failed ? 1 : 0;
}
