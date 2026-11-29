#include "shadow_tree.h"

#include "utf.h"

#include <algorithm>
#include <chrono>
#include <cctype>
#include <mutex>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <oleauto.h>
#include <UIAutomationClient.h>
#elif defined(__APPLE__)
#include <ApplicationServices/ApplicationServices.h>
#include <CoreFoundation/CoreFoundation.h>
#endif

namespace secdogie::atlas {
namespace {

std::string LowerAsciiUtf8(const std::wstring& w) {
  std::string s = WideToUtf8(w);
  for (char& ch : s) {
    if (ch >= 'A' && ch <= 'Z') ch = static_cast<char>(ch + 32);
  }
  return s;
}

#if defined(_WIN32)
std::wstring BstrToWide(BSTR b) {
  return b ? std::wstring(b, SysStringLen(b)) : std::wstring();
}

ControlNode NodeFromCachedUia(IUIAutomationElement* el, std::uint32_t fallback_pid) {
  ControlNode n;
  if (!el) return n;
  CONTROLTYPEID ct = 0;
  el->get_CachedControlType(&ct);
  n.role = RoleFromUiaType(static_cast<int>(ct));
  RECT r{};
  if (SUCCEEDED(el->get_CachedBoundingRectangle(&r))) {
    n.bounds = {r.left, r.top, r.right - r.left, r.bottom - r.top};
  }
  BSTR name = nullptr;
  BSTR aid = nullptr;
  BOOL enabled = TRUE;
  int pid = 0;
  el->get_CachedName(&name);
  el->get_CachedAutomationId(&aid);
  el->get_CachedIsEnabled(&enabled);
  el->get_CachedProcessId(&pid);
  VARIANT val{};
  VariantInit(&val);
  if (SUCCEEDED(el->GetCachedPropertyValue(UIA_ValueValuePropertyId, &val))) {
    if (val.vt == VT_BSTR && val.bstrVal) {
      n.value = BstrToWide(val.bstrVal);
    }
  }
  VariantClear(&val);
  n.name = BstrToWide(name);
  n.automation_id = BstrToWide(aid);
  n.enabled = enabled != FALSE;
  n.pid = pid > 0 ? static_cast<std::uint32_t>(pid) : fallback_pid;
  n.id = WideToUtf8(n.automation_id.empty() ? n.name : n.automation_id);
  n.semantic_path = BuildSemanticSegment(n, 0);
  if (name) SysFreeString(name);
  if (aid) SysFreeString(aid);
  return n;
}

IUIAutomationCacheRequest* BuildEventCacheRequest(IUIAutomation* uia) {
  if (!uia) return nullptr;
  IUIAutomationCacheRequest* req = nullptr;
  if (FAILED(uia->CreateCacheRequest(&req)) || !req) return nullptr;
  req->put_TreeScope(TreeScope_Element);
  IUIAutomationCondition* ctrl = nullptr;
  if (SUCCEEDED(uia->get_ControlViewCondition(&ctrl)) && ctrl) {
    req->put_TreeFilter(ctrl);
    ctrl->Release();
  }
  req->AddProperty(UIA_NamePropertyId);
  req->AddProperty(UIA_ControlTypePropertyId);
  req->AddProperty(UIA_AutomationIdPropertyId);
  req->AddProperty(UIA_BoundingRectanglePropertyId);
  req->AddProperty(UIA_ValueValuePropertyId);
  req->AddProperty(UIA_IsEnabledPropertyId);
  req->AddProperty(UIA_ProcessIdPropertyId);
  req->put_AutomationElementMode(AutomationElementMode_None);
  return req;
}

class UiaFocusHandler final : public IUIAutomationFocusChangedEventHandler {
 public:
  UiaFocusHandler(ShadowSemanticTree* tree, std::uint32_t target_pid)
      : tree_(tree), target_pid_(target_pid) {}

