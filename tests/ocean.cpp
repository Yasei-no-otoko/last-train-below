#include "../core/ocean.h"
#include "../core/story.h"
#include "../core/fish.h"
#include "../core/station.h"

namespace {
using namespace train;
using namespace train::ocean;
Vertex vertices[600000];
u32 indices[3200000];
Mesh testMesh{vertices,indices,600000,3200000};
u32 firstTransparent;
u32 firstTransVertex;
bool finite(float a){return a==a&&abs(a)<1.e6f;}
Frame frame;
V4 subjects[2];
float boundedMse,linearMse;
void reconstruction_test(){
    // Translate a smooth density profile by 1/2 cell. Inspect only the
    // interior. Compare the bounded and linear methods to the exact shift.
    for(int j=0;j<Wake::H;++j)for(int i=0;i<Wake::W;++i) {
        float g=.5f+.44f*sin(.553f*i+.343f*j);
        wake.next[Wake::id(i,j)]={0,0,g};
    }
    boundedMse=linearMse=0.f;
    for(int j=2;j<Wake::H-2;++j)for(int i=2;i<Wake::W-2;++i) {
        V2 x{i-.5f,j-.5f};
        float exact=.5f+.44f*sin(.553f*x.x+.343f*x.y);
        float linear=Wake::sample(wake.next,x).d;
        float bounded=Wake::reconstruct(wake.next,x).d;
        linearMse+=sq(exact-linear);
        boundedMse+=sq(exact-bounded);
    }
    linearMse/=float((Wake::W-4)*(Wake::H-4));
    boundedMse/=float((Wake::W-4)*(Wake::H-4));
}
}
extern "C" const Frame* ocean_frame(float t){
    Story story{};
    story.evaluate(frame,t,1.f/60.f,Film|Reset,0,0,3840,2160,0,0);
    for(int j=0;j<2;++j) {
        sardine::juvenile(j,t,frame.time.w,frame.time.x,frame.time.y,frame.time.z);
        subjects[j]=sardine::poses[j].pos;
    }
    return &frame;
}
extern "C" const V4* ocean_subjects(){return subjects;}
extern "C" int ocean_append_station(){
    station_mesh(testMesh,false);
    return testMesh.overflow?1:0;
}
extern "C" u32 ocean_build() {
    testMesh.nv=testMesh.ni=0;
    testMesh.overflow=false;
    ocean_mesh(testMesh,false);
    firstTransparent=testMesh.ni;
    firstTransVertex=testMesh.nv;
    ocean_mesh(testMesh,true);
    return testMesh.overflow?1u:0u;
}
extern "C" u32 ocean_count(int k) {
    return k==0?testMesh.nv:k==1?testMesh.ni:k==2?firstTransVertex:firstTransparent;
}
extern "C" const Vertex* ocean_vertices(){return vertices;}
extern "C" const u32* ocean_indices(){return indices;}
extern "C" int ocean_check(){
    if(testMesh.overflow||testMesh.nv<100000)return 1;
    u32 kinds=0, whaleVertices=0;
    for(u32 i=0;i<testMesh.nv;++i){
        Vertex v=vertices[i];
        if(!finite(v.p.x)||!finite(v.p.y)||!finite(v.p.z)||!finite(v.n.x)||!finite(v.n.y)||!finite(v.n.z))return 2;
        if(!finite(v.uv.x)||!finite(v.uv.y)||!finite(v.color.x)||!finite(v.color.y)||!finite(v.color.z)||!finite(v.color.w))return 3;
        if(!finite(v.aux.x)||!finite(v.aux.y)||!finite(v.aux.z)||!finite(v.aux.w))return 4;
        int id=int(v.aux.x);
        if(id<20||id>37||id!=v.aux.x)return 5;
        if(id==37)++whaleVertices;
        kinds|=1u<<(id-20);
        if((i>=firstTransVertex)!=(id>=31&&id<=33))return 6;
        if(id!=33&&abs(length(v.n)-1)>.006f)return 7;
        if(id>=22&&id<=24&&v.p.y>=-.5f&&v.p.y<4.67f&&clearance(v.p.x,v.p.z)<2.42f)return 8;
        if(v.p.y>=20.0f)return 9;
    }
    if(kinds!=(1u<<18)-1u)return 10;
    if(testMesh.nv-whaleVertices>480000||whaleVertices>2300)return 1;
    for(u32 i=0;i<testMesh.ni;i+=3){
        u32 a=indices[i],b=indices[i+1],c=indices[i+2];
        if(a>=testMesh.nv||b>=testMesh.nv||c>=testMesh.nv)return 11;
        if(i<firstTransparent&&(a>=firstTransVertex||b>=firstTransVertex||c>=firstTransVertex))return 12;
        if(vertices[a].aux.x!=vertices[b].aux.x||vertices[b].aux.x!=vertices[c].aux.x)return 13;
        if(a==b||a==c||b==c)return 14;
        if(i<firstTransparent) {
            V3 area=cross(vertices[b].p-vertices[a].p,vertices[c].p-vertices[a].p);
            if(dot(area,area)<1.e-18f)return 23;
        }
    }
    // The bounded filter reproduces constants and rejects under/overshoot.
    for(auto &q:wake.next)q={.37f,-.25f,.69f};
    for(int i=-7;i<67;++i) {
        auto c=Wake::reconstruct(wake.next,{i*.73f,i*.432f});
        if(abs(c.d-.69f)>.00001f||abs(c.u-.37f)>.00001f||abs(c.v+.25f)>.00001f)return 15;
    }
    if(Wake::bounded(-.01f,.43f,0,1,.3f,.4f,false)!=.43f)return 16;
    if(abs(Wake::bounded(.8f,.43f,0,1,.3f,.4f,true)-.45f)>.00001f)return 17;
    int moved=0;
    for(auto &m:wake.grain){
        if(m.peak>1||m.d0<0||m.d0>m.peak)return 18;
        if(abs(m.key[3].x-m.key[0].x)>.16f)++moved;
    }
    if(moved<50)return 19;
    for(auto &q:wake.old)if(!finite(q.d)||q.d<0||q.d>1)return 20;
    reconstruction_test();
    if(!(boundedMse<linearMse))return 22;
    return 0;
}
#ifndef __wasm__
#include <stdio.h>
int main() {
    if(ocean_build()!=0)return 21;
    int code=ocean_check();
    printf("Ocean %u vertices, %u triangles, %u opaque, result %d\n",
                testMesh.nv,testMesh.ni/3,firstTransparent/3,code);
    printf("Half-cell MSE, bounded %g, linear %g\n",boundedMse,linearMse);
    return code;
}
#endif
