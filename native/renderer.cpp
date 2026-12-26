// SPDX-License-Identifier: MIT
// One command stream for both APIs. Only the bytecode and swap chain differ.
#include "runtime.hpp"
#include "hud.hpp"
#include "film_samples.hpp"
#include "capture_pacing.hpp"
#include "capture_gaps.hpp"
#include "adapter_activity.hpp"
#include "telemetry.hpp"
#include <d3d12.h>

#include <NRI.h>
#include <Extensions/NRIDeviceCreation.h>
#include <Extensions/NRISwapChain.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <limits>
#include <map>
#include <numeric>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <utility>

namespace player {
namespace {
namespace fs=std::filesystem;
using namespace nri;
using train::Binding;
using train::DrawFlags;
using train::Graph;
using train::TextureFormat;
using train::has;
using Kind=Graph::Pass::Kind;
using B=Binding::Kind;
using A=AccessBits;
using L=Layout;
using S=StageBits;
using BU=BufferUsageBits;
using TU=TextureUsageBits;
using Clock=std::chrono::steady_clock;
constexpr S graphics=S::VERTEX_SHADER | S::FRAGMENT_SHADER;
constexpr int kOitLayers=8;
struct OitWork {
    uint32_t mode=6, rounds=0, pending=0, previousDepth=0, pages=0;
};
constexpr char swapName[]="$backbuffer";

void check(Result result, std::string_view what) {
    if (result!=Result::SUCCESS)
        throw std::runtime_error(std::string(what)+" failed (NRI "+std::to_string(int(result))+")");
}
void require(bool cond, std::string_view what) {
    if (!cond) throw std::runtime_error(std::string(what));
}
void NRI_CALL report(Message severity, const char* file, uint32_t line, const char* message, void* userdata) {
    if (severity==Message::ERROR)
        static_cast<std::atomic<uint32_t>*>(userdata)->fetch_add(1,std::memory_order_relaxed);
    if (severity==Message::INFO) std::fprintf(stderr,"%s\n",message);
    else std::fprintf(stderr,"[NRI %s] %s (%s:%u)\n",severity==Message::ERROR?"error":"warning",message,file?file:"",line);
}
uint64_t alignTo(uint64_t n, uint64_t multiple) {
    return ((n+multiple-1)/multiple)*multiple;
}
std::vector<std::byte> readFile(const fs::path& path) {
    std::ifstream f(path,std::ios::binary|std::ios::ate);
    if (!f) throw std::runtime_error("File unavailable: "+path.string());
    auto n=f.tellg();
    require(n>0 && n<=std::streampos(1ll<<31),"Invalid asset length: "+path.string());
    std::vector<std::byte> bytes(static_cast<size_t>(n));
    f.seekg(0);
    if (!f.read(reinterpret_cast<char*>(bytes.data()),std::streamsize(bytes.size())))
        throw std::runtime_error("Cannot read: "+path.string());
    return bytes;
}
struct FormatInfo {Format gpu; uint32_t bytes;};
FormatInfo formatOf(TextureFormat fmt) {
    using enum TextureFormat;
    switch (fmt) {
        case RGBA16F:return {Format::RGBA16_SFLOAT,8};
        case RGBA32F:return {Format::RGBA32_SFLOAT,16};
        case R32F:return {Format::R32_SFLOAT,4};
        case R16F:return {Format::R16_SFLOAT,2};
        case RG16F:return {Format::RG16_SFLOAT,4};
        case RG32F:return {Format::RG32_SFLOAT,8};
        case R32U:return {Format::R32_UINT,4};
        case R16U:return {Format::R16_UINT,2};
        case RG8Snorm:return {Format::RG8_SNORM,2};
        case R8:return {Format::R8_UNORM,1};
        case RGBA8:return {Format::RGBA8_UNORM,4};
        case D32F:return {Format::D32_SFLOAT,4};
    }
    throw std::runtime_error("Unknown scene format");
}
struct Resource {
    const Graph::Resource* source{};
    Buffer* buffer{};
    Buffer* upload{};
    Texture* texture{};
    uint64_t bytes{};
    Format format=Format::UNKNOWN;
    BU bufferUsage=BU::NONE;
    TU textureUsage=TU::NONE;
    std::vector<AccessLayoutStage> mips;
    AccessStage state{A::NONE,S::NONE};
    bool external=false;
    bool isTexture() const {return source->mips!=0;}
    bool constant() const {return bool(bufferUsage & BU::CONSTANT);}
    bool dynamic() const {return source->slot>=0 && source->slot!=1 && source->slot!=2;}
    const std::string& name() const {return source->name;}
};
struct Compiled {
    PipelineLayout* layout{};
    Pipeline* pipeline{};
};
struct PassData {
    const Graph::Pass* source{};
    Compiled* compiled{};
    std::vector<DescriptorSet*> sets;
    std::vector<AttachmentDesc> colors;
    AttachmentDesc depth{};
    int width{}, height{};
    std::vector<Resource*> bindings;
};
struct PresentImage {
    Texture* texture{};
    Descriptor* view{};
    Fence* acquire{};
    Fence* release{};
    Fence* alternate{};
    AccessLayoutStage state{A::NONE,L::UNDEFINED,S::NONE};
};

class Barriers {
    std::vector<TextureBarrierDesc> images;
    std::vector<BufferBarrierDesc> buffers;
public:
    void image(Texture* texture, AccessLayoutStage& prev, AccessLayoutStage next, int mip=0) {
        // Separate partial-mip views may be simultaneously sampled and stored.
        // An unchanged layout still needs a dependency between UAV writes.
        bool same=prev.access==next.access && prev.layout==next.layout && prev.stages==next.stages;
        if (same && (next.access==A::SHADER_RESOURCE || next.access==A::COPY_SOURCE)) return;
        TextureBarrierDesc b{};
        b.texture=texture; b.before=prev; b.after=next;
        b.mipOffset=Dim_t(mip); b.mipNum=1; b.layerNum=1;
        images.push_back(b);
        prev=next;
    }
    void texture(Resource& r, AccessLayoutStage next, int mip=-1) {
        if (mip<0) {
            for (int i=0;i<r.source->mips;i++) image(r.texture,r.mips[i],next,i);
        } else image(r.texture,r.mips.at(mip),next,mip);
    }
    void buffer(Resource& r, AccessStage next) {
        if (r.constant()) return; // upload heap, GPU read-only for the lifetime of the buffer
        auto& prev=r.state;
        if (prev.access==next.access && prev.stages==next.stages &&
            next.access!=A::SHADER_RESOURCE_STORAGE && next.access!=A::COPY_DESTINATION) return;
        BufferBarrierDesc b{};
        b.buffer=r.buffer; b.before=prev; b.after=next;
        buffers.push_back(b);
        prev=next;
    }
    void emit(const CoreInterface& api, CommandBuffer& cmd) {
        if (images.empty() && buffers.empty()) return;
        BarrierDesc d{};
        d.buffers=buffers.data(); d.bufferNum=uint32_t(buffers.size());
        d.textures=images.data(); d.textureNum=uint32_t(images.size());
        api.CmdBarrier(cmd,d);
        images.clear(); buffers.clear();
    }
};

// Centered antithetic Halton pairs keep the average shutter and sensor position
// fixed for each sample count. The single-sample render always uses pixel centers.
float radicalInverse(unsigned i, unsigned base) {
    float x=0, scale=1;
    for (;i;i/=base) {scale/=float(base); x+=scale*float(i%base);}
    return x;
}
std::array<float,2> jitter(unsigned i, unsigned count) {
    film_samples::Sample s{};
    if (film_samples::lookup(i,count,s)) return {s.sensorX,s.sensorY};
    if ((count&1u) && i==count-1) return {0,0};
    auto pair=i/2+1;
    float sign=(i&1u)?-1.f:1.f;
    return {sign*(radicalInverse(pair,2)-.5f),sign*(radicalInverse(pair,3)-.5f)};
}
} // namespace

struct Renderer::Impl {
    Options options;
    DeviceInfo hardware;
    VideoTelemetry captureBudget;
    AdapterMemory adapterMemory;
    gaps::MemoryGate gapGate;
    AdapterActivity activity;
    Clock::time_point gapResume{};
    std::atomic<uint32_t> errors{0};
    CoreInterface api{};
    SwapChainInterface flip{};
    Device* device{};
    Queue* queue{};
    const DeviceDesc* caps{};
    CommandAllocator* arena{};
    CommandBuffer* cmd{};
    Fence* fence{};
    uint64_t serial=0;
    SwapChain* chain{};
    std::vector<PresentImage> images;
    uint32_t acquired=0,frameCounter=0;
    Fence* acquire{};
    DescriptorPool* pool{};
    QueryPool* timestamps{};
    uint32_t queryCount=0, queryCapacity=0;
    std::vector<size_t> labels;
    std::vector<std::string> names;
    Buffer* queryReadback{};
    Buffer* statsReadback{};
    Buffer* captureReadback{};
    TextureDataLayoutDesc captureLayout{};
    std::vector<Buffer*> ownedBuffers;
    std::vector<Descriptor*> descriptors;
    std::vector<Texture*> ownedTextures;
    std::map<std::string,Compiled> programs;
    std::map<std::string,Resource> resources;
    std::unordered_map<std::string,std::vector<std::byte>> binaries;
    std::vector<PassData> passes;
    std::unique_ptr<Graph> graph;
    Resource* vertices{};
    Resource* indices{};
    Resource* output{};
    Resource* hudFeedback{};
    bool deferred=false, historyAvailable=false;
    size_t oitFirst{}, oitLast{};
    std::vector<size_t> historyCopies;
    Barriers transitions;