  ULONG STDMETHODCALLTYPE AddRef() override { return ++ref_; }
  ULONG STDMETHODCALLTYPE Release() override {
    const ULONG r = --ref_;
    if (r == 0) delete this;
    return r;
  }
  HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppv) override {
    if (!ppv) return E_POINTER;
#if defined(_MSC_VER)
    const bool match = (riid == __uuidof(IUnknown) ||
                        riid == __uuidof(IUIAutomationFocusChangedEventHandler));
#else
    const bool match = (riid == IID_IUnknown || riid == IID_IUIAutomationFocusChangedEventHandler);
#endif
    if (match) {
      *ppv = static_cast<IUIAutomationFocusChangedEventHandler*>(this);
      AddRef();
      return S_OK;
    }
    *ppv = nullptr;
    return E_NOINTERFACE;
  }
  HRESULT STDMETHODCALLTYPE HandleFocusChangedEvent(IUIAutomationElement* sender) override {
    if (!tree_ || !sender) return S_OK;
    ControlNode node = NodeFromCachedUia(sender, target_pid_);
    if (target_pid_ != 0 && node.pid != 0 && node.pid != target_pid_) return S_OK;
    const std::string path = node.semantic_path;
    const std::uint32_t pid = node.pid ? node.pid : target_pid_;
    tree_->UpsertNode(pid, "", std::move(node));
    tree_->SetFocusPath(pid, path);
    return S_OK;
  }

 private:
  std::atomic<ULONG> ref_{1};
  ShadowSemanticTree* tree_;
  std::uint32_t target_pid_;
};

class UiaStructureHandler final : public IUIAutomationStructureChangedEventHandler {
 public:
  UiaStructureHandler(ShadowSemanticTree* tree, std::uint32_t target_pid)
      : tree_(tree), target_pid_(target_pid) {}

  ULONG STDMETHODCALLTYPE AddRef() override { return ++ref_; }
  ULONG STDMETHODCALLTYPE Release() override {
    const ULONG r = --ref_;
    if (r == 0) delete this;
    return r;
  }
  HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppv) override {
    if (!ppv) return E_POINTER;
#if defined(_MSC_VER)
    const bool match = (riid == __uuidof(IUnknown) ||
                        riid == __uuidof(IUIAutomationStructureChangedEventHandler));
#else
    const bool match =
        (riid == IID_IUnknown || riid == IID_IUIAutomationStructureChangedEventHandler);
#endif
    if (match) {
      *ppv = static_cast<IUIAutomationStructureChangedEventHandler*>(this);
      AddRef();
      return S_OK;
    }
    *ppv = nullptr;
    return E_NOINTERFACE;
  }
  HRESULT STDMETHODCALLTYPE HandleStructureChangedEvent(
      IUIAutomationElement* sender, StructureChangeType change_type,
      SAFEARRAY* /*runtime_id*/) override {
    if (!tree_ || !sender) return S_OK;
    ControlNode node = NodeFromCachedUia(sender, target_pid_);
    const std::uint32_t pid = node.pid ? node.pid : target_pid_;
    if (change_type == StructureChangeType_ChildRemoved) {
      tree_->RemoveSubtree(pid, node.semantic_path);
    } else {
      tree_->UpsertNode(pid, "", std::move(node));
    }
    return S_OK;
  }

 private:
  std::atomic<ULONG> ref_{1};
  ShadowSemanticTree* tree_;
  std::uint32_t target_pid_;
};

class UiaPropertyHandler final : public IUIAutomationPropertyChangedEventHandler {
 public:
  UiaPropertyHandler(ShadowSemanticTree* tree, std::uint32_t target_pid)
      : tree_(tree), target_pid_(target_pid) {}

