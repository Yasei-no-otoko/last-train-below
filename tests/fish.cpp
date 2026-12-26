// A host-independent rig check. Exports the mesh and poses for headless
// inspection as well as the same checks in native builds and wasm32.
#include "../core/fish.h"
namespace {
using namespace train;
using namespace train::sardine;
Vertex vertices[6400];
u32 indices[40000];
Draw draws[8];
Mesh rig{vertices,indices,6400,40000};
u32 seen[population];
u32 tris;
bool sane(float v){return v==v && abs(v)<1.e5f;}
bool finite3(V3 v){return sane(v.x)&&sane(v.y)&&sane(v.z);}
}
extern "C" const Vertex* fish_vertices(){return vertices;}
extern "C" const u32* fish_indices(){return indices;}
extern "C" const Draw* fish_draws(){return draws;}
extern "C" u32 fish_count(int i){return i==0?rig.nv:i==1?rig.ni:i==2?population:tris;}
extern "C" const FishInstance* fish_step(float t,float x,float open,float reunion,float departure){
    fish_update(t,x,open,reunion,departure);
    return fish_data();
}
extern "C" int fish_build(){
    fish_init();
    if(overflow)return 1;
    rig.nv=0;rig.ni=0;rig.overflow=false;tris=0;
    const u32 start[]={0,2,512,4096,population};
    for(int j=0;j<8;++j){
        int l=j&3;
        u32 first=rig.ni;
        fish_mesh(rig,l,j>=4);
        draws[j]={first,rig.ni-first,start[l],start[l+1]-start[l]};
        tris+=(draws[j].indexCount/3)*draws[j].instanceCount;
    }
    if(rig.overflow || tris>1100000 || tris<600000)return 2;
    for(u32 i=0;i<rig.nv;++i){
        Vertex v=vertices[i];
        if(!finite3(v.p)||!finite3(v.n)||abs(length(v.n)-1)>.0001f)return 3;
        if(!sane(v.uv.x)||!sane(v.uv.y)||v.aux.x<10||v.aux.x>19)return 4;
    }
    for(u32 i=0;i<rig.ni;i+=3){
        if(indices[i]>=rig.nv||indices[i+1]>=rig.nv||indices[i+2]>=rig.nv)return 5;
        V3 a=vertices[indices[i]].p,b=vertices[indices[i+1]].p,c=vertices[indices[i+2]].p;
        if(length(cross(b-a,c-a))<1.e-10f)return 6;
    }
    for(u32 i=2;i<population;++i)seen[i]=0;
    float prow=0,forehead=0,back=0,crown=0;
    for(u32 i=2;i<population;++i){
        u32 j=byDistance[i];
        if(j<2||j>=population||seen[j])return 7;
        seen[j]=1;
        if(i>2&&priority(byDistance[i-1])>priority(j))return 8;
        if(slots[j].size<.1f||slots[j].size>.60f)return 9;
        V3 p=slots[j].home;
        if(p.y>2.82f){
            forehead=min(forehead,p.x);
            crown=max(crown,p.x);
        }
        if(p.y<1.8f){
            prow=min(prow,p.x);
            back=max(back,p.x);
        }
    }
    if(forehead-prow<.77f||back-crown<.22f)return 21;
    return 0;
}
extern "C" int fish_verify(){
    for(int j=0;j<21;++j){
        float v=float(j)/20;
        fish_update(32+2*v,0,v,max(0,(v-.425f)/.575f),-18+2*v);
        u32 wings=0;
        for(u32 i=0;i<population;++i){
            const FishInstance& a=poses[i];
            V3 p=xyz(a.pos),d=xyz(a.dir);
            if(!finite3(p)||!finite3(d)||abs(length(d)-1)>.0001f)return 10;
            if(!sane(a.dir.w)||!finite3(xyz(a.anim))||!sane(a.anim.w))return 11;
            if(i<2||p.z<-1.0f)continue;
            if(abs(p.x)<.815f&&p.y>.85f&&p.y<3.070f)++wings;
            if(j==0&&abs(p.y-2.485f)<.36f&&
               (abs(abs(p.x)-2.16f)<.60f||abs(abs(p.x)-4.224f)<.60f))return 12;
        }
        if((j==0&&wings<80)||(j==20&&wings!=0))return 13;
    }
    V3 previous[2],heading[2],lateral[2];
    for(int frame=-60;frame<=1200;++frame){
        float t=float(frame)/60, depart=t-16, x=-.195f*max(depart,0)*max(depart,0);
        for(int j=0;j<2;++j){
            juvenile(j,34+t,x,1,saturate(1+t/1.15f),depart);
            V3 p=xyz(poses[j].pos),d=xyz(poses[j].dir);
            if(!finite3(p)||!finite3(d)||abs(length(d)-1)>.0001f)return 14;
            if(frame>-60 && length(p-previous[j])>.082f)return 15;
            V3 side=normalize(cross(d,V3{0,1,0}));
            if(frame>-60 && (dot(d,heading[j])<.9945f||dot(side,lateral[j])<.991f))return 16;
            previous[j]=p;heading[j]=d;lateral[j]=side;
        }
        float dist=length(previous[0]-previous[1]);
        if(dist<.37f)return 17;
        if(frame==0 && abs(dist-.497f)>.001f)return 18;
        if(frame>=960 && abs(dist-1.8f)>.08f)return 19;
    }
    V3 p1={-12,1,1.2f},p2={-12.0001f,1,1.2f},d1={-1,0,0},d2=d1;
    rail(p1,d1);rail(p2,d2);
    if(length(p1-p2)>.0002f||dot(d1,d2)<.99999f)return 20;
    return 0;
}
#ifdef FISH_STANDALONE
#include <stdio.h>
int main(){
    int result=fish_build();
    if(!result)result=fish_verify();
    printf("Fish rig %d, %u vertices, %u indices, %u fish, %u triangles\n",
           result,rig.nv,rig.ni,population,tris);
    return result;
}
#endif
