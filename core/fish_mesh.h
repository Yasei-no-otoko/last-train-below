#pragma once
#include "mesh.h"

// Local +X points to the nose, +Y to the dorsal fin. A whole fish, including
// the fork of the tail, is one unit long. Its axis is shared by every LOD.
namespace train::sardine {
enum Part { Skin=10, Fin=11, Eye=12, Gill=13, Jaw=14 };

// Distances from the snout, with separate dorsal/ventral profiles. The small
// rise of the lower jaw and narrow caudal peduncle matter even in silhouette.
struct Section { float u, top, bottom, breadth; };
inline constexpr Section profile[] = {
    {0, .011f, .011f, 0}, {.021f,.029f,-.010f,.019f},
    {.055f,.047f,-.029f,.033f}, {.112f,.068f,-.054f,.046f},
    {.182f,.085f,-.082f,.055f}, {.292f,.099f,-.105f,.062f},
    {.383f,.102f,-.102f,.060f}, {.467f,.094f,-.086f,.054f},
    {.574f,.072f,-.062f,.041f}, {.671f,.044f,-.039f,.027f},
    {.743f,.022f,-.021f,.016f}, {.786f,.016f,-.017f,.011f},
    {.819f,.018f,-.018f,.008f}, {.851f,0,0,0}
};
inline V3 widths(Section s){return {s.top,s.bottom,s.breadth};}
inline V3 section(float u){
    constexpr int last=int(sizeof(profile)/sizeof(Section))-1;
    int j=1;
    while(j<last && profile[j].u<u)++j;
    const Section a=profile[j>1?j-2:0],b=profile[j-1],c=profile[j],d=profile[j<last?j+1:j];
    const float w=c.u-b.u, t=saturate((u-b.u)/w);
    V3 m0=(widths(c)-widths(a))*(w/(c.u-a.u)), m1=(widths(d)-widths(b))*(w/(d.u-b.u));
    return mix(widths(b),widths(c),t*t*(3-2*t))+(m0*(1-t)-m1*t)*(t*(1-t));
}
inline V3 body_point(float u,float c,float s){
    V3 h=section(u);
    return {.5f-u,mix(h.y,h.x,.5f+.5f*c),s*h.z};
}
inline V3 body_normal(float u,float c,float s){
    V3 h=section(u);
    return normalize(cross(body_point(u+.0007f,c,s)-body_point(u-.0007f,c,s),
                           V3{0,-.5f*(h.x-h.y)*s,h.z*c}));
}
inline u32 node(Mesh& m,V3 p,V3 n,V2 uv,int part,float opacity=1){
    return m.vert({p,n,uv,{1,1,1,opacity},{float(part),0,0,0}});
}
inline void body(Mesh& m,int lod){
    constexpr int rings[]={52,15,6,3}, segments[]={32,12,6,4};
    constexpr float medium[]={.060f,.183f,.352f,.556f,.682f,.785f}, far[]={.165f,.410f,.718f};
    const int nr=rings[lod], ns=segments[lod];
    u32 nose=node(m,{.5f,.011f,0},{1,0,0},{0,.011f},Skin);
    u32 first=0, prev=0;
    for(int i=0;i<nr;++i){
        float u=lod==3?far[i]:lod==2?medium[i]:.851f*float(i+1)/float(nr+1);
        for(int j=0;j<ns;++j){
            float theta=TAU*float(j)/float(ns), c=cos(theta),s=sin(theta);
            V3 p=body_point(u,c,s);
            u32 v=node(m,p,body_normal(u,c,s),{u,p.y},Skin);
            if(!j)first=v;
        }
        for(int j=0;j<ns;++j){
            int k=(j+1)%ns;
            if(!i)m.tri(nose,first+j,first+k);
            else m.quad(prev+j,first+j,first+k,prev+k);
        }
        prev=first;
    }
    u32 tail=node(m,{-.351f,0,0},{-1,0,0},{.851f,0},Skin);
    for(int j=0;j<ns;++j)m.tri(prev+j,tail,prev+(j+1)%ns);
}

// A convex cornea with a circular UV chart. The cap sinks slightly into
// the cheek at the rim so the eyelid stays attached during tail beats.
inline void eyes(Mesh& m,int lod){
    const int rings=lod==0?8:1, n=lod==0?36:10;
    for(int side=-1;side<=1;side+=2){
        const float k=float(side);
        V3 center={.385f,.021f,k*.037f};
        u32 pole=node(m,center+V3{0,0,(lod==0?.026f:.023f)*k},{0,0,k},{0,0},Eye);
        u32 prev=0;
        for(int i=1;i<=rings;++i){
            float a=float(i)/float(rings)*1.27f,r=sin(a),z=cos(a);
            u32 base=0;
            for(int j=0;j<n;++j){
                float b=TAU*float(j)/float(n), x=r*cos(b), y=r*sin(b);
                V3 d=normalize(V3{x-.13f*z,y,k*z});
                V3 cap=lod==0?V3{x*.031f,y*.027f,(z*.026f-x*.004f)*k}
                              :V3{x*.026f,y*.023f,(z*.023f-x*.004f)*k};
                u32 v=node(m,center+cap,d,{x,y},Eye);
                if(!j)base=v;
            }
            for(int j=0;j<n;++j){
                int a0=side>0?j:(j+1)%n, b0=side>0?(j+1)%n:j;
                if(i==1)m.tri(pole,base+a0,base+b0);
                else m.quad(prev+a0,base+a0,base+b0,prev+b0);
            }
            prev=base;
        }
    }
}

// Small anatomical ridges follow the actual hull rather than a tangent plane.
inline void ridges(Mesh& m){
    for(int side=-1;side<=1;side+=2){
        for(int feature=0;feature<3;++feature){
            u32 prev=0;
            for(int i=0;i<=22;++i){
                float t=float(i)/22, arc=4*t*(1-t);
                float u=feature==2?.012f+.106f*t:.172f+.026f*t+.033f*arc-.014f*float(feature);
                float y=feature==2?.005f-.023f*t-.005f*arc:.055f-.120f*t;
                u32 base=0;
                for(int edge=0;edge<2;++edge){
                    float w=(float(edge)-.5f)*(.0008f+.0038f*arc);
                    float x=u+(feature==2?0:w);
                    V3 h=section(x);
                    float c=clamp((2*(y+(feature==2?w:0))-h.x-h.y)/(h.x-h.y),-.97f,.97f);
                    float s=float(side)*sqrt(1-c*c);
                    V3 n=body_normal(x,c,s);
                    u32 v=node(m,body_point(x,c,s)+n*(.0012f+.00055f*arc),n,
                               {t,float(edge)+float(feature==1?2:0)},feature==2?Jaw:Gill);
                    if(!edge)base=v;
                }
                if(i)m.quad(prev,base,base+1,prev+1);
                prev=base;
            }
        }
    }
}
struct Fan {
    V3 root0,root1,tip0,tip1;
    V3 curve; // bowed trailing edge
};
inline V3 ray_point(Fan f,float v,float r){
    V3 p=mix(mix(f.root0,f.root1,v),mix(f.tip0,f.tip1,v)+f.curve*(4*v*(1-v)),r);
    p.z+=.010f*4*r*(1-r)*(v-.4f);
    return p;
}
inline void fan(Mesh& m,Fan f,int lod){
    // Four samples per fin ray for the vertex-lit transparent pass.
    const int angular=lod==0?36:(lod==1?3:1), radial=lod==0?6:(lod==1?2:1);
    u32 prev=0;
    for(int i=0;i<=angular;++i){
        float v=float(i)/float(angular);
        u32 base=0;
        for(int j=0;j<=radial;++j){
            float r=float(j)/float(radial);
            V3 p=ray_point(f,v,r);
            if(lod==0){
                float ridge=cos(9*TAU*v);
                float ripple=.012f*r*r*(1-ridge);
                p=mix(p,ray_point(f,v,0),ripple);
                p.z+=.0015f*ridge*sin(PI*r)*sin(PI*v);
            }
            V3 n=normalize(cross(ray_point(f,v+.001f,r)-p,ray_point(f,v,r+.001f)-p));
            u32 id=node(m,p,n,{v,r},Fin,lod<2?.72f:1.f);
            if(!j)base=id;
        }
        if(i)for(int j=0;j<radial;++j)m.quad(prev+j,base+j,base+j+1,prev+j+1);
        prev=base;
    }
}
inline void fins(Mesh& m,int lod){
    for(int side=-1;side<=1;side+=2){
        float d=float(side);
        // Each lobe terminates independently, leaving a real fork.
        fan(m,{{-.300f,.016f*d,0},{-.330f,0,0},
               {-.500f,.116f*d,0},{-.398f,0,0},{.014f,-.003f*d,0}},lod);
        if(lod<2){
            fan(m,{{.284f,-.012f,.055f*d},{.265f,-.040f,.054f*d},
                   {.082f,-.064f,.119f*d},{.164f,-.085f,.093f*d},{.001f,-.012f,.004f*d}},lod);
            fan(m,{{.033f,-.074f,.024f*d},{-.008f,-.068f,.023f*d},
                   {-.080f,-.135f,.054f*d},{-.064f,-.103f,.043f*d},{-.009f,0,0}},lod);
        }
    }
    fan(m,{{.171f,.092f,0},{-.018f,.077f,0},
           {.092f,.176f,0},{-.034f,.108f,0},{.013f,-.016f,0}},lod);
    if(lod<3)fan(m,{{-.097f,-.052f,0},{-.220f,-.021f,0},
                    {-.145f,-.106f,0},{-.237f,-.039f,0},{0,.009f,0}},lod);
}
} // namespace train::sardine

namespace train {
inline void fish_mesh(Mesh& m,int lod,bool transparent){
    if(!transparent){
        sardine::body(m,lod);
        if(lod<2)sardine::eyes(m,lod);
        if(lod==0)sardine::ridges(m);
    }
    // Distant fins cover a few pixels. Keeping them in the depth pass avoids
    // unstable coverage when the school is seen against the bright surface.
    if(transparent==(lod<2))sardine::fins(m,lod);
}
}