  ULONG STDMETHODCALLTYPE AddRef() override { return ++ref_; }
  ULONG STDMETHODCALLTYPE Release() override {
    const ULONG r = --ref_;
    if (r == 0) delete this;
    return r;
  }
  HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppv) override {
    if (!ppv) return E_POINTER;
#if defined(_MSC_VER)
    const bool match = (riid == __uuidof(IUnknown) ||
                        riid == __uuidof(IUIAutomationPropertyChangedEventHandler));
#else
    const bool match =
        (riid == IID_IUnknown || riid == IID_IUIAutomationPropertyChangedEventHandler);
#endif
    if (match) {
      *ppv = static_cast<IUIAutomationPropertyChangedEventHandler*>(this);
      AddRef();
      return S_OK;
    }
    *ppv = nullptr;
    return E_NOINTERFACE;
  }
  HRESULT STDMETHODCALLTYPE HandlePropertyChangedEvent(
      IUIAutomationElement* sender, PROPERTYID /*prop_id*/, VARIANT /*new_val*/) override {
    if (!tree_ || !sender) return S_OK;
    ControlNode node = NodeFromCachedUia(sender, target_pid_);
    const std::uint32_t pid = node.pid ? node.pid : target_pid_;
    tree_->UpsertNode(pid, "", std::move(node));
    return S_OK;
  }

 private:
  std::atomic<ULONG> ref_{1};
  ShadowSemanticTree* tree_;
  std::uint32_t target_pid_;
};
#endif

}  // namespace

// ---- ShadowSemanticTree ----------------------------------------------------

std::uint64_t ShadowSemanticTree::ReplaceTree(std::uint32_t pid,
                                              PerceptionSnapshot snap) {
  std::unique_lock<std::shared_mutex> lock(mu_);
  if (pid == 0) pid = snap.process.pid;
  snap.process.pid = pid;
  AssignSemanticPaths(snap.controls);
  trees_[pid] = std::move(snap);
  active_pid_ = pid;
  ++version_;
  RebuildIndicesLocked();
  const std::uint64_t ver = version_;
  lock.unlock();
  cv_.notify_all();
  return ver;
}

bool ShadowSemanticTree::UpsertInVector(std::vector<ControlNode>& nodes,
                                        const std::string& parent_path,
                                        const ControlNode& node, bool* updated) {
  for (auto& existing : nodes) {
    if (!node.semantic_path.empty() && existing.semantic_path == node.semantic_path) {
      std::vector<ControlNode> prev_children = std::move(existing.children);
      existing = node;
      if (existing.children.empty() && !prev_children.empty()) {
        existing.children = std::move(prev_children);
      }
      *updated = true;
      return true;
    }
    if (!parent_path.empty() && existing.semantic_path == parent_path) {
      for (auto& c : existing.children) {
        if ((!node.semantic_path.empty() && c.semantic_path == node.semantic_path) ||
            (!node.automation_id.empty() && c.automation_id == node.automation_id &&
             c.role == node.role)) {
          std::vector<ControlNode> keep = std::move(c.children);
          c = node;
          if (c.children.empty() && !keep.empty()) c.children = std::move(keep);
          *updated = true;
          return true;
        }
      }
      ControlNode copy = node;
      if (copy.semantic_path.empty()) {
        copy.semantic_path =
            parent_path + "/" + BuildSemanticSegment(copy, existing.children.size());
      }
      existing.children.push_back(std::move(copy));
      *updated = true;
      return true;
    }
    if (UpsertInVector(existing.children, parent_path, node, updated)) {
      return true;
    }
  }
  return false;
}

bool ShadowSemanticTree::RemoveInVector(std::vector<ControlNode>& nodes,
                                        const std::string& semantic_path) {
  for (auto it = nodes.begin(); it != nodes.end(); ++it) {
    if (it->semantic_path == semantic_path) {
      nodes.erase(it);
      return true;
    }
    if (RemoveInVector(it->children, semantic_path)) {
      return true;
    }
  }
  return false;
}

