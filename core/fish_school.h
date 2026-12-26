#pragma once
#include "math3.h"

namespace train::sardine {
// The livery is carried by living groups. These numbers also name the palettes
// in fish.wgsl. No train surface, windows, or opaque backing geometry is drawn.
enum Band { Silver, Petrol, Current, Brass, Door, Interior, Roof, Lantern, Poppy, Saffron,
            Shadow, Wisp, Crown, Fillet, Rail, Moon };
inline constexpr u32 population=16384;
inline constexpr float spacing=12.35f;
struct Slot {
    V3 home, heading;
    float size, seed, phase, drift, gate, band;
};
inline Slot slots[population];
inline u32 byDistance[population];
inline u32 shellEnd[3];
inline bool overflow=false;

// Scalar distance goes left along the rail. Keep the lane offset on the
// normal through the corner so the train retains its width as it recedes.
inline void rail(V3& p,V3& d){
    float s=-12-p.x;
    if(s>0){
        float a=min(s*(1.f/17),1.27f), b=max(0,s-17*1.27f), c=cos(a), h=sin(a);
        p={-12-(17+p.z)*h-b*c,p.y,(17+p.z)*c-17-b*h};
        d={d.x*c-d.z*h,d.y,d.x*h+d.z*c};
    }
    p.z-=2;
}
inline float rounding(float v,float r){
    v=saturate(v/r);
    return r*(1-sqrt(1-v*v));
}
inline float face(float x,float y){
    return 1.45f-rounding(abs(y-2.15f)-1.255f,.47f)-rounding(abs(x)-5.67f,.33f);
}
inline bool frontCab(int car,float x){return car==-1 && x<-3.17f;}
inline int livery(float y){
    if(y<.74f)return Petrol;
    if(y>3.37f && y<3.65f)return Crown;
    if(y>3.57f)return Roof;
    if(y>1.28f && y<1.79f)return Petrol;
    if(y>3.16f && y<3.29f)return Petrol;
    return Silver;
}

struct Builder {
    Rng rng{0x53454146u};
    u32 count=2;
    int car=0;
    void add(V3 p,float size,int band,float drift,float gate=0,float tilt=0,bool right=false,float yaw=0){
        if(count>=population){overflow=true;return;}
        // Sculpt a swept windscreen and tapered prow in all layers, including
        // the roof, side stripes and cap. Use the local slope for fish pitch.
        if(frontCab(car,p.x)){
            float w=saturate((-p.x-3.17f)/2.83f);
            float taper=w*w*(1.35f-.35f*w);
            float dy=p.y-1.35f, above=smoothstep(1.23f,3.80f,p.y), below=1-smoothstep(.51f,1.25f,p.y);
            p.x+=taper*(-.29f+1.45f*above+.48f*below);
            p.y-=taper*(.37f*dy+.25f*above);
            p.z*=1-taper*(.81f-.21f*above);
            tilt=clamp(tilt-.34f*w*dy,-1.46f,1.46f);
            if(dy>.61f && dy<1.9f && w>.37f && band==Silver)band=Petrol;
        }
        // Rake the back observation window clear of the two tail lights.
        if(car==1 && p.x>4.49f){
            float w=smoothstep(4.49f,6.f,p.x);
            float top=smoothstep(1.62f,3.76f,p.y);
            p.x-=w*(.68f*top+.24f*(1-smoothstep(.5f,1.47f,p.y)));
            p.y=mix(p.y,1.91f,w*.155f);
            p.z*=1-.31f*w;
            tilt+=.20f*w*top;
        }
        p.x+=float(car)*spacing;
        float t=tilt+rng.range(-.115f,.115f)*drift, a=yaw+rng.range(-.135f,.135f)*drift;
        V3 fwd={(right?1.f:-1.f)*cos(t)*cos(a),sin(t),cos(t)*sin(a)};
        slots[count]={p,fwd,size,rng.next(),rng.next()*TAU,drift,gate,float(band)};
        byDistance[count]=count;
        ++count;
    }

