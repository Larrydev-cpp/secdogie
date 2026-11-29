#include "memory_inspector.h"

#include "token_wall.h"
#include "unique_handle.h"
#include "utf.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <psapi.h>
#include <windows.h>
#elif defined(__APPLE__)
#include <libproc.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#endif

namespace secdogie::atlas {
namespace {

std::wstring Basename(const std::wstring& path) {
  const std::size_t slash = path.find_last_of(L"\\/");
  if (slash == std::wstring::npos) return path;
  return path.substr(slash + 1);
}

std::wstring ToLowerAscii(std::wstring s) {
  for (auto& c : s) {
    if (c >= L'A' && c <= L'Z') c = static_cast<wchar_t>(c + 32);
  }
  return s;
}

bool LooksLikeNoise(const std::wstring& s) {
  if (s.size() < 2) return true;
  bool all_same = true;
  for (std::size_t i = 1; i < s.size(); ++i) {
    if (s[i] != s[0]) {
      all_same = false;
      break;
    }
  }
  if (all_same) return true;
  unsigned letters = 0;
  unsigned cjk = 0;
  for (wchar_t c : s) {
    const char32_t cp = static_cast<char32_t>(c);
    if (LetterCp(cp)) ++letters;
    if (CjkCp(cp)) ++cjk;
  }
  if (cjk >= 2) return false;
  if (letters < 3) return true;
  if (letters * 2 < s.size()) return true;
  return false;
}

bool JsonIdentChar(unsigned char c) {
  return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
         (c >= '0' && c <= '9') || c == '_' || c == '-';
}

#if defined(_WIN32) && !defined(SECDOGIE_ATLAS_NO_MEMORY_READ)
RemoteRegion FromMbi(const MEMORY_BASIC_INFORMATION& m) {
  RemoteRegion r;
  r.start = reinterpret_cast<std::uint64_t>(m.BaseAddress);
  r.size = static_cast<std::uint64_t>(m.RegionSize);
  r.protect = m.Protect;
  r.committed = m.State == MEM_COMMIT;
  r.priv = m.Type == MEM_PRIVATE;
  const DWORD p = m.Protect & 0xFFu;
  r.noaccess = (p == PAGE_NOACCESS);
  r.guard = (m.Protect & PAGE_GUARD) != 0;
  r.execute = (p == PAGE_EXECUTE || p == PAGE_EXECUTE_READ ||
               p == PAGE_EXECUTE_READWRITE || p == PAGE_EXECUTE_WRITECOPY);
  r.readable = (p == PAGE_READONLY || p == PAGE_READWRITE || p == PAGE_WRITECOPY ||
                p == PAGE_EXECUTE_READ || p == PAGE_EXECUTE_READWRITE ||
                p == PAGE_EXECUTE_WRITECOPY);
  r.writable = (p == PAGE_READWRITE || p == PAGE_WRITECOPY ||
                p == PAGE_EXECUTE_READWRITE || p == PAGE_EXECUTE_WRITECOPY);
  if (m.Type == MEM_IMAGE) r.pathname = "[image]";
  else if (m.Type == MEM_MAPPED) r.pathname = "[mapped]";
  else if (m.Type == MEM_PRIVATE) r.pathname = "[private]";
  return r;
}

std::vector<RemoteRegion> QueryWindows(HANDLE h) {
  std::vector<RemoteRegion> out;
  unsigned char* addr = nullptr;
  MEMORY_BASIC_INFORMATION mbi{};
  while (VirtualQueryEx(h, addr, &mbi, sizeof(mbi)) == sizeof(mbi)) {
    out.push_back(FromMbi(mbi));
    auto* next = reinterpret_cast<unsigned char*>(mbi.BaseAddress) + mbi.RegionSize;
    if (next <= addr) break;
    addr = next;
    if (out.size() > 65536) break;
  }
  wchar_t path[MAX_PATH];
  for (RemoteRegion& r : out) {
    if (!r.committed || r.size == 0) continue;
    const DWORD n = GetMappedFileNameW(
        h, reinterpret_cast<LPVOID>(static_cast<uintptr_t>(r.start)), path, MAX_PATH);
    if (n == 0) continue;
    r.pathname = WideToUtf8(std::wstring(path, n));
  }
  return out;
}
#endif

#if defined(__linux__) && !defined(SECDOGIE_ATLAS_NO_MEMORY_READ)
int ParseLinuxProtect(const std::string& perm) {
  int p = 0;
  if (perm.size() >= 1 && perm[0] == 'r') p |= 1;
  if (perm.size() >= 2 && perm[1] == 'w') p |= 2;
  if (perm.size() >= 3 && perm[2] == 'x') p |= 4;
  return p;
}

std::vector<RemoteRegion> QueryLinux(std::uint32_t pid) {
  std::vector<RemoteRegion> out;
  std::ifstream in("/proc/" + std::to_string(pid) + "/maps");
  if (!in) return out;
  std::string line;
  while (std::getline(in, line)) {
    unsigned long long start = 0, end = 0;
    char perm[8] = {};
    if (std::sscanf(line.c_str(), "%llx-%llx %7s", &start, &end, perm) < 3) continue;
    RemoteRegion r;
    r.start = start;
    r.size = end > start ? end - start : 0;
    const int p = ParseLinuxProtect(perm);
    r.protect = static_cast<std::uint32_t>(p);
    r.committed = r.size > 0;
    r.readable = (p & 1) != 0;
    r.writable = (p & 2) != 0;
    r.execute = (p & 4) != 0;
    r.noaccess = !r.readable && !r.writable && !r.execute;
    r.guard = false;
    const auto slash = line.find('/');
    const auto bracket = line.find('[');
    if (slash != std::string::npos) r.pathname = line.substr(slash);
    else if (bracket != std::string::npos) r.pathname = line.substr(bracket);
    r.priv = r.pathname.empty() || r.pathname == "[heap]" ||
             r.pathname.rfind("[anon", 0) == 0;
    out.push_back(r);
    if (out.size() > 65536) break;
  }
  return out;
}
#endif

#if defined(__APPLE__) && !defined(SECDOGIE_ATLAS_NO_MEMORY_READ)
std::vector<RemoteRegion> QueryDarwin(const ReadOnlyProcessHandle& h) {
  std::vector<RemoteRegion> out;
  const auto task = static_cast<mach_port_t>(reinterpret_cast<uintptr_t>(h.get()));
  if (!task) return out;
  mach_vm_address_t addr = 0;
  for (;;) {
    mach_vm_size_t size = 0;
    vm_region_basic_info_data_64_t info{};
    mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
    mach_port_t object = MACH_PORT_NULL;
    const kern_return_t kr =
        mach_vm_region(task, &addr, &size, VM_REGION_BASIC_INFO_64,
                       reinterpret_cast<vm_region_info_t>(&info), &count, &object);
    if (kr != KERN_SUCCESS) break;
    if (object != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), object);
    RemoteRegion r;
    r.start = addr;
    r.size = size;
    r.protect = static_cast<std::uint32_t>(info.protection);
    r.committed = size > 0;
    r.readable = (info.protection & VM_PROT_READ) != 0;
    r.writable = (info.protection & VM_PROT_WRITE) != 0;
    r.execute = (info.protection & VM_PROT_EXECUTE) != 0;
    r.noaccess = !r.readable && !r.writable && !r.execute;
    // vm_region_basic_info_64 has `shared` (boolean), not `share_mode`
    // (that field lives on vm_region_extended_info). The wrong field
    // is what broke atlas-tests-macos.
    r.priv = !info.shared;
    char path[4096];
    const int n = proc_regionfilename(static_cast<int>(h.pid()), addr, path, sizeof(path));
    if (n > 0) {
      r.pathname.assign(path, static_cast<std::size_t>(n));
      if (!r.pathname.empty() && r.pathname[0] == '/') r.priv = false;
    } else if (r.priv) {
      r.pathname = "[private]";
    } else {
      r.pathname = "[shared]";
    }
    out.push_back(r);
    if (addr + size <= addr) break;
    addr += size;
    if (out.size() > 65536) break;
  }
  return out;
}
#endif

std::vector<RemoteRegion> QueryRegions(const ReadOnlyProcessHandle& h) {
#if defined(SECDOGIE_ATLAS_NO_MEMORY_READ)
  (void)h;
  return {};
#elif defined(_WIN32)
  return QueryWindows(h.get());
#elif defined(__APPLE__)
  return QueryDarwin(h);
#else
  return QueryLinux(h.pid());
#endif
}

void DedupHits(std::vector<MemoryHit>& hits) {
  std::sort(hits.begin(), hits.end(), [](const MemoryHit& a, const MemoryHit& b) {
    if (a.text != b.text) return a.text < b.text;
#if defined(_WIN32)
    if (a.utf16 != b.utf16) return a.utf16;
#else
    if (a.utf16 != b.utf16) return !a.utf16;
#endif
    return a.address < b.address;
  });
  hits.erase(std::unique(hits.begin(), hits.end(),
                         [](const MemoryHit& a, const MemoryHit& b) {
                           return a.text == b.text;
                         }),
             hits.end());
}

int HitScore(const MemoryHit& h) {
  int letters = 0;
  int us = 0;
  int slash = 0;
  int space = 0;
  for (wchar_t c : h.text) {
    if ((c >= L'A' && c <= L'Z') || (c >= L'a' && c <= L'z') || CjkCp(c)) {
      ++letters;
    } else if (c == L'_') {
      ++us;
    } else if (c == L'/' || c == L'\\') {
      ++slash;
    } else if (c == L' ') {
      ++space;
    }
  }
  int s = letters + us * 12 + space * 6 + static_cast<int>(h.text.size() / 4);
  if (slash >= 2) s -= 50;
  return s;
}

void TrimHits(std::vector<MemoryHit>& hits, std::size_t maxn) {
  DedupHits(hits);
  if (hits.size() <= maxn) return;
  std::partial_sort(hits.begin(), hits.begin() + static_cast<std::ptrdiff_t>(maxn), hits.end(),
                    [](const MemoryHit& a, const MemoryHit& b) {
                      const int sa = HitScore(a);
                      const int sb = HitScore(b);
                      if (sa != sb) return sa > sb;
                      return a.text < b.text;
                    });
  hits.resize(maxn);
}

void ExtractUtf16Le(const std::uint8_t* data, std::size_t n, std::uint64_t base,
                    std::uint32_t pid, const InspectConfig& cfg,
                    std::vector<MemoryHit>& out, bool strict) {
  if (!data || n < 2) return;
  const std::size_t min_n = cfg.min_string;
  const std::size_t max_n = cfg.max_string;
  for (std::size_t i = 0; i + 1 < n && out.size() < cfg.max_strings;) {
    std::uint16_t u = 0;
    std::memcpy(&u, data + i, 2);
    if (!PrintableCp(u)) {
      i += 2;
      continue;
    }
    std::size_t j = i;
    std::wstring s;
    s.reserve(16);
    int ascii_u16 = 0;
    int ascii_pair = 0;
    int cjk = 0;
    int letters = 0;
    while (j + 1 < n && s.size() < max_n) {
      std::uint16_t w = 0;
      std::memcpy(&w, data + j, 2);
      if (!PrintableCp(w)) break;
      const unsigned lo = w & 0xFFu;
      const unsigned hi = (w >> 8) & 0xFFu;
      if (hi == 0 && lo >= 0x20 && lo < 0x7f) ++ascii_u16;
      if (lo >= 0x20 && lo < 0x7f && hi >= 0x20 && hi < 0x7f) ++ascii_pair;
      if (CjkCp(w)) ++cjk;
      if (LetterCp(w)) ++letters;
      AppendWide(s, w);
      j += 2;
    }
    const int units = static_cast<int>(s.size());
    bool ok = (s.size() >= min_n) || (cjk >= 2 && s.size() >= 2);
    if (ok && letters < 2 && cjk == 0) ok = false;
    if (ok && LooksLikeNoise(s)) ok = false;
    // UTF-8 ASCII paired as UTF-16LE lands in the CJK range (e.g. 'Z','o'
    // → U+6F5A). Real UTF-16LE English has a zero high byte. Real CJK can
    // have a few units whose both bytes happen to be ASCII, so require a
    // 75% ASCII-pair majority before dropping the run.
    if (ok && units > 0 && ascii_u16 * 2 < units && ascii_pair * 4 >= units * 3) {
      ok = false;
    }
    if (ok && strict) {
      // Linux/macOS heaps are UTF-8. UTF-16LE is kept only when every
      // code unit has a zero high byte (real wchar / CFString ASCII).
      // CJK on these platforms comes from ExtractUtf8; pairing UTF-8 as
      // UTF-16LE is what produced the garbled 明文.
      if (ascii_u16 != units) ok = false;
    }
    if (ok) {
      MemoryHit hit;
      hit.address = base + i;
      hit.text = std::move(s);
      hit.utf16 = true;
      hit.pid = pid;
      out.push_back(std::move(hit));
    }
    i = (j > i) ? j : i + 2;
  }
}

void ExtractUtf8(const std::uint8_t* data, std::size_t n, std::uint64_t base,
                 std::uint32_t pid, const InspectConfig& cfg,
                 std::vector<MemoryHit>& out) {
  if (!data || n == 0) return;
  const std::size_t min_n = cfg.min_string;
  const std::size_t max_n = cfg.max_string;
  for (std::size_t i = 0; i < n && out.size() < cfg.max_strings;) {
    char32_t cp = 0;
    const std::size_t used = Utf8Decode(data + i, n - i, &cp);
    if (used == 0 || !PrintableCp(cp)) {
      ++i;
      continue;
    }
    std::size_t j = i;
    std::wstring s;
    s.reserve(16);
    int letters = 0;
    int cjk = 0;
    std::size_t weight = 0;
    while (j < n && s.size() < max_n) {
      char32_t c = 0;
      const std::size_t u = Utf8Decode(data + j, n - j, &c);
      if (u == 0 || !PrintableCp(c)) break;
      AppendWide(s, c);
      if (LetterCp(c)) ++letters;
      if (CjkCp(c)) {
        ++cjk;
        weight += 2;
      } else {
        ++weight;
      }
      j += u;
    }
    if (weight >= min_n && (letters >= 2 || cjk >= 2) && !LooksLikeNoise(s)) {
      MemoryHit hit;
      hit.address = base + i;
      hit.text = std::move(s);
      hit.utf16 = false;
      hit.pid = pid;
      out.push_back(std::move(hit));
    }
    i = j == i ? i + 1 : j;
  }
}

}  // namespace