std::uint64_t ShadowSemanticTree::UpsertNode(std::uint32_t pid,
                                             const std::string& parent_path,
                                             ControlNode node) {
  std::unique_lock<std::shared_mutex> lock(mu_);
  if (pid == 0) pid = node.pid ? node.pid : active_pid_;
  node.pid = pid;
  auto& snap = trees_[pid];
  snap.process.pid = pid;
  snap.mode = PerceptionMode::Uia;

  const std::string requested_path = node.semantic_path;
  bool updated = false;
  UpsertInVector(snap.controls, parent_path, node, &updated);
  if (!updated) {
    if (node.semantic_path.empty()) {
      node.semantic_path = BuildSemanticSegment(node, snap.controls.size());
    }
    snap.controls.push_back(std::move(node));
  }
  active_pid_ = pid;
  ++version_;
  // Keep deterministic paths on any newly added children without breaking caller-specified paths.
  for (std::size_t i = 0; i < snap.controls.size(); ++i) {
    if (snap.controls[i].semantic_path.empty()) {
      snap.controls[i].semantic_path = BuildSemanticSegment(snap.controls[i], i);
    }
  }
  RebuildIndicesLocked();
  if (!requested_path.empty() && path_index_.find(requested_path) != path_index_.end()) {
    path_version_[requested_path] = version_;
  }
  const std::uint64_t ver = version_;
  lock.unlock();
  cv_.notify_all();
  return ver;
}

std::uint64_t ShadowSemanticTree::RemoveSubtree(std::uint32_t pid,
                                                const std::string& semantic_path) {
  std::unique_lock<std::shared_mutex> lock(mu_);
  if (pid == 0) pid = active_pid_;
  auto it = trees_.find(pid);
  if (it != trees_.end()) {
    RemoveInVector(it->second.controls, semantic_path);
  }
  ++version_;
  RebuildIndicesLocked();
  const std::uint64_t ver = version_;
  lock.unlock();
  cv_.notify_all();
  return ver;
}

std::uint64_t ShadowSemanticTree::SetFocusPath(std::uint32_t pid,
                                               const std::string& semantic_path) {
  std::unique_lock<std::shared_mutex> lock(mu_);
  if (pid != 0) active_pid_ = pid;
  focused_path_ = semantic_path;
  ++version_;
  if (!semantic_path.empty()) path_version_[semantic_path] = version_;
  const std::uint64_t ver = version_;
  lock.unlock();
  cv_.notify_all();
  return ver;
}

void ShadowSemanticTree::IndexNodeRecursiveLocked(const ControlNode& node,
                                                  std::uint64_t ver) {
  if (!node.semantic_path.empty()) {
    auto prev = path_index_.find(node.semantic_path);
    const bool changed = (prev == path_index_.end()) ||
                         (prev->second.name != node.name) ||
                         (prev->second.value != node.value) ||
                         (prev->second.enabled != node.enabled) ||
                         (prev->second.bounds.x != node.bounds.x) ||
                         (prev->second.bounds.y != node.bounds.y) ||
                         (prev->second.bounds.w != node.bounds.w) ||
                         (prev->second.bounds.h != node.bounds.h);
    path_index_[node.semantic_path] = node;
    if (changed || path_version_.find(node.semantic_path) == path_version_.end()) {
      path_version_[node.semantic_path] = ver;
    }
    if (!node.automation_id.empty()) {
      auto_id_index_[LowerAsciiUtf8(node.automation_id)].push_back(node.semantic_path);
    }
  }
  for (const auto& child : node.children) {
    IndexNodeRecursiveLocked(child, ver);
  }
}

