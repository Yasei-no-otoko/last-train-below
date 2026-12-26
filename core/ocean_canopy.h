#pragma once
#include "ocean_life.h"

namespace train::ocean {
// Large fronds bend over the outer lip of the ravine. A smooth, nonuniform
// path lets their leaves catch the surface light above each train sightline.
struct Crown {
    V3 knot[7];
    V3 at(float t)const{
        float a=saturate(t)*6;
        int i=a>=6?5:int(a);
        float f=a-i;
        V3 p=knot[i],q=knot[i+1];
        V3 v=(q-knot[i>0?i-1:0])*.5f;
        V3 w=(knot[i<5?i+2:6]-p)*.5f;
        return mix(p,q,f*f*(3-2*f))+f*(1-f)*((1-f)*v-f*w);
    }
    V3 tangent(float t)const{return normalize(at(t+.003f)-at(t-.003f));}
};

inline void crown(Mesh &m,Rng &rng,const Crown &path,float scale,int leaves,int quality,bool fringe=false) {
    float base=path.knot[0].y;
    float seed=rng.range(0,TAU);
    float bearing=seed;
    V3 stem=mix({.287f,.122f,.019f},{.473f,.267f,.059f},rng.next());
    V3 bronze=mix({.207f,.107f,.011f},{.391f,.221f,.036f},rng.next());
    V3 olive={.109f,.15f,.028f};
    V4 data{stipe,seed,0,base};
    Sweep w{};
    for(int i=0;i<=leaves*3;++i) {
        float t=float(i)/(leaves*3);
        V3 p=path.at(t),d=path.tangent(t);
        float h=p.y;
        float r=scale*(.055f-.033f*t)*(1.f+.083f*sin(seed+t*34.14f));
        w.add(m,8,i==0,p,d,r,pigment(stem*(.61f+.53f*t)),data,t);
        if(i%3||i<6)continue;
        bearing+=rng.range(2.01f,3.67f);
        V3 out=radial(bearing);
        float size=scale*rng.range(.76f,1.09f)*(.88f+.22f*sin(t*PI));
        float buoyancy=rng.range(.13f,1.01f);
        float current=.48f*sin(t*PI*2+seed);
        V3 dir=normalize(out+up*buoyancy+east*current+d*.37f);
        if(fringe&&h<5.32f)dir=normalize({dir.x,dir.y,.22f+.19f*dir.z});
        if(h>16.f)dir=normalize(V3{dir.x,.0f,dir.z});
        float span=size*rng.range(1.14f,2.19f);
        float width=size*rng.range(.15f,.246f);
        if(fringe&&h<3.4f){span*=.66f;width*=.81f;}
        float phase=rng.range(0,TAU);
        float len=size*.156f;
        float browning=rng.range(.1f,.82f);
        V3 tint=mix(bronze,olive,browning)*rng.range(.81f,1.21f);
        bool close=quality<0&&h<8.7f&&h>.32f;
        bool macro=close&&fringe&&p.x>0.f&&h>=.91f&&h<2.73f;
        int level=macro?-2:close?-1:(h>11.6f?1:quality<0?0:quality);
        ovoid(m,p+dir*.54f*len,dir,len*.57f,.043f*size,.33f,
              macro?16:close?8:5,macro?9:close?5:2,pigment(stem*1.27f),{bladder,phase,0,base});
        lamina(m,p+dir*(len*.97f),dir,span,width,phase,tint,{blade,phase,span,base},level);
    }
}
inline void fringeGarden(Mesh &m) {
    Rng rng{0xfb6728u};
    // An encrusted pillar and the old seaward coping. Keep the approach side
    // open at eye height as the camera crosses the platform on departure.
    Boulder right{{5.97f,-.06f,4.98f},{.48f,.34f,.43f},east,fore,1.832f};
    Boulder left{{-15.96f,-.02f,.99f},{.88f,.49f,.69f},east,fore,.673f};
    right.emit(m,21,13,{.088f,.081f,.044f});
    left.emit(m,21,13,{.102f,.088f,.059f});
    V3 r=right.point(up),l=left.point(up);
    haptera(m,rng,right,r);
    haptera(m,rng,left,l);
    inhabitants(m,rng,right,8);
    inhabitants(m,rng,left,9);
    crown(m,rng,{{r,{5.59f,1.47f,5.04f},{5.82f,3.51f,5.37f},{5.13f,5.46f,5.66f},
        {6.36f,9.18f,4.56f},{6.26f,14.91f,4.05f},{11.08f,18.67f,3.35f}}},.69f,39,-1,true);
    crown(m,rng,{{r,{6.15f,1.71f,5.25f},{6.62f,3.32f,5.56f},{7.11f,5.32f,5.41f},
        {6.49f,7.59f,4.92f},{4.91f,11.48f,4.11f},{7.44f,17.52f,3.66f}}},.61f,33,0,true);
    crown(m,rng,{{l,{-15.79f,2.34f,1.27f},{-15.11f,4.23f,2.11f},{-14.66f,7.2f,2.18f},
        {-15.08f,9.35f,1.94f},{-12.4f,15.08f,1.38f},{-9.35f,18.26f,1.73f}}},1.27f,46,-1,true);
    crown(m,rng,{{l,{-16.88f,1.61f,1.13f},{-17.23f,4.72f,1.67f},{-16.52f,6.57f,1.18f},
        {-16.86f,9.29f,.97f},{-15.77f,13.45f,2.77f},{-13.32f,18.1f,3.51f}}},1.13f,43,0,true);
    Boulder near{{-1.23f,-.049f,4.96f},{.47f,.264f,.38f},east,fore,2.732f};
    near.emit(m,15,9,{.099f,.124f,.079f});
    V3 a=near.point(up);
    haptera(m,rng,near,a);
    inhabitants(m,rng,near,5);
    crown(m,rng,{{a,{-1.21f,1.49f,5.07f},{-1.07f,2.94f,5.16f},{-2.16f,4.47f,5.45f},
        {-2.3f,7.66f,5.72f},{-2.27f,12.18f,4.94f},{3.39f,18.53f,5.39f}}},.89f,35,-1,true);
}
inline void canopy(Mesh &m) {
    Rng rng{0x32360445u};
    // In the station approach the light falls between the two shelves.
    Boulder r=reef(m,rng,5.1f,-8.25f,2.33f,0);
    Boulder l=reef(m,rng,-11.74f,-8.71f,2.16f,0);
    V3 re=r.point(up),le=l.point(up);
    haptera(m,rng,r,re);
    haptera(m,rng,l,le);
    crown(m,rng,{{re,{5.21f,1.3f,-7.78f},{4.63f,5.14f,-6.88f},{4.35f,6.94f,-3.27f},
        {5.94f,9.3f,-.16f},{5.22f,15.3f,1.48f},{8.1f,18.63f,1.2f}}},1.33f,42,-1);
    crown(m,rng,{{re,{6.69f,2.71f,-8.65f},{6.23f,5.24f,-7.35f},{5.12f,6.77f,-5.83f},
        {5.58f,11.24f,-3.25f},{7.21f,16.41f,-2.4f},{11.39f,18.65f,-2.11f}}},1.16f,43,0);
    crown(m,rng,{{le,{-11.26f,2.01f,-7.89f},{-10.27f,5.17f,-7.21f},{-8.91f,7.35f,-5.82f},
        {-7.11f,8.35f,-2.61f},{-7.4f,14.11f,-1.24f},{-2.84f,18.19f,-1.53f}}},1.37f,47,-1);
    crown(m,rng,{{le,{-12.36f,1.43f,-7.84f},{-12.68f,5.7f,-5.87f},{-12.26f,8.31f,-3.02f},
        {-10.51f,11.47f,-1.43f},{-9.73f,15.26f,.42f},{-6.14f,18.31f,2.83f}}},1.28f,41,0);
    inhabitants(m,rng,r,8);
    inhabitants(m,rng,l,8);

    // Spires inside and outside the banked turn. These define the negative
    // space that the last two fish cross in the final wide shot.
    Boulder west=reef(m,rng,-29.3f,-4.11f,3.11f,0);
    Boulder eastBank=reef(m,rng,-16.15f,-11.85f,2.54f,0);
    V3 w=west.point(up),e=eastBank.point(up);
    haptera(m,rng,west,w);
    haptera(m,rng,eastBank,e);
    crown(m,rng,{{w,{-29.15f,.64f,-3.27f},{-28.8f,4.15f,-4.87f},{-27.63f,7.15f,-5.9f},
        {-27.2f,11.38f,-8.89f},{-27.12f,17.52f,-10.88f},{-24.1f,18.12f,-11.6f}}},1.46f,49,-1);
    crown(m,rng,{{w,{-30.32f,1.42f,-4.75f},{-31.3f,5.14f,-6.03f},{-30.35f,7.4f,-8.72f},
        {-27.9f,10.65f,-8.9f},{-26.82f,14.72f,-7.53f},{-23.4f,18.04f,-5.8f}}},1.41f,40,0);
    crown(m,rng,{{e,{-16.15f,1.73f,-11.54f},{-16.59f,4.93f,-12.87f},{-16.26f,6.63f,-9.76f},
        {-17.14f,9.53f,-7.72f},{-15.24f,14.25f,-6.51f},{-11.76f,18.59f,-5.12f}}},1.28f,42,-1);
    crown(m,rng,{{e,{-17.31f,1.64f,-12.57f},{-18.09f,4.71f,-13.14f},{-19.43f,6.86f,-12.94f},
        {-20.16f,10.86f,-14.71f},{-18.8f,15.14f,-15.31f},{-15.48f,18.7f,-16.7f}}},1.21f,47,0);
    inhabitants(m,rng,west,10);
    inhabitants(m,rng,eastBank,10);
}
inline void banks(Mesh &m) {
    Rng rng{0xc185fa03u};
    constexpr V2 patch[]={{-33,-9},{-37,-12},{-37,-16},{-39,-18},{-40,-22},{-40,-29},
        {-46,-32},{-42,-21},{-35,-5},{-36,-1},{-27,2},{-23,3},{-29,7},{-21,4},
        {-18.9f,-15.35f},{-21,-19},{-17,-13},{-21.7f,-22.3f},{21,-8},{24,-12},{19,-14},{16,-9},
        {11,-8},{-12,-12},{-6,-18},{2,-19},{23,2},{24,5}};
    int k=0;
    for(V2 p:patch) {
        float radius=rng.range(1.93f,3.68f);
        Boulder b=reef(m,rng,p.x,p.y,radius,0);
        int count=(k%3==0)?4:3;
        if(clearance(p.x,p.y)>6.8f)grove(m,rng,b,1,count,.29f);
        if(k%3==0)inhabitants(m,rng,b,5);
        for(int i=0;i<7;++i) {
            V3 d=radial(i*2.399963f)*rng.range(1.4f,4.39f);
            float rr=radius*rng.range(.19f,.81f);
            reef(m,rng,p.x+d.x,p.y+d.z,rr,1);
        }
        ++k;
    }
}
} // namespace train::ocean