bool RegionSafeToRead(const RemoteRegion& r, const InspectConfig& cfg) noexcept {
  if (!r.committed || r.size == 0) return false;
  if (r.noaccess || r.guard) return false;
  if (!r.readable) return false;
  if (r.execute && !cfg.include_executable) return false;
  if (!r.priv && !cfg.include_mapped) return false;
  if (!cfg.include_stack && r.pathname.find("[stack") != std::string::npos) return false;
  constexpr std::uint64_t kMaxRegion = 1ull << 30;
  if (r.size > kMaxRegion) return false;
  return true;
}

namespace {
std::uint64_t Fnv1a64LowerAscii(const std::wstring& s) noexcept {
  std::uint64_t h = 0xcbf29ce484222325ULL;
  for (wchar_t ch : s) {
    if (ch > 0x7f) return 0;
    unsigned char b = static_cast<unsigned char>(ch);
    if (b >= 'A' && b <= 'Z') b = static_cast<unsigned char>(b + 32);
    h ^= static_cast<std::uint64_t>(b);
    h *= 0x100000001b3ULL;
  }
  return h;
}
}  // namespace

bool ImageNameDenied(const std::wstring& image) noexcept {
  const std::wstring base = ToLowerAscii(Basename(image));
  if (base.empty()) return false;
  const std::uint64_t digest = Fnv1a64LowerAscii(base);
  if (digest == 0) return false;
  // Precomputed FNV-1a 64-bit hashes of protected OS & security service basenames.
  // Primary enforcement is OS-native ProcessProtectionLevelInfo + TokenIntegrityLevel;
  // this secondary hash table keeps protected service names out of binary string tables.
  static constexpr std::uint64_t kProtectedImageHashes[] = {
      0x150270ffa2ef34cfULL,
      0x4a0587f76ace66d7ULL,
      0xc0c1b5e6455d2875ULL,
      0x295ac9a47967f029ULL,
      0x376603f26202195bULL,
      0xaa4a5e4a3f6f51e1ULL,
      0xae1d631a15997f9eULL,
      0xd49858979b8aef48ULL,
      0x1372da77c0d31d8eULL,
      0x2ec22cae5856e936ULL,
      0x93f6a1b20e71102dULL,
      0xe3b1c3adf6eb5ab2ULL,
      0xc02d616b941a3511ULL,
      0xba517b2226212f80ULL,
      0x0116721f8683d2f8ULL,
      0x3e4b8ed44301ef5bULL,
      0xf90f5a5e067cdf7bULL,
  };
  for (std::uint64_t h : kProtectedImageHashes) {
    if (digest == h) return true;
  }
  return false;
}