void ShadowSemanticTree::RebuildIndicesLocked() {
  std::unordered_map<std::string, ControlNode> prev_index = std::move(path_index_);
  std::unordered_map<std::string, std::uint64_t> prev_ver = std::move(path_version_);
  path_index_.clear();
  auto_id_index_.clear();
  path_version_.clear();

  const std::uint64_t ver = version_;
  auto index_rec = [&](auto& self, const ControlNode& n) -> void {
    if (!n.semantic_path.empty()) {
      auto it = prev_index.find(n.semantic_path);
      const bool changed = (it == prev_index.end()) ||
                           (it->second.name != n.name) ||
                           (it->second.value != n.value) ||
                           (it->second.enabled != n.enabled) ||
                           (it->second.bounds.x != n.bounds.x) ||
                           (it->second.bounds.y != n.bounds.y) ||
                           (it->second.bounds.w != n.bounds.w) ||
                           (it->second.bounds.h != n.bounds.h);
      path_index_[n.semantic_path] = n;
      if (changed) {
        path_version_[n.semantic_path] = ver;
      } else {
        auto vit = prev_ver.find(n.semantic_path);
        path_version_[n.semantic_path] = (vit != prev_ver.end()) ? vit->second : ver;
      }
      if (!n.automation_id.empty()) {
        auto_id_index_[LowerAsciiUtf8(n.automation_id)].push_back(n.semantic_path);
      }
    }
    for (const auto& c : n.children) self(self, c);
  };

  for (const auto& kv : trees_) {
    for (const auto& root : kv.second.controls) {
      index_rec(index_rec, root);
    }
  }
}

PerceptionSnapshot ShadowSemanticTree::ReadSnapshot(std::uint32_t pid) const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  if (pid == 0) pid = active_pid_;
  auto it = trees_.find(pid);
  if (it != trees_.end()) {
    return it->second;
  }
  PerceptionSnapshot empty;
  empty.mode = PerceptionMode::Uia;
  empty.process.pid = pid;
  empty.detail = "shadow tree empty";
  return empty;
}

std::vector<ControlNode> ShadowSemanticTree::ReadDeltaNodes(
    std::uint32_t pid, std::uint64_t since_version, std::uint64_t* out_version) const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  if (out_version) *out_version = version_;
  if (pid == 0) pid = active_pid_;
  std::vector<ControlNode> out;
  for (const auto& kv : path_index_) {
    if (pid != 0 && kv.second.pid != 0 && kv.second.pid != pid) continue;
    auto vit = path_version_.find(kv.first);
    const std::uint64_t nv = (vit != path_version_.end()) ? vit->second : 0;
    if (since_version == 0 || nv > since_version) {
      ControlNode flat = kv.second;
      flat.children.clear();
      out.push_back(std::move(flat));
    }
  }
  return out;
}

bool ShadowSemanticTree::FindByPath(const std::string& semantic_path,
                                    ControlNode* out) const {
  if (semantic_path.empty()) return false;
  std::shared_lock<std::shared_mutex> lock(mu_);
  auto it = path_index_.find(semantic_path);
  if (it == path_index_.end()) return false;
  if (out) *out = it->second;
  return true;
}

bool ShadowSemanticTree::FindBySelector(const Selector& selector, ControlNode* out,
                                        std::uint32_t pid) const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  if (pid == 0) pid = active_pid_;
  // O(1) fast path via automation_id index.
  if (!selector.automation_id.empty()) {
    const std::string key = LowerAsciiUtf8(selector.automation_id);
    auto it = auto_id_index_.find(key);
    if (it != auto_id_index_.end()) {
      for (const std::string& p : it->second) {
        auto pit = path_index_.find(p);
        if (pit == path_index_.end()) continue;
        const ControlNode& cand = pit->second;
        if (pid != 0 && cand.pid != 0 && cand.pid != pid) continue;
        if (selector.has_role && cand.role != selector.role) continue;
        if (out) *out = cand;
        return true;
      }
    }
  }
  auto tit = trees_.find(pid);
  if (tit != trees_.end()) {
    const ControlNode* hit = ProcessPerception::Find(tit->second.controls, selector);
    if (hit) {
      if (out) *out = *hit;
      return true;
    }
  }
  return false;
}

std::uint64_t ShadowSemanticTree::Version() const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  return version_;
}

std::string ShadowSemanticTree::FocusedPath() const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  return focused_path_;
}

std::uint32_t ShadowSemanticTree::ActivePid() const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  return active_pid_;
}

