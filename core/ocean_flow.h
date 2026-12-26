#pragma once
#include "math3.h"

// The opening is a short, repeatable stroke. Advect a local slice once while
// building the mesh, and let each suspended grain carry its own trajectory.
// All cells are in the x,y plane near the door. Velocity is in metres/second.
namespace train::ocean {
struct Wake {
    static constexpr int W=48, H=32, count=W*H, steps=36, N=448;
    static constexpr float dx=.115f, dt=1.f/30.f;
    struct Cell { float u,v,d; };
    struct Marker { V2 key[4]; float d0,peak,z,radius,phase; };
    Cell old[count], next[count];
    float pressure[count], scratch[count], divergence[count];
    Marker grain[N];

    static int id(int x,int y) {
        return (y<0?0:y>=H?H-1:y)*W+(x<0?0:x>=W?W-1:x);
    }
    static float xAt(int i) { return (i-.5f*(W-1))*dx; }
    static float yAt(int i) { return (i-.5f*(H-1))*dx+1.44f; }
    static V2 gridPt(V2 q) { return {(q.x-xAt(0))/dx,(q.y-yAt(0))/dx}; }
    static Cell blend(Cell a,Cell b,float t) {
        return {mix(a.u,b.u,t),mix(a.v,b.v,t),mix(a.d,b.d,t)};
    }
    static Cell bilinear(const Cell *p,int i,int j,float u,float v) {
        return blend(blend(p[id(i,j)],p[id(i+1,j)],u),
                     blend(p[id(i,j+1)],p[id(i+1,j+1)],u),v);
    }
    static Cell sample(const Cell *p,V2 xy) {
        int i=int(floor(xy.x)),j=int(floor(xy.y));
        return bilinear(p,i,j,xy.x-i,xy.y-j);
    }
    static float kernel(float x) {
        if(abs(x)<.0001f)return 1.f;
        if(abs(x)>=2.f)return 0.f;
        float a=PI*x;
        return sin(a)*sin(.5f*a)*2.f/(a*a);
    }
    static void weights(float t,float (&w)[4]) {
        float sum=0.f;
        for(int i=0;i<4;++i){w[i]=kernel(t+1-i);sum+=w[i];}
        for(float &v:w)v/=sum;
    }