void ExtractStrings(const std::uint8_t* data, std::size_t n, std::uint64_t base,
                    std::uint32_t pid, const InspectConfig& cfg,
                    std::vector<MemoryHit>& out) {
  if (!data || n == 0) return;
#if defined(_WIN32)
  ExtractUtf16Le(data, n, base, pid, cfg, out, /*strict=*/false);
  ExtractUtf8(data, n, base, pid, cfg, out);
#else
  ExtractUtf8(data, n, base, pid, cfg, out);
  ExtractUtf16Le(data, n, base, pid, cfg, out, /*strict=*/true);
#endif
}

void FillRgbaPreviewFromBgra(DibHit& d, const std::uint8_t* bgra, int src_w, int src_h,
                             int max_edge) {
  d.rgba.clear();
  if (!bgra || src_w <= 0 || src_h <= 0) return;
  if (max_edge <= 0) max_edge = 640;
  int dw = src_w;
  int dh = src_h;
  const int edge = src_w > src_h ? src_w : src_h;
  if (edge > max_edge) {
    dw = (std::max)(1, src_w * max_edge / edge);
    dh = (std::max)(1, src_h * max_edge / edge);
  }
  d.width = dw;
  d.height = dh;
  d.bit_count = 32;
  d.rgba.assign(static_cast<std::size_t>(dw) * static_cast<std::size_t>(dh) * 4, 255);
  for (int y = 0; y < dh; ++y) {
    const int sy = y * src_h / dh;
    for (int x = 0; x < dw; ++x) {
      const int sx = x * src_w / dw;
      const std::uint8_t* s =
          bgra + (static_cast<std::size_t>(sy) * static_cast<std::size_t>(src_w) +
                  static_cast<std::size_t>(sx)) *
                     4;
      std::uint8_t* t =
          d.rgba.data() +
          (static_cast<std::size_t>(y) * static_cast<std::size_t>(dw) + static_cast<std::size_t>(x)) *
              4;
      t[0] = s[2];
      t[1] = s[1];
      t[2] = s[0];
      t[3] = s[3] ? s[3] : 255;
    }
  }
}