    explicit Impl(const Options& opt):options(opt) {}
    ~Impl();
    void initialize(void* window);
    bool awaitGap(gaps::Phase phase, Trace& trace, int sample);
    [[noreturn]] void yieldForPressure();
    void setupDisplay(void* window);
    void setupScene();
    void allocate();
    void buildPasses();
    void uploadStatic();
    void uploadFrame(int sample);
    void beginChunk(bool timed=true);
    void endChunk(Trace* trace, bool present=false, bool delayPresent=false);
    void queuePresent();
    bool canDefer();
    void runDeferred(Trace& trace);
    void mark(size_t label);
    void execute(size_t pi);
    void clear(Resource& r);
    void copy(Resource& from, Resource& to);
    void beginOit(const Graph::Pass& pass, const OitWork& work);
    void copyStats(const Graph::Pass& pass);
    std::array<uint32_t,8> readStats();
    bool needsReplay(Trace& trace, OitWork& work);
    void run(Trace& trace,int sample);
    Trace render(const Input& input);
    void capture(std::FILE* file);
    Buffer* createBuffer(uint64_t bytes, MemoryLocation location, BU usage=BU::NONE, int stride=0);
    TextureDataLayoutDesc pitch(uint32_t w, uint32_t h, uint32_t pixelBytes) const;
    Descriptor* view(Resource& res, const Binding& b);
    Descriptor* target(Texture* texture, bool depth=false);
    Descriptor* sampler(B kind);
    DescriptorType typeOf(const Binding& b, Resource* resource) const;
    ShaderDesc binary(const std::string& name, StageBits stage);
    void buildPipeline(PassData& pd);
    Resource& resource(const std::string& name) {
        auto it=resources.find(name);
        if (it==resources.end()) throw std::runtime_error("No resource named "+name);
        return it->second;
    }
    void fill(Buffer& buffer, const void* src, size_t size) const {
        void* dst=api.MapBuffer(buffer,0,size);
        require(dst!=nullptr,"Buffer map failed");
        std::memcpy(dst,src,size);
        api.UnmapBuffer(buffer);
    }
};

Renderer::Impl::~Impl() {
    if (!device) return;
    if (queue) api.QueueWaitIdle(queue);
    if (cmd) api.DestroyCommandBuffer(cmd);
    if (arena) api.DestroyCommandAllocator(arena);
    if (fence) api.DestroyFence(fence);
    if (timestamps) api.DestroyQueryPool(timestamps);
    if (pool) api.DestroyDescriptorPool(pool);
    for (auto& [key,program]: programs) {
        if (program.pipeline) api.DestroyPipeline(program.pipeline);
        if (program.layout) api.DestroyPipelineLayout(program.layout);
    }
    for (auto* d:descriptors) api.DestroyDescriptor(d);
    for (auto* b:ownedBuffers) api.DestroyBuffer(b);
    for (auto* t:ownedTextures) api.DestroyTexture(t);
    for (auto& img:images) {
        if (img.acquire) api.DestroyFence(img.acquire);
        if (img.release) api.DestroyFence(img.release);
        if (img.alternate) api.DestroyFence(img.alternate);
    }
    if (chain) flip.DestroySwapChain(chain);
    nriDestroyDevice(device);
}

void Renderer::Impl::initialize(void* window) {
    DeviceCreationDesc spec{};
    spec.graphicsAPI=options.api=="vulkan"?GraphicsAPI::VK:GraphicsAPI::D3D12;
    spec.enableNRIValidation=options.validation;
    spec.enableGraphicsAPIValidation=options.apiValidation;
    spec.enableVKSynchronizationValidation=options.apiValidation && options.api=="vulkan";
    spec.disableVKRayTracing=true;
    spec.callbackInterface.MessageCallback=report;
    // Surface a controlled error in the CLI instead of raising a debugger
    // breakpoint in a batch film export on a validation failure.
    spec.callbackInterface.AbortExecution=[](void*) {};
    spec.disableD3D12BreakOnError=true;
    spec.callbackInterface.userArg=&errors;
    check(nriCreateDevice(spec,device),"Device initialization");
    check(nriGetInterface(*device,NRI_INTERFACE(CoreInterface),&api),"Core interface");
    caps=&api.GetDeviceDesc(*device);
    auto& adapter=caps->adapterDesc;
    std::ostringstream id;
    id << std::hex << std::setfill('0') << std::setw(16) << adapter.uid.high << std::setw(16) << adapter.uid.low;
    hardware={adapter.name,id.str(),adapter.driverVersion,adapter.deviceId,caps->nriVersion,
              caps->other.timestampFrequencyHz,adapter.videoMemorySize,caps->shaderFeatures.rasterizedOrderedView,caps->features.timestamp};
    if (!options.captureUid.empty())
        require(hardware.uid==options.captureUid && hardware.driver==options.captureDriver,
                "Capture adapter or driver changed");
    std::fprintf(stderr,"API=%s adapter=%s id=%s NRI=%u orderedViews=%d timestampHz=%llu\n",
        options.api.c_str(),hardware.adapter.c_str(),hardware.uid.c_str(),hardware.nriVersion,
        int(hardware.orderedViews),hardware.timestampHz);
    if (options.probe) return;
    require(hardware.timestamps && hardware.timestampHz,"GPU timestamps are unavailable");
    if (options.captureDuty) captureBudget.open(hardware);
    const auto checkRoom=[&](uint64_t reserve) {
        Trace memory{};
        captureBudget.sample(memory);
        require(memory.vramAvailable && memory.budgetBytes>=memory.vramBytes+reserve,
                "Insufficient process memory budget during setup");
    };
    if (options.shareGpu) {
        if (!options.captureGaps) waitForMemory(hardware,10);
        adapterMemory.open(hardware);
        if (options.captureGaps) activity.open(hardware);
        if (!options.captureGaps) checkRoom(2ull<<30);
    }
    check(api.GetQueue(*device,QueueType::GRAPHICS,0,queue),"Graphics queue");
    check(api.CreateFence(*device,{},fence),"Execution fence");
    check(api.CreateCommandAllocator(*queue,arena),"Command allocator");
    check(api.CreateCommandBuffer(*arena,cmd),"Command buffer");
    if (window) setupDisplay(window);
    setupScene();
    deferred=canDefer();
    require(!graph->reuseFilmImages || !deferred,"Shared film targets require strict layer completion");
    Trace startup{};
    if (options.captureGaps) awaitGap(gaps::Phase::Acquire,startup,-1);
    allocate();
    if (options.captureGaps) awaitGap(gaps::Phase::Setup,startup,-1);
    buildPasses();
    if (options.captureGaps) {
        awaitGap(gaps::Phase::Setup,startup,-1);
    } else if (options.shareGpu) {
        checkRoom(512ull<<20);
        require(adapterMemory.available()>=(1024ull<<20),"Adapter memory pressure before upload");
    }
    uploadStatic();
    require(!errors.load(),"NRI validation failed during initialization");
}

void Renderer::Impl::setupDisplay(void* window) {
    check(nriGetInterface(*device,NRI_INTERFACE(SwapChainInterface),&flip),"Swap chain interface");
    SwapChainDesc d{};
    d.window.windows.hwnd=window;
    d.queue=queue;
    d.width=Dim_t(options.width);
    d.height=Dim_t(options.height);
    d.textureNum=3;
    d.queuedFrameNum=1;
    d.flags=options.vsync?SwapChainBits::VSYNC:SwapChainBits::NONE;
    d.scaling=Scaling::STRETCH;
    if (options.hdr) {
        d.format=SwapChainFormat::BT709_G10_16BIT;
        auto result=flip.CreateSwapChain(*device,d,chain);
        DisplayDesc display{};
        if (result!=Result::SUCCESS || flip.GetDisplayDesc(*chain,display)!=Result::SUCCESS || !display.isHDR) {
            std::fprintf(stderr,"No active HDR display for this window. Using SDR.\n");
            if (chain) flip.DestroySwapChain(chain);
            chain=nullptr;
            options.hdr=false;
        }
    }
    if (!chain) {
        d.format=SwapChainFormat::BT709_G22_8BIT;
        check(flip.CreateSwapChain(*device,d,chain),"SDR swap chain");
    }
    uint32_t count=0;
    auto textures=flip.GetSwapChainTextures(*chain,count);
    require(count>0,"Swap chain has no textures");
    images.resize(count);
    for (uint32_t i=0;i<count;++i) {
        auto& img=images[i];
        img.texture=textures[i];
        const auto& info=api.GetTextureDesc(*img.texture);
        require(info.width==options.width && info.height==options.height,"Swap chain dimensions changed");
        img.view=target(img.texture);
        FenceDesc fd{};
        fd.initialValue=SWAPCHAIN_SEMAPHORE;
        check(api.CreateFence(*device,fd,img.acquire),"Acquire semaphore");
        check(api.CreateFence(*device,fd,img.release),"Present semaphore");
        check(api.CreateFence(*device,fd,img.alternate),"Replay semaphore");
    }
}

void Renderer::Impl::setupScene() {
    auto w=options.width, h=options.height;
    graph=std::make_unique<Graph>(w,h,options.samples,options.hdr,options.offline(),options.light,
                                  options.shareGpu);
    Graph& g=*graph;
    sceneGraph(g);
    if (options.samples>1) g.filmAccumulator();
    if (!options.offline()) {
        g.texture(swapName,options.hdr?TextureFormat::RGBA16F:TextureFormat::RGBA8,w,h);
        if (chain && !options.noHud && !options.film && !options.headless()) addHudBlit(g,swapName);
        else g.draw("blitVS","blitPS",{train::read("present")},{swapName},"",3);
    }
    require(!g.passes.empty(),"Empty render graph");
    for (auto& desc:g.resources) {
        auto [it,unique]=resources.try_emplace(desc.name);
        require(unique && !desc.name.empty(),"Duplicate or empty resource: "+desc.name);
        auto& r=it->second;
        r.source=&desc;
        r.external=chain && desc.name==swapName;
        if (desc.name=="$hudFeedback") hudFeedback=&r;
        if (r.isTexture()) {
            r.format=r.external?api.GetTextureDesc(*images[0].texture).format:formatOf(desc.format).gpu;
            r.mips.resize(desc.mips,{A::NONE,L::UNDEFINED,S::NONE});
        } else {
            r.bytes=desc.bytes;
            if (desc.slot>=0) {
                auto available=slotSize(desc.slot);
                require(desc.offset<available,"Invalid scene offset: "+desc.name);
                if (!r.bytes) r.bytes=available-desc.offset;
                require(r.bytes<=available-desc.offset,"Scene buffer too short: "+desc.name);
            }
            require(r.bytes && r.bytes%4==0,"Invalid buffer length: "+desc.name);
            if (desc.slot==1) {r.bufferUsage|=BU::VERTEX; vertices=&r;}
            if (desc.slot==2) {r.bufferUsage|=BU::INDEX; indices=&r;}
        }
    }

    // Derive usage from the complete graph before allocating. In particular
    // sampled-only R16_UINT and RG8_SNORM tables never need storage features.
    bool insideOit=false;
    for (auto& pass:g.passes) {
        if (pass.kind==Kind::BeginOit) {
            require(!insideOit && hardware.orderedViews,"Pixel interlock / rasterizer ordered views unavailable");
            insideOit=true;
            auto& params=resource(pass.shader);
            params.bufferUsage|=BU::CONSTANT;
            require(g.oitSlots() && params.bytes==32 && resource(pass.fragment).bytes>=uint64_t(w)*h*4
                     && resource(pass.depth).bytes>=32,"Invalid OIT metadata buffers");
        } else if (pass.kind==Kind::EndOit) {
            require(insideOit,"Missing OIT begin");
            insideOit=false;
        } else if (pass.kind==Kind::Indexed) {
            require(vertices && indices,"Indexed draws require slot 1 and slot 2");
            require(pass.x>=0 && (uint64_t(pass.x)+1)*sizeof(DrawRange)<=slotSize(5),"Draw range is outside slot 5");
        }
        PassData pd{};
        pd.source=&pass;
        std::array<int,4> next{};
        std::set<std::pair<int,int>> used;
        for (auto& b:pass.bindings) {
            require(b.group>=0 && b.group<int(next.size()),"Invalid descriptor group");
            if (b.index<0) b.index=next[b.group];
            next[b.group]=b.index+1;
            require(used.emplace(b.group,b.index).second,"Duplicate binding in "+pass.shader);
            auto* r=b.name.empty()?nullptr:&resource(b.name);
            pd.bindings.push_back(r);
            if (!r) {
                require(b.kind==B::LinearRepeat || b.kind==B::LinearClamp || b.kind==B::NearestClamp,
                        "Unnamed resource in "+pass.shader);
                continue;
            }
            if (r->isTexture()) {
                require(b.kind!=B::Constant && b.mip>=-1 && b.mip<r->source->mips &&
                       (b.kind!=B::Write || b.mip>=0),"Invalid texture binding "+r->name());
                r->textureUsage |= b.kind==B::Read ? TU::SHADER_RESOURCE : TU::SHADER_RESOURCE_STORAGE;
            } else {
                r->bufferUsage |= b.kind==B::Constant ? BU::CONSTANT :
                                   b.kind==B::Read ? BU::SHADER_RESOURCE : BU::SHADER_RESOURCE_STORAGE;
            }
        }
        auto addTarget=[&](const std::string& name, TU usage) {
            auto& image=resource(name);
            require(image.isTexture(),"Expected attachment texture "+name);
            image.textureUsage|=usage;
            if (pd.width) require(pd.width==image.source->width && pd.height==image.source->height,
                                  "Attachment size mismatch in "+pass.shader);
            pd.width=image.source->width; pd.height=image.source->height;
        };
        for (auto& name:pass.colors) addTarget(name,TU::COLOR_ATTACHMENT);
        if (!pass.depth.empty() && (pass.kind==Kind::Indexed || pass.kind==Kind::Draw))
            addTarget(pass.depth,TU::DEPTH_STENCIL_ATTACHMENT);
        passes.emplace_back(std::move(pd));
        switch (pass.kind) {
            case Kind::BeginOit:names.emplace_back("OIT clear");break;
            case Kind::EndOit:names.emplace_back("OIT statistics");break;
            case Kind::Clear:names.push_back("Clear "+pass.shader);break;
            case Kind::Copy:names.push_back("Copy "+pass.shader+" to "+pass.fragment);break;
            case Kind::Compute:names.push_back(pass.shader);break;
            default:names.push_back(pass.shader+"/"+pass.fragment+
                (pass.kind==Kind::Indexed?" #"+std::to_string(pass.x):""));break;
        }
    }
    require(!insideOit,"Unclosed OIT region");
    output=&resource(options.samples>1?"$resolved":options.captureSource);
    require(output->format==Format::RGBA16_SFLOAT && output->source->width==w &&
            output->source->height==h,"Capture source must be a full-resolution RGBA16F texture");
}

Buffer* Renderer::Impl::createBuffer(uint64_t bytes, MemoryLocation location, BU usage, int stride) {
    BufferDesc d{};
    d.size=bytes;
    d.usage=usage;
    d.structureStride=uint32_t(stride);
    d.byteAddress=!stride && bool(usage&(BU::SHADER_RESOURCE|BU::SHADER_RESOURCE_STORAGE));
    Buffer* result=nullptr;
    const float priority=options.captureGaps && location==MemoryLocation::DEVICE?-.5f:0.f;
    check(api.CreateCommittedBuffer(*device,location,priority,d,result),"Allocating "+std::to_string(bytes)+" B");
    ownedBuffers.push_back(result);
    return result;
}

TextureDataLayoutDesc Renderer::Impl::pitch(uint32_t w, uint32_t h, uint32_t pixelBytes) const {
    const auto& a=caps->memoryAlignment;
    uint64_t row=alignTo(uint64_t(w)*pixelBytes,std::max<uint32_t>(a.uploadBufferTextureRow,pixelBytes));
    uint64_t slice=alignTo(row*h,std::max(a.uploadBufferTextureSlice,1u));
    require(slice<=UINT32_MAX,"Texture transfer is too large");
    return {0,uint32_t(row),uint32_t(slice)};
}

void Renderer::Impl::allocate() {
    queryCapacity=options.profile?uint32_t(passes.size()+3):2;
    check(api.CreateQueryPool(*device,{QueryType::TIMESTAMP,queryCapacity},timestamps),"Timestamp pool");
    queryReadback=createBuffer(uint64_t(queryCapacity)*8,MemoryLocation::HOST_READBACK);
    statsReadback=createBuffer(32,MemoryLocation::HOST_READBACK);
    if (!options.capture.empty()) {
        captureLayout=pitch(options.width,options.height,8);
        captureReadback=createBuffer(captureLayout.slicePitch,MemoryLocation::HOST_READBACK);
    }
    for (auto& [name,r]:resources) {
        if (r.external) continue;
        const auto& desc=*r.source;
        if (r.isTexture()) {
            TextureDesc td{};
            td.type=TextureType::TEXTURE_2D;
            td.format=r.format;
            td.usage=r.textureUsage;
            td.width=Dim_t(desc.width); td.height=Dim_t(desc.height);
            td.depth=1; td.layerNum=1; td.sampleNum=1; td.mipNum=Dim_t(desc.mips);
            if (r.format==Format::D32_SFLOAT) td.optimizedClearValue.depthStencil.depth=1.f;
            const float priority=options.captureGaps?-.5f:0.f;
            check(api.CreateCommittedTexture(*device,MemoryLocation::DEVICE,priority,td,r.texture),"Texture "+name);
            ownedTextures.push_back(r.texture);
        } else if (r.constant()) {
            require(r.bufferUsage==BU::CONSTANT && r.bytes<=65536,"Invalid constant buffer "+name);
            r.buffer=createBuffer(alignTo(r.bytes,256),MemoryLocation::HOST_UPLOAD,BU::CONSTANT);
        } else {
            r.buffer=createBuffer(r.bytes,MemoryLocation::DEVICE,r.bufferUsage,desc.stride);
            if (r.dynamic()) r.upload=createBuffer(r.bytes,MemoryLocation::HOST_UPLOAD);
        }
    }
    DescriptorPoolDesc d{};
    auto n=uint32_t(passes.size()*4+4);
    d.descriptorSetMaxNum=n;
    d.constantBufferMaxNum=n*2;
    d.textureMaxNum=n*4;
    d.storageTextureMaxNum=n*2;
    d.structuredBufferMaxNum=n*2;
    d.storageStructuredBufferMaxNum=n*2;
    d.samplerMaxNum=std::min(n,1024u);
    check(api.CreateDescriptorPool(*device,d,pool),"Descriptor pool");
}

Descriptor* Renderer::Impl::target(Texture* texture, bool depth) {
    TextureViewDesc d{};
    d.texture=texture;
    d.type=depth?TextureView::DEPTH_STENCIL_ATTACHMENT:TextureView::COLOR_ATTACHMENT;
    d.planes=depth?PlaneBits::DEPTH:PlaneBits::COLOR;
    d.mipNum=1; d.layerNum=1;
    Descriptor* out=nullptr;
    check(api.CreateTextureView(d,out),"Attachment");
    descriptors.push_back(out);
    return out;
}

Descriptor* Renderer::Impl::view(Resource& r, const Binding& b) {
    Descriptor* out=nullptr;
    bool write=b.kind==B::Write;
    if (r.isTexture()) {
        TextureViewDesc d{};
        d.texture=r.texture;
        d.type=write?TextureView::STORAGE_TEXTURE:TextureView::TEXTURE;
        d.mipOffset=Dim_t(std::max(0,b.mip));
        d.mipNum=Dim_t(b.mip<0?r.source->mips:1);
        d.layerNum=1;
        if (r.format==Format::D32_SFLOAT) d.planes=PlaneBits::DEPTH;
        check(api.CreateTextureView(d,out),"Texture view "+r.name());
    } else {
        BufferViewDesc d{};
        d.buffer=r.buffer;
        d.size=r.constant()?alignTo(r.bytes,256):r.bytes;
        if (r.constant()) d.type=BufferView::CONSTANT_BUFFER;
        else if (r.source->stride) {
            d.structureStride=r.source->stride;
            d.type=write?BufferView::STORAGE_STRUCTURED_BUFFER:BufferView::STRUCTURED_BUFFER;
        } else d.type=write?BufferView::STORAGE_BYTE_ADDRESS_BUFFER:BufferView::BYTE_ADDRESS_BUFFER;
        check(api.CreateBufferView(d,out),"Buffer view "+r.name());
    }
    descriptors.push_back(out);
    return out;
}

Descriptor* Renderer::Impl::sampler(B kind) {
    SamplerDesc d{};
    auto filter=kind==B::NearestClamp?Filter::NEAREST:Filter::LINEAR;
    d.filters.min=d.filters.mag=d.filters.mip=filter;
    d.mipMax=1000.f;
    auto mode=kind==B::LinearRepeat?AddressMode::REPEAT:AddressMode::CLAMP_TO_EDGE;
    d.addressModes={mode,mode,mode};
    Descriptor* out=nullptr;
    check(api.CreateSampler(*device,d,out),"Sampler");
    descriptors.push_back(out);
    return out;
}

DescriptorType Renderer::Impl::typeOf(const Binding& b, Resource* r) const {
    using enum DescriptorType;
    if (!r) return SAMPLER;
    if (b.kind==B::Constant) return CONSTANT_BUFFER;
    if (r->isTexture()) return b.kind==B::Write?STORAGE_TEXTURE:TEXTURE;
    return b.kind==B::Write?STORAGE_STRUCTURED_BUFFER:STRUCTURED_BUFFER;
}


ShaderDesc Renderer::Impl::binary(const std::string& name, StageBits stage) {
    auto [it,inserted]=binaries.try_emplace(name);
    if (inserted) it->second=readFile(options.shaders/(name+(options.api=="vulkan"?".spv":".dxil")));
    auto& bytes=it->second;
    require(bytes.size()%4==0 && bytes.size()>=16,"Invalid shader binary: "+name);
    ShaderDesc d{};
    d.stage=stage; d.bytecode=bytes.data(); d.size=bytes.size(); d.entryPointName=name.c_str();
    return d;
}

void Renderer::Impl::buildPipeline(PassData& pd) {
    const auto& p=*pd.source;
    bool compute=p.kind==Kind::Compute, indexed=p.kind==Kind::Indexed;
    auto stages=compute?S::COMPUTE_SHADER:graphics;
    std::map<int,std::vector<size_t>> groups;
    for (size_t i=0;i<p.bindings.size();++i) groups[p.bindings[i].group].push_back(i);
    std::vector<std::vector<DescriptorRangeDesc>> ranges(groups.size());
    std::vector<DescriptorSetDesc> sets;
    std::ostringstream key;
    key << int(p.kind) << "/" << p.shader << "/" << p.fragment << "/" << unsigned(p.flags);
    for (auto& [space,entries]:groups) {
        auto& dst=ranges[sets.size()];
        key << " g" << space;
        for (size_t i:entries) {
            const auto& binding=p.bindings[i];
            auto type=typeOf(binding,pd.bindings[i]);
            dst.push_back({uint32_t(binding.index),1,type,stages,DescriptorRangeBits::NONE});
            key << "." << binding.index << ":" << int(type);
        }
        sets.push_back({uint32_t(space),dst.data(),uint32_t(dst.size())});
    }
    for (const auto& name:p.colors) key << " c" << unsigned(resource(name).format);
    if (!p.depth.empty()) key << " d" << unsigned(resource(p.depth).format);

    auto [it,fresh]=programs.try_emplace(key.str());
    auto& program=it->second;
    pd.compiled=&program;
    if (fresh) {
        PipelineLayoutDesc layout{};
        layout.shaderStages=stages;
        layout.descriptorSets=sets.data();
        layout.descriptorSetNum=uint32_t(sets.size());
        layout.flags=PipelineLayoutBits::IGNORE_GLOBAL_SPIRV_OFFSETS;
        check(api.CreatePipelineLayout(*device,layout,program.layout),"Layout "+key.str());
        if (compute) {
            ComputePipelineDesc d{};
            d.pipelineLayout=program.layout;
            d.shader=binary(p.shader,stages);
            check(api.CreateComputePipeline(*device,d,program.pipeline),"Compute pipeline "+p.shader);
        } else {
            // LOCn is emitted by the WGSL-to-HLSL compiler. SPIR-V locations
            // are the same five ordinal values in the shared 64-byte Vertex.
            VertexAttributeDesc attrs[]={
                {{"LOC",0},{0},0,Format::RGB32_SFLOAT,0},
                {{"LOC",1},{1},12,Format::RGB32_SFLOAT,0},
                {{"LOC",2},{2},24,Format::RG32_SFLOAT,0},
                {{"LOC",3},{3},32,Format::RGBA32_SFLOAT,0},
                {{"LOC",4},{4},48,Format::RGBA32_SFLOAT,0},
            };
            VertexStreamDesc stream{0,VertexStreamStepRate::PER_VERTEX,64,0};
            VertexInputDesc vertex{attrs,5,&stream,1};
            GraphicsPipelineDesc d{};
            d.pipelineLayout=program.layout;
            d.vertexInput=indexed?&vertex:nullptr;
            d.inputAssembly.topology=Topology::TRIANGLE_LIST;
            d.rasterization.cullMode=CullMode::NONE;
            d.rasterization.frontCounterClockwise=true;
            std::vector<ColorAttachmentDesc> colors;
            for (const auto& name:p.colors) {
                ColorAttachmentDesc color{};
                color.format=resource(name).format;
                color.colorWriteMask=ColorWriteBits::RGBA;
                if (has(p.flags,DrawFlags::Premultiplied) || has(p.flags,DrawFlags::Additive)) {
                    auto dst=has(p.flags,DrawFlags::Additive)?BlendFactor::ONE:BlendFactor::ONE_MINUS_SRC_ALPHA;
                    color.blendEnabled=true;
                    color.colorBlend={BlendFactor::ONE,dst,BlendOp::ADD};
                    color.alphaBlend=color.colorBlend;
                }
                colors.push_back(color);
            }
            d.outputMerger.colors=colors.data();
            d.outputMerger.colorNum=uint32_t(colors.size());
            if (!p.depth.empty()) {
                d.outputMerger.depthStencilFormat=resource(p.depth).format;
                auto& depth=d.outputMerger.depth;
                depth.write=has(p.flags,DrawFlags::DepthWrite);
                depth.compareOp=has(p.flags,DrawFlags::DepthTest)?
                    (has(p.flags,DrawFlags::ReverseDepth)?CompareOp::GREATER:CompareOp::LESS):CompareOp::ALWAYS;
            }
            ShaderDesc shaders[2]{binary(p.shader,S::VERTEX_SHADER)};
            d.shaderNum=1;
            if (!p.fragment.empty()) shaders[d.shaderNum++]=binary(p.fragment,S::FRAGMENT_SHADER);
            d.shaders=shaders;
            check(api.CreateGraphicsPipeline(*device,d,program.pipeline),"Graphics pipeline "+key.str());
        }
    }

    for (auto& [space,entries]:groups) {
        auto setIndex=uint32_t(pd.sets.size());
        DescriptorSet* set=nullptr;
        check(api.AllocateDescriptorSets(*pool,*program.layout,setIndex,&set,1,0),"Descriptors "+key.str());
        pd.sets.push_back(set);
        uint32_t rangeIndex=0;
        for (size_t i:entries) {
            const auto& b=p.bindings[i];
            auto* r=pd.bindings[i];
            const Descriptor* desc=r?view(*r,b):sampler(b.kind);
            UpdateDescriptorRangeDesc write{};
            write.descriptorSet=set;
            write.rangeIndex=rangeIndex++;
            write.descriptors=&desc;
            write.descriptorNum=1;
            api.UpdateDescriptorRanges(&write,1);
        }
    }
    for (const auto& name:p.colors) {
        auto& r=resource(name);
        AttachmentDesc attachment{};
        attachment.loadOp=has(p.flags,DrawFlags::ClearColor)?LoadOp::CLEAR:LoadOp::LOAD;
        if (!r.external) attachment.descriptor=target(r.texture);
        pd.colors.push_back(attachment);
    }
    if (!p.depth.empty()) {
        pd.depth.descriptor=target(resource(p.depth).texture,true);
        pd.depth.loadOp=has(p.flags,DrawFlags::ClearDepth)?LoadOp::CLEAR:LoadOp::LOAD;
        pd.depth.clearValue.depthStencil.depth=has(p.flags,DrawFlags::ReverseDepth)?0.f:1.f;
    }
}

void Renderer::Impl::buildPasses() {
    for (auto& pass:passes) {
        auto k=pass.source->kind;
        if (k==Kind::Compute || k==Kind::Draw || k==Kind::Indexed) buildPipeline(pass);
    }
    binaries.clear(); // bytecode is no longer needed after the native pipeline is created
}

void Renderer::Impl::uploadStatic() {
    beginChunk(false);
    auto keep=ownedBuffers.size();
    for (auto& [name,r]:resources) {
        const auto& src=*r.source;
        if (!src.file.empty()) {
            require(src.mips==1,"Multi-mip assets require an explicit generator");
            const auto path=name=="$hudAtlas" && !options.hudAtlas.empty() ?
                options.hudAtlas : options.assets/src.file;
            auto bytes=readFile(path);
            auto pixelSize=formatOf(src.format).bytes;
            size_t rowBytes=size_t(src.width)*pixelSize;
            require(bytes.size()==rowBytes*src.height,"Wrong byte count for "+src.file);
            auto layout=pitch(src.width,src.height,pixelSize);
            Buffer* staging=createBuffer(layout.slicePitch,MemoryLocation::HOST_UPLOAD);
            auto* dst=static_cast<std::byte*>(api.MapBuffer(*staging,0,layout.slicePitch));
            require(dst!=nullptr,"Texture staging map failed");
            for (int y=0;y<src.height;y++)
                std::memcpy(dst+size_t(y)*layout.rowPitch,bytes.data()+size_t(y)*rowBytes,rowBytes);
            api.UnmapBuffer(*staging);
            transitions.texture(r,{A::COPY_DESTINATION,L::COPY_DESTINATION,S::COPY});
            transitions.emit(api,*cmd);
            TextureRegionDesc region{};
            region.width=Dim_t(src.width); region.height=Dim_t(src.height); region.depth=1;
            api.CmdUploadBufferToTexture(*cmd,*r.texture,region,*staging,layout);
        } else if (!r.isTexture() && !r.dynamic() && (src.slot>=0 || !src.payload.empty())) {
            auto* srcBytes=src.slot>=0?static_cast<const std::byte*>(slotData(src.slot))+src.offset:src.payload.data();
            if (r.constant()) {
                fill(*r.buffer,srcBytes,r.bytes);
                continue;
            }
            auto* staging=createBuffer(r.bytes,MemoryLocation::HOST_UPLOAD);
            fill(*staging,srcBytes,r.bytes);
            transitions.buffer(r,{A::COPY_DESTINATION,S::COPY});
            transitions.emit(api,*cmd);
            api.CmdCopyBuffer(*cmd,*r.buffer,0,*staging,0,r.bytes);
        }
    }
    endChunk(nullptr);
    while (ownedBuffers.size()>keep) {
        api.DestroyBuffer(ownedBuffers.back());
        ownedBuffers.pop_back();
    }
}
void Renderer::Impl::uploadFrame(int sample) {
    for (auto& [name,r]:resources) {
        if (!r.dynamic()) continue;
        auto& src=*r.source;
        auto* bytes=static_cast<const std::byte*>(slotData(src.slot))+src.offset;
        if (r.constant()) {
            fill(*r.buffer,bytes,r.bytes);
        } else {
            fill(*r.upload,bytes,r.bytes);
            transitions.buffer(r,{A::COPY_DESTINATION,S::COPY});
            transitions.emit(api,*cmd);
            api.CmdCopyBuffer(*cmd,*r.buffer,0,*r.upload,0,r.bytes);
        }
    }
    if (options.samples>1) {
        const uint32_t info[]={uint32_t(sample),uint32_t(options.samples),uint32_t(options.width),uint32_t(options.height)};
        fill(*resource("$sampleInfo").buffer,info,sizeof(info));
    }
}

void Renderer::Impl::beginChunk(bool timed) {
    api.ResetCommandAllocator(*arena);
    check(api.BeginCommandBuffer(*cmd,pool),"Begin command buffer");
    labels.clear();
    queryCount=0;
    if (timed) {
        api.CmdResetQueries(*cmd,*timestamps,0,queryCapacity);
        api.CmdEndQuery(*cmd,*timestamps,queryCount++);
    }
}

void Renderer::Impl::mark(size_t label) {
    if (!options.profile) return;
    require(queryCount+1<queryCapacity,"Timestamp capacity exceeded");
    api.CmdEndQuery(*cmd,*timestamps,queryCount++);
    labels.push_back(label);
}

void Renderer::Impl::endChunk(Trace* trace, bool present, bool delayPresent) {
    if (trace) {
        api.CmdEndQuery(*cmd,*timestamps,queryCount++);
        api.CmdCopyQueries(*cmd,*timestamps,0,queryCount,*queryReadback,0);
    }
    check(api.EndCommandBuffer(*cmd),"End command buffer");
    QueueSubmitDesc submit{};
    const CommandBuffer* one=cmd;
    submit.commandBuffers=&one;
    submit.commandBufferNum=1;
    FenceSubmitDesc signals[2]{{fence,++serial,S::ALL}};
    submit.signalFences=signals;
    submit.signalFenceNum=1;
    FenceSubmitDesc wait{};
    if (present) {
        wait={acquire,0,S::COLOR_ATTACHMENT};
        submit.waitFences=&wait;
        submit.waitFenceNum=1;
        signals[1]={images[acquired].release,0,S::ALL};
        submit.signalFenceNum=2;
    }
    auto lost=[&] {
        std::ostringstream reason;
        reason << "Device lost during GPU submission " << serial;
        if (options.api=="dx12") {
            auto* dx=static_cast<ID3D12Device*>(api.GetDeviceNativeObject(device));
            if (dx) reason << ", reason 0x" << std::hex << uint32_t(dx->GetDeviceRemovedReason());
        }
        throw std::runtime_error(reason.str());
    };
    const auto submitted=api.QueueSubmit(*queue,submit);
    if (submitted==Result::DEVICE_LOST) lost();
    check(submitted,"Submit command buffer");
    if (present && !delayPresent) queuePresent();
    const auto beforeWait=Clock::now();
    api.Wait(*fence,serial);
    const auto waited=std::chrono::duration<double,std::milli>(Clock::now()-beforeWait).count();
    if (trace) {
        trace->waitMs+=waited;
        ++trace->submissions;
    }
    // ID3D12Fence::GetCompletedValue uses UINT64_MAX for device removal.
    // A lost device must never authorize access to a readback buffer.
    const auto completed=api.GetFenceValue(*fence);
    if (completed==UINT64_MAX) lost();
    require(completed>=serial,"GPU did not reach the completion fence");
    if (options.captureDuty && waited>=250.) {
        std::fprintf(stderr,"GPU wait %.1f ms at submission %llu\n",waited,
                     static_cast<unsigned long long>(serial));
        std::fflush(stderr);
        require(waited<1500.,"Long GPU wait during paced capture");
        std::this_thread::sleep_for(std::chrono::milliseconds(500));
    }
    if (trace) {
        auto* ticks=static_cast<const uint64_t*>(api.MapBuffer(*queryReadback,0,uint64_t(queryCount)*8));
        require(ticks!=nullptr,"Could not map GPU timestamps");
        double toMs=1000./double(hardware.timestampHz);
        trace->gpuMs+=double(ticks[queryCount-1]-ticks[0])*toMs;
        for (size_t i=0;i<labels.size();++i)
            trace->passes[labels[i]]+=double(ticks[i+1]-ticks[i])*toMs;
        api.UnmapBuffer(*queryReadback);
    }
    require(!errors.load(),"GPU validation error");
}


void Renderer::Impl::clear(Resource& r) {
    require(r.buffer && !r.constant(),"Only writable buffers can be cleared");
    transitions.buffer(r,{A::COPY_DESTINATION,S::COPY});
    transitions.emit(api,*cmd);
    api.CmdZeroBuffer(*cmd,*r.buffer,0,r.bytes);
}
void Renderer::Impl::copy(Resource& from, Resource& to) {
    require(from.isTexture()==to.isTexture() && &from!=&to,"Incompatible copy");
    if (from.isTexture()) {
        require(from.source->width==to.source->width && from.source->height==to.source->height &&
            from.source->mips==to.source->mips && from.format==to.format,"Texture copy mismatch");
        transitions.texture(from,{A::COPY_SOURCE,L::COPY_SOURCE,S::COPY});
        transitions.texture(to,{A::COPY_DESTINATION,L::COPY_DESTINATION,S::COPY});
        transitions.emit(api,*cmd);
        api.CmdCopyTexture(*cmd,*to.texture,nullptr,*from.texture,nullptr);
    } else {
        require(from.bytes==to.bytes && !to.constant(),"Buffer copy mismatch");
        transitions.buffer(from,{A::COPY_SOURCE,S::COPY});
        transitions.buffer(to,{A::COPY_DESTINATION,S::COPY});
        transitions.emit(api,*cmd);
        api.CmdCopyBuffer(*cmd,*to.buffer,0,*from.buffer,0,from.bytes);
    }
}

void Renderer::Impl::execute(size_t pi) {
    auto& pd=passes[pi];
    const auto& p=*pd.source;
    if (p.kind==Kind::Clear) return clear(resource(p.shader));
    if (p.kind==Kind::Copy) return copy(resource(p.shader),resource(p.fragment));
    const bool compute=p.kind==Kind::Compute;
    const bool indexed=p.kind==Kind::Indexed;
    auto stages=compute?S::COMPUTE_SHADER:graphics;
    for (size_t i=0;i<p.bindings.size();i++) {
        auto* r=pd.bindings[i];
        if (!r || r->constant()) continue;
        const auto& binding=p.bindings[i];
        bool store=binding.kind==B::Write;
        auto access=store?A::SHADER_RESOURCE_STORAGE:A::SHADER_RESOURCE;
        if (r->isTexture()) {
            auto layout=store?L::SHADER_RESOURCE_STORAGE:L::SHADER_RESOURCE;
            transitions.texture(*r,{access,layout,stages},binding.mip);
        } else transitions.buffer(*r,{access,stages});
    }
    if (indexed) {
        transitions.buffer(*vertices,{A::VERTEX_BUFFER,S::VERTEX_SHADER});
        transitions.buffer(*indices,{A::INDEX_BUFFER,S::INDEX_INPUT});
    }
    for (size_t i=0;i<p.colors.size();++i) {
        auto& r=resource(p.colors[i]);
        if (r.external) {
            auto& img=images[acquired];
            pd.colors[i].descriptor=img.view;
            // Include the acquire semaphore's wait stage in the first layout
            // transition. An undefined or PRESENT source layout has no accesses.
            img.state.stages=S::COLOR_ATTACHMENT;
            transitions.image(img.texture,img.state,{A::COLOR_ATTACHMENT,L::COLOR_ATTACHMENT,S::COLOR_ATTACHMENT});
        } else transitions.texture(r,{A::COLOR_ATTACHMENT,L::COLOR_ATTACHMENT,S::COLOR_ATTACHMENT},0);
    }
    if (!p.depth.empty()) transitions.texture(resource(p.depth),
        {A::DEPTH_STENCIL_ATTACHMENT,L::DEPTH_STENCIL_ATTACHMENT,S::DEPTH_STENCIL_ATTACHMENT},0);
    transitions.emit(api,*cmd);

    BindPoint bind=compute?BindPoint::COMPUTE:BindPoint::GRAPHICS;
    auto& program=*pd.compiled;
    api.CmdSetPipelineLayout(*cmd,bind,*program.layout);
    api.CmdSetPipeline(*cmd,*program.pipeline);
    for (uint32_t setIndex=0;setIndex<pd.sets.size();++setIndex)
        api.CmdSetDescriptorSet(*cmd,{setIndex,pd.sets[setIndex],bind});
    if (compute) {
        api.CmdDispatch(*cmd,{uint32_t(p.x),uint32_t(p.y),uint32_t(p.z)});
        return;
    }

    if (indexed) {
        VertexBufferDesc vertex{vertices->buffer,0,64};
        api.CmdSetVertexBuffers(*cmd,0,&vertex,1);
        api.CmdSetIndexBuffer(*cmd,*indices->buffer,0,IndexType::UINT32);
    }
    Viewport vp{0,0,float(pd.width),float(pd.height),0,1,false};
    Rect rect{0,0,Dim_t(pd.width),Dim_t(pd.height)};
    api.CmdSetViewports(*cmd,&vp,1);
    api.CmdSetScissors(*cmd,&rect,1);
    RenderingDesc rd{};
    rd.colors=pd.colors.data();
    rd.colorNum=uint32_t(pd.colors.size());
    rd.depth=pd.depth;
    api.CmdBeginRendering(*cmd,rd);
    if (indexed) {
        DrawRange draw;
        std::memcpy(&draw,static_cast<const std::byte*>(slotData(5))+size_t(p.x)*sizeof(draw),sizeof(draw));
        if (draw.indexCount && draw.instanceCount) {
            require((uint64_t(draw.firstIndex)+draw.indexCount)*4<=indices->bytes,"Index range out of bounds");
            // The shader reads firstInstance from its own Draw CB on all APIs.
            api.CmdDrawIndexed(*cmd,{draw.indexCount,draw.instanceCount,draw.firstIndex,0,0});
        }
    } else api.CmdDraw(*cmd,{uint32_t(p.x),uint32_t(p.y),0,0});
    api.CmdEndRendering(*cmd);
}

void Renderer::Impl::beginOit(const Graph::Pass& pass, const OitWork& work) {
    const auto w=uint32_t(options.width), h=uint32_t(options.height);
    const uint32_t params[]={0,0,w,h,graph->oitSlots(),work.mode,0,0};
    fill(*resource(pass.shader).buffer,params,sizeof(params));
    if (work.mode==6) clear(resource(pass.fragment));
    clear(resource(pass.depth));
}

void Renderer::Impl::copyStats(const Graph::Pass& pass) {
    auto& stats=resource(pass.depth);
    transitions.buffer(stats,{A::COPY_SOURCE,S::COPY});
    transitions.emit(api,*cmd);
    api.CmdCopyBuffer(*cmd,*statsReadback,0,*stats.buffer,0,32);
}

std::array<uint32_t,8> Renderer::Impl::readStats() {
    std::array<uint32_t,8> values;
    auto* src=api.MapBuffer(*statsReadback,0,sizeof(values));
    require(src!=nullptr,"Could not map OIT counters");
    std::memcpy(values.data(),src,sizeof(values));
    api.UnmapBuffer(*statsReadback);
    for (size_t i=3;i<values.size();i++) if (values[i])
        throw std::runtime_error("OIT assertion "+std::to_string(i)+": "+std::to_string(values[i]));
    return values;
}

bool Renderer::Impl::needsReplay(Trace& trace, OitWork& work) {
    const auto stats=readStats();
    trace.iterations=std::max(trace.iterations,++work.rounds);
    trace.maxLayers=std::max(trace.maxLayers,stats[2]);
    trace.overflowPixels=std::max(trace.overflowPixels,stats[1]);
    if (work.mode==7) {
        require(!stats[0] && uint64_t(stats[2])+kOitLayers<=work.previousDepth,
                "OIT replay did not consume a full layer batch");
    } else {
        // Exactly one allocation attempt per ray with at least two fragments.
        // Reuse the pool only after every deep ray in this page is complete.
        if (work.mode==8) require(stats[0]==work.pending,"OIT page lost pending pixels");
        const auto slots=graph->oitSlots();
        trace.oitPages=std::max(trace.oitPages,++work.pages);
        trace.multiLayerPixels=std::max(trace.multiLayerPixels,stats[0]);
        work.pending=stats[0]>slots?stats[0]-slots:0;
    }
    work.previousDepth=stats[2];
    if (stats[1]) {
        require(stats[2]>kOitLayers,"Invalid OIT overflow counter");
        work.mode=7;
    } else if (work.pending) {
        work.mode=8;
    } else return false;
    return true;
}

void Renderer::Impl::queuePresent() {
    check(flip.QueuePresent(*chain,*images[acquired].release,0),"Present");
    ++frameCounter;
}

// Permit late validation only for a single OIT region with stateless post
// passes. The two previous-frame copies are delayed until the next frame.
// In particular the film accumulator is not idempotent and stays on the
// strict path. Unknown graph extensions fail closed to the strict path.
bool Renderer::Impl::canDefer() {
    if (options.strictOit || options.samples!=1 ||
        (options.captureSource!="scene" && options.captureSource!="present")) return false;
    bool found=false, complete=false;
    for (size_t i=0;i<passes.size();++i) {
        const auto& p=*passes[i].source;
        if (p.kind==Kind::BeginOit) {
            if (found) return false;
            found=true;
            oitFirst=i;
        } else if (p.kind==Kind::EndOit) {
            if (!found || complete) return false;
            complete=true;
            oitLast=i;
        } else if (complete) {
            if (p.kind==Kind::Copy) {
                if (!((p.shader=="resolved" && p.fragment=="history") ||
                      (p.shader=="idNow" && p.fragment=="idHistory"))) return false;
                historyCopies.push_back(i);
            } else if (p.kind==Kind::Draw) {
                if (p.colors.size()!=1 || p.colors[0]!=swapName || i+1!=passes.size()) return false;
            } else if (p.kind==Kind::Compute) {
                if (p.shader!="temporalCS" && p.shader!="glareCS" && p.shader!="blurCS" &&
                    p.shader!="finishCS" && p.shader!="displayCS") return false;
                for (auto& b:p.bindings)
                    if (b.kind==B::Write && !resource(b.name).isTexture()) return false;
            } else return false;
        }
    }
    return complete;
}

// The common case submits one command buffer. The GPU records its counters,
// continues through postprocessing and writes the back buffer. The CPU only
// presents after checking that all fragments were consumed. On overflow it
// reuses the acquired image and frozen inputs, reruns just gather+resolve+post,
// and never commits the provisional image as either history or a display frame.
void Renderer::Impl::runDeferred(Trace& trace) {
    OitWork work;
    for (;;) {
        beginChunk();
        if (!work.rounds) {
            uploadFrame(0);
            if (historyAvailable) for (auto i:historyCopies) {
                execute(i);
                mark(i);
            }
        }
        for (size_t i=work.rounds?oitFirst:0;i<passes.size();++i) {
            const auto& pass=*passes[i].source;
            if (i==oitFirst) beginOit(pass,work);
            else if (i==oitLast) copyStats(*passes[oitFirst].source);
            else {
                if (i>oitLast && pass.kind==Kind::Copy) continue;
                if (chain && !work.rounds && pass.colors.size()==1 && pass.colors.front()==swapName) {
                    acquire=images[frameCounter%images.size()].acquire;
                    check(flip.AcquireNextTexture(*chain,*acquire,acquired),"Acquire swap chain texture");
                }
                execute(i);
            }
            mark(i);
        }
        if (chain) {
            auto& img=images[acquired];
            transitions.image(img.texture,img.state,{A::NONE,L::PRESENT,S::NONE});
            transitions.emit(api,*cmd);
        }
        endChunk(&trace,chain!=nullptr,true);
        if (!needsReplay(trace,work)) break;
        if (chain) {
            auto& img=images[acquired];
            // Consume the unpublished release semaphore on the next submission.
            acquire=img.release;
            std::swap(img.release,img.alternate);
        }
    }
    if (chain) queuePresent();
    historyAvailable=true;
}

void Renderer::Impl::run(Trace& trace, int sample) {
    if (deferred) return runDeferred(trace);
    beginChunk();
    uploadFrame(sample);
    size_t first=0;
    OitWork work;
    for (size_t i=0;i<passes.size();i++) {
        const auto& pass=*passes[i].source;
        if (pass.kind==Kind::BeginOit) {
            first=i;
            beginOit(pass,work);
        } else if (pass.kind==Kind::EndOit) {
            // A partial stack is never presented. Each pass consumes the
            // nearest eight surviving records, preserving ties and radiance.
            copyStats(*passes[first].source);
            mark(i);
            endChunk(&trace);
            bool again=needsReplay(trace,work);
            beginChunk();
            if (again) {
                i=first-1; // unsigned wrap also handles a graph beginning with OIT
            } else work=OitWork{};
            continue;
        } else {
            if (chain && pass.colors.size()==1 && pass.colors.front()==swapName) {
                acquire=images[frameCounter%images.size()].acquire;
                check(flip.AcquireNextTexture(*chain,*acquire,acquired),"Acquire swap chain texture");
            }
            execute(i);
        }
        mark(i);
    }
    if (chain) {
        auto& img=images[acquired];
        transitions.image(img.texture,img.state,{A::NONE,L::PRESENT,S::NONE});
        transitions.emit(api,*cmd);
    }
    endChunk(&trace,chain!=nullptr);
}

[[noreturn]] void Renderer::Impl::yieldForPressure() {
    require(options.shareGpu,"Local GPU memory budget too small for paced capture");
    require(!errors.load() && api.GetFenceValue(*fence)==serial,
            "GPU error or incomplete fence before handoff");
    check(api.QueueWaitIdle(queue),"GPU handoff");
    if (options.api=="dx12") {
        auto* dx=static_cast<ID3D12Device*>(api.GetDeviceNativeObject(device));
        require(dx && SUCCEEDED(dx->GetDeviceRemovedReason()),
                "Device lost before handoff");
    }
    throw CapturePressure{};
}

bool Renderer::Impl::awaitGap(gaps::Phase phase, Trace& trace, int sample) {
    require(options.shareGpu && options.api=="dx12","Capture gaps need shared DX12");
    auto* dx=static_cast<ID3D12Device*>(api.GetDeviceNativeObject(device));
    auto health=[&] {
        gaps::validateCompletion(serial,api.GetFenceValue(*fence),errors.load()!=0,
                                 dx && SUCCEEDED(dx->GetDeviceRemovedReason()));
    };
    unsigned polls=0;
    const auto outcome=gapGate.awaitRoom(phase,[&] {
        trace.vramAvailable=false;
        const auto room=adapterMemory.available(true);
        captureBudget.sample(trace);
        require(trace.vramAvailable,"Capture gap lost its DXGI memory reading");
        health();
        if (phase==gaps::Phase::Acquire && ++polls%(60000/gaps::pollMs)==0) {
            std::fprintf(stderr,"Waiting for capture gap, adapter free %llu MiB\n",
                         static_cast<unsigned long long>(room>>20));
            std::fflush(stderr);
        }
        const auto engines=activity.pressure();
        return gaps::Reading{room,trace.vramBytes,trace.budgetBytes,engines.ordinary,engines.codec};
    },[] {
        return std::chrono::duration_cast<std::chrono::milliseconds>(
            Clock::now().time_since_epoch()).count();
    },[](int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); });
    if (outcome.sleeps || outcome.handoff) {
        std::fprintf(stderr,"Capture gap at sample %d, %lld ms, %s\n",sample,
                     static_cast<long long>(outcome.elapsedMs),
                     outcome.handoff?"release":"ready");
        std::fflush(stderr);
    }
    if (outcome.handoff) {
        // Initialization runs outside the render retry loop.
        require(phase==gaps::Phase::Submit,"No safe capture window during setup");
        yieldForPressure();
    }
    if (outcome.elapsedMs>=1000) gapResume=Clock::now();
    return outcome.sleeps!=0;
}