    // A broken horizontal stream spanning precisely [a,b]. Protect the outer
    // snouts but allow the inner fish to surge. Each course has its own phase.
    void course(float a,float b,float y,float depth,int band,float pitch,float gate=0){
        float span=b-a;
        if(span<.095f)return;
        int n=int(span/pitch+rng.range(.18f,.82f));
        if(n<1)n=1;
        float gap=span/float(n), stagger=rng.range(-.26f,.26f), wave=rng.range(-.15f,.15f);
        for(int j=0;j<n;++j){
            float fade=smoothstep(0,1.4f,min(float(j),float(n-j-1)));
            float x=a+gap*(float(j)+.5f+fade*(stagger+wave*sin(float(j)*1.47f)+rng.range(-.065f,.065f)));
            float flex=(band==Silver||band==Roof)?.014f:.008f;
            float h=y+rng.range(-flex,flex)+flex*sin(x*2.2f+y*1.1f);
            float z=face(x,y)-abs(depth)+rng.range(-.024f,.024f);
            if(depth<0)z=-z;
            float size=min(.49f,gap*rng.range(1.09f,1.36f));
            float tilt=.162f*sin(2.22f*x+2.47f*y+depth*6.38f);
            if(span<.54f)tilt+=.22f*cos(y*5.82f);
            add({x,h,z},size,band,.34f+.58f*fade,gate,tilt,gate>0);
        }
    }

