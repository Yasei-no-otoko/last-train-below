cmake_minimum_required(VERSION 3.30)
project(LastTrainBelow LANGUAGES CXX)
if(NOT WIN32 OR NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "This target requires 64-bit Windows. Browser playback is a separate build.")
endif()

# CMake may interpret a UTF-8 /showIncludes prefix as the local ANSI code
# page on Japanese Windows. Ninja otherwise records zero header dependencies.
set(CMAKE_CXX_SCAN_FOR_MODULES OFF)
if(MSVC AND CMAKE_GENERATOR STREQUAL "Ninja")
    file(WRITE "${CMAKE_BINARY_DIR}/train-include.h" "// include probe\n")
    file(WRITE "${CMAKE_BINARY_DIR}/train-include.cpp" "#include \"train-include.h\"\n")
    execute_process(COMMAND "${CMAKE_CXX_COMPILER}" /nologo /Zs /showIncludes train-include.cpp
                    WORKING_DIRECTORY "${CMAKE_BINARY_DIR}"
                    OUTPUT_VARIABLE train_prefix ERROR_VARIABLE train_error ENCODING UTF-8)
    if(NOT train_prefix MATCHES "�" AND train_prefix MATCHES "([^:\r\n]+: [^:\r\n]+:) +[A-Za-z]:")
        set(CMAKE_CL_SHOWINCLUDES_PREFIX "${CMAKE_MATCH_1}")
    endif()
endif()

option(TRAIN_STANDALONE "Link the static MSVC runtime for the portable release" OFF)
if(TRAIN_STANDALONE AND MSVC)
    set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endif()

include(FetchContent)
# Pin archives, including the allocators pulled in transitively by NRI.
# This avoids cloning git history, fetching binary vendor extensions or installing an SDK.
function(train_dependency name repo ref hash)
    set(url "https://codeload.github.com/${repo}/tar.gz/${ref}")
    set(archive "${CMAKE_BINARY_DIR}/download/${name}.tar.gz")
    if(EXISTS "${archive}")
        set(url "${archive}")
    endif()
    set(skip)
    if(NOT name STREQUAL "NRI")
        set(skip SOURCE_SUBDIR "headers-only")
    endif()
    FetchContent_Declare(${name} URL "${url}" URL_HASH "SHA256=${hash}"
                         DOWNLOAD_EXTRACT_TIMESTAMP OFF ${skip})
endfunction()

train_dependency(vulkan_headers KhronosGroup/Vulkan-Headers refs/tags/v1.4.371
    8f420e53af977e012041f73eb30015bdde48445bfa5661a640ba2e977d091c20)
train_dependency(vma GPUOpen-LibrariesAndSDKs/VulkanMemoryAllocator 0f1a757da579831283413295cc7f3b47eb521c77
    5e72cb8b7f788cb5c9ae8195936fcbb3f4e9a0b14cdf9abb05e472891e9098cf)
train_dependency(d3d12ma GPUOpen-LibrariesAndSDKs/D3D12MemoryAllocator effc7adce42a12b4fec956826baaff19d7e26b19
    4ecb94171662cb9b1367de4aa59559cef8b352e869ae4fc4145140c20d559cf8)
train_dependency(NRI NVIDIA-RTX/NRI 520ffb5fc3e3604e14f8d345eb9279fb7ad9f058
    127a69159598913a340c6a01c679019b8087184e6a60840fd93d3535f98841da)

set(NRI_STATIC_LIBRARY ON CACHE BOOL "" FORCE)
foreach(feature D3D11_SUPPORT NONE_SUPPORT WGPU_SUPPORT METAL_SUPPORT NVTX_SUPPORT AMDAGS NVAPI
                AGILITY_SDK_SUPPORT NGX_SDK NIS_SDK FFX_SDK XESS_SDK IMGUI_EXTENSION)
    set(NRI_ENABLE_${feature} OFF CACHE BOOL "" FORCE)