Trace Renderer::Impl::render(const Input& input) {
    const auto start=Clock::now();
    Trace trace;
    if (options.profile) trace.passes.resize(passes.size());
    if (hudFeedback) {
        const float values[]={input.retry,input.muted?1.f:0.f,0.f,0.f};
        fill(*hudFeedback->buffer,values,sizeof(values));
    }
    CapturePacing pacing(options.captureDuty);
    for (int sample=0;sample<options.samples;++sample) {
        if (options.captureGaps && sample%4==0) {
            if (awaitGap(gaps::Phase::Submit,trace,sample)) pacing.restartClock();
            const auto recent=gapResume==Clock::time_point{}?-1:
                std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now()-gapResume).count();
            pacing.limit(gaps::allowedDuty(options.captureDuty,recent,activity.codecPercent()));
        } else if (options.captureDuty && sample%4==0) {
            trace.vramAvailable=false;
            captureBudget.sample(trace);
            require(trace.vramAvailable && trace.budgetBytes,
                    "Paced capture needs a current adapter memory budget");
            const auto room=options.shareGpu?adapterMemory.available():UINT64_MAX;
            if (trace.budgetBytes<trace.vramBytes+(512ull<<20) || room<(1024ull<<20)) {
                std::fprintf(stderr,"Memory pressure at sample %d, process %llu/%llu MiB",
                             sample,static_cast<unsigned long long>(trace.vramBytes>>20),
                             static_cast<unsigned long long>(trace.budgetBytes>>20));
                if (options.shareGpu) std::fprintf(stderr,", adapter free %llu MiB",
                                                   static_cast<unsigned long long>(room>>20));
                std::fprintf(stderr,"\n");
                std::fflush(stderr);
                yieldForPressure();
            }
        }
        Input in=input;
        auto offset=jitter(unsigned(sample),unsigned(options.samples));
        double phase=(sample+.5)/options.samples-.5;
        in.time=std::max(0.,input.time+phase*options.shutter/(360.*options.fps));
        if (sample>0) {in.dt=0; in.reset=false;}
        const auto beforeUpdate=Clock::now();
        updateScene(options,in,offset[0],offset[1],sample);
        trace.updateMs+=std::chrono::duration<double,std::milli>(Clock::now()-beforeUpdate).count();
        try {
            run(trace,sample);
        } catch (...) {
            if (options.captureDuty)
                std::fprintf(stderr,"Stopped at sample %d, completed wait %.2f ms\n",sample,trace.waitMs);
            throw;
        }
        pacing.checkpoint(sample+1,options.samples,trace.gpuMs);
    }
    trace.wallMs=std::chrono::duration<double,std::milli>(Clock::now()-start).count();
    return trace;
}

