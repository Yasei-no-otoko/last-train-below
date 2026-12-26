#pragma once
#include "mesh.h"
#include "story.h"
#include "fish.h"
#include "ocean.h"
#include "station.h"
namespace train {
inline constexpr u32 maxverts=880000, maxinds=4096000;
alignas(16) inline Vertex allVerts[maxverts];
alignas(16) inline u32 allIndices[maxinds];
alignas(16) inline Frame uniforms{};
alignas(16) inline FishInstance lastSchool[16384];
inline Mesh mesh{allVerts,allIndices,maxverts,maxinds};
inline Story story{};
inline Draw sections[12];
#if defined(__wasm__)
#define BELOW_API(name) __attribute__((export_name(#name)))
#else
#define BELOW_API(name)
#endif
BELOW_API(init) inline void init(){
    story=Story{};mesh=Mesh{allVerts,allIndices,maxverts,maxinds};
    fish_init();
    for(u32 i=0;i<12;++i){
        u32 j=i%6;
        bool transparent=i>=6;
        auto &d=sections[i];d={mesh.ni,0,0,1};
        if(j==0)station_mesh(mesh,transparent);
        if(j==1)ocean_mesh(mesh,transparent);
        if(j>=2){
            constexpr u32 offsets[5]={0,2,512,4096,16384};
            d.firstInstance=offsets[j-2];d.instanceCount=offsets[j-1]-offsets[j-2];
            fish_mesh(mesh,int(j-2),transparent);
        }
        d.indexCount=mesh.ni-d.firstIndex;
    }
}
BELOW_API(update) inline void update(float t,float dt,int flags,float mx,float my,int w,int h,float jx,float jy){
    bool first=!story.initialized || (flags&Reset);
    story.evaluate(uniforms,t,dt,flags,mx,my,w,h,jx,jy);
    auto st=uniforms.time;
    if(!first)for(u32 i=0;i<16384;i++)lastSchool[i]=fish_data()[i];
    fish_update(t,st.w,st.x,st.y,st.z);
    if(first)for(u32 i=0;i<16384;i++)lastSchool[i]=fish_data()[i];
}
BELOW_API(data) inline void* data(int slot){
    switch(slot){
    case 0:return &uniforms;
    case 1:return allVerts;
    case 2:return allIndices;
    case 3:return fish_data();
    case 4:return lastSchool;
    case 5:return sections;
    default:return nullptr;
    }
}
BELOW_API(size_bytes) inline int size_bytes(int slot){
    if(mesh.overflow)return -1;
    switch(slot){
    case 0:return sizeof(uniforms);
    case 1:return sizeof(Vertex)*mesh.nv;
    case 2:return sizeof(u32)*mesh.ni;
    case 3:case 4:return sizeof(lastSchool);
    case 5:return sizeof(sections);
    default:return 0;
    }
}
} // namespace train
