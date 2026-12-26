// SPDX-License-Identifier: MIT
#pragma once
#include "mesh.h"

namespace train::ocean::whale {
// Metres from the upper jaw, measured along the animal to the fluke notch.
// Local +X points toward the nose, +Y toward the back. The flukes and long
// pectorals have volume even when viewed nearly edge-on.
constexpr float tag=37.f, origin=5.3f;
struct Rib { float s, top, bottom, half; };
inline constexpr Rib ribs[]={
    {0.f,.108f,.092f,.034f},{.05f,.185f,.015f,.189f},{.18f,.232f,-.094f,.338f},
    {.44f,.253f,-.247f,.451f},{.79f,.284f,-.379f,.494f},{1.17f,.327f,-.512f,.556f},
    {1.57f,.396f,-.622f,.598f},{1.99f,.529f,-.743f,.686f},{2.39f,.724f,-.846f,.772f},
    {2.78f,.824f,-.942f,.848f},{3.21f,.898f,-1.019f,.915f},{3.64f,.988f,-1.074f,.976f},
    {4.31f,1.078f,-1.104f,1.013f},{5.07f,1.112f,-1.059f,.981f},{5.85f,1.086f,-.974f,.893f},
    {6.59f,.982f,-.861f,.762f},{7.11f,.909f,-.726f,.639f},{7.44f,.917f,-.653f,.577f},
    {7.83f,.951f,-.552f,.485f},{8.09f,.968f,-.466f,.431f},{8.41f,.817f,-.397f,.362f},
    {8.72f,.683f,-.346f,.301f},{9.04f,.603f,-.311f,.264f},{9.42f,.502f,-.271f,.216f},
    {9.81f,.391f,-.238f,.181f},{10.18f,.281f,-.206f,.163f},{10.48f,.212f,-.176f,.181f},
    {10.76f,.156f,-.139f,.241f},{11.1f,.113f,-.101f,.321f},{11.49f,.072f,-.061f,.236f},
    {11.77f,.015f,-.012f,.104f}
};
struct Point { V3 p,tint; float span=0; };
template<int count,class F> inline void skin(Mesh& m,int rings,float part,F at,bool reverse=false){
    const u32 first=m.nv;
    for(int i=0;i<rings;++i){
        for(int j=0;j<count;++j){
            float a=TAU*float(j)/float(count);
            Point v=at(i,a);
            V3 t=at(i+1<rings?i+1:i,a).p-at(i>0?i-1:0,a).p;
            V3 b=at(i,a+.01f).p-at(i,a-.01f).p;
            V3 n=normalize(reverse?cross(b,t):cross(t,b));
            float tip=v.span;
            m.vert({v.p,n,{float(i)/float(rings-1),float(j)/count},v4(v.tint,1.f),{tag,part,tip,0}});
        }
        u32 base=first+count*i;
        if(i>0)for(int j=0;j<count;++j){
            u32 a=base+j,b=base+(j+1)%count;
            if(reverse)m.quad(a-count,b-count,b,a);
            else m.quad(a-count,a,b,b-count);
        }
    }
    const u32 end=first+count*(rings-1);
    for(int j=1;j<count-1;++j){
        u32 a=j+(reverse?1:0),b=j+(reverse?0:1);
        m.tri(first,first+a,first+b);
        m.tri(end,end+b,end+a);
    }
}
inline Point body(int i,float a){
    const Rib r=ribs[i];
    const float y=cos(a),z=sin(a);
    float broad=(1.f-smoothstep(1.4f,3.52f,r.s));
    float V=mix(r.bottom,r.top,.5f+.5f*y);
    // Flattened rostrum, a full lower jaw, and a narrow tail stock.
    float W=r.half*z*(1.f+broad*(.21f*y*y-.10f*y)-.16f*y*y*smoothstep(6.5f,9.f,r.s));
    V+=broad*.052f*z*z*smoothstep(.1f,.41f,r.s);
    V+=.038f*max(.0f,cos((r.s-8.7f)*12.f))*smoothstep(8.5f,9.f,r.s)*
        (1.f-smoothstep(9.64f,10.5f,r.s))*smoothstep(.83f,1.f,y);
    const float bib=(1.f-smoothstep(-.96f,-.63f,y))*(1.f-smoothstep(3.1f,5.95f,r.s));
    return {{origin-r.s,V,W},mix({.011f,.021f,.027f},{.067f,.078f,.083f},bib)};
}
inline void emit(Mesh& m){
    skin<20>(m,int(sizeof(ribs)/sizeof(Rib)),0,body);
    // The hump peaks at the dorsal fin's forward insertion.
    struct Sail {float front,back,h,w;};
    constexpr Sail sail[]={{7.28f,8.86f,.61f,.235f},{7.44f,8.7f,.798f,.18f},
        {7.73f,8.38f,.948f,.12f},{7.95f,8.316f,1.112f,.083f},
        {8.153f,8.377f,1.245f,.054f},{8.361f,8.392f,1.31f,.012f}};
    skin<10>(m,6,0,[&](int i,float a)->Point{
        Sail r=sail[i];
        return {{origin-mix(r.front,r.back,.5f+.5f*cos(a)),r.h,r.w*sin(a)},{.01f,.017f,.022f}};
    },true);
    for(int side=-1;side<=1;side+=2){
        const float h=float(side);
        // Each wing of the tail sweeps aft from a central notch. Shallow
        // scallops follow the trailing edge of a thick, rounded foil.
        skin<10>(m,24,2,[&](int i,float a)->Point{
            float u=float(i)/23.f;
            float z=2.29f*u;
            float lead=10.47f+.34f*u+1.46f*u*u;
            float trail=11.8f+.247f*smoothstep(0.f,.20f,u)+.269f*u*u*u*u;
            trail+=.041f*sin(62.f*u)*smoothstep(.05f,.31f,u);
            float s=mix(lead,trail,.5f-.5f*cos(a));
            float thick=.132f*(1.f-.92f*u*u)*(1.f+.31f*cos(a));
            float y=thick*sin(a)+.306f*u*u*u-.119f*u;
            float pale=smoothstep(.09f,.57f,u)*(1.f-smoothstep(.78f,.96f,u))*smoothstep(.02f,.083f,-y);
            return {{origin-s,y,h*z},mix({.018f,.022f,.025f},{.141f,.164f,.173f},pale),u};
        },side>0);
        // Long, tapering flippers with a knobby leading edge. The outer
        // arm is held slightly higher as the animal banks past the kelp.
        skin<10>(m,32,h,[&](int i,float a)->Point{
            float u=float(i)/31.f;
            float reach=side<0?1.91f:2.82f;
            float drop=side<0?2.43f:1.12f;
            float half=.51f*(1.f-.36f*u+.164f*sin(PI*u))*sqrt(1.004f-u*u);
            float boss=max(0.f,cos(52.4f*u+.73f))*(1.f-u*u);
            float camber=.123f*(1.02f-u*u)*sin(a);
            float s=3.79f+1.9f*u+1.1f*u*u-half*cos(a)-.077f*boss*max(0.f,cos(a));
            float z=.679f+reach*u+.183f*sin(PI*u)+camber*.58f;
            float y=-.229f-drop*u-.37f*sin(PI*u)+camber*.82f;
            float white=smoothstep(.31f,.83f,u)*(.74f-.26f*sin(a));
            return {{origin-s,y,h*z},mix({.019f,.031f,.036f},{.228f,.254f,.262f},white),u};
        },side>0);
    }
    // Tubercles break the silhouette of the broad upper jaw.
    for(int row=-1;row<=1;++row)for(int j=0;j<6;++j){
        V3 c=body(j+2,.879f*row).p;
        float r=.046f+.018f*sin(2.1f*j+row);
        skin<6>(m,4,0,[&](int i,float a)->Point{
            float t=.09f+(PI-.18f)*float(i)/3.f;
            return {c+V3{sin(t)*cos(a),cos(t),sin(t)*sin(a)}*r,{.017f,.023f,.026f}};
        },true);
    }
}
} // namespace train::ocean::whale