void Renderer::Impl::capture(std::FILE* file) {
    require(captureReadback && file,"Capture was not configured");
    if (options.captureGaps) {
        Trace memory{};
        awaitGap(gaps::Phase::Submit,memory,options.samples);
    }
    beginChunk(false);
    transitions.texture(*output,{A::COPY_SOURCE,L::COPY_SOURCE,S::COPY},0);
    transitions.emit(api,*cmd);
    TextureRegionDesc region{};
    region.width=Dim_t(options.width); region.height=Dim_t(options.height); region.depth=1;
    api.CmdReadbackTextureToBuffer(*cmd,*captureReadback,captureLayout,*output->texture,region);
    endChunk(nullptr);
    auto* src=static_cast<const std::byte*>(api.MapBuffer(*captureReadback,0,captureLayout.slicePitch));
    require(src!=nullptr,"Could not map captured frame");
    const auto line=size_t(options.width)*8;
    bool okay=true;
    if (line==captureLayout.rowPitch)
        okay=std::fwrite(src,1,line*options.height,file)==line*options.height;
    else {
        for (int y=0;y<options.height && okay;++y)
            okay=std::fwrite(src+size_t(y)*captureLayout.rowPitch,1,line,file)==line;
    }
    api.UnmapBuffer(*captureReadback);
    require(okay,"Capture write failed or output pipe closed");
}

Renderer::Renderer(const Options& options, void* window):impl(std::make_unique<Impl>(options)) {impl->initialize(window);}
Renderer::~Renderer()=default;
const DeviceInfo& Renderer::info() const {return impl->hardware;}
const std::vector<std::string>& Renderer::passNames() const {return impl->names;}
bool Renderer::hdrActive() const {return impl->options.hdr;}
bool Renderer::deferredOit() const {return impl->deferred;}
Trace Renderer::render(const Input& input) {return impl->render(input);}
void Renderer::capture(std::FILE* file) {impl->capture(file);}
uint32_t Renderer::validationErrors() const {return impl->errors.load();}

} // namespace player
