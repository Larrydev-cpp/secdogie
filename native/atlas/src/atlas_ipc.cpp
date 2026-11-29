#include "atlas_ipc.h"

#include "utf.h"

#include <algorithm>
#include <cstring>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <cerrno>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>
#endif

namespace secdogie::atlas {
namespace {

constexpr char kMagic[4] = {'S', 'D', 'A', 'T'};

void PutU8(std::vector<std::uint8_t>& b, std::uint8_t v) { b.push_back(v); }
void PutU16(std::vector<std::uint8_t>& b, std::uint16_t v) {
  b.push_back(static_cast<std::uint8_t>(v & 0xFFu));
  b.push_back(static_cast<std::uint8_t>((v >> 8) & 0xFFu));
}
void PutU32(std::vector<std::uint8_t>& b, std::uint32_t v) {
  for (int i = 0; i < 4; ++i) b.push_back(static_cast<std::uint8_t>((v >> (i * 8)) & 0xFFu));
}
void PutI32(std::vector<std::uint8_t>& b, std::int32_t v) {
  PutU32(b, static_cast<std::uint32_t>(v));
}
void PutU64(std::vector<std::uint8_t>& b, std::uint64_t v) {
  for (int i = 0; i < 8; ++i) b.push_back(static_cast<std::uint8_t>((v >> (i * 8)) & 0xFFu));
}

bool GetU8(const std::uint8_t* d, std::size_t n, std::size_t* off, std::uint8_t* out) {
  if (*off + 1 > n) return false;
  *out = d[(*off)++];
  return true;
}
bool GetU16(const std::uint8_t* d, std::size_t n, std::size_t* off, std::uint16_t* out) {
  if (*off + 2 > n) return false;
  *out = static_cast<std::uint16_t>(d[*off] | (static_cast<std::uint16_t>(d[*off + 1]) << 8));
  *off += 2;
  return true;
}
bool GetU32(const std::uint8_t* d, std::size_t n, std::size_t* off, std::uint32_t* out) {
  if (*off + 4 > n) return false;
  *out = static_cast<std::uint32_t>(d[*off]) |
         (static_cast<std::uint32_t>(d[*off + 1]) << 8) |
         (static_cast<std::uint32_t>(d[*off + 2]) << 16) |
         (static_cast<std::uint32_t>(d[*off + 3]) << 24);
  *off += 4;
  return true;
}
bool GetI32(const std::uint8_t* d, std::size_t n, std::size_t* off, std::int32_t* out) {
  std::uint32_t u = 0;
  if (!GetU32(d, n, off, &u)) return false;
  *out = static_cast<std::int32_t>(u);
  return true;
}
bool GetU64(const std::uint8_t* d, std::size_t n, std::size_t* off, std::uint64_t* out) {
  if (*off + 8 > n) return false;
  std::uint64_t v = 0;
  for (int i = 0; i < 8; ++i) {
    v |= static_cast<std::uint64_t>(d[*off + i]) << (i * 8);
  }
  *off += 8;
  *out = v;
  return true;
}

std::string ClampStr(const std::string& s) {
  return s.size() > 65535u ? s.substr(0, 65535u) : s;
}

#if !defined(_WIN32)
bool ReadExact(int fd, std::uint8_t* buf, std::size_t want) {
  std::size_t got = 0;
  while (got < want) {
    const ssize_t r = recv(fd, buf + got, want - got, 0);
    if (r <= 0) return false;
    got += static_cast<std::size_t>(r);
  }
  return true;
}

bool WriteExact(int fd, const std::uint8_t* buf, std::size_t want) {
  std::size_t sent = 0;
  while (sent < want) {
    const ssize_t w = send(fd, buf + sent, want - sent, 0);
    if (w <= 0) return false;
    sent += static_cast<std::size_t>(w);
  }
  return true;
}
#endif

}  // namespace

std::vector<std::uint8_t> EncodeIpcFrame(const IpcFrame& frame) {
  std::vector<std::uint8_t> out;
  out.reserve(kIpcHeaderBytes + frame.payload.size());
  out.insert(out.end(), kMagic, kMagic + 4);
  PutU16(out, kIpcProtocolVersion);
  PutU16(out, static_cast<std::uint16_t>(frame.type));
  PutU32(out, frame.req_id);
  PutU32(out, static_cast<std::uint32_t>(frame.payload.size()));
  out.insert(out.end(), frame.payload.begin(), frame.payload.end());
  return out;
}

bool DecodeIpcFrame(const std::uint8_t* data, std::size_t len, IpcFrame* out,
                    std::size_t* consumed) {
  if (!data || !out || len < kIpcHeaderBytes) return false;
  if (std::memcmp(data, kMagic, 4) != 0) return false;
  std::size_t off = 4;
  std::uint16_t ver = 0;
  std::uint16_t msg = 0;
  std::uint32_t req_id = 0;
  std::uint32_t plen = 0;
  if (!GetU16(data, len, &off, &ver) || !GetU16(data, len, &off, &msg) ||
      !GetU32(data, len, &off, &req_id) || !GetU32(data, len, &off, &plen)) {
    return false;
  }
  if (ver != kIpcProtocolVersion || plen > kIpcMaxPayloadBytes) return false;
  if (kIpcHeaderBytes + plen > len) return false;
  out->type = static_cast<IpcMsgType>(msg);
  out->req_id = req_id;
  out->payload.assign(data + kIpcHeaderBytes, data + kIpcHeaderBytes + plen);
  if (consumed) *consumed = kIpcHeaderBytes + plen;
  return true;
}

void AppendPackedNode(std::vector<std::uint8_t>& buf, const ControlNode& node) {
  const std::string path = ClampStr(node.semantic_path);
  const std::string aid = ClampStr(WideToUtf8(node.automation_id));
  const std::string name = ClampStr(WideToUtf8(node.name));
  const std::string val = ClampStr(WideToUtf8(node.value));
  PutU8(buf, static_cast<std::uint8_t>(node.role));
  PutU8(buf, node.enabled ? 1u : 0u);
  PutU32(buf, node.pid);
  PutU64(buf, node.hwnd);
  PutI32(buf, node.bounds.x);
  PutI32(buf, node.bounds.y);
  PutI32(buf, node.bounds.w);
  PutI32(buf, node.bounds.h);
  PutU16(buf, static_cast<std::uint16_t>(path.size()));
  PutU16(buf, static_cast<std::uint16_t>(aid.size()));
  PutU16(buf, static_cast<std::uint16_t>(name.size()));
  PutU16(buf, static_cast<std::uint16_t>(val.size()));
  buf.insert(buf.end(), path.begin(), path.end());
  buf.insert(buf.end(), aid.begin(), aid.end());
  buf.insert(buf.end(), name.begin(), name.end());
  buf.insert(buf.end(), val.begin(), val.end());
}

bool ReadPackedNode(const std::uint8_t* data, std::size_t len, std::size_t* offset,
                    ControlNode* out) {
  if (!data || !offset || !out) return false;
  std::uint8_t role_u8 = 0;
  std::uint8_t enabled_u8 = 0;
  std::uint16_t path_len = 0, aid_len = 0, name_len = 0, val_len = 0;
  ControlNode n;
  if (!GetU8(data, len, offset, &role_u8) || !GetU8(data, len, offset, &enabled_u8) ||
      !GetU32(data, len, offset, &n.pid) || !GetU64(data, len, offset, &n.hwnd) ||
      !GetI32(data, len, offset, &n.bounds.x) || !GetI32(data, len, offset, &n.bounds.y) ||
      !GetI32(data, len, offset, &n.bounds.w) || !GetI32(data, len, offset, &n.bounds.h) ||
      !GetU16(data, len, offset, &path_len) || !GetU16(data, len, offset, &aid_len) ||
      !GetU16(data, len, offset, &name_len) || !GetU16(data, len, offset, &val_len)) {
    return false;
  }
  const std::size_t total_str =
      static_cast<std::size_t>(path_len) + aid_len + name_len + val_len;
  if (*offset + total_str > len) return false;

  auto read_str = [&](std::uint16_t slen) -> std::string {
    std::string s(reinterpret_cast<const char*>(data + *offset), slen);
    *offset += slen;
    return s;
  };
  n.role = role_u8 <= static_cast<std::uint8_t>(ControlRole::Custom)
               ? static_cast<ControlRole>(role_u8)
               : ControlRole::Custom;
  n.enabled = enabled_u8 != 0;
  n.semantic_path = read_str(path_len);
  const std::string aid = read_str(aid_len);
  const std::string name = read_str(name_len);
  const std::string val = read_str(val_len);
  n.automation_id = Utf8ToWide(aid);
  n.name = Utf8ToWide(name);
  n.value = Utf8ToWide(val);
  n.id = aid.empty() ? name : aid;
  *out = std::move(n);
  return true;
}

std::vector<std::uint8_t> EncodeSnapshotResponse(std::uint64_t version,
                                                 std::uint32_t pid,
                                                 bool is_delta,
                                                 const std::string& focused_path,
                                                 const std::vector<ControlNode>& nodes) {
  std::vector<std::uint8_t> p;
  const std::string fp = ClampStr(focused_path);
  PutU64(p, version);
  PutU32(p, pid);
  PutU8(p, is_delta ? 1u : 0u);
  PutU16(p, static_cast<std::uint16_t>(fp.size()));
  p.insert(p.end(), fp.begin(), fp.end());
  PutU32(p, static_cast<std::uint32_t>(nodes.size()));
  for (const auto& n : nodes) AppendPackedNode(p, n);
  return p;
}

bool DecodeSnapshotResponse(const std::vector<std::uint8_t>& payload,
                            DecodedShadowSnapshot* out) {
  if (!out) return false;
  const std::uint8_t* d = payload.data();
  const std::size_t n = payload.size();
  std::size_t off = 0;
  std::uint8_t delta_u8 = 0;
  std::uint16_t fp_len = 0;
  std::uint32_t count = 0;
  DecodedShadowSnapshot s;
  if (!GetU64(d, n, &off, &s.version) || !GetU32(d, n, &off, &s.pid) ||
      !GetU8(d, n, &off, &delta_u8) || !GetU16(d, n, &off, &fp_len)) {
    return false;
  }
  if (off + fp_len > n) return false;
  s.is_delta = delta_u8 != 0;
  s.focused_path.assign(reinterpret_cast<const char*>(d + off), fp_len);
  off += fp_len;
  if (!GetU32(d, n, &off, &count) || count > 65536u) return false;
  s.nodes.reserve(count);
  for (std::uint32_t i = 0; i < count; ++i) {
    ControlNode node;
    if (!ReadPackedNode(d, n, &off, &node)) return false;
    s.nodes.push_back(std::move(node));
  }
  *out = std::move(s);
  return true;
}

std::vector<std::uint8_t> EncodeSnapshotRequest(std::uint32_t pid,
                                                std::uint64_t since_version) {
  std::vector<std::uint8_t> p;
  PutU32(p, pid);
  PutU64(p, since_version);
  return p;
}

std::vector<std::uint8_t> EncodeFindPathRequest(const std::string& semantic_path) {
  std::vector<std::uint8_t> p;
  const std::string s = ClampStr(semantic_path);
  PutU16(p, static_cast<std::uint16_t>(s.size()));
  p.insert(p.end(), s.begin(), s.end());
  return p;
}

bool DecodeFindPathResponse(const std::vector<std::uint8_t>& payload, bool* found,
                            ControlNode* out) {
  if (!found || payload.empty()) return false;
  std::size_t off = 0;
  std::uint8_t f = 0;
  if (!GetU8(payload.data(), payload.size(), &off, &f)) return false;
  *found = (f != 0);
  if (!*found) return true;
  if (!out) return true;
  return ReadPackedNode(payload.data(), payload.size(), &off, out);
}

// ---- AtlasIpcServer --------------------------------------------------------

AtlasIpcServer::AtlasIpcServer(ShadowSemanticTree* tree, InvokeHandler invoke)
    : tree_(tree), invoke_(std::move(invoke)) {}

AtlasIpcServer::~AtlasIpcServer() { Stop(); }

IpcFrame AtlasIpcServer::HandleFrame(const IpcFrame& req) const {
  IpcFrame resp;
  resp.req_id = req.req_id;
  if (!tree_) {
    resp.type = IpcMsgType::ErrorResp;
    return resp;
  }
  if (req.type == IpcMsgType::Ping) {
    resp.type = IpcMsgType::Pong;
    const char pong[] = "atlas-shadow-v1";
    resp.payload.assign(pong, pong + sizeof(pong) - 1);
    return resp;
  }
  if (req.type == IpcMsgType::SnapshotReq) {
    std::uint32_t pid = 0;
    std::uint64_t since_ver = 0;
    std::size_t off = 0;
    if (req.payload.size() >= 12) {
      GetU32(req.payload.data(), req.payload.size(), &off, &pid);
      GetU64(req.payload.data(), req.payload.size(), &off, &since_ver);
    }
    std::uint64_t ver = 0;
    std::vector<ControlNode> nodes = tree_->ReadDeltaNodes(pid, since_ver, &ver);
    resp.type = IpcMsgType::SnapshotResp;
    resp.payload = EncodeSnapshotResponse(
        ver, pid ? pid : tree_->ActivePid(), since_ver > 0, tree_->FocusedPath(), nodes);
    return resp;
  }
  if (req.type == IpcMsgType::FindPathReq) {
    std::size_t off = 0;
    std::uint16_t plen = 0;
    std::string path;
    if (GetU16(req.payload.data(), req.payload.size(), &off, &plen) &&
        off + plen <= req.payload.size()) {
      path.assign(reinterpret_cast<const char*>(req.payload.data() + off), plen);
    }
    ControlNode hit;
    const bool found = tree_->FindByPath(path, &hit);
    resp.type = IpcMsgType::FindPathResp;
    PutU8(resp.payload, found ? 1u : 0u);
    if (found) AppendPackedNode(resp.payload, hit);
    return resp;
  }
  if (req.type == IpcMsgType::InvokeReq) {
    std::size_t off = 0;
    std::uint8_t op_u8 = 0, hid_u8 = 0;
    std::uint32_t pid = 0;
    std::uint16_t plen = 0, vlen = 0;
    const auto* d = req.payload.data();
    const auto n = req.payload.size();
    resp.type = IpcMsgType::InvokeResp;
    if (!GetU8(d, n, &off, &op_u8) || !GetU8(d, n, &off, &hid_u8) ||
        !GetU32(d, n, &off, &pid) || !GetU16(d, n, &off, &plen) || off + plen > n) {
      PutU8(resp.payload, static_cast<std::uint8_t>(PrivilegeCode::BadCommand));
      PutU8(resp.payload, 0u);
      PutU8(resp.payload, 0u);
      PutU16(resp.payload, 0u);
      return resp;
    }
    std::string path(reinterpret_cast<const char*>(d + off), plen);
    off += plen;
    std::string val;
    if (GetU16(d, n, &off, &vlen) && off + vlen <= n) {
      val.assign(reinterpret_cast<const char*>(d + off), vlen);
    }
    ControlNode target;
    PrivilegeError err{PrivilegeCode::Failed, "semantic path not found in ShadowSemanticTree"};
    bool hid_used = false;
    if (tree_->FindByPath(path, &target)) {
      LoopAction act;
      act.kind = op_u8 <= static_cast<std::uint8_t>(ActionKind::Collapse)
                     ? static_cast<ActionKind>(op_u8)
                     : ActionKind::Invoke;
      act.semantic_path = path;
      act.value_text = Utf8ToWide(val);
      if (invoke_) {
        err = invoke_(target, act, hid_u8 != 0, &hid_used);
      } else {
        err = HybridControlLoop::ExecuteDefault(target, act);
      }
    }
    const std::string detail = ClampStr(err.detail);
    PutU8(resp.payload, static_cast<std::uint8_t>(err.code));
    PutU8(resp.payload, err.code == PrivilegeCode::InputBlocked ? 1u : 0u);
    PutU8(resp.payload, hid_used ? 1u : 0u);
    PutU16(resp.payload, static_cast<std::uint16_t>(detail.size()));
    resp.payload.insert(resp.payload.end(), detail.begin(), detail.end());
    return resp;
  }
  resp.type = IpcMsgType::ErrorResp;
  return resp;
}

PrivilegeError AtlasIpcServer::Start(const std::string& endpoint) {
  if (running_.load()) return PrivilegeError{PrivilegeCode::Ok, "IPC server already running"};
  if (endpoint.empty()) return PrivilegeError{PrivilegeCode::BadCommand, "empty IPC endpoint"};
  endpoint_ = endpoint;
  stop_requested_.store(false);

#if !defined(_WIN32)
  sockaddr_un addr{};
  if (endpoint.size() >= sizeof(addr.sun_path)) {
    return PrivilegeError{PrivilegeCode::BadCommand, "Unix socket path too long"};
  }
  unlink(endpoint.c_str());
  const int fd = socket(AF_UNIX, SOCK_STREAM, 0);
  if (fd < 0) return PrivilegeError{PrivilegeCode::Failed, "socket(AF_UNIX) failed"};
  addr.sun_family = AF_UNIX;
  std::strncpy(addr.sun_path, endpoint.c_str(), sizeof(addr.sun_path) - 1);
  if (bind(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
    close(fd);
    return PrivilegeError{PrivilegeCode::Failed, "bind(AF_UNIX) failed"};
  }
  chmod(endpoint.c_str(), 0600);
  if (listen(fd, 16) != 0) {
    close(fd);
    unlink(endpoint.c_str());
    return PrivilegeError{PrivilegeCode::Failed, "listen(AF_UNIX) failed"};
  }
  listen_fd_ = fd;
#endif
  running_.store(true);
  thread_ = std::thread([this]() { ServeLoop(); });
  return PrivilegeError{PrivilegeCode::Ok, "Atlas resident binary IPC started"};
}

void AtlasIpcServer::ServeLoop() {
#if defined(_WIN32)
  const std::wstring wpipe = Utf8ToWide(endpoint_);
  while (!stop_requested_.load()) {
    HANDLE pipe = CreateNamedPipeW(
        wpipe.c_str(), PIPE_ACCESS_DUPLEX,
        PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
        PIPE_UNLIMITED_INSTANCES, 65536, 65536, 200, nullptr);
    if (pipe == INVALID_HANDLE_VALUE) break;
    const BOOL connected = ConnectNamedPipe(pipe, nullptr) ||
                           GetLastError() == ERROR_PIPE_CONNECTED;
    if (connected && !stop_requested_.load()) {
      std::uint8_t hdr[kIpcHeaderBytes];
      DWORD got = 0;
      if (ReadFile(pipe, hdr, static_cast<DWORD>(kIpcHeaderBytes), &got, nullptr) &&
          got == static_cast<DWORD>(kIpcHeaderBytes)) {
        std::size_t off = 12;
        std::uint32_t plen = 0;
        if (GetU32(hdr, kIpcHeaderBytes, &off, &plen) && plen <= kIpcMaxPayloadBytes) {
          std::vector<std::uint8_t> raw(kIpcHeaderBytes + plen);
          std::memcpy(raw.data(), hdr, kIpcHeaderBytes);
          DWORD pgot = 0;
          if (plen == 0 ||
              (ReadFile(pipe, raw.data() + kIpcHeaderBytes, plen, &pgot, nullptr) &&
               pgot == plen)) {
            IpcFrame req;
            if (DecodeIpcFrame(raw.data(), raw.size(), &req)) {
              const std::vector<std::uint8_t> wire = EncodeIpcFrame(HandleFrame(req));
              DWORD written = 0;
              WriteFile(pipe, wire.data(), static_cast<DWORD>(wire.size()), &written, nullptr);
              FlushFileBuffers(pipe);
            }
          }
        }
      }
      DisconnectNamedPipe(pipe);
    }
    CloseHandle(pipe);
  }
#else
  while (!stop_requested_.load()) {
    fd_set rfds;
    FD_ZERO(&rfds);
    if (listen_fd_ < 0) break;
    FD_SET(listen_fd_, &rfds);
    timeval tv{};
    tv.tv_usec = 50000;  // 50ms accept wake
    const int sel = select(listen_fd_ + 1, &rfds, nullptr, nullptr, &tv);
    if (sel <= 0) continue;
    const int client = accept(listen_fd_, nullptr, nullptr);
    if (client < 0) continue;
    timeval rtv{};
    rtv.tv_sec = 2;
    setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &rtv, sizeof(rtv));
    setsockopt(client, SOL_SOCKET, SO_SNDTIMEO, &rtv, sizeof(rtv));

    std::uint8_t hdr[kIpcHeaderBytes];
    if (ReadExact(client, hdr, kIpcHeaderBytes)) {
      std::size_t off = 12;
      std::uint32_t plen = 0;
      if (GetU32(hdr, kIpcHeaderBytes, &off, &plen) && plen <= kIpcMaxPayloadBytes) {
        std::vector<std::uint8_t> raw(kIpcHeaderBytes + plen);
        std::memcpy(raw.data(), hdr, kIpcHeaderBytes);
        if (plen == 0 || ReadExact(client, raw.data() + kIpcHeaderBytes, plen)) {
          IpcFrame req;
          if (DecodeIpcFrame(raw.data(), raw.size(), &req)) {
            const std::vector<std::uint8_t> wire = EncodeIpcFrame(HandleFrame(req));
            WriteExact(client, wire.data(), wire.size());
          }
        }
      }
    }
    close(client);
  }
#endif
  running_.store(false);
}

void AtlasIpcServer::Stop() {
  stop_requested_.store(true);
#if defined(_WIN32)
  if (!endpoint_.empty()) {
    const std::wstring wpipe = Utf8ToWide(endpoint_);
    HANDLE wake = CreateFileW(wpipe.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr,
                              OPEN_EXISTING, 0, nullptr);
    if (wake != INVALID_HANDLE_VALUE) CloseHandle(wake);
  }
#else
  if (listen_fd_ >= 0) {
    shutdown(listen_fd_, SHUT_RDWR);
    close(listen_fd_);
    listen_fd_ = -1;
  }
#endif
  if (thread_.joinable()) thread_.join();
#if !defined(_WIN32)
  if (!endpoint_.empty()) unlink(endpoint_.c_str());
#endif
  running_.store(false);
}

Result<IpcFrame> SendIpcRequest(const std::string& endpoint, const IpcFrame& req,
                                std::uint32_t timeout_ms) {
  const std::vector<std::uint8_t> wire = EncodeIpcFrame(req);
#if defined(_WIN32)
  const std::wstring wpipe = Utf8ToWide(endpoint);
  if (!WaitNamedPipeW(wpipe.c_str(), timeout_ms)) {
    return PrivilegeError{PrivilegeCode::Failed, "WaitNamedPipeW timed out"};
  }
  HANDLE pipe = CreateFileW(wpipe.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr,
                            OPEN_EXISTING, 0, nullptr);
  if (pipe == INVALID_HANDLE_VALUE) {
    return PrivilegeError{PrivilegeCode::Failed, "CreateFileW(named pipe) failed"};
  }
  DWORD written = 0;
  const BOOL wok = WriteFile(pipe, wire.data(), static_cast<DWORD>(wire.size()), &written, nullptr);
  if (!wok || static_cast<std::size_t>(written) != wire.size()) {
    CloseHandle(pipe);
    return PrivilegeError{PrivilegeCode::Failed, "WriteFile(named pipe) failed"};
  }
  std::uint8_t hdr[kIpcHeaderBytes];
  DWORD got = 0;
  if (!ReadFile(pipe, hdr, static_cast<DWORD>(kIpcHeaderBytes), &got, nullptr) ||
      got != static_cast<DWORD>(kIpcHeaderBytes)) {
    CloseHandle(pipe);
    return PrivilegeError{PrivilegeCode::Failed, "ReadFile(header) failed"};
  }
  std::size_t off = 12;
  std::uint32_t plen = 0;
  if (!GetU32(hdr, kIpcHeaderBytes, &off, &plen) || plen > kIpcMaxPayloadBytes) {
    CloseHandle(pipe);
    return PrivilegeError{PrivilegeCode::Failed, "invalid IPC response header"};
  }
  std::vector<std::uint8_t> raw(kIpcHeaderBytes + plen);
  std::memcpy(raw.data(), hdr, kIpcHeaderBytes);
  DWORD pgot = 0;
  if (plen > 0 && (!ReadFile(pipe, raw.data() + kIpcHeaderBytes, plen, &pgot, nullptr) ||
                   pgot != plen)) {
    CloseHandle(pipe);
    return PrivilegeError{PrivilegeCode::Failed, "ReadFile(payload) failed"};
  }
  CloseHandle(pipe);
  IpcFrame resp;
  if (!DecodeIpcFrame(raw.data(), raw.size(), &resp)) {
    return PrivilegeError{PrivilegeCode::Failed, "DecodeIpcFrame failed"};
  }
  return resp;
#else
  sockaddr_un addr{};
  if (endpoint.size() >= sizeof(addr.sun_path)) {
    return PrivilegeError{PrivilegeCode::BadCommand, "Unix socket path too long"};
  }
  const int fd = socket(AF_UNIX, SOCK_STREAM, 0);
  if (fd < 0) return PrivilegeError{PrivilegeCode::Failed, "socket(AF_UNIX) failed"};
  timeval tv{};
  tv.tv_sec = static_cast<time_t>(timeout_ms / 1000u);
  tv.tv_usec = static_cast<suseconds_t>((timeout_ms % 1000u) * 1000u);
  setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
  setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
  addr.sun_family = AF_UNIX;
  std::strncpy(addr.sun_path, endpoint.c_str(), sizeof(addr.sun_path) - 1);
  if (connect(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
    close(fd);
    return PrivilegeError{PrivilegeCode::Failed, "connect(AF_UNIX) failed"};
  }
  if (!WriteExact(fd, wire.data(), wire.size())) {
    close(fd);
    return PrivilegeError{PrivilegeCode::Failed, "send(AF_UNIX) failed"};
  }
  std::uint8_t hdr[kIpcHeaderBytes];
  if (!ReadExact(fd, hdr, kIpcHeaderBytes)) {
    close(fd);
    return PrivilegeError{PrivilegeCode::Failed, "recv(header) failed"};
  }
  std::size_t off = 12;
  std::uint32_t plen = 0;
  if (!GetU32(hdr, kIpcHeaderBytes, &off, &plen) || plen > kIpcMaxPayloadBytes) {
    close(fd);
    return PrivilegeError{PrivilegeCode::Failed, "invalid IPC response header"};
  }
  std::vector<std::uint8_t> raw(kIpcHeaderBytes + plen);
  std::memcpy(raw.data(), hdr, kIpcHeaderBytes);
  if (plen > 0 && !ReadExact(fd, raw.data() + kIpcHeaderBytes, plen)) {
    close(fd);
    return PrivilegeError{PrivilegeCode::Failed, "recv(payload) failed"};
  }
  close(fd);
  IpcFrame resp;
  if (!DecodeIpcFrame(raw.data(), raw.size(), &resp)) {
    return PrivilegeError{PrivilegeCode::Failed, "DecodeIpcFrame failed"};
  }
  return resp;
#endif
}

}  // namespace secdogie::atlas
