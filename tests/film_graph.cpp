// SPDX-License-Identifier: MIT
// CPU only. Link with native/graph.cpp and native/scene.cpp.
#include "../native/runtime.hpp"
#include <algorithm>
#include <cstdio>
#include <map>
#include <set>
#include <stdexcept>
#include <tuple>

using train::Graph;
using Kind = Graph::Pass::Kind;
using Access = train::Binding::Kind;
using std::string;

static void require(bool ok, const string& message) {
    if (!ok) throw std::runtime_error(message);
}

static string physical(const string& logical) {
    if (logical == "motion" || logical == "aoRaw" || logical == "water") return "$resolved";
    return logical == "ao" ? "scene" : logical;
}

static auto layout(const Graph::Resource& r) {
    return std::tie(r.width, r.height, r.format, r.mips, r.bytes, r.offset, r.stride, r.slot, r.file, r.payload);
}

using Inventory = std::map<string, const Graph::Resource*>;
static Inventory inventory(const Graph& g) {
    Inventory resources;
    for (const auto& r : g.resources)
        require(resources.emplace(r.name, &r).second, "Duplicate resource " + r.name);
    return resources;
}

static void checkFilm(int w, int h, int samples) {
    Graph full(w, h, samples, false, true, false);
    Graph compact(w, h, samples, false, true, false, true);
    require(!full.reuseFilmImages && compact.reuseFilmImages, "Incorrect film mode");
    for (Graph* g : {&full, &compact}) {
        player::sceneGraph(*g);
        g->filmAccumulator();
    }
    const auto src = inventory(full), dst = inventory(compact);
    const auto fullSize = [&](const auto& r) {
        return r.width == w && r.height == h && r.mips == 1 && r.format == train::TextureFormat::RGBA16F;
    };
    require(std::ranges::count_if(full.resources, fullSize) == 9 &&
            std::ranges::count_if(compact.resources, fullSize) == 5, "Unexpected full-resolution image count");
    const std::set<string> images{"direct","normal","indirect","motion","aoRaw","ao","water","scene","$resolved"};
    for (const auto& name : images) require(fullSize(*src.at(name)), "Bad film image " + name);
    for (auto& [name, r] : src)
        require(dst.contains(physical(name)) && layout(*r) == layout(*dst.at(physical(name))),
                "Resource changed " + name);
    require(src.size() == dst.size() + 4 && full.oitSlots() == compact.oitSlots(), "Wrong storage savings");
    require(dst.at("$totals")->bytes == 16ull*w*h && dst.at("$sampleInfo")->bytes == 16, "Accumulator layout");
    require(full.passes.size() == compact.passes.size() && !full.passes.empty(), "Pass count changed");

    // Simulate the strict schedule. Replays may update only a subset of the
    // water pixels, so the previous water image must survive the entire loop.
    std::map<string, string> contents;
    size_t first = 0;
    unsigned rounds = 0, gathers = 0, resolves = 0, finishes = 0, accumulations = 0;
    for (size_t i = 0; i < full.passes.size(); ++i) {
        const auto& a = full.passes[i];
        const auto& b = compact.passes[i];
        require(std::tie(a.kind,a.shader,a.fragment,a.x,a.y,a.z,a.flags,a.depth) ==
                std::tie(b.kind,b.shader,b.fragment,b.x,b.y,b.z,b.flags,b.depth) &&
                a.bindings.size() == b.bindings.size() && a.colors.size() == b.colors.size(),
                "Pass changed " + a.shader);
        std::multimap<string, int> used;
        auto visit = [&](const string& name, const string& slot, int mip, bool write, bool retain = false) {
            require(slot == physical(name) && dst.contains(slot), a.shader + " invalid binding " + name);
            const int levels = dst.at(slot)->mips;
            require(!levels || (mip >= -1 && mip < levels), a.shader + " bad mip " + slot);
            // AO mip generation reads and writes distinct views of one image.
            const auto [begin, end] = used.equal_range(slot);
            for (auto it = begin; it != end; ++it)
                require(mip >= 0 && it->second >= 0 && mip != it->second, a.shader + " overlap " + slot);
            used.emplace(slot, mip);
            if (!images.contains(name)) return;
            if (!write || retain) require(contents[slot] == name, a.shader + " lost " + name);
            if (write) contents[slot] = name;
        };
        for (size_t j = 0; j < a.bindings.size(); ++j) {
            const auto& x = a.bindings[j];
            const auto& y = b.bindings[j];
            require(std::tie(x.kind,x.index,x.group,x.mip) == std::tie(y.kind,y.index,y.group,y.mip),
                    "Binding changed " + a.shader);
            visit(x.name, y.name, x.mip, x.kind == Access::Write, x.name == "water" && rounds > 0);
        }
        for (size_t j = 0; j < a.colors.size(); ++j)
            visit(a.colors[j], b.colors[j], 0, true, !train::has(a.flags, train::DrawFlags::ClearColor));
        if (a.kind == Kind::Indexed) visit(a.depth, b.depth, 0, false);
        if (a.kind == Kind::BeginOit) {
            require(!first, "Unexpected OIT region");
            first = i + 1;
        }
        if (a.fragment == "OitInsertPS") {
            require(first && rounds < 3, "Gather outside OIT");
            ++gathers;
        }
        if (a.shader == "waterCS") {
            require(first && rounds < 3 && contents["scene"] == "ao", "Missing AO during OIT");
            ++resolves;
        }
        if (a.kind == Kind::EndOit) {
            require(first && gathers && resolves == rounds + 1, "Incomplete OIT region");
            gathers = 0;
            if (++rounds < 3) i = first - 1; // Repeat the region for deep rays and a new page.
        }
        if (a.shader == "finishCS") {
            require(rounds == 3 && contents["$resolved"] == "water", "Early composite");
            ++finishes;
        }
        if (a.shader == "filmAccumulate") {
            const auto& args = a.bindings;
            require(finishes == 1 && i+1 == full.passes.size() && a.kind == Kind::Compute && args.size() == 4 &&
                    args[0].name == "$sampleInfo" && args[0].kind == Access::Constant &&
                    args[1].name == "scene" && args[1].kind == Access::Read &&
                    args[2].name == "$totals" && args[2].kind == Access::Write &&
                    args[3].name == "$resolved" && args[3].kind == Access::Write &&
                    contents["$resolved"] == "$resolved" && a.x == (w+7)/8 && a.y == (h+7)/8 && a.z == 1,
                    "Invalid film output");
            ++accumulations;
        }
    }
    require(accumulations == 1, "Missing accumulation");
    std::printf("%dx%d, %d samples, %zu passes, %.3f MiB saved\n",
                w, h, samples, full.passes.size(), 4.0*w*h*8/(1024*1024));
}

int main() try {
    player::initScene();
    require(!Graph(64,64,1,false,true,false,true).reuseFilmImages &&
            !Graph(64,64,2,false,false,false,true).reuseFilmImages, "Recycling outside film");
    checkFilm(3840, 2160, 256);
    checkFilm(1919, 1079, 2);
    return 0;
} catch (const std::exception& ex) {
    std::fprintf(stderr, "Film graph check failed: %s\n", ex.what());
    return 1;
}