void ExtractDibs(const std::uint8_t* data, std::size_t n, std::uint64_t base,
                 const InspectConfig& cfg, std::vector<DibHit>& out) {
  (void)cfg;
  if (!data || n < 40) return;

  const auto fill_rgba = [](DibHit& d, const std::uint8_t* pix, std::uint64_t stride,
                            bool bottom_up, int src_bpp) {
    if (d.width <= 0 || d.height <= 0) return;
    if (d.width > 256 || d.height > 256) return;
    if (src_bpp != 2 && src_bpp != 3 && src_bpp != 4) return;
    const std::int32_t h = d.height;
    const std::int32_t w = d.width;
    const std::uint64_t need = stride * static_cast<std::uint64_t>(h);
    if (need == 0) return;
    d.rgba.resize(static_cast<std::size_t>(w) * static_cast<std::size_t>(h) * 4);
    for (std::int32_t y = 0; y < h; ++y) {
      const std::int32_t src_y = bottom_up ? (h - 1 - y) : y;
      const std::uint8_t* row = pix + static_cast<std::size_t>(src_y) * stride;
      std::uint8_t* dst =
          d.rgba.data() + static_cast<std::size_t>(y) * static_cast<std::size_t>(w) * 4;
      for (std::int32_t x = 0; x < w; ++x) {
        if (src_bpp == 4) {
          dst[x * 4 + 0] = row[x * 4 + 2];
          dst[x * 4 + 1] = row[x * 4 + 1];
          dst[x * 4 + 2] = row[x * 4 + 0];
          dst[x * 4 + 3] = row[x * 4 + 3] ? row[x * 4 + 3] : 255;
        } else if (src_bpp == 3) {
          dst[x * 4 + 0] = row[x * 3 + 2];
          dst[x * 4 + 1] = row[x * 3 + 1];
          dst[x * 4 + 2] = row[x * 3 + 0];
          dst[x * 4 + 3] = 255;
        } else {  // src_bpp == 2: 16bpp RGB555 (BI_RGB), little-endian
          const std::uint16_t px =
              static_cast<std::uint16_t>(row[x * 2] | (row[x * 2 + 1] << 8));
          const std::uint8_t r5 = (px >> 10) & 0x1f;
          const std::uint8_t g5 = (px >> 5) & 0x1f;
          const std::uint8_t b5 = px & 0x1f;
          dst[x * 4 + 0] = static_cast<std::uint8_t>((r5 << 3) | (r5 >> 2));
          dst[x * 4 + 1] = static_cast<std::uint8_t>((g5 << 3) | (g5 >> 2));
          dst[x * 4 + 2] = static_cast<std::uint8_t>((b5 << 3) | (b5 >> 2));
          dst[x * 4 + 3] = 255;
        }
      }
    }
  };

  const auto try_info = [&](std::size_t hdr, std::size_t pix_off) -> bool {
    if (hdr + 40 > n) return false;
    std::uint32_t biSize = 0, biCompression = 0, biSizeImage = 0;
    std::int32_t biWidth = 0, biHeight = 0;
    std::uint16_t biPlanes = 0, biBitCount = 0;
    std::memcpy(&biSize, data + hdr, 4);
    if (biSize != 40) return false;
    std::memcpy(&biWidth, data + hdr + 4, 4);
    std::memcpy(&biHeight, data + hdr + 8, 4);
    std::memcpy(&biPlanes, data + hdr + 12, 2);
    std::memcpy(&biBitCount, data + hdr + 14, 2);
    std::memcpy(&biCompression, data + hdr + 16, 4);
    std::memcpy(&biSizeImage, data + hdr + 20, 4);
    if (biCompression != 0 && biCompression != 3) return false;
    if (biPlanes != 1) return false;
    if (biBitCount != 8 && biBitCount != 16 && biBitCount != 24 && biBitCount != 32) {
      return false;
    }
    const std::int32_t h = biHeight < 0 ? -biHeight : biHeight;
    if (biWidth < 16 || biWidth > 4096 || h < 16 || h > 4096) return false;
    const std::uint64_t stride =
        (static_cast<std::uint64_t>(biWidth) * biBitCount + 31u) / 32u * 4u;
    const std::uint64_t bytes = stride * static_cast<std::uint64_t>(h);
    if (bytes == 0 || bytes > (1ull << 24)) return false;
    if (biSizeImage != 0 && biSizeImage > bytes * 2 + 256) return false;
    DibHit d;
    d.address = base + hdr;
    d.width = biWidth;
    d.height = h;
    d.bit_count = biBitCount;
    d.compression = biCompression;
    d.source = "heap";
    // Reconstruct an RGBA preview for the true-color formats. 16bpp only when
    // uncompressed (BI_RGB == RGB555); BI_BITFIELDS (3) carries channel masks we
    // do not parse, so it is detected but not previewed.
    const bool can_preview = (biBitCount == 24 || biBitCount == 32) ||
                             (biBitCount == 16 && biCompression == 0);
    if (can_preview && pix_off + bytes <= n) {
      fill_rgba(d, data + pix_off, stride, biHeight > 0, biBitCount / 8);
    }
    out.push_back(std::move(d));
    return true;
  };

  for (std::size_t i = 0; i + 40 <= n && out.size() < 32; i += 2) {
    if (i + 54 <= n && data[i] == 'B' && data[i + 1] == 'M') {
      std::uint32_t off_bits = 0;
      std::memcpy(&off_bits, data + i + 10, 4);
      if (off_bits >= 54 && off_bits < n - i) {
        if (try_info(i + 14, i + off_bits)) {
          i += 52;
          continue;
        }
      }
    }
    if ((i % 4) == 0) {
      if (try_info(i, i + 40)) {
        i += 38;
      }
    }
  }
}

