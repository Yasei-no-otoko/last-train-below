#pragma once
#include "mesh.h"

namespace train::ocean {
// Components in aux after the material number are local to each family.
// Spatial animation uses the same world coordinates for touching parts.
inline constexpr float sand=20.f, rock=21.f, stipe=22.f, blade=23.f,
    bladder=24.f, holdfast=25.f, seaFan=26.f, anemone=27.f, tentacle=28.f,
    urchin=29.f, star=30.f, detritus=31.f, air=32.f, sediment=33.f, dulse=34.f;
inline constexpr V3 up{0,1,0}, east{1,0,0}, fore{0,0,1};

inline V3 radial(float a) {return {cos(a),0,sin(a)};}
inline V3 perpendicular(V3 a) {
    return normalize(cross(a,abs(a.z)>.89f?east:fore));
}
inline V4 pigment(V3 rgb,float a=1.f){return v4(rgb,a);}
inline float sq(float v){return v*v;}
inline float bed(float x,float z) {
    float shelf=.61f*sin(.143f*x+.074f*z)+.42f*cos(.225f*z-.103f*x);
    float dune=.16f*sin(.83f*x+.39f*z+.86f*sin(.32f*z))+.08f*cos(.41f*x-.84f*z);
    float trench=1.54f*exp(-.017f*x*x-.00095f*sq(z+9.f));
    return -3.87f+shelf+dune-trench;
}
inline V3 bedNormal(float x,float z) {
    constexpr float h=.075f;
    return normalize({bed(x-h,z)-bed(x+h,z),h+h,bed(x,z-h)-bed(x,z+h)});
}
inline void join(Mesh &m,u32 a,u32 b,int sides) {
    for(int i=0;i<sides;++i){int j=(i+1)%sides;m.quad(a+i,a+j,b+j,b+i);}
}

// Rotation-minimising frames so the strands don't flip at a change of tangent.
struct Sweep {
    V3 x;
    u32 ring;
    void add(Mesh &m,int sides,bool first,V3 p,V3 dir,float radius,V4 tint,V4 data,float v) {
        x=first?perpendicular(dir):normalize(x-dir*dot(x,dir));
        V3 y=cross(dir,x);
        u32 start=m.nv;
        for(int j=0;j<sides;++j) {
            float theta=TAU*j/sides;
            V3 n=x*cos(theta)+y*sin(theta);
            m.vert({p+n*radius,n,{float(j)/sides,v},tint,data});
        }
        if(!first)join(m,ring,start,sides);
        ring=start;
    }
};
inline void twig(Mesh &m,V3 a,V3 b,float r0,float r1,int sides,V4 tint,V4 data) {
    V3 d=normalize(b-a);
    Sweep w{};
    w.add(m,sides,true,a,d,r0,tint,data,0);
    w.add(m,sides,false,b,d,r1,tint,data,1);
}

// Closed smooth ovoid with a single vertex at either pole. 'pear' shifts
// the widest section toward the tip of a gas float.
inline void ovoid(Mesh &m,V3 center,V3 dir,float len,float r,float pear,int sides,
                  int rings,V4 tint,V4 data) {
    V3 x=perpendicular(dir),y=cross(dir,x);
    u32 lo=m.vert({center-dir*len,-dir,{.5f,0},tint,data});
    u32 prev=0;
    for(int i=1;i<=rings;++i) {
        float v=float(i)/(rings+1),h=-cos(PI*v),width=sin(PI*v);
        u32 b=m.nv;
        for(int k=0;k<sides;++k) {
            float a=TAU*k/sides;
            V3 n=x*cos(a)+y*sin(a);
            V3 p=center+dir*(h*len)+n*(width*r*(1+pear*h));
            V3 normal=normalize(n*(width*len)+dir*(r*(h+pear*(2*h*h-1.f))));
            m.vert({p,normal,{float(k)/sides,v},tint,data});
        }
        if(i==1){for(int k=0;k<sides;++k)m.tri(lo,b+(k+1)%sides,b+k);}
        else join(m,prev,b,sides);
        prev=b;
    }
    u32 hi=m.vert({center+dir*len,dir,{.5f,1},tint,data});
    for(int k=0;k<sides;++k)m.tri(prev+k,prev+(k+1)%sides,hi);
}

// Eroded, sheared blocks rather than a scatter of perfectly round pebbles.
// Reconstruct smooth normals from the same relief function as the positions.
struct Boulder {
    V3 center,scale,x,z;
    float phase;
    u32 start=0;
    int slices=0,bands=0;
    V3 point(V3 n) const {
        float a=.119f*sin(3.4f*n.x+2.25f*n.y-2.1f*n.z+phase);
        float b=.089f*cos(5.2f*n.z+3.6f*n.y+1.2f*n.x+phase*2);
        float h=.053f*sin(6.93f*n.x-4.8f*n.y+1.6f*n.z-phase);
        V3 block=n*(1.25f-a+b+h)-n*n*n*.255f;
        block.x+=.18f*n.y;
        block.y-=.1f*n.z;
        block=block*scale;
        return center+x*block.x+up*block.y+z*block.z;
    }
    V3 normal(V3 n) const {
        V3 a=.012f*perpendicular(n),b=cross(n,a);
        return normalize(cross(point(normalize(n+a))-point(normalize(n-a)),
                               point(normalize(n+b))-point(normalize(n-b))));
    }
    // Place sessile animals on a rendered triangle. Evaluating the original
    // high frequency displacement between vertices can leave visible gaps.
    V3 anchor(const Mesh &m,V3 q) const {
        if(m.overflow||slices==0||start+1+bands*slices>=m.nv)return point(q);
        float latitude=atan2(sqrt(q.x*q.x+q.z*q.z),-q.y)/PI;
        float y=clamp(latitude*(bands+1),0.f,float(bands+1));
        int row=int(min(y,float(bands)));
        float v=y-row;
        if(row==bands&&v>.9999f)return m.vertices[start+1+bands*slices].p;
        float stagger=.19f*mix(float(row%2),float((row+1)%2),v);
        if(row==0)stagger=.19f;
        if(row==bands)stagger=.19f*float(bands%2);
        float s=fract(atan2(-q.z,q.x)/TAU)*slices-stagger;
        int ix=int(floor(s));
        float u=s-ix;
        int i=(ix+slices)%slices,j=(i+1)%slices;
        u32 lo=start+1+(row?row-1:0)*slices,hi=start+1+row*slices;
        if(row==0)return mix(m.vertices[start].p,mix(m.vertices[hi+i].p,m.vertices[hi+j].p,u),v);
        if(row==bands)return mix(mix(m.vertices[lo+i].p,m.vertices[lo+j].p,u),m.vertices[hi].p,v);
        V3 a=m.vertices[lo+i].p,c=m.vertices[hi+j].p;
        if(u>v)return a*(1-u)+m.vertices[lo+j].p*(u-v)+c*v;
        return a*(1-v)+m.vertices[hi+i].p*(v-u)+c*u;
    }
    void emit(Mesh &m,int sides,int rings,V3 c) {
        start=m.nv; slices=sides; bands=rings;
        V4 data{rock,phase,scale.x,scale.z};
        u32 lo=m.vert({point(-up),-up,{.5f,0},pigment(c*.33f),data}),prev=0;
        for(int i=1;i<=rings;++i) {
            float t=float(i)/(rings+1);
            u32 b=m.nv;
            for(int j=0;j<sides;++j) {
                float angle=TAU*(j+.19f*float(i%2))/sides;
                V3 n=radial(-angle)*sin(PI*t)-up*cos(PI*t);
                V3 p=point(n),nn=normal(n);
                float ao=.39f+.61f*smoothstep(.18f,.85f,p.y-bed(p.x,p.z));
                m.vert({p,nn,{float(j)/sides,t},pigment(c*ao),data});
            }
            if(i==1){for(int k=0;k<sides;++k)m.tri(lo,b+(k+1)%sides,b+k);}
            else join(m,prev,b,sides);
            prev=b;
        }
        u32 hi=m.vert({point(up),normal(up),{.5f,1},pigment(c),data});
        for(int k=0;k<sides;++k)m.tri(prev+k,prev+(k+1)%sides,hi);
    }
};
inline Boulder reef(Mesh &m,Rng &rng,float x,float z,float radius,int lod) {
    float a=rng.range(0,TAU);
    V3 scale{radius,radius*rng.range(.33f,.75f),radius*rng.range(.54f,1.03f)};
    Boulder b{{x,bed(x,z)-scale.y*.079f,z},scale,radial(a),radial(a+.5f*PI),rng.range(0,TAU)};
    float hue=rng.next();
    V3 c=mix({.109f,.084f,.077f},{.129f,.156f,.149f},hue)*rng.range(.57f,1.16f);
    b.emit(m,lod==0?16:lod==1?9:6,lod==0?9:lod==1?5:3,c);
    return b;
}
inline void ground(Mesh &m) {
    constexpr int nx=127,nz=93;
    u32 base=m.nv;
    for(int j=0;j<nz;++j)for(int i=0;i<nx;++i) {
        float x=2.f*i/(nx-1)-1.f,z=2.f*j/(nz-1)-1.f;
        x*=28.f+80.f*x*x;
        z=z*(28.f+73.f*z*z)-13.f;
        float h=bed(x,z);
        V3 n=bedNormal(x,z);
        float shell=saturate(.44f+.39f*cos(.37f*x+.51f*z)+.18f*sin(x*.76f-z*.27f));
        V3 tint=mix({.145f,.122f,.088f},{.392f,.321f,.196f},shell);
        m.vert({{x,h,z},n,{x,z},pigment(tint),{sand,0,0,0}});
        if(i&&j) {
            u32 b=base+j*nx+i;
            m.quad(b-nx-1,b-1,b,b-nx);
        }
    }
}
// Distance to the rails including their 17 m turn and straight offshore exit.
inline float clearance(float x,float z) {
    if(x>=-12)return abs(z+2);
    const float s=sin(1.27f),c=cos(1.27f);
    float qx=x+12,qz=z+19;
    if(qx*c+qz*s<0)return abs(qx*s-qz*c+17.f);
    return abs(sqrt(qx*qx+qz*qz)-17.f);
}
} // namespace train::ocean
