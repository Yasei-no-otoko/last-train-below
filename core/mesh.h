#pragma once
#include "math3.h"
namespace train {
struct Vertex { V3 p; V3 n; V2 uv; V4 color; V4 aux; };
static_assert(sizeof(Vertex)==64);
struct Draw {u32 firstIndex,indexCount,firstInstance,instanceCount;};
struct Mesh {
    Vertex* vertices;
    u32* indices;
    u32 maxVertices,maxIndices,nv=0,ni=0;
    bool overflow=false;
    u32 vert(Vertex v){if(nv>=maxVertices){overflow=true;return 0;}vertices[nv]=v;return nv++;}
    void tri(u32 a,u32 b,u32 c){if(ni+3>maxIndices){overflow=true;return;}indices[ni++]=a;indices[ni++]=b;indices[ni++]=c;}
    void quad(u32 a,u32 b,u32 c,u32 d){tri(a,b,c);tri(c,d,a);}
};
}
