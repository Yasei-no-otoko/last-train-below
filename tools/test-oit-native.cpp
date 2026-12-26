// SPDX-License-Identifier: MIT
// Headless test scene. Link against the same graph + renderer as the player.
#include "native/runtime.hpp"
#include <cstdio>
#include <stdexcept>

namespace player {
static uint32_t reverseOrder = 0;
static bool exhaustPool = false;
void updateScene(const Options&, const Input&, float, float, int) {}
const void* slotData(int) { return nullptr; }
size_t slotSize(int) { return 0; }

void sceneGraph(train::Graph& g) {
    using namespace train;
    const uint32_t config[] = { reverseOrder, 0, 0, 0 };
    g.constant("test", config, sizeof(config));
    g.texture("scene", TextureFormat::RGBA16F, g.width, g.height);
    g.texture("depth", TextureFormat::D32F, g.width, g.height);
    g.oitStorage(exhaustPool ? 7u : 0u);
    g.beginOit();
    g.draw("oitNativeVS", "OitInsertPS", {
        cb("test", 3), cb("oitParams", 0, 1), write("oitCounts", 1, 1),
        write("oitLayers", 3, 1), write("oitScratch", 4, 1), write("oitStats", 5, 1)
    }, {}, "depth", 3, 39, DrawFlags::DepthTest | DrawFlags::ClearDepth);
    g.compute("oitNativeCS", {
        write("scene", 4), cb("oitParams", 0, 1), write("oitCounts", 1, 1),
        write("oitOffsets", 2, 1), write("oitLayers", 3, 1),
        write("oitScratch", 4, 1), write("oitStats", 5, 1)
    }, (g.width+7)/8, (g.height+7)/8);
    g.endOit();
}
} // namespace player

int main(int argc, char** argv) {
    player::exhaustPool = argc == 6 && std::string(argv[5]) == "--spill";
    if (argc != 5 && !player::exhaustPool) {
        std::fprintf(stderr, "Usage: TestTrainOit dx12|vulkan shaders output.rgba16f 0|1 [--spill]\n");
        return 1;
    }
    try {
        player::Options options;
        options.width = 32;
        options.height = 8;
        options.validation = true;
        options.api = argv[1];
        options.shaders = argv[2];
        options.capture = argv[3];
        player::reverseOrder = argv[4][0] == '1';
        player::Renderer renderer(options);
        auto trace = renderer.render({});
        std::fprintf(stderr, "Order %u, peak %u, rounds %u, overflow %u, %.3f ms GPU\n",
            player::reverseOrder, trace.maxLayers, trace.iterations, trace.overflowPixels, trace.gpuMs);
        if (player::exhaustPool) {
            // 256 two-or-more-layer rays fill 37 pages. At least 28 pages
            // contain a 37-layer ray, each needing four additional passes.
            if (trace.maxLayers != 37 || trace.iterations < 149 || trace.iterations > 185 ||
                !trace.overflowPixels || trace.overflowPixels > 7)
                throw std::runtime_error("Incorrect sparse page or depth replay count");
        } else if (trace.maxLayers != 37 || trace.iterations != 5 || trace.overflowPixels != 192)
            throw std::runtime_error("Incorrect depth, coverage or replay count");
        std::FILE* file = nullptr;
        if (fopen_s(&file, argv[3], "wb") != 0) throw std::runtime_error("Cannot open capture");
        renderer.capture(file);
        if (std::fclose(file) || renderer.validationErrors()) throw std::runtime_error("Capture failed");
        return 0;
    } catch (const std::exception& ex) {
        std::fprintf(stderr, "%s\n", ex.what());
        return 2;
    }
}
