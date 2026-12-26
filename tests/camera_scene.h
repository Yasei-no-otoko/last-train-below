// SPDX-License-Identifier: MIT
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>
#include <vector>
#include "../core/scene.h"

namespace train::camera_test {

// CPU position equivalents of the opaque deformations in ocean.wgsl
// and station.wgsl.
// Bound the whole animation before constructing the tree. Evaluate only
// vertices in leaves touched by this frame's lens and sightlines.
inline V3 displacement(const Vertex& v,float t,bool extent,float cue=-1.f) {
    const int k=int(v.aux.x);
    if(k==5){
        const float r=v.uv.y;
        if(extent)return {0,r,r+.0028f};
        if(v.aux.z!=2)return {0,v.aux.z==1?-r:r,0};
        constexpr float stops[]={.49126f,.74177f,.93571f,1.14619f,1.41093f};
        const int group=int(v.aux.y)*5/13;
        const float delay=.049f*group;
        const float phase=cue<0?0:saturate((t-cue-delay)/(stops[group]-delay))*(6+2*group);
        const float p=min(1,fract(phase)*1.10f),a=PI*p*(.26f+.74f*p);
        return {0,cos(a)*r,sin(a)*r+.0028f};
    }
    const float s=v.uv.y,tip=s*s*v.aux.z;
    if(k==28){
        float a=v.aux.y+dot(v.p,{2.6f,3.41f,4.12f});
        return (extent?V3{.155f,.031f,.094f}:
            V3{.155f*sin(a+t*1.23f),.031f*cos(t+a),.094f*sin(t*1.63f+a)})*tip;
    }
    if(k==36){
        float a=.63f*t+v.aux.y+dot(v.p,{1.1f,.95f,1.7f});
        return (extent?V3{.31f,.068f,.147f}:
            V3{.31f*sin(a),-.068f*cos(a),.147f*cos(a*.77f)})*tip;
    }
    if((k<22 || k>24)&&k!=34)return {};
    float h=max(0.f,v.p.y-v.aux.w);
    float g=smoothstep(0,4.4f,h)*(.26f+.022f*min(h,20.f));
    float bend=k==23||k==34?tip:0;
    if(extent)return V3{1.09f,.093f,.54f}*g+V3{.118f,.121f,.081f}*abs(bend);
    float a=dot(v.p,{.126f,-.258f,.204f})+.556f*t;
    float b=dot(v.p,{-.231f,-.421f,.17f})+.307f*t;
    V3 q=V3{.81f*sin(a)+.28f*cos(b),.093f*cos(a),.40f*cos(a)+.14f*sin(b)}*g;
    if(bend!=0){
        float ripple=v.aux.y-.91f*t+6.47f*s+.67f*sin(a);
        float flap=1.78f*t+v.aux.y*2.23f-9.4f*s+v.uv.x*.36f;
        q+=V3{.118f*sin(ripple),.085f*cos(ripple)+.036f*sin(flap),.081f*cos(flap)}*bend;
    }
    q.y*=1-.88f*smoothstep(18.05f,19.51f,v.p.y);
    return q;
}

inline float coord(V3 p,int axis){return axis==0?p.x:axis==1?p.y:p.z;}
inline float squared(V3 p){return dot(p,p);}
inline float edgeDistance2(V3 p,V3 a,V3 b){
    const V3 v=b-a;
    return squared((p-a)-v*saturate(dot(p-a,v)/max(1.e-30f,squared(v))));
}
inline float triangleDistance2(V3 p,V3 a,V3 b,V3 c) {
    V3 n=cross(b-a,c-a);
    float d=dot(p-a,n);
    if(squared(n)>1.e-24f&&dot(cross(b-a,p-a),n)>=0&&
       dot(cross(c-b,p-b),n)>=0&&dot(cross(a-c,p-c),n)>=0)return d*d/squared(n);
    return min(edgeDistance2(p,a,b),min(edgeDistance2(p,b,c),edgeDistance2(p,c,a)));
}
inline float fraction(V3 origin,V3 d,V3 a,V3 b,V3 c) {
    V3 e=b-a,h=c-a,p=cross(d,h),r=origin-a;
    float det=dot(e,p);
    if(abs(det)<1.e-11f)return 2.f;
    float u=dot(r,p)/det;
    if(u<0||u>1)return 2.f;
    V3 q=cross(r,e);
    float v=dot(d,q)/det;
    if(v<0||u+v>1)return 2.f;
    float hit=dot(h,q)/det;
    return hit>=0?hit:2.f;
}

struct Bounds {
    V3 lo{1.e4f,1.e4f,1.e4f},hi{-1.e4f,-1.e4f,-1.e4f};
    void include(V3 p){
        lo={min(lo.x,p.x),min(lo.y,p.y),min(lo.z,p.z)};
        hi={max(hi.x,p.x),max(hi.y,p.y),max(hi.z,p.z)};
    }
    float distance2(V3 p)const {
        return squared(p-V3{clamp(p.x,lo.x,hi.x),clamp(p.y,lo.y,hi.y),clamp(p.z,lo.z,hi.z)});
    }
    bool intersects(V3 p,V3 d,float limit)const {
        float start=0;
        for(int j=0;j<3;++j) {
            float m=coord(p,j),r=coord(d,j),l=coord(lo,j),h=coord(hi,j);
            if(abs(r)<1.e-9f){if(m<l||m>h)return false;continue;}
            float a=(l-m)/r,b=(h-m)/r;
            start=max(start,min(a,b));limit=min(limit,max(a,b));
            if(start>limit)return false;
        }
        return true;
    }
};

struct Hit {float metres;int material=0;};
class Scene {
    struct Node {Bounds box;int first,stop,next;};
    struct Face {Bounds box;u32 index;};
    struct Cache {int stamp=0;V3 position{};};
    std::vector<Node> nodes;
    std::vector<Face> faces;
    std::vector<Cache> pose;
    float time=0,cue=-1;
    int stamp=0;
    int tracks=0;
    V3 previousRailEye{};
    float previousRailDistance=100;
    void build(int first,int stop) {
        Bounds box;
        for(int i=first;i<stop;++i){box.include(faces[i].box.lo);box.include(faces[i].box.hi);}
        auto root=nodes.size();
        bool leaf=stop-first<=10;
        nodes.push_back({box,first,leaf?stop:first,0});
        if(!leaf) {
            V3 spread=box.hi-box.lo;
            int axis=spread.x>spread.y?0:1;
            if(spread.z>coord(spread,axis))axis=2;
            int mid=(first+stop)/2;
            std::nth_element(faces.begin()+first,faces.begin()+mid,faces.begin()+stop,
                [axis](const Face& a,const Face& b) {
                    return coord(a.box.lo+a.box.hi,axis)<coord(b.box.lo+b.box.hi,axis);
                });
            build(first,mid);build(mid,stop);
        }
        nodes[root].next=int(nodes.size());
    }
    V3 vertex(u32 j) {
        auto& entry=pose[j];
        if(entry.stamp!=stamp) {
            const Vertex& v=allVerts[j];
            entry.position=v.p+displacement(v,time,false,cue);
            entry.stamp=stamp;
        }
        return entry.position;
    }
    template<bool ray> Hit query(V3 origin,V3 d,float limit,int root=0) {
        float best=ray?1.f:limit*limit;
        int material=0;
        auto overlaps=[&](const Bounds& b){
            if constexpr(ray)return b.intersects(origin,d,best);
            else return b.distance2(origin)<best;
        };
        for(int j=root;j<nodes[root].next;) {
            const Node& n=nodes[j];
            if(!overlaps(n.box)){j=n.next;continue;}
            ++j;
            for(int i=n.first;i<n.stop;++i) {
                if(!overlaps(faces[i].box))continue;
                const u32* v=allIndices+faces[i].index;
                V3 a=vertex(v[0]),b=vertex(v[1]),c=vertex(v[2]);
                float test=ray?fraction(origin,d,a,b,c):triangleDistance2(origin,a,b,c);
                if(test<best){best=test;material=int(allVerts[v[0]].aux.x);}
            }
        }
        return {ray?best*length(d):sqrt(best),material};
    }
public:
    Bounds board;
    std::array<Bounds,13> cards{};
    Scene() {
        init();
        if(mesh.overflow)throw std::runtime_error("Scene exceeded a mesh buffer");
        pose.resize(mesh.nv);
        std::vector<Bounds> swept(mesh.nv);
        std::vector<Face> heads;
        for(int group=0;group<2;++group){
            auto batch=sections[group];
            for(u32 i=batch.firstIndex;i<batch.firstIndex+batch.indexCount;i+=3){
                Face face{{},i};
                for(int j=0;j<3;++j) {
                    u32 id=allIndices[i+j];
                    auto& b=swept[id];
                    if(b.lo.x>b.hi.x){
                        const auto& v=allVerts[id];
                        V3 extent=displacement(v,0,true)+V3{.0001f,.0001f,.0001f};
                        b.include(v.p-extent);b.include(v.p+extent);
                        if(v.aux.x==3&&v.n.z>.99f&&v.uv.y<.65f)board.include(v.p);
                        if(v.aux.x==5&&v.n.z>.99f)cards.at(u32(v.aux.y)).include(v.p);
                    }
                    face.box.include(b.lo);face.box.include(b.hi);
                }
                faces.push_back(face);
                // The running rails have a dedicated finish. Exclude the
                // submerged trim and the bolts on the overhead board.
                const auto& first=allVerts[allIndices[i]];
                if(group==0&&first.aux.z==platform::rail.metal&&
                   face.box.lo.y>0&&face.box.hi.y<.2f)heads.push_back(face);
            }
        }
        if(board.hi.x-board.lo.x<4.f||board.hi.y-board.lo.y<1.f||faces.empty())
            throw std::runtime_error("Station plate or scene geometry missing");
        if(heads.empty())throw std::runtime_error("Running rails missing");
        for(auto cell:cards)if(cell.hi.x-cell.lo.x<.20f)
            throw std::runtime_error("Split-flap cell missing");
        const int end=int(faces.size());
        build(0,end);
        tracks=int(nodes.size());
        faces.insert(faces.end(),heads.begin(),heads.end());
        build(end,int(faces.size()));
    }
    void begin(float t,float start=-1){time=t;cue=start;++stamp;}
    Hit nearest(V3 p,float maxDistance){return query<false>(p,{},maxDistance);}
    float railClearance(V3 p){
        // The rails are static. Triangle inequality supplies a tight upper
        // bound even when replay jumps between two disconnected paths.
        float radius=previousRailDistance+length(p-previousRailEye)+.001f;
        previousRailEye=p;
        auto hit=query<false>(p,{},radius,tracks);
        if(!hit.material)throw std::runtime_error("Rail search lost its upper bound");
        previousRailDistance=hit.metres;
        return hit.metres;
    }
    Hit trace(V3 p,V3 end){return query<true>(p,end-p,0);}
};
} // namespace train::camera_test
