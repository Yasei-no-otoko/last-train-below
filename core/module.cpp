#include "scene.h"
#if defined(__wasm__)
// Bulk-memory intrinsics without a JS memory shim or C runtime.
extern "C" void* memset(void* dst,int b,unsigned int n){
    auto d=static_cast<unsigned char*>(dst);
    for(unsigned i=0;i<n;i++)d[i]=(unsigned char)b;
    return dst;
}
extern "C" void* memcpy(void* dst,const void* src,unsigned int n){
    auto d=static_cast<unsigned char*>(dst);
    auto s=static_cast<const unsigned char*>(src);
    for(unsigned i=0;i<n;i++)d[i]=s[i];
    return dst;
}
#endif
