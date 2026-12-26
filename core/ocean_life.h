#pragma once
#include "ocean_kelp.h"
#include "ocean_turf.h"

namespace train::ocean {
// A cone with a continuous base and a single endpoint, for spines and polyps.
inline void spine(Mesh &m,V3 p,V3 dir,float radius,float height,V3 a,V3 b,V4 tag) {
    V3 x=perpendicular(dir),z=cross(dir,x);
    u32 base=m.nv;
    for(int j=0;j<3;++j) {
        float theta=TAU*j/3.f;
        V3 n=x*cos(theta)+z*sin(theta);
        m.vert({p+n*radius,normalize(n+dir*.23f),{float(j)/3,0},pigment(a),tag});
    }
    u32 tip=m.vert({p+dir*height,dir,{.5f,1},pigment(b),tag});
    for(int j=0;j<3;++j)m.tri(base+j,base+(j+1)%3,tip);
}

inline void purpleUrchin(Mesh &m,Rng &rng,V3 base,V3 normal,float r) {
    V3 x=perpendicular(normal),z=cross(normal,x),p=base+r*.25f*normal;
    V4 tag{urchin,0,0,0};
    V3 a={.039f,.012f,.061f},b={.204f,.058f,.199f};
    ovoid(m,p,normal,.49f*r,.59f*r,0,8,3,pigment(a),tag);
    for(int i=0;i<34;++i) {
        float h=(i+.5f)/34.f,theta=i*2.399962f;
        V3 dir=normal*h+(x*cos(theta)+z*sin(theta))*sqrt(1-h*h);
        spine(m,p+.41f*r*dir,dir,.075f*r,r*rng.range(.45f,.75f),a,b,tag);
    }
}
inline void oralDisc(Mesh &m,Rng &rng,V3 p,V3 n,float r,bool cup) {
    V3 x=perpendicular(n),z=cross(n,x);
    V3 body=cup?V3{.48f,.092f,.015f}:V3{.12f,.184f,.103f};
    V3 centre=cup?V3{.79f,.19f,.022f}:V3{.213f,.381f,.196f};
    V3 tips=cup?V3{1.f,.486f,.07f}:V3{.671f,.828f,.411f};
    float phase=rng.range(0,TAU);
    V4 tag{anemone,phase,0,0};
    ovoid(m,p+n*(.39f*r),n,.59f*r,.67f*r,.28f,8,3,pigment(body),tag);
    V3 top=p+n*.84f*r;
    ovoid(m,top,n,.15f*r,.72f*r,.01f,9,2,pigment(centre),tag);
    ovoid(m,top+n*.14f*r,n,.044f*r,.18f*r,.0f,6,1,pigment(body*.33f),tag);
    int count=cup?11:21;
    for(int i=0;i<count;++i) {
        float t=i*2.399963f+phase;
        float reach=.74f-.42f*(float(i)/count);
        V3 out=x*cos(t)+z*sin(t);
        V3 a=top+r*reach*out;
        V3 d=normalize(n+rng.range(.28f,.92f)*out);
        float h=r*rng.range(.35f,.93f);
        V4 data{tentacle,phase,r,0};
        if(cup)spine(m,a,d,r*.136f,h,centre,tips,data);
        else {
            V3 side=cross(n,d);
            Sweep w{};
            w.add(m,3,true,a,d,.115f*r,pigment(centre),data,0);
            w.add(m,3,false,a+d*.54f*h,d,.082f*r,pigment(mix(centre,tips,.44f)),data,.5f);
            w.add(m,3,false,a+(d+side*(.34f*sin(t)))*h,d,.031f*r,pigment(tips),data,1.f);
        }
    }
}
inline void ochreStar(Mesh &m,Rng &rng,V3 p,V3 n,float r) {
    V3 x=perpendicular(n),z=cross(n,x);
    V3 body=mix({.44f,.102f,.039f},{.231f,.04f,.106f},rng.next());
    V4 tag{star,0,r,0};
    ovoid(m,p+n*r*.05f,n,r*.13f,r*.34f,0,9,2,pigment(body),tag);
    for(int i=0;i<5;++i) {
        float theta=TAU*i/5;
        V3 d=x*cos(theta)+z*sin(theta);
        V3 s=cross(n,d);
        float bend=rng.range(-.28f,.28f);
        float reach=r*rng.range(.79f,1.13f);
        for(int j=0;j<=4;++j) {
            float v=float(j)/4;
            V3 q=p+reach*(d*(.123f+v*.87f)+s*(bend*v*v)+n*(.048f-.129f*v*v));
            float w=r*(.189f-.155f*v);
            V3 c=body*(1.f+.16f*v);
            u32 base=m.nv;
            m.vert({q-s*w,normalize(n-s),{-1,v},pigment(c),tag});
            m.vert({q+n*w*.83f,n,{0,v},pigment(c*1.28f),tag});
            m.vert({q+s*w,normalize(n+s),{1,v},pigment(c),tag});
            if(j){m.quad(base-3,base,base+1,base-2);m.quad(base-2,base+1,base+2,base-1);}
        }
    }
}
// Calcified red algae and red understory blades create a second, smaller
// scale of branching between the holdfast and the sea floor.
inline void understory(Mesh &m,Rng &rng,V3 base,V3 n,float h) {
    V3 x=perpendicular(n),z=cross(n,x);
    V3 wine=mix({.213f,.044f,.052f},{.367f,.088f,.038f},rng.next());
    float seed=rng.range(0,TAU);
    for(int i=0;i<6;++i) {
        float theta=seed+i*2.399963f;
        V3 d=normalize(n*.83f+x*cos(theta)+z*sin(theta));
        float len=h*rng.range(.58f,1.19f);
        if(i<3){
            lamina(m,base,d,len,.146f*len,theta,wine,{dulse,theta,len,base.y},1);
        } else {
            V4 data{seaFan,seed,0,base.y},c=pigment(wine*1.52f);
            V3 root=base+d*.49f*len;
            twig(m,base,root,.048f*len,.031f*len,3,c,data);
            for(int k=-1;k<=1;++k) {
                V3 fork=root+(.47f*d+.27f*x*float(k))*len;
                twig(m,root,fork,.029f*len,.017f*len,3,c,data);
                for(int side=-1;side<=1;side+=2) {
                    V3 tip=fork+(.19f*n+.144f*float(side)*x)*len;
                    twig(m,fork,tip,.017f*len,.006f*len,3,c,data);
                }
            }
        }
    }
}
inline void inhabitants(Mesh &m,Rng &rng,const Boulder &rocky,int count) {
    colonize(m,rocky,count>=8?6:2);
    for(int i=0;i<count;++i) {
        float a=TAU*i/count+.32f*rocky.phase;
        V3 q=normalize(up+radial(a)*rng.range(.39f,1.63f));
        V3 p=rocky.anchor(m,q),n=rocky.normal(q);
        float r=min(1.f,rocky.scale.x*.92f)*rng.range(.8f,1.36f);
        p-=n*.044f*r;
        switch(i%5) {
            case 0: understory(m,rng,p,n,r*.66f);break;
            case 1: oralDisc(m,rng,p,n,r*.21f,false);break;
            case 2: purpleUrchin(m,rng,p,n,r*.168f);break;
            case 3: ochreStar(m,rng,p,n,r*.3f);break;
            default: {
                V3 x=perpendicular(n),z=cross(n,x);
                for(int j=0;j<4;++j) {
                    float angle=j*2.39996f;
                    V3 offset=(x*cos(angle)+z*sin(angle))*(r*.066f*sqrt(float(j)));
                    oralDisc(m,rng,p+offset,n,r*rng.range(.051f,.097f),true);
                }
            }
        }
    }
}
} // namespace train::ocean