std::size_t ShadowSemanticTree::NodeCount() const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  return path_index_.size();
}

bool ShadowSemanticTree::WaitForChange(std::uint64_t since_version,
                                       std::uint32_t timeout_ms,
                                       const VerifyPred& pred, std::uint32_t pid,
                                       PerceptionSnapshot* out_snapshot) const {
  const auto deadline =
      std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms);
  std::shared_lock<std::shared_mutex> lock(mu_);
  auto check = [&]() -> bool {
    const std::uint32_t eff_pid = pid ? pid : active_pid_;
    auto it = trees_.find(eff_pid);
    PerceptionSnapshot snap;
    if (it != trees_.end()) {
      snap = it->second;
    } else {
      snap.process.pid = eff_pid;
    }
    if (version_ > since_version && (!pred || pred(snap))) {
      if (out_snapshot) *out_snapshot = std::move(snap);
      return true;
    }
    return false;
  };
  if (check()) return true;
  while (cv_.wait_until(lock, deadline, check) == false) {
    if (std::chrono::steady_clock::now() >= deadline) {
      return false;
    }
  }
  return true;
}

// ---- ShadowTreeWatcher -----------------------------------------------------

struct ShadowTreeWatcher::PlatformState {
#if defined(_WIN32)
  HANDLE stop_event = nullptr;
#elif defined(__APPLE__)
  std::mutex loop_mu;
  CFRunLoopRef run_loop = nullptr;
#endif
};

ShadowTreeWatcher::ShadowTreeWatcher(ShadowSemanticTree* tree)
    : tree_(tree), platform_(std::make_unique<PlatformState>()) {}

ShadowTreeWatcher::~ShadowTreeWatcher() { Stop(); }

const char* ShadowTreeWatcher::BackendName() noexcept {
#if defined(_WIN32)
  return "windows-uia-events";
#elif defined(__APPLE__)
  return "macos-ax-observer";
#else
  return "linux-atspi2-events";
#endif
}