endforeach()
foreach(feature D3D12_SUPPORT VK_SUPPORT VALIDATION_SUPPORT)
    set(NRI_ENABLE_${feature} ON CACHE BOOL "" FORCE)
endforeach()
FetchContent_MakeAvailable(NRI)

# A competing GPU process can deschedule a long capture for more than
# NRI's default five seconds. Keep a bounded wait on both backends. This
# changes only the application's event wait, never the OS watchdog.
foreach(backend NRI_D3D12 NRI_VK)
    target_compile_definitions(${backend} PRIVATE NRI_TIMEOUT_FENCE=60000u)
endforeach()

# Windows SDK 10.0.26100 ships OMM types without their alignment constant.
# Supply the missing definition so NRI does not redeclare both structures.
include(CheckCXXSourceCompiles)
check_cxx_source_compiles([=[
#include <windows.h>
#include <d3d12.h>
#ifdef D3D12_RAYTRACING_OPACITY_MICROMAP_ARRAY_BYTE_ALIGNMENT
#error The alignment constant already exists.
#endif
int main() {
    D3D12_RAYTRACING_OPACITY_MICROMAP_HISTOGRAM_ENTRY entry{};
    D3D12_RAYTRACING_GEOMETRY_OMM_LINKAGE_DESC desc{};
    return sizeof(desc) == sizeof(entry);
}
]=] TRAIN_SDK_NEEDS_OMM_ALIGNMENT)
if(TRAIN_SDK_NEEDS_OMM_ALIGNMENT)
    target_compile_definitions(NRI_D3D12 PRIVATE D3D12_RAYTRACING_OPACITY_MICROMAP_ARRAY_BYTE_ALIGNMENT=128)
endif()

