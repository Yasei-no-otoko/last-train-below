// SPDX-License-Identifier: MIT
#pragma once
#include "core/story.h"
#include "film_samples.hpp"
#include <numeric>

namespace player {
// Film only. Each exposure sample uses one light ray, one shadow-map
// subtexel offset and a stratum in every fog interval.
inline void sampleBeam(train::Frame& f, unsigned i, unsigned n, bool light) {
    using namespace train;
    struct Order { unsigned sunA, sunB, cellA, cellB, fogA, fogB; };
    // Odd strides modulo powers of two visit every row once. Choose the
    // orders separately to limit coupling with sensor, pupil and shutter.
    Order order{};
    switch (n) {
    case 32:  order={ 3, 2,11, 17,11, 5}; break;
    case 64:  order={13,29,21, 17,25,33}; break;
    case 128: order={41,66,19, 12,49,54}; break;
    case 256: order={ 1, 2,59,232,81,64}; break;
    case 512: order={1,267,73,41,21,128}; break;
    case 1024: order={149,163,95,151,287,414}; break;
    default:
        order.fogA=1u+unsigned(float(n)*.41421356f);
        while (std::gcd(order.fogA,n)!=1u) ++order.fogA;
    }
    film_samples::Sample sun{}, cell{};
    if (order.sunA) {
        film_samples::lookup((i*order.sunA+order.sunB)%n,n,sun);
        film_samples::lookup((i*order.cellA+order.cellB)%n,n,cell);
    } else if (i<2u*(n/2u)) {
        // Fallback for other budgets. Opposing pairs cancel the angular
        // centroid. An odd final sample remains on axis.
        const float pair=float(i/2u);
        const float sign=(i&1u)?-1.f:1.f;
        const float radius=sign*train::sqrt((pair+.5f)/float(n/2u));
        const float angle=.77f+pair*1.19998161f;
        sun.pupilX=radius*train::cos(angle);
        sun.pupilY=radius*train::sin(angle);
        cell.sensorX=(fract((pair+.5f)*.7548776662f)-.5f)*sign;
        cell.sensorY=(fract((pair+.5f)*.5698402910f)-.5f)*sign;
    }
    // Restore the air-side beam axis and map a unit disk uniformly in
    // solid angle over a spherical cap. Refract through flat water.
    constexpr float index=1.335f, radius=.004652f;
    const float x=f.light.x*index,z=f.light.z*index;
    const float scale=min(1.f,.985f/train::sqrt(max(1.e-6f,x*x+z*z)));
    const V3 axis{x*scale,train::sqrt(1.f-(x*x+z*z)*scale*scale),z*scale};
    const V3 pole=axis.y<.999f?V3{0,1,0}:V3{0,0,1};
    const V3 t=normalize(cross(axis,pole)), b=cross(axis,t);
    const float chord=2.f*train::sin(.5f*radius);
    const V3 delta=(t*sun.pupilX+b*sun.pupilY)*chord;
    const float d2=dot(delta,delta);
    const V3 ray=axis*(1.f-.5f*d2)+delta*train::sqrt(1.f-.25f*d2);
    const float sx=ray.x/index,sz=ray.z/index;
    f.light={sx,train::sqrt(max(.0f,1.f-sx*sx-sz*sz)),sz,f.light.w};
    // Film capture has no live inputs. Negative misc.w marks this layout.
    // The texel pitch in clip space matches the offline map in core/graph.hpp.
    const float texel=2.f/(light?1536.f:4096.f);
    const float u=(float((i*order.fogA+order.fogB)%n)+.5f)/float(n);
    f.misc={f.misc.x,cell.sensorX*texel,cell.sensorY*texel,-u};
}
} // namespace player
