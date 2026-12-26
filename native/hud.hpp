// SPDX-License-Identifier: MIT
#pragma once

#include "graph.hpp"

namespace player {
constexpr int hudWidth=1280, hudHeight=512;

// The native swapchain is the only destination. No temporal state, film
// accumulation, exposure or captured texture can contain these glyphs.
inline void addHudBlit(train::Graph& graph, const char* destination) {
    graph.texture("$hudAtlas",train::TextureFormat::R8,hudWidth,hudHeight,1,"hud.bin");
    graph.buffer("$hudFeedback",16);
    graph.draw("blitVS","nativeHudPS",
               {train::cb("frame"),train::read("present"),train::read("$hudAtlas"),train::cb("$hudFeedback")},
               {destination},"",3);
}

struct HoldHint {
    bool held=false;
    double retryEnd=-1;
    float update(double t,bool down,bool joined,bool reset) {
        if (reset || down || joined) retryEnd=-1;
        else if (held) retryEnd=t+1.72;
        held=down;
        return retryEnd>t ? float(retryEnd-t) : 0.f;
    }
};
} // namespace player