    // Kim & Um, Lanczos Advection (2026), Alg. 1. A value outside its
    // four-cell source envelope reverts to bilinear. Inside it, only the
    // velocity correction is soft limited. The scalar keeps its sharpness.
    static float bounded(float q,float lin,float a,float b,float c,float d,bool velocity) {
        float lo=min(min(a,b),min(c,d)),hi=max(max(a,b),max(c,d));
        if(q<lo||q>hi)return lin;
        if(!velocity)return q;
        float delta=.02f*(hi-lo);
        return clamp(q,lin-delta,lin+delta);
    }
    static Cell reconstruct(const Cell *p,V2 xy) {
        int i=int(floor(xy.x)),j=int(floor(xy.y));
        float u=xy.x-i,v=xy.y-j,wx[4],wy[4];
        weights(u,wx); weights(v,wy);
        Cell q{0,0,0};
        for(int y=0;y<4;++y)for(int x=0;x<4;++x) {
            Cell h=p[id(i+x-1,j+y-1)];
            float k=wx[x]*wy[y];
            q.u+=k*h.u; q.v+=k*h.v; q.d+=k*h.d;
        }
        Cell a=p[id(i,j)],b=p[id(i+1,j)],c=p[id(i,j+1)],d=p[id(i+1,j+1)];
        Cell lin=blend(blend(a,b,u),blend(c,d,u),v);
        return {bounded(q.u,lin.u,a.u,b.u,c.u,d.u,true),
                bounded(q.v,lin.v,a.v,b.v,c.v,d.v,true),
                bounded(q.d,lin.d,a.d,b.d,c.d,d.d,false)};
    }
    void project() {
        for(int j=0;j<H;++j)for(int i=0;i<W;++i) {
            int k=id(i,j);
            pressure[k]=0;
            divergence[k]=.5f*(next[id(i+1,j)].u-next[id(i-1,j)].u+
                                next[id(i,j+1)].v-next[id(i,j-1)].v);
        }
        // Fixed iteration count and clamped neighbours make the bake stable
        // across render rates. The pressure is stored in grid units.
        float *a=pressure,*b=scratch;
        for(int iteration=0;iteration<12;++iteration) {
            for(int j=0;j<H;++j)for(int i=0;i<W;++i) {
                int k=id(i,j);
                b[k]=.25f*(a[id(i-1,j)]+a[id(i+1,j)]+a[id(i,j-1)]+a[id(i,j+1)]-divergence[k]);
            }
            float *swap=a;a=b;b=swap;
        }
        for(int j=0;j<H;++j)for(int i=0;i<W;++i) {
            int k=id(i,j);
            float wall=saturate(.48f*min(min(float(i),float(W-1-i)),min(float(j),float(H-1-j))));
            old[k]={(next[k].u-.5f*(a[id(i+1,j)]-a[id(i-1,j)]))*wall,
                    (next[k].v-.5f*(a[id(i,j+1)]-a[id(i,j-1)]))*wall,next[k].d};
        }
    }
    void advance(float stroke) {
        float edge=.11f+.83f*smoothstep(0,.8f,stroke);
        float push=sin(PI*saturate(stroke/.77f));
        float h=dt/dx;
        for(int j=0;j<H;++j)for(int i=0;i<W;++i) {
            int k=id(i,j);
            Cell p=old[k];
            Cell mid=sample(old,{i-.5f*h*p.u,j-.5f*h*p.v});
            Cell c=reconstruct(old,{i-h*mid.u,j-h*mid.v});
            float x=xAt(i), y=yAt(j);
            float r=abs(x)-edge;
            float jet=exp(-r*r*18.f-(y-.82f)*(y-.82f)*2.8f)*push;
            c.u=.976f*c.u+(x<0?-1.f:1.f)*jet*.24f;
            c.v=.976f*c.v+.102f*jet+.006f*c.d;
            float entrain=exp(-r*r*32.f-(y-.32f)*(y-.32f)*32.f)*push;
            c.d=saturate(c.d*.993f+.22f*entrain);
            next[k]=c;
        }
        project();
    }
    void bake() {
        Rng rng{0x2dfea1bu};
        for(int j=0;j<H;++j)for(int i=0;i<W;++i) {
            float x=xAt(i),y=yAt(j),floorFog=exp(-1.7f*x*x-6.f*(y-.32f)*(y-.32f));
            old[id(i,j)]={.032f*sin(3.f*y),.025f*cos(x*2.7f),rng.range(.17f,.63f)*floorFog};
        }
        V2 pos[N];
        int g=0;
        for(auto &m:grain) {
            float f=rng.next();
            pos[g]=m.key[0]={rng.range(-1.36f,1.36f),.12f+2.26f*f*f};
            m.d0=m.peak=sample(old,gridPt(pos[g])).d;
            m.z=rng.range(-.36f,.79f);
            m.radius=rng.range(.0015f,.0082f);
            m.phase=rng.range(0,TAU);
            ++g;
        }
        for(int s=1;s<=steps;++s) {
            advance(float(s)/steps);
            for(int i=0;i<N;++i) {
                V2 p=pos[i];
                Cell c=sample(old,gridPt(p));
                Cell mid=sample(old,gridPt({p.x+.5f*dt*c.u,p.y+.5f*dt*c.v}));
                pos[i]={p.x+dt*mid.u,p.y+dt*(mid.v-.023f)};
                grain[i].peak=max(grain[i].peak,mid.d);
                if(s%(steps/3)==0)grain[i].key[s/(steps/3)]=pos[i];
            }
        }
    }
};
// Avoid placing the grid on the small wasm stack. The scene builds serially.
inline Wake wake;
} // namespace train::ocean
