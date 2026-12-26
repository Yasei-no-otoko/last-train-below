#pragma once
#include "ocean_canopy.h"
#include "ocean_flow.h"
#include "humpback.h"

namespace train::ocean {
inline void forest(Mesh &m) {
    ground(m);
    canopy(m);
    banks(m);
    fringeGarden(m);
    Rng rng{0xca119697u};
    // Tall groves bracket the train. Their upper halves reach toward the
    // camera while the lower channel stays clear of the rails and sightline.
    struct Anchor {float x,z,r,lean;int n;};
    constexpr Anchor frame[]={
        {6.57f,-7.82f,2.27f,4.15f,4},{-12.95f,-7.92f,2.86f,3.43f,4},
        {9.12f,-9.33f,2.11f,3.32f,3},{-9.62f,-10.53f,1.81f,4.26f,3},
        {-16.91f,-9.82f,1.67f,3.92f,2},{4.76f,-12.83f,2.04f,3.6f,2}
    };
    for(Anchor a:frame) {
        Boulder b=reef(m,rng,a.x,a.z,a.r,0);
        grove(m,rng,b,0,a.n,a.lean);
        inhabitants(m,rng,b,8);
    }
    // Forest gaps follow the light, not a uniform grid. Each stand shares
    // a holdfast yet has a distinct age, length, torsion and canopy spread.
    for(int lod=1;lod<=2;++lod) {
        int target=lod==1?23:58,placed=0;
        for(int attempt=0;attempt<480&&placed<target;++attempt) {
            float z=lod==1?rng.range(-23.6f,-8.1f):rng.range(-58.f,-20.f);
            float x=lod==1?rng.range(-25.f,23.f):rng.range(-55.f,39.f);
            float gap=abs(x-.31f*z);
            if(clearance(x,z)<6.65f)continue;
            if(gap<4.1f-z*.116f&&z>-38.f)continue;
            if(z>-13.5f&&abs(x)<11.f)continue;
            if(lod==1&&x>14.f&&rng.next()<.41f)continue;
            float r=rng.range(1.29f,3.13f);
            Boulder b=reef(m,rng,x,z,r,lod);
            int n=rng.next()<.339f?3:2;
            float drift=rng.range(-.84f,1.03f);
            grove(m,rng,b,lod,n,drift);
            if(lod==1&&z>-18)inhabitants(m,rng,b,4);
            ++placed;
        }
    }
    // A broken ledge on each side of the sandy former stream channel.
    for(int i=0;i<53;++i) {
        float sign=i%2==0?-1.f:1.f;
        float z=rng.range(-24.f,-4.91f);
        float x=sign*rng.range(3.87f,19.32f)+z*.171f;
        float r=rng.range(.69f,2.49f);
        Boulder b=reef(m,rng,x,z,r,i%4?1:0);
        if(i<8)inhabitants(m,rng,b,5);
        for(int k=0;k<8;++k) {
            float a=rng.range(0,TAU),s=r*rng.range(.91f,1.74f);
            float size=r*rng.range(.043f,.281f);
            reef(m,rng,x+s*cos(a),z+s*sin(a),size,2);
        }
    }
}

// The angular sampling is deliberately nonuniform. The critical angle at
// the water/air interface appears near 0.75 of the projected bubble radius.
inline void bubble(Mesh &m,V3 p,float radius,float speed,float phase,bool coarse) {
    constexpr float detailed[]={.394f,.661f,.731f,.746f,.753f,.808f,.945f,.998f};
    constexpr float simple[]={.67f,.753f,.969f};
    int sides=coarse?9:19,rings=coarse?3:8;
    V4 tint{1,1,1,.48f},data{air,radius,speed,phase};
    u32 pole=m.vert({p,fore,{0,0},tint,data}),prev=0;
    for(int j=0;j<rings;++j) {
        float q=coarse?simple[j]:detailed[j];
        u32 ring=m.nv;
        for(int k=0;k<sides;++k) {
            float a=TAU*k/sides;
            V3 local{q*cos(a),q*sin(a),sqrt(max(0.f,1.f-q*q))};
            m.vert({p,local,{local.x,local.y},tint,data});
        }
        if(j==0) {
            for(int k=0;k<sides;++k)m.tri(pole,ring+k,ring+(k+1)%sides);
        } else join(m,prev,ring,sides);
        prev=ring;
    }
}
inline void plumes(Mesh &m) {
    Rng rng{0x6b756277u};
    constexpr V3 vents[]={
        {-5.57f,0,-.73f},{4.35f,0,-.39f},{-9.44f,0,-6.21f},{7.66f,0,-7.2f},
        {2.72f,0,-5.7f},{-4.44f,0,-8.28f},{-10.16f,0,-15.82f},{11.29f,0,-13.87f},
        {-28.92f,0,-5.47f},{-16.46f,0,-12.2f}
    };
    int col=0;
    for(V3 vent:vents) {
        for(int i=0;i<24;++i) {
            float phase=rng.range(0,TAU);
            float size=.004f+.039f*sq(rng.next());
            float velocity=.257f+size*3.49f+rng.range(.0f,.119f);
            V3 p=vent+V3{rng.range(-.15f,.15f),rng.range(0,13.8f),rng.range(-.166f,.166f)};
            bubble(m,p,size,velocity,phase,col>3||size<.009f);
        }
        ++col;
    }
}
// The native interlock path interpolates premultiplied vertex colours.
// A clear outer ring feathers each mote without a second texture or pass.
inline void mote(Mesh &m,V3 p,V3 key,V4 tint,V4 data,bool rising=false) {
    constexpr float d=.70710678f,c=.92387953f,s=.38268343f;
    constexpr V2 orbit[]={{1,0},{c,s},{d,d},{s,c},{0,1},{-s,c},{-d,d},{-c,s},
                         {-1,0},{-c,-s},{-d,-d},{-s,-c},{0,-1},{s,-c},{d,-d},{c,-s}};
    // The larger air rings resolve to 25 to 30 pixels in the 4K close-up.
    int sides=rising?16:8;
    u32 centre=m.vert({p,key,{0,0},tint,data}),ring=centre+1;
    for(int k=0;k<(rising?2:1);++k) {
        float r=rising&&k==0?.655f:1.f;
        for(int j=0;j<16;j+=16/sides) {
            V2 q=orbit[j];
            m.vert({p,key,{q.x*r,q.y*r},tint,data});
        }
    }
    for(int k=0;k<sides;++k)m.tri(centre,ring+k,ring+((k+1)%sides));
    if(rising)join(m,ring,ring+sides,sides);
}
inline void snow(Mesh &m) {
    Rng rng{0xdc077b1u};
    for(int i=0;i<1152;++i) {
        bool near=i<820;
        V3 p{rng.range(-1,1),rng.range(-1,1),rng.range(-1,1)};
        if(i<120)p=p*V3{1.85f,1.06f,1.28f}+V3{.2f,1.92f,-.06f};
        else if(i<186)p=p*V3{.974f,.78f,.267f}+V3{.925f,1.67f,.736f};
        else p=near?p*V3{11.3f,3.33f,4.91f}+V3{0,3.03f,1.02f}:p*V3{22.4f,6.1f,10.1f}+V3{0,4.92f,-9.67f};
        float s=rng.next();
        float radius=.0031f+(near?.0074f:.0156f)*s*s;
        V4 data{detritus,radius,rng.range(.0045f,.036f),rng.range(0,TAU)};
        V3 color=rng.next()<.7f?V3{.186f,.795f,.84f}:V3{1.f,.786f,.415f};
        float weight=i>=120&&i<186?1.26f:1.f;
        mote(m,p,up,pigment(color,weight*rng.range(.148f,.74f)),data);
    }
    // Entrained air from two gaskets at the foot of the opening. Negative
    // settling speed tags the refractive rim of the tiny air motes.
    Rng spray{0xc1c4e2b1u};
    for(int i=0;i<32;++i) {
        float x=(i%2?1.f:-1.f)*spray.range(.49f,.874f);
        V3 p{x,spray.range(0,3.8f),spray.range(-.42f,.33f)};
        V4 data{detritus,spray.range(.0056f,.0129f),-spray.range(.084f,.171f),spray.range(0,TAU)};
        mote(m,p,up,{.444f,.941f,1.f,.68f},data,true);
    }
    wake.bake();
    for(auto &g:wake.grain) {
        V3 p{g.key[0].x,g.key[0].y,g.z};
        V3 key1{g.key[1].x,g.key[1].y,g.radius};
        V4 key23{g.key[2].x,g.key[2].y,g.key[3].x,g.key[3].y};
        V4 data{sediment,g.phase,g.d0,g.peak};
        mote(m,p,key1,key23,data);
    }
}
} // namespace train::ocean

namespace train {
inline void ocean_mesh(Mesh &m,bool transparent) {
    if(transparent){ocean::plumes(m);ocean::snow(m);}
    else {ocean::forest(m);ocean::whale::emit(m);}
}
} // namespace train