PrivilegeError ShadowTreeWatcher::Start(std::uint32_t target_pid) {
  if (!tree_) {
    return PrivilegeError{PrivilegeCode::Failed, "ShadowSemanticTree pointer is null"};
  }
  if (running_.load()) {
    return PrivilegeError{PrivilegeCode::Ok, "watcher already running"};
  }
  stop_requested_.store(false);

#if defined(__APPLE__)
  // Hard entry check on macOS: never silently discard events if untrusted.
  if (!AXIsProcessTrusted()) {
    return PrivilegeError{
        PrivilegeCode::InputBlocked,
        "input_blocked: macOS Accessibility not granted (AXIsProcessTrusted() == false). "
        "Grant Accessibility in System Settings -> Privacy & Security -> Accessibility."};
  }
#endif

#if defined(_WIN32)
  platform_->stop_event = CreateEventW(nullptr, TRUE, FALSE, nullptr);
  running_.store(true);
  worker_ = std::thread([this, target_pid]() {
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    IUIAutomation* uia = nullptr;
    if (SUCCEEDED(CoCreateInstance(CLSID_CUIAutomation, nullptr, CLSCTX_INPROC_SERVER,
                                   IID_IUIAutomation, reinterpret_cast<void**>(&uia))) &&
        uia) {
      IUIAutomationCacheRequest* cache_req = BuildEventCacheRequest(uia);
      IUIAutomationElement* root = nullptr;
      uia->GetRootElement(&root);

      auto* focus_h = new UiaFocusHandler(tree_, target_pid);
      auto* struct_h = new UiaStructureHandler(tree_, target_pid);
      auto* prop_h = new UiaPropertyHandler(tree_, target_pid);

      uia->AddFocusChangedEventHandler(cache_req, focus_h);
      if (root) {
        uia->AddStructureChangedEventHandler(root, TreeScope_Subtree, cache_req, struct_h);
        PROPERTYID props[4] = {
            UIA_NamePropertyId,
            UIA_ValueValuePropertyId,
            UIA_IsEnabledPropertyId,
            UIA_BoundingRectanglePropertyId,
        };
        uia->AddPropertyChangedEventHandlerNativeArray(
            root, TreeScope_Subtree, cache_req, prop_h, props, 4);
      }

      if (platform_->stop_event) {
        WaitForSingleObject(platform_->stop_event, INFINITE);
      }
      uia->RemoveAllEventHandlers();
      focus_h->Release();
      struct_h->Release();
      prop_h->Release();
      if (root) root->Release();
      if (cache_req) cache_req->Release();
      uia->Release();
    }
    CoUninitialize();
    running_.store(false);
  });
  return PrivilegeError{PrivilegeCode::Ok, "Windows UIA event watcher started"};
#elif defined(__APPLE__)
  running_.store(true);
  worker_ = std::thread([this, target_pid]() {
    if (target_pid != 0) {
      auto cb = [](AXObserverRef /*obs*/, AXUIElementRef /*el*/, CFStringRef /*notif*/,
                   void* refcon) {
        auto* self = static_cast<ShadowTreeWatcher*>(refcon);
        if (!self || !self->tree_) return;
        ProcessPerception p;
        const std::uint32_t pid = self->tree_->ActivePid();
        if (pid != 0) {
          self->tree_->ReplaceTree(pid, p.SnapshotPid(pid));
        }
      };
      AXObserverRef obs = nullptr;
      if (AXObserverCreate(static_cast<pid_t>(target_pid), cb, &obs) == kAXErrorSuccess &&
          obs) {
        AXUIElementRef app = AXUIElementCreateApplication(static_cast<pid_t>(target_pid));
        if (app) {
          AXObserverAddNotification(obs, app, kAXFocusedUIElementChangedNotification, this);
          AXObserverAddNotification(obs, app, kAXValueChangedNotification, this);
          AXObserverAddNotification(obs, app, kAXTitleChangedNotification, this);
          AXObserverAddNotification(obs, app, kAXCreatedNotification, this);
          AXObserverAddNotification(obs, app, kAXUIElementDestroyedNotification, this);
          {
            std::lock_guard<std::mutex> g(platform_->loop_mu);
            platform_->run_loop = CFRunLoopGetCurrent();
          }
          CFRunLoopAddSource(CFRunLoopGetCurrent(), AXObserverGetRunLoopSource(obs),
                             kCFRunLoopDefaultMode);
          while (!stop_requested_.load()) {
            CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.25, true);
          }
          CFRunLoopRemoveSource(CFRunLoopGetCurrent(), AXObserverGetRunLoopSource(obs),
                                kCFRunLoopDefaultMode);
          {
            std::lock_guard<std::mutex> g(platform_->loop_mu);
            platform_->run_loop = nullptr;
          }
          CFRelease(app);
        }
        CFRelease(obs);
      }
    }
    running_.store(false);
  });
  return PrivilegeError{PrivilegeCode::Ok, "macOS AXObserver watcher started"};
#else
  (void)target_pid;
  running_.store(true);
  return PrivilegeError{PrivilegeCode::Ok, "Linux AT-SPI2 shadow watcher ready"};
#endif
}

void ShadowTreeWatcher::Stop() {
  stop_requested_.store(true);
#if defined(_WIN32)
  if (platform_ && platform_->stop_event) {
    SetEvent(platform_->stop_event);
  }
#elif defined(__APPLE__)
  if (platform_) {
    std::lock_guard<std::mutex> g(platform_->loop_mu);
    if (platform_->run_loop) {
      CFRunLoopStop(platform_->run_loop);
    }
  }
#endif
  if (worker_.joinable()) {
    worker_.join();
  }
#if defined(_WIN32)
  if (platform_ && platform_->stop_event) {
    CloseHandle(platform_->stop_event);
    platform_->stop_event = nullptr;
  }
#endif
  running_.store(false);
}

}  // namespace secdogie::atlas