void ExtractPe(const std::uint8_t* data, std::size_t n, std::uint64_t base,
               std::vector<PeHit>& out) {
  if (!data || n < 64 || out.size() >= 32) return;
  if (data[0] != 'M' || data[1] != 'Z') return;
  std::uint32_t e_lfanew = 0;
  std::memcpy(&e_lfanew, data + 0x3c, 4);
  if (e_lfanew < 64 || static_cast<std::uint64_t>(e_lfanew) + 24 > n) return;
  if (data[e_lfanew] != 'P' || data[e_lfanew + 1] != 'E' || data[e_lfanew + 2] != 0 ||
      data[e_lfanew + 3] != 0) {
    return;
  }
  std::uint16_t machine = 0;
  std::memcpy(&machine, data + e_lfanew + 4, 2);
  std::uint16_t opt_magic = 0;
  if (static_cast<std::uint64_t>(e_lfanew) + 24 + 2 <= n) {
    std::memcpy(&opt_magic, data + e_lfanew + 24, 2);
  }
  PeHit pe;
  pe.address = base;
  pe.e_lfanew = e_lfanew;
  pe.machine = machine;
  pe.pe32plus = opt_magic == 0x20b;
  out.push_back(pe);
}

void ExtractJson(const std::uint8_t* data, std::size_t n, std::uint64_t base,
                 const InspectConfig& cfg, std::vector<JsonHit>& out) {
  if (!data || n < 8 || out.size() >= 64) return;
  const std::size_t cap = cfg.max_string < 512 ? 512 : cfg.max_string;
  for (std::size_t i = 0; i + 8 < n && out.size() < 64; ++i) {
    if (data[i] != '{') continue;
    if (i + 3 >= n || data[i + 1] != '"') continue;
    std::size_t k = i + 2;
    std::size_t ident = 0;
    while (k < n && JsonIdentChar(data[k]) && ident < 64) {
      ++k;
      ++ident;
    }
    if (ident < 2) continue;
    if (k + 1 >= n || data[k] != '"' || data[k + 1] != ':') continue;
    std::size_t j = i + 1;
    int depth = 1;
    while (j < n && j - i < cap && depth > 0) {
      const unsigned char c = data[j];
      if (c == '{') ++depth;
      else if (c == '}') --depth;
      else if (c == '"') {
        ++j;
        while (j < n && data[j] != '"') {
          if (data[j] == '\\' && j + 1 < n) ++j;
          ++j;
        }
      }
      ++j;
    }
    if (depth != 0) continue;
    const std::size_t len = j - i;
    if (len < 10) continue;
    JsonHit hit;
    hit.address = base + i;
    hit.text.assign(reinterpret_cast<const char*>(data + i), len);
    out.push_back(std::move(hit));
    i = j - 1;
  }
}

