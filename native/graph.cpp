// SPDX-License-Identifier: MIT
#include "graph.hpp"

#include <cstring>
#include <stdexcept>
#include <utility>

namespace train {
void Graph::buffer(std::string name, uint64_t bytes, int stride, int slot, uint64_t offset) {
    Resource r;
    r.name=std::move(name);
    r.bytes=bytes;
    r.offset=offset;
    r.stride=stride;
    r.slot=slot;
    resources.emplace_back(std::move(r));
}
void Graph::constant(std::string name, const void* src, size_t bytes) {
    if (!src || !bytes) throw std::invalid_argument("Empty constant: " + name);
    buffer(std::move(name),bytes);
    auto& data=resources.back().payload;
    data.resize(bytes);
    std::memcpy(data.data(),src,bytes);
}
void Graph::texture(std::string name, TextureFormat format, int w, int h, int mips, std::string file) {
    if (w<1 || h<1 || mips<1 || mips>16 || w>16384 || h>16384 || !((w|h)>>(mips-1)))
        throw std::invalid_argument("Invalid texture dimensions: " + name);
    Resource r;
    r.name=std::move(name);
    r.width=w; r.height=h; r.mips=mips; r.format=format;
    r.file=std::move(file);
    resources.emplace_back(std::move(r));
}
void Graph::compute(std::string shader, Bindings bindings, int x, int y, int z) {
    if (x<=0 || y<=0 || z<=0) throw std::invalid_argument("Empty compute dispatch: " + shader);
    Pass p;
    p.kind=Pass::Kind::Compute;
    p.shader=std::move(shader); p.bindings=std::move(bindings);
    p.x=x; p.y=y; p.z=z;
    passes.emplace_back(std::move(p));
}
void Graph::draw(std::string vs, std::string ps, Bindings bindings, Targets colors, std::string depth,
                 int vertices, int instances, DrawFlags flags) {
    Pass p;
    p.kind=Pass::Kind::Draw;
    p.shader=std::move(vs); p.fragment=std::move(ps);
    p.bindings=std::move(bindings);
    p.colors=std::move(colors); p.depth=std::move(depth);
    p.x=vertices; p.y=instances;
    p.flags=flags;
    passes.emplace_back(std::move(p));
}
void Graph::indexed(std::string vs, std::string ps, Bindings bindings, Targets colors, std::string depth,
                    int drawIndex, DrawFlags flags) {
    draw(std::move(vs),std::move(ps),std::move(bindings),std::move(colors),std::move(depth),drawIndex,0,flags);
    passes.back().kind=Pass::Kind::Indexed;
}
void Graph::filmAccumulator() {
    if (!offline || samples<=1) throw std::invalid_argument("Expected a multi-sample film");
    buffer("$sampleInfo",16);
    buffer("$totals",uint64_t(width)*height*16);
    texture("$resolved",TextureFormat::RGBA16F,width,height);
    compute("filmAccumulate",{cb("$sampleInfo"),read("scene"),write("$totals"),write("$resolved")},
            (width+7)/8,(height+7)/8);
}
void Graph::clear(std::string bufferName) {
    Pass p;
    p.kind=Pass::Kind::Clear; p.shader=std::move(bufferName);
    passes.emplace_back(std::move(p));
}
void Graph::copy(std::string src, std::string dest) {
    Pass p;
    p.kind=Pass::Kind::Copy; p.shader=std::move(src); p.fragment=std::move(dest);
    passes.emplace_back(std::move(p));
}
void Graph::beginOit(std::string params, std::string counts, std::string stats) {
    Pass p;
    p.kind=Pass::Kind::BeginOit;
    p.shader=std::move(params); p.fragment=std::move(counts); p.depth=std::move(stats);
    passes.emplace_back(std::move(p));
}
void Graph::endOit() {
    Pass p;
    p.kind=Pass::Kind::EndOit;
    passes.emplace_back(std::move(p));
}
} // namespace train
