#pragma once

// Common scene description compiled into the native player. The order of g.*
// calls is the execution order. No NRI or Windows headers are required here.
#include <cstdint>
#include <algorithm>
#include <initializer_list>
#include <string>
#include <vector>
#include <cstddef>

namespace train {
enum class TextureFormat {
    RGBA16F, RGBA32F, R32F, R16F, RG16F, RG32F, R32U, R16U, RG8Snorm, R8, RGBA8, D32F
};
enum class DrawFlags : unsigned {
    None=0, DepthTest=1, DepthWrite=2, ClearColor=4, ClearDepth=8, ReverseDepth=16,
    Premultiplied=32, Additive=64
};
constexpr DrawFlags operator|(DrawFlags a, DrawFlags b) {
    return DrawFlags(unsigned(a)|unsigned(b));
}
constexpr bool has(DrawFlags a, DrawFlags b) { return (unsigned(a)&unsigned(b))!=0; }

struct Binding {
    enum class Kind { Constant, Read, Write, LinearClamp, LinearRepeat, NearestClamp };
    Kind kind;
    std::string name;
    int index=-1, group=0, mip=-1; // -1 = next consecutive binding, -1 mip = entire SRV
};
inline Binding cb(std::string name, int index=-1, int group=0) {
    return {Binding::Kind::Constant, name, index, group};
}
inline Binding read(std::string name, int index=-1, int group=0, int mip=-1) {
    return {Binding::Kind::Read, name, index, group, mip};
}
inline Binding write(std::string name, int index=-1, int group=0, int mip=0) {
    return {Binding::Kind::Write, name, index, group, mip};
}
inline Binding linearClamp(int index=-1, int group=0) {return {Binding::Kind::LinearClamp, {}, index,group};}
inline Binding linearRepeat(int index=-1, int group=0) {return {Binding::Kind::LinearRepeat, {}, index,group};}
inline Binding nearestClamp(int index=-1, int group=0) {return {Binding::Kind::NearestClamp, {}, index,group};}
using Bindings = std::vector<Binding>;
using Targets = std::vector<std::string>;

class Graph {
    uint32_t poolSlots=0;
public:
    const int width, height, samples;
    const bool hdr, offline, light, reuseFilmImages;
    Graph(int w, int h, int n, bool h10, bool filmOutput, bool low, bool recycle=false):
        width(w), height(h), samples(n), hdr(h10), offline(filmOutput), light(low),
        reuseFilmImages(recycle && filmOutput && n>1) {}

    // slot >= 0 binds a region in train::data(slot). bytes==0 infers the whole slot.
    // Slots 1 (vertex) and 2 (index) are immutable. Slots 0/3/4/5 are refreshed
    // after train::update. For a draw CB pass slot=5 and offset=16*drawIndex.
    // Use stride=0 for raw storage buffers, including ByteAddressBuffer.
    void buffer(std::string name, uint64_t bytes, int stride=0, int slot=-1, uint64_t offset=0);
    // Static data copied immediately. Pass unpacked little-endian bytes.
    void constant(std::string name, const void* data, size_t bytes);
    // File paths are relative to web/assets. Exact-size tightly packed binary images.
    void texture(std::string name, TextureFormat format, int w, int h, int mips=1, std::string file={});

    void compute(std::string shader, Bindings bindings, int groupsX, int groupsY=1, int groupsZ=1);
    void draw(std::string vs, std::string ps, Bindings bindings, Targets colors, std::string depth,
              int vertices, int instances=1, DrawFlags flags=DrawFlags::None);
    // Vertex and index buffers in slots 1 & 2. Slot 5's Draw supplies actual counts.
    void indexed(std::string vs, std::string ps, Bindings bindings, Targets colors, std::string depth,
                 int drawIndex, DrawFlags flags=DrawFlags::None);
    void clear(std::string bufferName);             // zero the entire buffer
    void copy(std::string src, std::string dest);   // equal-sized textures or buffers
    // One inline layer per pixel. On its second arrival, a ray moves into a
    // pooled nearest-eight array. Only rays still deep use their replay state.
    uint32_t oitSlots() const { return poolSlots; }
    void oitStorage(uint32_t slotLimit=0) {
        const uint64_t pixels=uint64_t(width)*height;
        const uint64_t budget=slotLimit?slotLimit:std::max<uint64_t>(1024,(pixels+31)/32);
        const uint64_t slots=std::min(pixels,budget);
        poolSlots=uint32_t(slots);
        buffer("oitParams",32);
        buffer("oitCounts",4*pixels);
        buffer("oitOffsets",16);
        buffer("oitLayers",16*(pixels+8*slots));
        buffer("oitScratch",48*slots);
        buffer("oitStats",32);
    }
    // Mode 6 starts a frame, 7 finishes deep rays and 8 revisits unassigned
    // rays. End repeats the enclosed commands until both queues are empty.
    void beginOit(std::string params="oitParams", std::string counts="oitCounts", std::string stats="oitStats");
    void endOit();
    void filmAccumulator();

    struct Resource {
        std::string name;
        uint64_t bytes{}, offset{};
        int stride{}, slot=-1;
        int width{}, height{}, mips{};
        TextureFormat format{};
        std::vector<std::byte> payload;
        std::string file;
    };
    struct Pass {
        enum class Kind { Compute, Draw, Indexed, Clear, Copy, BeginOit, EndOit } kind{};
        std::string shader, fragment;
        Bindings bindings;
        Targets colors;
        std::string depth;
        int x{}, y{}, z{};
        DrawFlags flags{};
    };
    std::vector<Resource> resources;
    std::vector<Pass> passes;
};
// Defined by core/graph.hpp. The last scene pass must produce "scene" (linear
// RGBA16F). Interactive playback must also write "present" (display RGBA16F).
void setup(Graph& g);
} // namespace train
