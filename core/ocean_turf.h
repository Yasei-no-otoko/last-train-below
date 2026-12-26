#pragma once
#include "ocean_forms.h"

namespace train::ocean {
inline constexpr float shell=35.f, turf=36.f;

// Acorn barnacles. Plates flare out over the settlement surface and leave
// a dark opercular opening at the top of each crown.
inline void barnacle(Mesh &m,V3 p,V3 n,float r,float seed) {
    V3 x=perpendicular(n),z=cross(n,x);
    V4 tag{shell,seed,r,0};
    constexpr int count=6;
    V3 chalk=mix({.41f,.344f,.231f},{.659f,.634f,.541f},.5f+.44f*sin(seed));
    u32 start=m.nv;
    for(int j=0;j<2;++j) {
        for(int k=0;k<count;++k) {
            float t=TAU*k/count+seed;
            V3 d=x*cos(t)+z*sin(t);
            float h=j==0?-.32f:.93f+.156f*cos(t*3.f);
            V3 q=p+r*(d*(j?.43f:1.f)+n*h);
            V3 color=chalk*((k%2?.76f:1.f)*(j?1.f:.4f));
            m.vert({q,normalize(d+n*.57f),{float(k)/count,float(j)},pigment(color),tag});
        }
    }
    join(m,start,start+count,count);
    u32 eye=m.vert({p+n*.39f*r,n,{.5f,0},pigment(chalk*.032f),tag});
    for(int i=0;i<count;++i)m.tri(start+count+i,start+count+(i+1)%count,eye);
}

// Wrack, filamentous algae and the pale bases of settlers follow the rock
// normal. Their widths are in world units, independent of camera distance.
inline void turfPatch(Mesh &m,const Boulder &b,Rng &rng,V3 local,float scale) {
    float seed=rng.range(0,TAU);
    V3 side=perpendicular(local),second=cross(local,side);
    V3 green=mix({.044f,.079f,.018f},{.192f,.157f,.025f},rng.next());
    for(int i=0;i<26;++i) {
        float angle=seed+2.399963f*i;
        float extent=scale*sqrt(float(i)/26.f);
        V3 d=side*cos(angle)+second*sin(angle);
        V3 q=normalize(local+d*(extent/b.scale.x));
        V3 n=b.normal(q),p=b.anchor(m,q)-n*.015f;
        if(i<7) {
            float r=rng.range(.025f,.067f);
            barnacle(m,p+n*.019f,n,r,angle);
            continue;
        }
        float h=rng.range(.074f,.225f);
        float width=rng.range(.013f,.035f);
        V3 bend=east*.36f+radial(angle)*.48f;
        V3 edge=perpendicular(n)*cos(angle)+cross(n,perpendicular(n))*sin(angle);
        V3 plate=normalize(cross(edge,n));
        V4 tag{turf,seed,h,p.y};
        u32 k=m.nv;
        for(int j=0;j<3;++j) {
            float t=.5f*j;
            V3 center=p+(n*t+bend*(t*t))*h;
            V3 reach=edge*(width*(1.05f-.94f*t));
            V3 c=green*(.38f+.91f*t);
            m.vert({center-reach,plate,{-1,t},pigment(c),tag});
            m.vert({center+reach,plate,{1,t},pigment(c),tag});
        }
        m.quad(k,k+1,k+3,k+2);
        m.quad(k+2,k+3,k+5,k+4);
    }
}
inline void colonize(Mesh &m,const Boulder &b,int colonies) {
    // Separate seeds keep the canopy layout independent of microdetail.
    Rng rng{0x7ca0df45u+u32(b.phase*9169.f)};
    for(int j=0;j<colonies;++j) {
        float u=b.phase+2.39996f*j;
        float extent=rng.range(.31f,1.91f);
        V3 local=normalize(up+radial(u)*extent);
        float scale=min(.421f,b.scale.x*.311f);
        turfPatch(m,b,rng,local,scale);
    }
}
} // namespace train::ocean
