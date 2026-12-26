// SPDX-License-Identifier: MIT
#pragma once

#include "graph.hpp"
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <memory>
#include <string>
#include <vector>

namespace player {

struct Options {
    std::filesystem::path assets, shaders, capture, benchmark, hudAtlas;
    std::string api, captureSource="scene";
    int width=1920, height=1080, start=0, frames=0, samples=1, warmup=0;
    int captureDuty=0;
    bool shareGpu=false, captureGaps=false;
    std::string captureUid;
    uint32_t captureDriver=0;
    double fps=60, shutter=180;
    bool film=false, light=false, hdr=false, mute=false, vsync=true, noHud=false;
    bool validation=false, apiValidation=false, profile=false, probe=false, strictOit=false;
    bool offline() const {return (!capture.empty() && captureSource!="present" && benchmark.empty()) || samples>1;}
    bool headless() const {return probe || !capture.empty() || !benchmark.empty();}
};

struct Input {
    double time{}, dt{};
    float mouseX{}, mouseY{};
    bool holding=false, reset=false, paused=false, film=false, discardHistory=false;
    int controls=0;
    float retry=0;
    bool muted=false;
};

struct SoundState {
    float open{}, reunion{}, depart{}, pressed{}, signAt=-1.f;
};
struct DrawRange {
    uint32_t firstIndex, indexCount, firstInstance, instanceCount;
};

// One translation unit includes the freestanding core. The renderer only needs
// the packed data interface, and never depends on its C++ math implementation.
void initScene();
void updateScene(const Options& options, const Input& input, float jx, float jy, int sampleIndex);
void sceneGraph(train::Graph& graph);
const void* slotData(int slot);
size_t slotSize(int slot);
SoundState soundState();

struct DeviceInfo {
    std::string adapter, uid;
    uint32_t driver{}, deviceId{}, nriVersion{};
    uint64_t timestampHz{}, dedicatedBytes{};
    bool orderedViews{}, timestamps{};
};
struct Trace {
    double gpuMs=0, wallMs=0, updateMs=0, waitMs=0, elapsedMs=0;
    uint32_t submissions=0;
    bool vramAvailable=false;
    uint64_t vramBytes{}, budgetBytes{};
    uint32_t iterations=0, maxLayers=0, overflowPixels=0, oitPages=0, multiLayerPixels=0;
    std::vector<double> passes;
};

class Renderer {
public:
    explicit Renderer(const Options& options, void* window=nullptr);
    ~Renderer();
    Renderer(const Renderer&)=delete;
    Renderer& operator=(const Renderer&)=delete;

    const DeviceInfo& info() const;
    const std::vector<std::string>& passNames() const;
    bool hdrActive() const;
    bool deferredOit() const;
    Trace render(const Input& input);
    void capture(std::FILE* file);
    uint32_t validationErrors() const;
private:
    struct Impl;
    std::unique_ptr<Impl> impl;
};
} // namespace player
