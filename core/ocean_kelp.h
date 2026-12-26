#pragma once
#include "ocean_forms.h"

namespace train::ocean {
// A blade has a flexible midrib, a rolled cross section and two independent
// fluted margins. Close blades carry a physically serrated silhouette.
inline void lamina(Mesh &m,V3 p,V3 dir,float span,float halfWidth,float phase,
                   V3 tint,V4 data,int lod) {
    int rows=lod==-2?80:lod<0?28:lod==0?18:lod==1?9:5;
    int cols=lod==-2?13:lod<0?7:lod==0?5:lod==1?3:2;
    V3 side=normalize(cross(dir,up));
    V3 dorsal=cross(side,dir);
    float roll=.87f*sin(phase*3.f),twist=1.23f*cos(phase*1.7f);
    float curl=.073f+.32f*sin(phase*1.7f);
    float bow=.143f*cos(phase);
    u32 base=m.nv;
    for(int i=0;i<=rows;++i) {
        float t=float(i)/rows;
        float s=sin(PI*t);
        float tip=t*t;
        float meander=sin(6.7f*t+phase);
        float lift=.082f+.059f*cos(phase*2.7f);
        float hook=.164f+.109f*sin(phase*1.78f);
        V3 axis=p+span*(dir*(t-hook*tip*t)+
            dorsal*(curl*tip+lift*s)+side*(bow*tip+.078f*t*meander));
        V3 tangent=normalize(dir*(1-3*hook*tip)+dorsal*(2*curl*t+lift*PI*cos(PI*t))+
            side*(2*bow*t+.078f*meander+.5226f*t*cos(6.7f*t+phase)));
        float angle=roll+twist*t+.35f*sin(5.73f*t+phase*1.2f);
        V3 edge=side*cos(angle)+dorsal*sin(angle);
        V3 n=normalize(cross(edge,tangent));
        edge=cross(tangent,n);
        float ramp=smoothstep(.0f,.18f,t);
        float width=halfWidth*(.064f+.98f*sqrt(max(0.f,s))*(1.13f-.22f*t));
        float ripples=phase+TAU*(3.41f+.52f*sin(phase))*t;
        float scallop=(i%2==0?1.f:-1.f)*(lod==-2?.021f:.043f)*ramp;
        for(int j=0;j<cols;++j) {
            float u=2.f*j/(cols-1)-1.f;
            float a=ripples+2.04f*u;
            float lip=.24f+.29f*sin(a);
            float bite=1.f-.28f*smoothstep(.81f,.99f,sin(phase*4.4f+u)*cos(t*10.7f));
            float fluting=1.f+.092f*cos(a)*ramp+(scallop+bite-1.f)*sq(u);
            float fold=.013f*sin(13.f*u+2.43f*meander)*ramp;
            V3 q=axis+width*(edge*(fluting*u)+n*(u*u*lip-.09f*(1-abs(u))+fold));
            // Buoyancy flattens the blades into the underside of the canopy.
            if(q.y>19.12f)q.y=19.12f+.53f*(1.f-exp(-(q.y-19.12f)*1.88f));
            V3 normal=normalize(n-edge*(2.f*u*lip+.19f*sq(u)*cos(a))-
                tangent*(u*u*.33f*ramp*cos(a)));
            V3 c=tint*(.69f+.36f*ramp+.09f*tip+.065f*u);
            m.vert({q,normal,{u,t},pigment(c),data});
            if(i&&j){
                u32 k=base+i*cols+j;
                m.quad(k-cols-1,k-cols,k,k-1);
            }
        }
    }
    // At macro scale a gas float fills tens of pixels. Recalculate the
    // blade normal from actual local curvature, smoothing only the very
    // fine tooth-to-tooth changes in width at the blade margin.
    if(lod==-2&&!m.overflow) {
        for(int i=0;i<=rows;++i)for(int j=0;j<cols;++j) {
            u32 k=base+i*cols+j;
            auto &v=m.vertices[k];
            V3 sideEdge=m.vertices[j<cols-1?k+1:k].p-m.vertices[j?k-1:k].p;
            V3 along=m.vertices[i<rows-1?k+2*cols:base+rows*cols+j].p-
                     m.vertices[i>=2?k-2*cols:base+j].p;
            V3 curved=normalize(cross(sideEdge,along));
            v.n=normalize(mix(v.n,curved,.81f));
        }
    }
}

struct Frond {
    V3 foot,lean,reach;
    float height,phase,bend,canopy;
    V3 point(float t) const {
        float f=saturate(t/canopy);
        float c=smoothstep(canopy-.17f,1.f,t);
        // Gradual lateral bend in the upper water column, followed by a
        // turn just below the surface to form the horizontal canopy.
        float k=saturate((f-.84f)*6.25f);
        float h=height*(f-.061f*k*k);
        float a=phase+2.6f*f+sin(5.4f*f+phase);
        V3 twist=radial(a)*(.35f*f*(1.f+.56f*sin(15.3f*f+phase)));
        float free=smoothstep(.0f,.32f,f);
        float flex=min(1.f,height*.085f);
        V3 ripple={.57f*sin(7.3f*f+phase)+.13f*cos(20.f*f+phase),0,.39f*sin(9.76f*f+phase)};
        return foot+up*(h-.11f*c+.12f*c*sin(phase+10.f*t))+
            lean*(.27f*f+.73f*smoothstep(.06f,.86f,f))+reach*c+
            flex*(twist+free*ripple)+fore*(bend*smoothstep(.39f,.72f,f));
    }
};

inline void frond(Mesh &m,Rng &rng,Frond f,int lod,float breadth,bool juvenile) {
    int steps=(lod==0?41:lod==1?32:25);
    if(juvenile)steps=lod==0?15:10;
    int sides=lod==0?6:lod==1?4:3;
    V3 gold=mix({.251f,.137f,.028f},{.405f,.272f,.049f},rng.next());
    V3 tone=mix({.067f,.128f,.017f},{.317f,.207f,.023f},rng.next());
    V4 data{stipe,f.phase,0,f.foot.y};
    float bearing=f.phase;
    float start=rng.range(.046f,.197f);
    Sweep w{};
    for(int i=0;i<=steps;++i) {
        float t=float(i)/steps;
        V3 p=f.point(t);
        V3 d=normalize(f.point(min(1.f,t+.009f))-f.point(max(.0f,t-.009f)));
        float r=breadth*(.044f-.023f*t)*(lod==2?1.48f:1.f);
        if(lod==0&&i) {
            float mid=(i-.5f)/steps;
            V3 md=normalize(f.point(mid+.004f)-f.point(mid-.004f));
            w.add(m,sides,false,f.point(mid),md,r,pigment(gold*(.5f+.61f*mid)),data,mid);
        }
        w.add(m,sides,i==0,p,d,r,pigment(gold*(.5f+.61f*t)),data,t);
        if(t<start)continue;
        if(t<.55f&&rng.next()<.13f)continue;
        bearing+=rng.range(2.09f,3.81f);
        float size=breadth*rng.range(.79f,1.24f)*(.79f+.34f*smoothstep(.13f,.63f,t));
        if(i==steps)size*=.49f;
        float phi=rng.range(0,TAU);
        float drift=.42f+.21f*sin(f.phase+5.52f*t);
        float rise=rng.range(.051f,1.08f);
        V3 dir=normalize(radial(bearing)+up*rise+east*drift+fore*(.24f*cos(11.f*t+f.phase)));
        if(t>f.canopy-.08f)dir=normalize({dir.x,.019f,dir.z});
        float span=size*rng.range(1.05f,2.28f);
        float width=size*rng.range(.161f,.245f)*(lod==2?1.32f:1.f);
        float bulb=size*(lod==2?.006f:.115f);
        float hue=rng.range(.05f,.51f);
        V3 c=mix(tone,{.126f,.173f,.026f},hue)*rng.range(.73f,1.38f);
        if(lod<2) {
            ovoid(m,p+dir*(bulb*.53f),dir,bulb*.57f,size*.034f,.29f,
                  lod==0?6:4,lod==0?3:1,pigment(gold*1.13f),{bladder,phi,0,f.foot.y});
        }
        lamina(m,p+dir*(bulb*.94f),dir,span,width,phi,c,{blade,phi,span,f.foot.y},lod);
    }
}

// Branched haptera radiate over the rock. Roots and lower stipe share a
// displacement anchor, keeping the plant attached in the strongest surge.
inline void haptera(Mesh &m,Rng &rng,const Boulder &b,V3 origin) {
    V4 tint{.184f,.091f,.022f,1},data{holdfast,0,0,0};
    for(int i=0;i<9;++i) {
        float phi=TAU*i/9.f+rng.range(-.24f,.24f);
        float len=rng.range(.26f,.62f);
        Sweep strand{};
        V3 last=origin;
        V3 p=origin+up*(.131f+.08f*sin(phi));
        for(int j=0;j<=9;++j) {
            float u=float(j)/9;
            float theta=phi+.35f*sin(u*6.7f+phi);
            V3 d=radial(theta);
            V3 q=b.anchor(m,normalize(up+u*len*d));
            q+=up*(.048f*sin(7.14f*u+phi)*sin(PI*u)+.022f);
            q=mix(origin+up*.18f,q,smoothstep(0.f,.36f,u));
            V3 axis=j?normalize(q-last):d;
            strand.add(m,5,j==0,q,axis,.055f-.047f*u,tint,data,u);
            if(j==3||j==5||j==7) {
                float side=j==5?1.f:-1.f;
                V3 tip=b.anchor(m,normalize(up+radial(theta+side*.378f)*(u+.23f)*len));
                V3 bend=mix(q,tip,.61f)+up*.031f;
                twig(m,q,bend,.021f,.014f,4,tint,data);
                twig(m,bend,tip,.014f,.005f,3,tint,data);
            }
            last=q;
        }
        twig(m,origin,p,.083f,.041f,5,tint,data);
    }
}

inline void grove(Mesh &m,Rng &rng,const Boulder &b,int lod,int count,float towardViewer) {
    V3 p=b.point(up)-up*.04f;
    if(lod==0)haptera(m,rng,b,p);
    float seed=rng.range(0,TAU);
    for(int i=0;i<count;++i) {
        float a=seed+i*2.39996f;
        bool juvenile=(i==count-1&&count>2);
        float height=juvenile?rng.range(4.f,9.3f):rng.range(17.71f,19.15f)-p.y;
        V3 lean=radial(a)*rng.range(.75f,2.64f)+east*(.31f*sin(seed)+.51f);
        V3 reach=east*rng.range(1.21f,3.98f)+radial(a)*1.4f;
        if(juvenile){lean*=.53f;reach*=.19f;}
        float canopy=juvenile?1.f:rng.range(.844f,.951f);
        float width=juvenile?.63f:rng.range(.8f,1.18f);
        Frond f{p,lean,reach,height/.939f,a,juvenile?0:towardViewer,canopy};
        frond(m,rng,f,lod,width,juvenile);
    }
}
} // namespace train::ocean
