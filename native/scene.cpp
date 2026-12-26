// SPDX-License-Identifier: MIT
#include "runtime.hpp"
#include "film_samples.hpp"
#include "beam.hpp"

#include <cstring>
#include <numeric>
#include <stdexcept>

// This unit intentionally does not include windows.h, NRI or the audio API.
#include "core/scene.h"
#include "core/graph.hpp"

namespace player {
void initScene() {
    train::init();
}
void updateScene(const Options& opt, const Input& in, float jx, float jy, int sampleIndex) {
    int flags=(in.holding?1:0) | (in.film?2:0) | (in.reset?4:0) | (opt.hdr?8:0)
             | (opt.light?16:0) | (in.paused?32:0) | (opt.offline()?64:0) | in.controls;
    train::update(float(in.time),float(in.dt),flags,in.mouseX,in.mouseY,opt.width,opt.height,jx,jy);
    if (in.film && opt.samples > 1 && sampleIndex < 2*(opt.samples/2)) {
        using namespace train;
        Frame& f=uniforms;
        // Sample opposing points of equal-area annuli. A permutation of
        // the radii decorrelates pupil position from shutter time.
        const float t=f.eye.w;
        const float r=static_cast<float>(sampleIndex/2);
        const float side=(sampleIndex&1)?-1.f:1.f;
        const float angle=r*2.39996322973f;
        const int count=opt.samples/2;
        int stride=1+int(.41421356f*count);
        while (std::gcd(stride,count)!=1) ++stride;
        const int ring=(sampleIndex/2*stride)%count;
        const float radius=train::sqrt((float(ring)+.5f)/float(count));
        const float signShot=smoothstep(7.f,10.f,t)*(1.f-smoothstep(14.6f,18.f,t));
        const float closeUp=smoothstep(19.f,24.f,t)*(1.f-smoothstep(27.f,30.8f,t));
        const float pair=smoothstep(31.f,33.55f,t)*(1.f-smoothstep(35.f,38.8f,t));
        const float aperture=.011f+.013f*signShot+.024f*closeUp+.021f*pair;
        film_samples::Sample s{};
        const bool fitted=film_samples::lookup(unsigned(sampleIndex),unsigned(opt.samples),s);
        const float x=aperture*(fitted?s.pupilX:side*radius*train::cos(angle));
        const float y=aperture*(fitted?s.pupilY:side*radius*train::sin(angle));
        const float focus=max(.15f,f.misc.x);
        // Convert inverse depth error to the radius of the defocus disc in
        // pixels. The live HUD owns this lane outside the film capture.
        f.extra.y=.5f*f.lens.y*aperture/f.right.w;
        // Shift the origin on the pupil and shear the off-axis frustum
        // through the original focus plane. The AO inverse follows f.lens.
        f.eye.x+=f.right.x*x+f.up.x*y;
        f.eye.y+=f.right.y*x+f.up.y*y;
        f.eye.z+=f.right.z*x+f.up.z*y;
        f.lens.z+=.5f*f.lens.y*x/(focus*f.right.w);
        f.lens.w-=.5f*f.lens.y*y/(focus*f.right.w);
    }
    if (in.film && opt.samples>1 && !opt.capture.empty())
        sampleBeam(train::uniforms,unsigned(sampleIndex),unsigned(opt.samples),opt.light);
    // Recreating a swapchain discards temporal storage but keeps the story clock.
    if (in.discardHistory) train::uniforms.extra.w=0.f;
}
void sceneGraph(train::Graph& graph) {train::setup(graph);}
const void* slotData(int slot) {return train::data(slot);}
size_t slotSize(int slot) {
    const auto size=train::size_bytes(slot);
    if (size<=0) throw std::runtime_error("Invalid scene buffer " + std::to_string(slot));
    return size_t(size);
}
SoundState soundState() {
    static_assert(sizeof(train::Frame)==256);
    SoundState state;
    const auto& frame=train::uniforms;
    state={frame.time.x, frame.time.y, frame.time.z, frame.extra.x, frame.light.w};
    return state;
}
} // namespace player