# The graph type is an ABI shared across independently built translation
# units. Invalidate even objects from older localized /showIncludes builds.
set_source_files_properties(native/graph.cpp native/renderer.cpp native/scene.cpp
    tools/test-oit-native.cpp tests/oit-demo.cpp PROPERTIES
    OBJECT_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/native/graph.hpp")
add_library(TrainRenderer STATIC native/graph.cpp native/renderer.cpp)
target_compile_features(TrainRenderer PUBLIC cxx_std_20)
target_compile_definitions(TrainRenderer PUBLIC WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE)
target_include_directories(TrainRenderer PUBLIC "${PROJECT_SOURCE_DIR}")
target_link_libraries(TrainRenderer PUBLIC NRI user32 gdi32 dxgi pdh)
if(MSVC)
    target_compile_options(TrainRenderer PUBLIC /W4 /utf-8 /permissive- /EHsc /Zc:__cplusplus)
endif()

# Use the same mark in the browser tab, the Windows shell and the player.
enable_language(RC)
find_program(TRAIN_POWERSHELL NAMES pwsh.exe powershell.exe REQUIRED)
set(train_icon "${CMAKE_CURRENT_BINARY_DIR}/mark.ico")
add_custom_command(OUTPUT "${train_icon}"
    COMMAND "${TRAIN_POWERSHELL}" -NoProfile -NonInteractive
            -File "${CMAKE_CURRENT_SOURCE_DIR}/native/make-icon.ps1"
            -Svg "${CMAKE_CURRENT_SOURCE_DIR}/web/mark.svg" -Output "${train_icon}"
    DEPENDS native/make-icon.ps1 web/mark.svg
    VERBATIM)
set_source_files_properties(native/player.rc PROPERTIES OBJECT_DEPENDS "${train_icon}")
add_executable(LastTrainBelow native/main.cpp native/scene.cpp native/player.rc "${train_icon}")
target_include_directories(LastTrainBelow PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
target_link_libraries(LastTrainBelow PRIVATE TrainRenderer shell32 ole32 xaudio2 dxgi)

option(TRAIN_BUILD_TEST_OIT "Build the synthetic native OIT regression runner" OFF)
if(TRAIN_BUILD_TEST_OIT)
    add_executable(TestTrainOit tools/test-oit-native.cpp)
    target_link_libraries(TestTrainOit PRIVATE TrainRenderer)
    add_executable(OitDemo tests/oit-demo.cpp)
    target_link_libraries(OitDemo PRIVATE TrainRenderer)
endif()

# Stage only the runtime manifest. The intermediate WGSL, generated HLSL,
# compiler sidecars and any local test shaders are deliberately excluded.
set(TRAIN_SHADER_DIR "${PROJECT_SOURCE_DIR}/build/native/shaders" CACHE PATH "Output of tools/shaders.py")
set(TRAIN_PREFERRED_API "" CACHE STRING "Backend chosen by paired runs: dx12 or vulkan")
if(TRAIN_PREFERRED_API AND NOT TRAIN_PREFERRED_API MATCHES "^(dx12|vulkan)$")
    message(FATAL_ERROR "TRAIN_PREFERRED_API must be dx12, vulkan or empty")
endif()
install(TARGETS LastTrainBelow RUNTIME DESTINATION .)
if(TRAIN_PREFERRED_API)
    file(WRITE "${CMAKE_BINARY_DIR}/preferred-api.txt" "${TRAIN_PREFERRED_API}\n")
    install(FILES "${CMAKE_BINARY_DIR}/preferred-api.txt" DESTINATION .)
endif()
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS web/pipeline.json)
file(READ "${PROJECT_SOURCE_DIR}/web/pipeline.json" manifest)
string(JSON modules LENGTH "${manifest}")
math(EXPR modules "${modules} - 1")
set(entries OitInsertPS)
foreach(idx RANGE ${modules})
    string(JSON key MEMBER "${manifest}" ${idx})
    string(JSON web_only ERROR_VARIABLE err GET "${manifest}" "${key}" webOnly)
    if(NOT err AND web_only)
        continue()
    endif()
    string(JSON last LENGTH "${manifest}" "${key}" entry)
    math(EXPR last "${last} - 1")
    foreach(i RANGE ${last})
        string(JSON entry GET "${manifest}" "${key}" entry ${i})
        list(APPEND entries "${entry}")
    endforeach()
endforeach()
list(REMOVE_DUPLICATES entries)
foreach(entry IN LISTS entries)
    install(FILES "${TRAIN_SHADER_DIR}/${entry}.dxil" "${TRAIN_SHADER_DIR}/${entry}.spv" DESTINATION shaders)
endforeach()
install(FILES native/hud.bin web/assets/rail.bin web/assets/ao-occluder.bin web/assets/ao-bent.bin
              web/assets/ao-license.txt DESTINATION assets)
install(FILES web/assets/audio/board.wav web/assets/audio/station.wav web/assets/audio/open.wav web/assets/audio/hold.wav
              web/assets/audio/release.wav web/assets/audio/home.wav web/assets/audio/prelude.wav DESTINATION assets/audio)
install(FILES LICENSE LICENSE.md LICENSE.txt NOTICE NOTICE.md NOTICE.txt DESTINATION . OPTIONAL)
install(FILES native/PLAYER.md THIRD_PARTY.md DESTINATION .)
install(FILES "${FETCHCONTENT_BASE_DIR}/d3d12ma-src/NOTICES.txt" DESTINATION licenses RENAME d3d12ma-NOTICES.txt)
install(FILES "${nri_SOURCE_DIR}/LICENSE.txt" DESTINATION licenses RENAME NRI.txt)
foreach(dependency vma d3d12ma)
    install(FILES "${FETCHCONTENT_BASE_DIR}/${dependency}-src/LICENSE.txt" DESTINATION licenses RENAME "${dependency}.txt")
endforeach()
install(FILES "${FETCHCONTENT_BASE_DIR}/vulkan_headers-src/LICENSE.md" DESTINATION licenses/Vulkan-Headers)
install(DIRECTORY "${FETCHCONTENT_BASE_DIR}/vulkan_headers-src/LICENSES" DESTINATION licenses/Vulkan-Headers)
install(FILES third_party/barlow/barlow-OFL.txt third_party/barlow/barlowcondensed-OFL.txt DESTINATION licenses)