Result<InspectSnapshot> InspectHandle(const ReadOnlyProcessHandle& handle,
                                      const InspectConfig& cfg) {
  InspectSnapshot snap;
  snap.pid = handle.pid();
  if (!handle.valid()) {
    return PrivilegeError{PrivilegeCode::Failed, "handle closed before inspect"};
  }

  auto image = handle.ImageName();
  if (image) {
    snap.image = image.value();
    if (ImageNameDenied(snap.image)) {
      return PrivilegeError{
          PrivilegeCode::DeniedProtected,
          "Refused: this image is a protected OS / servicing process "
          "(PPL / security boundary). Atlas inspects operator GUI targets only."};
    }
  }
  auto sid = handle.SessionId();
  if (sid) snap.session_id = sid.value();
  auto mods = handle.ModuleNames();
  if (mods) snap.modules = mods.value();
  auto cmd = handle.CommandLine();
  if (cmd) snap.cmdline = cmd.value();
  auto rss = handle.WorkingSetKb();
  if (rss) snap.rss_kb = rss.value();

  const std::vector<RemoteRegion> regions = QueryRegions(handle);
  snap.stats.regions_seen = regions.size();
  snap.regions = regions;
  if (snap.regions.size() > cfg.max_regions) snap.regions.resize(cfg.max_regions);
  if (regions.empty()) {
#if defined(_WIN32)
    snap.detail =
        "VAD list empty: VirtualQueryEx returned no committed regions "
        "(handle lost the target, or the process is exiting).";
#elif defined(__APPLE__)
    snap.detail =
        "VAD list empty: mach_vm_region returned no regions "
        "(task_for_pid denied, or the process is exiting).";
#else
    snap.detail =
        "VAD list empty: /proc/<pid>/maps unreadable (Yama ptrace_scope on "
        "unrelated PIDs) or the process has no mapped pages. Token/cmdline "
        "are still filled. Inspect a descendant (atlas_target) to exercise "
        "process_vm_readv.";
#endif
  }

  std::vector<std::uint8_t> chunk;
  chunk.resize(cfg.chunk_bytes == 0 ? 65536 : cfg.chunk_bytes);

  InspectConfig walk = cfg;
  walk.max_strings = (std::max)(cfg.max_strings * 8, std::size_t{8192});

  for (RemoteRegion& r : snap.regions) {
    if (snap.stats.regions_read >= cfg.max_regions) break;
    if (snap.stats.bytes_read >= cfg.max_bytes) break;
    if (!RegionSafeToRead(r, cfg)) continue;

    std::uint64_t off = 0;
    bool any = false;
    while (off < r.size) {
      if (snap.stats.bytes_read >= cfg.max_bytes) break;
      std::size_t want = chunk.size();
      if (off + want > r.size) want = static_cast<std::size_t>(r.size - off);
      auto got = handle.Read(r.start + off, chunk.data(), want);
      if (!got) {
        ++snap.stats.chunks_failed;
        off += want;
        continue;
      }
      const std::size_t n = got.value();
      if (n == 0) {
        ++snap.stats.chunks_failed;
        off += want;
        continue;
      }
      any = true;
      snap.stats.bytes_read += n;
      ExtractStrings(chunk.data(), n, r.start + off, handle.pid(), walk, snap.strings);
      ExtractDibs(chunk.data(), n, r.start + off, cfg, snap.dibs);
      if (off == 0) ExtractPe(chunk.data(), n, r.start, snap.pes);
      ExtractJson(chunk.data(), n, r.start + off, cfg, snap.json);
      if (n < want) break;
      off += n;
    }
    if (any) {
      r.scanned = true;
      ++snap.stats.regions_read;
    }
  }

  for (const RemoteRegion& r : snap.regions) {
    if (r.pathname.empty() || r.pathname[0] == '[') continue;
    bool seen = false;
    for (auto& m : snap.mapped) {
      if (WideToUtf8(m.path) == r.pathname) {
        if (r.start < m.start) m.start = r.start;
        m.size += r.size;
        seen = true;
        break;
      }
    }
    if (seen) continue;
    LoadedModule m;
    m.start = r.start;
    m.size = r.size;
    m.path = Utf8ToWide(r.pathname);
    snap.mapped.push_back(std::move(m));
  }

  TrimHits(snap.strings, cfg.max_strings);
  snap.stats.strings_found = snap.strings.size();
  snap.stats.dibs_found = snap.dibs.size();
  snap.stats.pes_found = snap.pes.size();
  snap.stats.json_found = snap.json.size();
  if (snap.stats.regions_read > 0) {
    snap.detail = "read-only inspect ok";
  } else if (snap.detail.empty()) {
    snap.detail = "no safe private pages were readable";
  }
  return snap;
}

