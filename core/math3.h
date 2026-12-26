#pragma once
// Shared by the offline camera, the player and a freestanding wasm32 build.
#if defined(_MSC_VER)
# include <math.h>
#endif
namespace train {
using u32 = unsigned int;
inline constexpr float PI=3.14159265358979323846f, TAU=6.28318530717958647692f;
inline float min(float a,float b){return a < b ? a : b;}
inline float max(float a,float b){return a > b ? a : b;}
inline float abs(float x){return x < 0 ? -x : x;}
inline float clamp(float a,float l,float h){return min(max(a,l),h);}
inline float saturate(float a){return clamp(a,0.f,1.f);}
inline float mix(float a,float b,float t){return a+(b-a)*t;}
inline float smoothstep(float a,float b,float x){float t=saturate((x-a)/(b-a));return t*t*(3.f-2.f*t);}
#if defined(_MSC_VER)
inline float sqrt(float x){return ::sqrtf(x);}
inline float floor(float x){return ::floorf(x);}
#else
inline float sqrt(float x){return __builtin_sqrtf(x);}
inline float floor(float x){return __builtin_floorf(x);}
#endif
inline float fract(float x){return x-floor(x);}
// Small-angle polynomials keep geometry reproducible without wasm imports.
inline float sin(float x){
    float r=x-TAU*floor(x*(1.f/TAU)+.5f);
    r=min(PI-r,max(-PI-r,r));
    float z=r*r;
    return r*(1.f+z*(-.1666666664f+z*(.0083333294f+z*(-.00019840874f+z*(2.7525562e-6f-z*2.3889859e-8f)))));
}
inline float cos(float x){return sin(x+PI*.5f);}
inline float atan2(float y,float x){
    float a=abs(x),b=abs(y),k=min(a,b)/max(1e-18f,max(a,b)),s=k*k;
    float v=k*(.99997726f+s*(-.33262347f+s*(.19354346f+s*(-.11643287f+s*(.05265332f-.0117212f*s)))));
    if(b>a)v=1.5707963268f-v;
    if(x<0)v=PI-v;
    return y<0?-v:v;
}
inline float exp(float x){
    x=clamp(x,-80.f,80.f);
    int n=(int)floor(x*1.44269504089f+.5f);
    const float z=x-n*.69314718056f;
    union {u32 bits;float f;} power{(u32)(127+n)<<23};
    return power.f*(1.f+z*(1.f+z*(.5f+z*(1.f/6.f+z*(1.f/24.f+z*(1.f/120.f+z/720.f))))));
}
inline float pow(float base,float exponent){
    if(base<=0.f)return exponent==0.f?1.f:0.f;
    union {float f;u32 bits;} u{base};
    int e=int(u.bits>>23)-127;
    u.bits=(u.bits&0x7fffffu)|0x3f800000u;
    float x=(u.f-1.f)/(u.f+1.f),z=x*x;
    return exp(exponent*(e*.69314718056f+2.f*x*(1.f+z*(1.f/3.f+z*(.2f+z*(1.f/7.f+z*(1.f/9.f+z/11.f)))))));
}
struct V2 {float x,y;};
struct V3 {float x,y,z;};
struct V4 {float x,y,z,w;};
inline V3 operator+(V3 a,V3 b){return {a.x+b.x,a.y+b.y,a.z+b.z};}
inline V3 operator-(V3 a,V3 b){return {a.x-b.x,a.y-b.y,a.z-b.z};}
inline V3 operator-(V3 a){return {-a.x,-a.y,-a.z};}
inline V3 operator*(V3 a,V3 b){return {a.x*b.x,a.y*b.y,a.z*b.z};}
inline V3 operator*(V3 a,float b){return {a.x*b,a.y*b,a.z*b};}
inline V3 operator*(float b,V3 a){return a*b;}
inline V3 operator/(V3 a,float b){return a*(1.f/b);}
inline V3& operator+=(V3&a,V3 b){a=a+b;return a;}
inline V3& operator-=(V3&a,V3 b){a=a-b;return a;}
inline V3& operator*=(V3&a,float b){a=a*b;return a;}
inline float dot(V3 a,V3 b){return a.x*b.x+a.y*b.y+a.z*b.z;}
inline V3 cross(V3 a,V3 b){return {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};}
inline float length(V3 a){return sqrt(dot(a,a));}
inline V3 normalize(V3 a){return a/sqrt(max(1.e-30f,dot(a,a)));}
inline V3 mix(V3 a,V3 b,float t){return a+(b-a)*t;}
inline V3 xyz(V4 v){return {v.x,v.y,v.z};}
inline V4 v4(V3 v,float w){return {v.x,v.y,v.z,w};}
struct Rng {
    u32 state;
    u32 bits(){state=state*747796405u+2891336453u;u32 w=((state>>((state>>28u)+4u))^state)*277803737u;return (w>>22u)^w;}
    float next(){return float(bits()>>8)*(1.f/16777216.f);}
    float range(float a,float b){return mix(a,b,next());}
};
} // namespace train
