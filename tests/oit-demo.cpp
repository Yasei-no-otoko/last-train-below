// SPDX-License-Identifier: MIT
// Comparison plate for the technical film. Both draws share one welded mesh,
// the same indexed VS, the same camera and the same subpixel sample.
#include "native/runtime.hpp"
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <numbers>
#include <stdexcept>

namespace {
using namespace std::numbers;
constexpr int rings = 1920;
constexpr int sides = 112;
constexpr float tau = 2.0f * pi_v<float>;
struct V3 { float x, y, z; };
V3 operator+(V3 a, V3 b) { return {a.x+b.x,a.y+b.y,a.z+b.z}; }
V3 operator-(V3 a, V3 b) { return {a.x-b.x,a.y-b.y,a.z-b.z}; }
V3 operator*(float a, V3 b) { return {a*b.x,a*b.y,a*b.z}; }
V3 cross(V3 a, V3 b) { return {a.y*b.z-a.z*b.y, a.z*b.x-a.x*b.z, a.x*b.y-a.y*b.x}; }
V3 unit(V3 v) { return (1.0f / std::sqrt(v.x*v.x+v.y*v.y+v.z*v.z))*v; }
struct Vertex {
    V3 position, normal;
    float u, v, color[4];
    V3 tangent;
    float id;
};
static_assert(sizeof(Vertex)==64);
std::vector<Vertex> vertices;
std::vector<uint32_t> indices;
player::DrawRange draw{};
float frameData[4]{};

V3 center(float t) {
    const float r = 1.72f + 0.86f*std::cos(4*t);
    return {r*std::cos(3*t), r*std::sin(3*t), 0.95f*std::sin(4*t)};
}
void knot() {
    // The meridional frame closes exactly since the centre line is periodic
    // and its tangent never becomes parallel to the knot's axis.
    for (int i=0; i<rings; ++i) {
        const float u = float(i)/rings;
        const float t = tau*u;
        V3 p = center(t);
        V3 tangent = unit(center(t+0.0005f)-center(t-0.0005f));
        V3 a = unit(cross(tangent,{0,0,1}));
        V3 b = cross(tangent,a);
        const float radius = 0.315f*(1.0f + 0.035f*std::cos(8*t));
        for (int j=0; j<sides; ++j) {
            float v=float(j)/sides;
            auto normal = std::cos(tau*v)*a + std::sin(tau*v)*b;
            uint32_t id=uint32_t(vertices.size());
            vertices.push_back({p + radius*normal, normal,u,v,{1,1,1,1},tangent,float(id)});
            uint32_t x = uint32_t(i*sides), y = uint32_t(((i+1)%rings)*sides);
            uint32_t here = j, next = (j+1)%sides;
            indices.insert(indices.end(), {x+here,y+here,y+next, x+here,y+next,x+next});
        }
    }
    draw = {0, uint32_t(indices.size()), 0, 1};
}
} // namespace

namespace player {
const void* slotData(int slot) {
    switch (slot) {
        case 0: return frameData;
        case 1: return vertices.data();
        case 2: return indices.data();
        case 5: return &draw;
        default: return nullptr;
    }
}
size_t slotSize(int slot) {
    switch (slot) {
        case 0: return sizeof(frameData);
        case 1: return vertices.size()*sizeof(Vertex);
        case 2: return indices.size()*sizeof(uint32_t);
        case 5: return sizeof(draw);
        default: return 0;
    }
}
void updateScene(const Options& opt, const Input& in, float jx, float jy, int) {
    frameData[0]=float(in.time);
    frameData[1]=2.0f*jx/(opt.width/2);
    frameData[2]=2.0f*jy/opt.height;
    frameData[3]=float(opt.width/2)/opt.height;
}

void sceneGraph(train::Graph& g) {
    using namespace train;
    const int w=g.width/2, h=g.height;
    g.buffer("demoFrame", 0, 0, 0);
    g.buffer("demoMesh", 0, 0, 1);
    g.buffer("demoIndices", 0, 0, 2);
    g.texture("unsorted", TextureFormat::RGBA16F, w, h);
    g.texture("depth", TextureFormat::D32F, w, h);
    g.texture("scene", TextureFormat::RGBA16F, g.width, h);
    // The knot can cover the entire transparency panel with overlapping glass.
    g.oitStorage(uint32_t(w)*uint32_t(h));
    g.indexed("knotVS", "unsortedPS", {cb("demoFrame")}, {"unsorted"}, "", 0,
              DrawFlags::ClearColor | DrawFlags::Premultiplied);
    g.beginOit();
    g.indexed("knotVS", "OitInsertPS", {
        cb("demoFrame"), cb("oitParams", 0, 1), write("oitCounts", 1, 1),
        write("oitLayers", 3, 1), write("oitScratch", 4, 1), write("oitStats", 5, 1)
    }, {}, "depth", 0, DrawFlags::DepthTest | DrawFlags::ClearDepth);
    g.compute("knotCS", {
        read("unsorted", 1), write("scene", 2), cb("oitParams", 0, 1),
        write("oitCounts", 1, 1), write("oitOffsets", 2, 1), write("oitLayers", 3, 1),
        write("oitScratch", 4, 1), write("oitStats", 5, 1)
    }, (w+7)/8, (h+7)/8);
    g.endOit();
}
} // namespace player

int main(int argc, char** argv) {
    if (argc < 5) {
        std::fprintf(stderr, "Usage: OitDemo dx12|vulkan shaders output-folder frame [frame ...]\n");
        return 1;
    }
    try {
        knot();
        player::Options opt;
        opt.api = argv[1];
        opt.shaders = argv[2];
        opt.capture = argv[3];
        opt.width = 1920;
        opt.height = 1080;
        opt.fps = 30;
        opt.shutter = 90;
        opt.samples = 4;
        opt.validation = true;
        player::Renderer renderer(opt);
        for (int i=4; i<argc; ++i) {
            int frame = std::atoi(argv[i]);
            player::Input input;
            input.time = frame/opt.fps;
            auto trace = renderer.render(input);
            char name[32];
            std::snprintf(name, sizeof(name), "%04d.rgba16f", frame);
            std::FILE* f=nullptr;
            if (_wfopen_s(&f, (opt.capture/name).c_str(), L"wb"))
                throw std::runtime_error("Cannot open render target");
            renderer.capture(f);
            if (std::fclose(f) || renderer.validationErrors()) throw std::runtime_error("Invalid capture");
            std::printf("%d %u %u %u %.4f\n",frame,trace.maxLayers,trace.iterations,
                        trace.overflowPixels,trace.gpuMs);
            std::fflush(stdout);
        }
        return 0;
    } catch (const std::exception& ex) {
        std::fprintf(stderr, "%s\n", ex.what());
        return 2;
    }
}