    // Rounded windows are holes cut out of both layers. The far wall gets
    // another set of windows to produce true parallax from a moving viewpoint.
    void side(int layer){
        int n=layer==2?31:39;
        float pitch=layer==2?.382f:.339f;
        float d=layer==2?-.018f:(layer==1?.145f:.010f);
        for(int j=0;j<n;++j){
            float y=.535f+(float(j)+(layer==1?.50f:0))*(3.205f/float(n-1));
            int band=livery(y);
            if(layer==2)band=Interior;
            float a=5.955f, b=y>.584f&&y<3.325f?1.03f:0;
            float row=abs(y-2.487f);
            if(row<.577f){
                float r=rounding(row-.393f,.184f);
                for(int s=-1;s<=1;s+=2){
                    float k=float(s), u[6]={b,1.336f+r,2.980f-r,3.378f+r,5.069f-r,a};
                    for(int i=0;i<6;i+=2){
                        float x1=k*u[i], x2=k*u[i+1];
                        if(frontCab(car,(x1+x2)*.5f) && i==4)continue;
                        course(min(x1,x2),max(x1,x2),y,d,band,pitch);
                    }
                }
            }else if(b>0){
                course(-a,-b,y,d,band,pitch);
                course(b,a,y,d,band,pitch);
            }else course(-a,a,y,d,band,pitch);
        }
        if(layer==2){
            // Far doors remain shut, deep in shadow.
            for(int j=0;j<26;++j)course(-1,1,.635f+float(j)*.105f,d,Interior,.34f);
        }
    }
    void line(V3 a,V3 b,int n,float size,int band,float gate=0){
        float h=atan2(b.y-a.y,abs(b.x-a.x)+.001f);
        float tilt=clamp(h,-1.46f,1.46f)*(gate>0?1.f:-1.f);
        for(int j=0;j<n;++j){
            float t=(float(j)+.5f)/float(n);
            V3 p=mix(a,b,t);
            p+=V3{rng.range(-.007f,.007f),rng.range(-.004f,.004f),rng.range(-.009f,.009f)};
            if(p.z>1)p.z-=1.45f-face(p.x,p.y);
            add(p,size*rng.range(.94f,1.065f),band,.13f,gate,tilt,gate>0);
        }
    }
    void gate(){
        for(int s=-1;s<=1;s+=2){
            float k=float(s), slide=car==0?k:0;
            for(int layer=0;layer<2;++layer){
                for(int j=0;j<33;++j){
                    float y=.628f+(float(j)+(layer?.5f:0))*.081f;
                    float d=layer?.130f:.014f;
                    int band=y>1.54f && y<1.77f?Petrol:Silver;
                    float r=abs(y-2.454f);
                    if(r<.463f){
                        float h=rounding(r-.376f,.087f);
                        course(k<0?-.985f:.817f-h,k<0?-.817f+h:.985f,y,d,Petrol,.20f,slide);
                        course(k<0?-.195f-h:.046f,k<0?-.046f:.195f+h,y,d,Petrol,.18f,slide);
                    }else{
                        course(k<0?-.985f:.046f,k<0?-.046f:.985f,y,d,band,.319f,slide);
                    }
                }
            }
            line({k*.082f,.596f,1.539f},{k*.082f,3.32f,1.539f},11,.314f,Door,slide);
            line({k*.973f,.617f,1.521f},{k*.973f,3.29f,1.521f},11,.300f,Petrol,slide);
            line({k*.183f,1.990f,1.53f},{k*.812f,1.990f,1.53f},2,.341f,Door,slide);
            line({k*.183f,2.918f,1.53f},{k*.812f,2.918f,1.53f},2,.341f,Door,slide);
            line({k*.10f,1.309f,1.532f},{k*.95f,1.309f,1.532f},3,.328f,Rail,slide);
            line({k*1.066f,.585f,1.54f},{k*1.066f,3.34f,1.54f},10,.345f,Moon);
        }
        line({-1.128f,3.325f,1.513f},{1.128f,3.325f,1.513f},7,.391f,Door);
        line({-.768f,3.508f,1.542f},{.768f,3.508f,1.542f},5,.389f,Brass);
        line({-1.11f,.53f,1.493f},{1.11f,.53f,1.493f},7,.394f,Current);
    }
    void belt(){
        for(int s=-1;s<=1;s+=2){
            float k=float(s);
            for(int i=0;i<2;++i){
                if(s<0 && i==1 && car==-1)continue;
                float cx=(i==0?2.158f:4.2235f)*k;
                line({cx-.759f,1.856f,1.511f},{cx+.759f,1.856f,1.511f},5,.366f,Moon);
                line({cx-.762f,3.113f,1.522f},{cx+.762f,3.113f,1.522f},5,.360f,Crown);
                for(int j=-1;j<=1;j+=2){
                    float x=cx+.859f*float(j);
                    line({x,2.034f,1.518f},{x,2.957f,1.518f},3,.336f,Door);
                    float inner=cx+.60f*float(j);
                    line({inner,3.137f,1.578f},{x,2.975f,1.578f},1,.39f,Fillet);
                    line({inner,1.825f,1.578f},{x,1.99f,1.578f},1,.39f,Moon);
                }
            }
            line({k*1.128f,1.309f,1.536f},{k*5.948f,1.309f,1.536f},15,.391f,Rail);
            line({k*1.11f,1.695f,1.513f},{k*5.946f,1.695f,1.513f},15,.377f,Current);
            line({k*1.146f,3.281f,1.509f},{k*5.926f,3.281f,1.509f},14,.399f,Current);
            line({k*.845f,3.505f,1.531f},{k*5.85f,3.505f,1.531f},13,.487f,Fillet);
            line({k*.04f,3.665f,1.526f},{k*5.86f,3.665f,1.526f},15,.499f,Moon);
            line({k*5.762f,.742f,1.51f},{k*5.762f,3.590f,1.51f},10,.349f,Petrol);
        }
        line({-5.816f,.771f,1.533f},{5.816f,.771f,1.533f},35,.405f,Current);
    }
    void caps(){
        for(int s=-1;s<=1;s+=2){
            float k=float(s);
            for(int j=0;j<30;++j){
                float y=.584f+.108f*float(j);
                for(int q=0;q<9;++q){
                    float z=(float(q)-4.f)*.275f;
                    int band=abs(z)<.590f && y>1.92f && y<3.024f?Interior:Roof;
                    if(car==-1 && s==-1 && abs(z)>.74f && abs(y-1.36f)<.15f)band=Lantern;
                    if(car==1 && s==1){
                        if(abs(z)<.96f && y>1.92f && y<3.024f)band=Shadow;
                        if(abs(y-3.27f)<.10f)band=Crown;
                        if(abs(y-3.47f)<.05f)band=Fillet;
                        if(abs(y-1.78f)<.06f)band=Moon;
                    }
                    float x=5.932f-rounding(abs(y-2.15f)-1.19f,.54f)
                                     -rounding(abs(z)-.86f,.33f);
                    V3 p={k*(x+rng.range(-.022f,.022f)),y+rng.range(-.015f,.015f),z+rng.range(-.065f,.065f)};
                    add(p,rng.range(.353f,.434f),band,.41f,0,0,false,k*1.425f);
                }
            }
        }
    }
    void canopy(){
        for(int s=-1;s<=1;s+=2){
            int width=s>0?13:8;
            for(int j=0;j<width;++j){
                float z=(float(j)/float(width-1)-.5f)*2.438f;
                for(int i=0;i<31;++i){
                    float x=(float(i)-15)*.373f+rng.range(-.079f,.079f);
                    float h=1.677f-rounding(abs(z)-.909f,.46f)-rounding(abs(x)-5.495f,.47f);
                    V3 p={x,2.15f+float(s)*h+rng.range(-.036f,.036f),z+rng.range(-.049f,.049f)};
                    add(p,rng.range(.387f,.493f),s>0?Roof:Interior,.58f);
                }
            }
        }
    }
    void refuge(){
        // Three curved groups swim in the darker water behind the pair.
        // Stagger neighbours in depth so the open door reads as a recess,
        // with parallax and a few shafts of light between moving bodies.
        int layers=car==0?3:2, width=car==0?10:8;
        for(int l=0;l<layers;++l)for(int j=0;j<24;++j)for(int i=0;i<width;++i){
            float x=(float(i)-.5f*float(width-1))*.354f + .089f*float((l+j)%3-1)+rng.range(-.026f,.026f);
            float y=.635f+float(j)*.126f+.042f*float(l)+rng.range(-.009f,.009f);
            float z=-.283f+.179f*x*x-.265f*float(l)+rng.range(-.065f,.065f);
            float pitch=.125f*sin(1.9f*x-2.7f*y+float(l));
            add({x,y,z},rng.range(.537f,.592f),Shadow,.47f,0,pitch,l==1,-.16f*x);
        }
        // Windows have shallower pockets. They show more of the far water.
        int courses=car==0?1:3;
        for(int l=0;l<courses;++l)for(int j=0;j<4;++j)for(int k=0;k<40;++k){
            if(car==-1 && j==0)continue;
            float center=(j<2?-1.f:1.f)*((j==0||j==3)?4.21f:2.164f);
            float x=center+float(k%5-2)*.389f+rng.range(-.081f,.081f);
            float y=1.934f+float(k/5)*.155f+rng.range(-.035f,.035f);
            float z=.40f-.413f*float(l)+rng.range(-.124f,.124f);
            float pitch=.27f*sin(.85f*x-3.3f*y);
            add({x,y,z},rng.range(.451f,.58f),Shadow,.65f,0,pitch,l==1);
        }
        if(car==0)for(int j=0;j<20;++j){
            V3 p={rng.range(-1.16f,1.16f),rng.range(.98f,3.02f),rng.range(.29f,.658f)};
            add(p,rng.range(.24f,.37f),Wisp,1.01f,0,.18f*sin(3*p.x),p.x>0);
        }
    }
    void finish(u32 end){
        refuge();
        if(count>end){overflow=true;return;}
        while(count<end){
            float x=rng.range(-5.73f,5.73f), y=rng.range(.69f,3.56f);
            float z=rng.range(-1.17f,abs(x)<1.22f?-.42f:.55f);
            // Sequence the PRNG explicitly. C++ function argument order is
            // unspecified and the Windows and wasm compilers may disagree.
            float size=rng.range(.291f,.418f), drift=rng.range(.61f,1.36f);
            float tilt=rng.range(-.31f,.31f);
            bool right=rng.next()<.16f;
            if(car==0 && abs(x)<.99f && abs(y-1.93f)<.72f)x+=x>0?1.6f:-1.6f;
            add({x,y,z},size,Interior,drift,0,tilt,right,rng.range(-.48f,.48f));
        }
    }
};
inline float priority(u32 index){
    V3 p=slots[index].home;
    V3 delta=(p-V3{0,2.15f,1.53f})*V3{1,1.15f,4.15f};
    return dot(delta,delta);
}
// Sort only at initialization. A stable logical ID follows the same fish
// through camera moves, plate changes and the separation of the door.
inline void sift(u32 first,u32 n){
    u32* queue=byDistance+2;
    u32 id=queue[first];
    while(first*2+1<n){
        u32 k=first*2+1;
        if(k+1<n && priority(queue[k])<priority(queue[k+1]))++k;
        if(priority(id)>=priority(queue[k]))break;
        queue[first]=queue[k];
        first=k;
    }
    queue[first]=id;
}
inline void arrange(){
    Builder build;
    overflow=false;
    for(int car=-1;car<=1;++car){
        build.car=car;
        build.side(0);build.side(1);build.side(2);build.gate();build.belt();build.caps();build.canopy();
        shellEnd[car+1]=build.count;
        build.finish(car==1?population:2+5460u*u32(car+2));
    }
    for(int j=int((population-2)/2)-1;j>=0;--j)sift(u32(j),population-2);
    for(u32 j=population-1;j>2;--j){
        u32 tmp=byDistance[j];byDistance[j]=byDistance[2];byDistance[2]=tmp;
        sift(0,j-2);
    }
}
} // namespace train::sardine