Result<InspectSnapshot> InspectPid(std::uint32_t pid, const InspectConfig& cfg) {
#if defined(SECDOGIE_ATLAS_NO_MEMORY_READ)
  (void)pid;
  (void)cfg;
  return PrivilegeError{
      PrivilegeCode::Unsupported,
      "Optional read-only memory plugin is not bundled; Atlas is running in pure UIA/AX semantic mode."};
#else
  if (pid == 0) {
    return PrivilegeError{PrivilegeCode::DeniedEmpty, "pid 0 is not inspectable."};
  }

  Result<TokenSnapshot> self_tok = QueryOwnToken();
  Result<TokenSnapshot> tgt_tok = QueryProcessToken(pid);
  if (self_tok && tgt_tok) {
    const PrivilegeError wall = AllowInspect(self_tok.value(), tgt_tok.value());
    if (wall.code != PrivilegeCode::Ok) return wall;
  } else if (tgt_tok && ImageNameDenied(tgt_tok.value().image)) {
    return PrivilegeError{PrivilegeCode::DeniedProtected,
                          "Refused: protected image (token query)."};
  }

  Result<ReadOnlyProcessHandle> opened =
      ReadOnlyProcessHandle::Open(pid, kReadOnlyAccess);
  if (!opened && cfg.allow_debug_privilege) {
    ScopedDebugPrivilege dbg(true);
    opened = ReadOnlyProcessHandle::Open(pid, kReadOnlyAccess);
  }
  if (!opened) return opened.error();

  Result<InspectSnapshot> snap = InspectHandle(opened.value(), cfg);
  if (snap) {
    snap.value().stats.handle_closed = true;
    snap.value().stats.token_closed = true;
    if (tgt_tok) snap.value().token = tgt_tok.take();
    else if (self_tok && pid == self_tok.value().pid) snap.value().token = self_tok.take();
  }
  return snap;
#endif
}

}  // namespace secdogie::atlas
