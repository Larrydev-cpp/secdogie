cmake_minimum_required(VERSION 3.16)
# Intel Macs (x86_64) + Apple Silicon. 11.0 covers Big Sur through Sequoia.
# Intel slice: cmake -DCMAKE_OSX_ARCHITECTURES=x86_64
# Universal:   lipo -create arm64-bin x86_64-bin -output universal-bin
if(APPLE AND NOT CMAKE_OSX_DEPLOYMENT_TARGET)
  set(CMAKE_OSX_DEPLOYMENT_TARGET "11.0" CACHE STRING
      "macOS 11+ (Intel x86_64 and Apple Silicon)")
endif()
project(secdogie_atlas LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

option(SECDOGIE_ATLAS_MCT_MEMORY_FALLBACK
  "Link optional ReadProcessMemory fallback into atlas_mct (OFF by default: pure UIA/AX/AT-SPI2)"
  OFF)

set(SECD_ATLAS_SOURCES
  src/readonly_handle.cpp
  src/unique_handle.cpp
  src/privilege_manager.cpp
  src/token_wall.cpp
  src/process_perception.cpp
  src/hybrid_control_loop.cpp
  src/memory_inspector.cpp
  src/hybrid_tree.cpp
  src/inspect_json.cpp
  src/mct_command.cpp
  src/mct_server.cpp
  src/process_chain.cpp
  src/shadow_tree.cpp
  src/atlas_ipc.cpp
)

# Default pure UIA / AX / AT-SPI2 semantic library: ZERO ReadProcessMemory imports.
add_library(secdogie_atlas_uia STATIC ${SECD_ATLAS_SOURCES})
target_include_directories(secdogie_atlas_uia PUBLIC include)
target_compile_definitions(secdogie_atlas_uia PRIVATE SECDOGIE_ATLAS_NO_MEMORY_READ=1)

# Optional read-only memory plugin library (used by standalone atlas_inspect plugin & tests).
add_library(secdogie_atlas STATIC ${SECD_ATLAS_SOURCES})
target_include_directories(secdogie_atlas PUBLIC include)

set(THREADS_PREFER_PTHREAD_FLAG ON)
find_package(Threads REQUIRED)
foreach(lib secdogie_atlas_uia secdogie_atlas)
  target_link_libraries(${lib} PUBLIC Threads::Threads)
  if (WIN32)
    target_compile_definitions(${lib} PRIVATE UNICODE _UNICODE _CRT_SECURE_NO_WARNINGS)
    target_compile_definitions(${lib} PUBLIC NOMINMAX)
    target_link_libraries(${lib} PUBLIC
      ole32 oleaut32 oleacc uuid psapi advapi32 wtsapi32 user32 gdi32 shell32 ws2_32
    )
  endif()
  if (APPLE)
    target_link_libraries(${lib} PUBLIC
      "-framework ApplicationServices"
      "-framework CoreFoundation"
      "-framework CoreGraphics"
      "-framework CoreServices"
    )
  endif()
endforeach()

add_executable(atlas_test
  tests/test_atlas.cpp
  tests/test_memory_inspector.cpp
  tests/test_mct.cpp
  tests/test_chain.cpp
)
target_link_libraries(atlas_test PRIVATE secdogie_atlas)
target_include_directories(atlas_test PRIVATE include)

add_executable(atlas_inspect src/atlas_inspect.cpp)
target_link_libraries(atlas_inspect PRIVATE secdogie_atlas)
target_include_directories(atlas_inspect PRIVATE include)

add_executable(atlas_mct src/atlas_mct.cpp)
if (SECDOGIE_ATLAS_MCT_MEMORY_FALLBACK)
  target_link_libraries(atlas_mct PRIVATE secdogie_atlas)
else()
  target_link_libraries(atlas_mct PRIVATE secdogie_atlas_uia)
endif()
target_include_directories(atlas_mct PRIVATE include)

add_executable(atlas_target src/atlas_target.cpp)

if (WIN32)
  target_compile_definitions(atlas_target PRIVATE UNICODE _UNICODE)
  target_link_libraries(atlas_target PRIVATE user32)
  if (MSVC)
    foreach(tgt secdogie_atlas_uia secdogie_atlas atlas_test atlas_inspect atlas_mct atlas_target)
      target_compile_options(${tgt} PRIVATE /utf-8 /W3 /EHsc)
    endforeach()
  endif()
endif()

enable_testing()
add_test(NAME atlas_test COMMAND atlas_test)
