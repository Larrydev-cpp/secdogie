#pragma once

// Zero-copy compact binary IPC daemon for resident Atlas ShadowSemanticTree.
//
// Eliminates per-call subprocess spawns and large JSON serialization overhead:
//   - POSIX (Linux/macOS): local Unix Domain Socket (AF_UNIX, 0600 owner-only)
//   - Windows            : local Named Pipe (PIPE_REJECT_REMOTE_CLIENTS)
//
// Wire header (16 bytes, little-endian):
//   magic[4] = "SDAT" | version(u16=1) | msg_type(u16) | req_id(u32) | payload_len(u32)

#include "hybrid_control_loop.h"
#include "privilege_error.h"
#include "shadow_tree.h"

#include <atomic>
#include <cstdint>
#include <functional>
#include <string>
#include <thread>
#include <vector>

namespace secdogie::atlas {

constexpr std::uint16_t kIpcProtocolVersion = 1;
constexpr std::size_t kIpcHeaderBytes = 16;
constexpr std::uint32_t kIpcMaxPayloadBytes = 8u * 1024u * 1024u;

enum class IpcMsgType : std::uint16_t {
  Ping = 0x0001,
  SnapshotReq = 0x0002,
  FindPathReq = 0x0003,
  InvokeReq = 0x0004,
  Pong = 0x0081,
  SnapshotResp = 0x0082,
  FindPathResp = 0x0083,
  InvokeResp = 0x0084,
  ErrorResp = 0x00FF,
};

struct IpcFrame {
  IpcMsgType type = IpcMsgType::Ping;
  std::uint32_t req_id = 0;
  std::vector<std::uint8_t> payload;
};

struct DecodedShadowSnapshot {
  std::uint64_t version = 0;
  std::uint32_t pid = 0;
  bool is_delta = false;
  std::string focused_path;
  std::vector<ControlNode> nodes;
};

// Wire-level binary codecs (shared bit-for-bit with Python desktop_harness.py).
std::vector<std::uint8_t> EncodeIpcFrame(const IpcFrame& frame);
bool DecodeIpcFrame(const std::uint8_t* data, std::size_t len, IpcFrame* out,
                    std::size_t* consumed = nullptr);

void AppendPackedNode(std::vector<std::uint8_t>& buf, const ControlNode& node);
bool ReadPackedNode(const std::uint8_t* data, std::size_t len, std::size_t* offset,
                    ControlNode* out);

std::vector<std::uint8_t> EncodeSnapshotResponse(std::uint64_t version,
                                                 std::uint32_t pid,
                                                 bool is_delta,
                                                 const std::string& focused_path,
                                                 const std::vector<ControlNode>& nodes);
bool DecodeSnapshotResponse(const std::vector<std::uint8_t>& payload,
                            DecodedShadowSnapshot* out);

std::vector<std::uint8_t> EncodeSnapshotRequest(std::uint32_t pid,
                                                std::uint64_t since_version);
std::vector<std::uint8_t> EncodeFindPathRequest(const std::string& semantic_path);
bool DecodeFindPathResponse(const std::vector<std::uint8_t>& payload, bool* found,
                            ControlNode* out);

// Resident daemon serving ShadowSemanticTree + semantic invoke over local IPC.
class AtlasIpcServer {
 public:
  using InvokeHandler =
      std::function<PrivilegeError(const ControlNode&, const LoopAction&, bool allow_hid,
                                   bool* hid_used)>;

  explicit AtlasIpcServer(ShadowSemanticTree* tree, InvokeHandler invoke = {});
  ~AtlasIpcServer();

  AtlasIpcServer(const AtlasIpcServer&) = delete;
  AtlasIpcServer& operator=(const AtlasIpcServer&) = delete;

  // Handle a single decoded binary frame (usable in-process or over socket/pipe).
  IpcFrame HandleFrame(const IpcFrame& req) const;

  // Start resident listener on `endpoint` (Unix socket path or Windows pipe name).
  PrivilegeError Start(const std::string& endpoint);
  void Stop();
  bool Running() const noexcept { return running_.load(); }
  const std::string& Endpoint() const noexcept { return endpoint_; }

 private:
  void ServeLoop();

  ShadowSemanticTree* tree_;
  InvokeHandler invoke_;
  std::string endpoint_;
  std::atomic<bool> running_{false};
  std::atomic<bool> stop_requested_{false};
  std::thread thread_;
#if !defined(_WIN32)
  int listen_fd_ = -1;
#endif
};

// Local synchronous binary IPC client (for C++ unit tests & resident callers).
Result<IpcFrame> SendIpcRequest(const std::string& endpoint, const IpcFrame& req,
                                std::uint32_t timeout_ms = 2000);

}  // namespace secdogie::atlas
