// SPDX-License-Identifier: MIT
#pragma once
#include "camera_scene.h"
#include <array>
#include <bit>
#include <cstdio>

namespace train::camera_test {
// Keep these checks active under -DNDEBUG and report the exact replay input.
struct Sample {
    float t,x,y;
    V3 eye;
    const char* stage;
};
inline void print(const Sample& s){
    std::printf(" %s t=%.4f input=(%+.3f,%+.3f) eye=(%.3f,%.3f,%.3f)",
                s.stage,s.t,s.x,s.y,s.eye.x,s.eye.y,s.eye.z);
}
inline int errors=0;
inline void require(bool good,const char* message,Sample at={}){
    if(good)return;
    if(++errors<=12){
        std::printf("FAIL %s",message);
        if(at.stage)print(at);
        std::puts("");
    }
}
struct Metric {
    float minimum=1.e6f;
    Sample at{};
    int count=0,kind=0;
    void record(float value,float limit,Sample sample,int material=0){
        require(std::isfinite(value),"invalid spatial measurement",sample);
        if(value<limit)++count;
        if(value<minimum){minimum=value;at=sample;kind=material;}
    }
    void show(const char* name)const{
        if(!at.stage)return;
        std::printf("  %-23s %.5f",name,minimum);
        print(at);
        if(kind)std::printf(" material=%d",kind);
        std::printf(" violations=%d\n",count);
        if(count)++errors;
    }
};

inline V2 project(const Frame& f,V3 world){
    V3 d=world-xyz(f.eye);
    float z=dot(d,xyz(f.forward));
    if(z<=.045f)return {100,100};
    return {dot(d,xyz(f.right))/(z*f.right.w*f.up.w),dot(d,xyz(f.up))/(z*f.right.w)};
}
inline float border(const Frame& f,V3 point){
    V2 xy=project(f,point);
    return 1-max(abs(xy.x),abs(xy.y));
}
inline bool equal(V4 a,V4 b){return a.x==b.x&&a.y==b.y&&a.z==b.z&&a.w==b.w;}
inline bool coherent(const Frame& f){
    for(float value:std::bit_cast<std::array<float,64>>(f))if(!std::isfinite(value))return false;
    V3 x=xyz(f.right),y=xyz(f.up),z=xyz(f.forward);
    return abs(length(x)-1)<.00005f&&abs(length(y)-1)<.00005f&&abs(length(z)-1)<.00005f&&
           abs(dot(x,z))<.00005f&&length(cross(z,x)+y)<.00005f&&
           f.right.w>.19f&&f.right.w<.62f&&abs(f.up.w-16.f/9)<.0001f&&
           f.misc.x>1&&f.misc.x<48&&length(xyz(f.eye))<90&&
           f.time.x>=0&&f.time.x<=1&&f.time.y>=0&&f.time.y<=1&&
           f.extra.y>=0&&f.extra.y<=1&&f.misc.y>=0&&f.misc.y<=1;
}
inline bool history(const Frame& frame,const Frame& last){
    return equal(frame.prevRight,last.right)&&equal(frame.prevUp,last.up)&&
           equal(frame.prevForward,last.forward)&&equal(frame.prevEye,last.eye)&&
           equal(frame.prevLens,last.lens)&&equal(frame.prevTime,last.time);
}

// Reconstruct the animated tip of the first skin vertex including its
// small lateral head beat. See fish_mesh.h and fish.wgsl.
inline V3 snout(const FishInstance& p){
    const V3 d=xyz(p.dir),side=normalize({-d.z,0,d.x}),up=cross(side,d);
    float a=cos(p.dir.w),b=sin(p.dir.w);
    float h=int(p.anim.w+.001f)==sardine::Saffron?1.28f:1.17f;
    float beat=.0057f*p.anim.y*sin(p.anim.x);
    return xyz(p.pos)+(d*.5f+(up*a+side*b)*(.011f*h)+(side*a-up*b)*beat)*p.pos.w;
}

struct Composition {
    int frames=0,boardFrames=0,subjects=0,sightlines=0;
    Metric lens,rail,centre,plate,subject,blocked,school;
    void aim(Scene& scene,Sample q,const Frame& f,V3 p,Metric& margin,float marginLimit){
        margin.record(border(f,p),marginLimit,q);
        ++sightlines;
        auto hit=scene.trace(q.eye,p);
        if(hit.material)blocked.record(hit.metres,1.e6f,q,hit.material);
    }
    void frame(Scene& scene,Sample q,const Frame& f,bool readSign,int fishMask,bool movie){
        ++frames;
        require(coherent(f),"invalid camera basis, focus or control state",q);
        scene.begin(q.t,f.light.w);
        auto h=scene.nearest(q.eye,.4f);
        lens.record(h.metres,.10f,q,h.material);
        rail.record(scene.railClearance(q.eye),.25f,q);
        auto a=scene.trace(q.eye,q.eye+xyz(f.forward)*1.6f);
        centre.record(a.metres,.45f,q,a.material);
        // Abrupt input changes can jump across a thin leaf between samples.
        if(f.extra.w>0){
            Hit swept=scene.trace(xyz(f.prevEye),q.eye);
            if(swept.material)blocked.record(swept.metres,1.e6f,q,swept.material);
        }
        if(readSign){
            ++boardFrames;
            const auto& b=scene.board;
            for(int i=0;i<3;++i)for(int j=0;j<3;++j) {
                V3 p{mix(b.lo.x,b.hi.x,.5f*i),mix(b.lo.y,b.hi.y,.5f*j),b.hi.z+.001f};
                aim(scene,q,f,p,plate,.01f);
            }
            // Aim 1 mm behind the fixed top and bottom panels. The first
            // intersection must be a card, even mid-turn.
            for(const auto& cell:scene.cards)for(float y:{-.09f,.09f}){
                const V3 p=(cell.lo+cell.hi)*.5f+V3{0,y,-.001f};
                plate.record(border(f,p),.01f,q);
                ++sightlines;
                require(scene.trace(q.eye,p).material==5,"split-flap cell hidden",q);
            }
        }
        V4 t=f.time;
        V3 anchor=(scene.board.hi+scene.board.lo)*.5f+V3{0,0,.001f};
        float readable=border(f,anchor);
        for(int k=0;k<2;++k){
            sardine::juvenile(k,q.t,t.w,t.x,t.y,t.z);
            V4 p=sardine::poses[k].pos;
            float edge=border(f,xyz(p));
            if(edge>readable){readable=edge;anchor=xyz(p);}
            if((fishMask&(1<<k))==0)continue;
            ++subjects;
            V3 dx=xyz(f.right)*(.27f*p.w),dy=xyz(f.up)*(.13f*p.w);
            for(V3 delta:{V3{},dx,-dx,dy,-dy})aim(scene,q,f,xyz(p)+delta,subject,.005f);
        }
        require(readable>=0,"neither fish nor board centre on screen",q);
        if(!readSign&&fishMask==0){
            // During pans the intended subject changes. At least the
            // more central subject must have a clear centre line.
            ++sightlines;
            Hit hit=scene.trace(q.eye,anchor);
            if(hit.material)blocked.record(hit.metres,1.e6f,q,hit.material);
        }
        if(movie){
            // The school follows the rails. Conservatively enclose a fish's
            // pose, including its bent tail, in a sphere about the instance.
            sardine::school(q.t,t.w,t.x,t.z);
            float separation=1.e6f;
            for(const auto& p:sardine::poses){
                if(!(p.anim.y>=0&&p.anim.y<=1.32f&&p.pos.w>0&&length(xyz(p.pos))<250))
                    throw std::runtime_error("Invalid pose or unsupported fish amplitude");
                separation=min(separation,length(xyz(p.pos)-q.eye)-.72f*p.pos.w);
            }
            school.record(separation,.10f,q);
        }
    }
    void report(const char* title)const{
        std::printf("%s  %d poses, %d board views, %d juvenile views, %d rays\n",
                    title,frames,boardFrames,subjects,sightlines);
        lens.show("lens (m, cap 0.4)");
        rail.show("rail head (m)");
        centre.show("forward (m, cap 1.6)");
        school.show("school lower bound (m)");
        plate.show("board border (NDC)");
        subject.show("juvenile border (NDC)");
        blocked.show("obstructed ray (m)");
    }
};
} // namespace train::camera_test
