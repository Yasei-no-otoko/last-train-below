#pragma once
#include "mesh.h"

namespace train::platform {
struct Finish {V3 paint;float rough=.58f,metal=.0f,energy=0.f,code=2.f;};
inline constexpr Finish
  stone{{.265f,.315f,.309f},.74f,0,0,1},
  lip{{.46f,.473f,.432f},.68f,0,0,1},
  joint{{.037f,.054f,.050f},.88f,0,0,1},
  oak{{.411f,.177f,.054f},.54f,.01f},
  beam{{.027f,.084f,.083f},.41f,.42f},
  dark{{.019f,.035f,.041f},.49f,.22f},
  rail{{.285f,.312f,.294f},.21f,.75f},
  verdigris{{.068f,.273f,.236f},.49f,.62f},
  brass{{.64f,.295f,.067f},.33f,.65f},
  tile{{.89f,.46f,.033f},.65f,.05f,.056f,1.f},
  glass{{1.f,.44f,.100f},.14f,.08f,8.57f},
  pearl{{.69f,.90f,.82f},.11f,.02f,1.21f},
  green{{.086f,1.f,.88f},.24f,.01f,2.29f},
  ruby{{1.f,.083f,.016f},.21f,.04f,4.2f};
inline constexpr V3 X{1,0,0},Y{0,1,0},Z{0,0,1};
struct Builder {
    Mesh& m;
    u32 vert(V3 p,V3 n,Finish f,float u=0,float v=0){
        return m.vert({p,n,{u,v},v4(f.paint,1.f),{f.code,f.rough,f.metal,f.energy}});
    }
    void face(V3 c,V3 a,V3 b,Finish f) {
        V3 n=normalize(cross(a,b));u32 j=m.nv;
        vert(c-a-b,n,f,0,1);vert(c+a-b,n,f,1,1);
        vert(c+a+b,n,f,1,0);vert(c-a+b,n,f,0,0);
        m.quad(j,j+1,j+2,j+3);
    }
    void prism(V3 c,V3 a,V3 b,V3 d,Finish f) {
        face(c+d,a,b,f);face(c-d,-a,b,f);
        face(c+a,b,d,f);face(c-a,-b,d,f);
        face(c+b,d,a,f);face(c-b,-d,a,f);
    }
    void box(V3 c,V3 scale,Finish f){
        prism(c,X*(scale.x*.5f),Y*(scale.y*.5f),Z*(scale.z*.5f),f);
    }
    void tube(V3 p,V3 q,float r,Finish f,int count=12,float taper=1.f,bool capped=false) {
        V3 axis=normalize(q-p);
        V3 a=normalize(cross(axis,abs(axis.y)<.95f?Y:X));
        V3 b=cross(axis,a);
        u32 base=m.nv;
        for(int j=0;j<count;++j){
            float t=TAU*float(j)/float(count);
            V3 n=a*cos(t)+b*sin(t);
            vert(p+n*r,n,f);vert(q+n*(taper*r),n,f);
        }
        for(int j=0;j<count;++j){
            u32 i=base+2*j,k=base+2*((j+1)%count);
            m.quad(i,k,k+1,i+1);
            if(capped && j>0 && j<count-1){m.tri(base,k,i);m.tri(base+1,i+1,k+1);}
        }
    }
    void plate(V3 c,V3 halfW,V3 halfH,float lo,float hi,float intensity) {
        V3 n=normalize(cross(halfW,halfH));u32 p=m.nv;
        Finish f{{1,1,1},.5f,0.f,intensity,3};
        float u0=.0005f,u1=.9995f;
        lo=(lo+1.f)/1024.f;hi=(hi-1.f)/1024.f;
        vert(c-halfW-halfH,n,f,u0,hi);vert(c+halfW-halfH,n,f,u1,hi);
        vert(c+halfW+halfH,n,f,u1,lo);vert(c-halfW+halfH,n,f,u0,lo);
        m.quad(p,p+1,p+2,p+3);
    }
    void arch(float x,float z) {
        V3 foot{x,0,z};
        tube(foot,foot+Y*.16f,.27f,beam,16,1,true);
        tube(foot+Y*.16f,foot+Y*.87f,.196f,beam,16,.73f);
        tube(foot+Y*.87f,foot+Y*5.81f,.13f,beam,16,.69f);
        constexpr float set1[]={.185f,.689f,.843f,1.1f,2.63f,4.5f,5.48f,5.78f};
        for(float h:set1){
            float r=h<.88f?.193f:h>4?.122f:.14f;
            tube(foot+Y*h,foot+Y*(h+.055f),r,brass,16,1,true);
        }
        for(int i=0;i<8;i++){
            float phi=TAU*i/8;
            V3 d=X*cos(phi)+Z*sin(phi);
            tube(foot+d*.128f+Y*.90f,foot+d*.100f+Y*4.48f,.014f,verdigris,6);
        }
        // Long flanged cantilevers free the passenger side of the platform.
        const float span=z-.83f;
        V3 rib={x,5.73f,z-.5f*span};
        box(rib,{.063f,.148f,span+.25f},beam);
        box(rib+Y*.074f,{.185f,.031f,span+.25f},verdigris);
        box(rib-Y*.074f,{.119f,.021f,span+.25f},beam);
        V3 last=foot+Y*3.90f;
        for(int j=1;j<=10;++j){
            float a=PI*.05f*j;
            V3 end=foot+Y*(3.9f+1.76f*sin(a))-Z*(1.76f-1.76f*cos(a));
            tube(last,end,.049f,brass,8);last=end;
        }
        tube({x,4.78f,z},{x,5.67f,z-2.88f},.032f,beam,8);
        lamp({x,5.64f,1.28f},.86f);
    }
    void lamp(V3 p,float drop) {
        tube(p,p-Y*drop,.022f,brass,8);
        V3 q=p-Y*drop;
        tube(q+Y*.13f,q,.067f,brass,18,4.8f,true);
        tube(q,q-Y*.048f,.34f,beam,24,1,true);
        tube(q-Y*.05f,q-Y*.27f,.14f,glass,16,.72f,true);
        tube(q-Y*.27f,q-Y*.30f,.113f,brass,14,1,true);
        for(int j=0;j<5;++j){
            float a=TAU*j/5;
            V3 dir=X*cos(a)+Z*sin(a);
            tube(q+dir*.164f,q+dir*.109f-Y*.277f,.009f,beam,6);
        }
    }
    // Two stationary half cards and one falling, double-sided leaf in
    // each of thirteen cells. The rear face has its own fixed destination.
    void cards(V3 c,bool rear) {
        constexpr float ux=4.72f/2046.f, uy=1.53f/662.f;
        const float sideZ=rear?-1.f:1.f;
        for(int j=0;j<13;++j){
            float x=(348.f+j*127.f+59.5f-1024.f)*ux;
            V3 hinge=c+X*(x*sideZ)+Y*(90.f*uy)+Z*(rear?-.151f:.144f);
            for(int side=-1;side<=1;++side){
                V3 at=hinge+X*(side*56.f*ux)+Z*(.005f*sideZ);
                tube(at-X*.0085f,at+X*.0085f,.013f,rail,10,1.f,true);
            }
            for(int panel=0;panel<(rear?2:3);++panel){
                u32 base=m.nv;
                for(int k=0;k<4;++k){
                    float u=(k==1 || k==2)?1.f:0.f;
                    float radius=k<2?2.f:82.f;
                    V3 root=hinge+X*((u-.5f)*110.f*ux*sideZ);
                    m.vert({root,Z*sideZ,{u,radius*uy},{1,1,1,1},{5.f,float(j),float(panel),rear?.73f:1.04f}});
                }
                m.quad(base,base+1,base+2,base+3);
            }
        }
    }
    void board(){
        V3 c{-4.30f,4.105f,.83f};
        // Ceramic destination head, bronze returns and recessed flap cards.
        box(c,{4.94f,1.74f,.19f},dark);
        box(c-Z*.106f,{4.84f,1.64f,.039f},brass);
        box(c-Z*.130f,{4.808f,1.598f,.025f},beam);
        plate(c-Z*.145f,-X*2.36f,Y*.765f,0,664,.73f);
        box(c+Z*.099f,{4.84f,1.64f,.039f},brass);
        box(c+Z*.122f,{4.808f,1.598f,.025f},beam);
        plate(c+Z*.138f,X*2.36f,Y*.765f,0,664,1.05f);
        cards(c,false);cards(c,true);
        for(int i=0;i<2;++i){
            float s=i?1.f:-1.f;
            V3 wire=c+X*(s*1.94f);
            tube(wire+Y*.855f,wire+Y*1.696f,.034f,brass,10);
            box(wire+Y*.884f,{.297f,.12f,.225f},beam);
            box(wire+Y*1.562f,{.21f,.151f,.196f},beam);
            for(int j=0;j<3;j++){
                V3 b=c+X*(s*2.43f)+Z*.102f+Y*(.801f*(j-1));
                tube(b,b+Z*.024f,.021f,rail,6,1,true);
            }
        }
        box(c+Y*.881f,{5.07f,.052f,.33f},brass);
        box(c+Y*1.628f,{5.55f,.126f,.115f},beam);
        tube(c+X*(-2.64f)+Y*1.637f,c+X*(-2.64f)+Y*1.637f+Z*6.05f,.052f,beam,10);
        tube(c+X*2.64f+Y*1.637f,c+X*2.64f+Y*1.637f+Z*6.05f,.052f,beam,10);
        box(c-Y*.903f,{4.93f,.061f,.195f},beam);
        box(c-Y*.929f,{4.62f,.04f,.106f},glass);
    }
    void platformFloor(){
        Rng random{70007};
        box({0,-.247f,3.56f},{36.f,.404f,7.12f},joint);
        for(int i=-18;i<18;++i){
            const float x=i+.5f;
            for(int k=0;k<7;++k){
                Finish surface=k==0?lip:stone;
                surface.paint*=random.range(.86f,1.02f);
                float size=k==0?.62f:1.07f;
                float z=k==0?.329f:1.185f+(k-1)*1.08f;
                box({x,-.043f,z},{.987f,.084f,size},surface);
            }
            box({x,.002f,.446f},{.99f,.019f,.357f},tile);
            box({x,.002f,.082f},{.99f,.013f,.069f},lip);
            if(i>=-15 && i<15){
                for(int k=0;k<14;k++)for(int l=0;l<4;l++){
                    V3 p{i+.041f+.0707f*k,.011f,.333f+.075f*l};
                    tube(p,p+Y*.014f,.0175f,tile,8,.78f,true);
                }
            }
            box({x,-.197f,.005f},{.983f,.22f,.055f},beam);
            box({x,-.205f,-.025f},{.709f,.033f,.014f},(i%4==0)?pearl:rail);
            if(i%2==0){
                box({x,-1.41f,.315f},{.44f,2.12f,.58f},joint);
                tube({x,-2.47f,.315f},{x,-6.4f,.315f},.32f,stone,10);
            }
        }
        for(int j=-2;j<=2;++j){
            plate({float(j)*6.0f,.004f,.97f},X*1.445f,-Z*.1016f,880,1024,.12f);
        }
    }
    V3 location(float x,float y,float lateral){
        float s=max(0.f,-12.f-x);
        float a=min(s/17.f,1.27f);
        float b=max(0.f,s-17.f*1.27f);
        if(s<=0)return {x,y,-2.f+lateral};
        return {-12.f-(17.f+lateral)*sin(a)-b*cos(a),y,
                -19.f+(17.f+lateral)*cos(a)-b*sin(a)};
    }
    void track(){
        for(int i=-119;i<59;++i){
            float t=i*.64f;
            V3 a=location(t,0,0),b=location(t+.64f,0,0);
            V3 d=normalize(b-a), l=cross(d,Y), c=(a+b)*.5f;
            prism(c-Y*.236f,d*.338f,Y*.19f,l*1.468f,beam);
            prism(a-Y*.015f,d*.088f,Y*.061f,l*1.19f,oak);
            for(int j=-1;j<=1;j+=2){
                float h=.7175f*j;
                V3 from=location(t,.093f,h), to=location(t+.64f,.093f,h);
                prism((from+to)*.5f,d*.345f,Y*.061f,l*.049f,rail);
                prism(a+l*h+Y*.042f,d*.147f,Y*.022f,l*.166f,brass);
                V3 center=c+l*(j*1.27f);
                prism(center,d*.289f,Y*.058f,l*.044f,dark);
                prism(center+Y*.062f,d*.253f,Y*.009f,l*.023f,i%6==0?green:verdigris);
            }
            if(i%7==0)tube(a-Y*.25f,a-Y*6.7f,.5f,stone,12);
        }
    }
    void bench(float x,float z){
        for(int i=0;i<5;++i)box({x,.477f,z-.265f+.122f*i},{2.51f,.072f,.102f},oak);
        for(int i=0;i<4;++i)box({x,.642f+.109f*i,z+.27f+.016f*i},{2.51f,.088f,.062f},oak);
        constexpr float set2[]={-.98f,.98f};
        for(float side:set2){
            V3 c{x+side,0,z};
            constexpr float set3[]={-.187f,.187f};
            for(float k:set3){
                tube(c+Z*k,c+Z*k+Y*.447f,.038f,beam,10);
                tube(c+Z*k,c+Z*k+Y*.067f,.094f,brass,10);
            }
            tube(c+Z*.286f+Y*.393f,c+Z*.38f+Y*1.046f,.036f,beam,9);
            tube(c-Z*.24f+Y*.408f,c+Z*.29f+Y*.408f,.053f,beam,10);
        }
    }
    void station(){
        platformFloor();track();
        constexpr float set4[]={-16.4f,-12.3f,-7.45f,-1.07f,7.65f,11.1f,16.96f};
        for(float x:set4)arch(x,6.88f);
        constexpr float set5[]={.83f,6.88f};
        for(float z:set5){
            tube({-17.96f,5.77f,z},{17.97f,5.77f,z},.075f,verdigris,10);
            tube({-17.96f,5.93f,z},{17.97f,5.93f,z},.039f,brass,10);
        }
        board();
        constexpr float set6[]={-10.f,3.15f,13.7f};
        for(float x:set6){
            V3 c{x,4.45f,.83f};
            box(c,{4.04f,.52f,.11f},beam);plate(c+Z*.064f,X*1.97f,Y*.192f,672,872,.71f);
            plate(c-Z*.064f,-X*1.97f,Y*.192f,672,872,.59f);
            constexpr float trims[]={-1.f,1.f};
            for(float sign:trims){
                box(c+Z*.003f+Y*(sign*.24f),{4.049f,.018f,.142f},brass);
            }
            constexpr float set7[]={-1.53f,1.53f};
            for(float side:set7){
                V3 p=c+X*side;
                tube(p+Y*.241f,p+Y*1.33f,.023f,brass,8);
            }
        }
        bench(-9.4f,3.30f);bench(9.27f,3.7f);bench(15.01f,3.7f);
    }
};
} // namespace train::platform
namespace train {
inline void station_mesh(Mesh& mesh,bool transparent){
    if(!transparent)platform::Builder{mesh}.station();
}
}
