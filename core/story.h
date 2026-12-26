#pragma once
#include "math3.h"

namespace train {
// World XYZ in metres. The eye basis is orthonormal even as the platform
// bends away. The camera lives in the WASM module so both films are replays.
struct Frame {
    V4 right,up,forward,eye;
    V4 time,lens,light,modes;
    V4 prevRight,prevUp,prevForward,prevEye,prevTime,prevLens,extra,misc;
};
static_assert(sizeof(Frame)==256);
enum Control : int { Hold=1, Film=2, Reset=4, HDR=8, Light=16, Pause=32, Offline=64, Inspect=128, Sign=256, DebugAO=512, Conventional=1024, DisableAO=2048 };
struct Shot { float t; V3 eye,look; float fovy; };
inline constexpr Shot cuts[]={
    // An immediately readable silhouette. Drift past the platform edge.
    { 0, { 5.6f,1.52f,7.25f}, {.05f,2.33f,-.63f}, 48.f},
    { 4, { 2.77f,1.84f,5.72f},{.06f,2.07f,-.52f},45.f},
    { 7, { .4f,1.6f,4.27f},{-.36f,2.13f,-.42f},42.f},
    {10.6f, {-3.36f,2.91f,5.67f},{-4.30f,4.10f,.93f},40.5f},
    {11.7f, {-3.70f,3.06f,5.54f},{-4.30f,4.10f,.93f},39.5f},
    {13.5f, {-4.27f,3.28f,5.41f},{-4.30f,4.10f,.93f},39.3f},
    {14.65f, {-4.41f,3.29f,5.42f},{-4.30f,4.10f,.93f},39.5f},
    {18.6f, {-1.41f,1.81f,3.70f},{.30f,1.93f,-.15f},40.f},
    {21.6f, {-.44f,1.58f,3.20f},{.36f,1.92f,-.09f},41.f},
    {26.0f, {1.83f,1.20f,2.50f},{.84f,1.67f,.38f},32.f},
    {29.5f, {1.34f,1.62f,2.96f},{.25f,1.95f,-.32f},41.f},
    {31.5f, { .56f,1.74f,3.92f},{.08f,1.99f,-.47f},42.f},
    {34.4f, {-.14f,1.78f,2.38f},{0,1.928f,-.22f},29.8f},
    {37.8f, {-.92f,1.92f,2.86f},{0,2.f,0},35.f},
    {40.8f, {1.72f,1.44f,3.92f},{1.56f,2.04f,-.20f},39.f},
    {45.6f, {7.82f,1.70f,4.40f},{9.53f,1.94f,-.37f},44.f},
    {49.8f, {17.6f,2.85f,5.31f},{16.95f,2.0f,-1.35f},52.f},
    {53.2f, {21.83f,3.8f,5.24f},{13.70f,1.96f,-2.f},45.f},
    {57.5f, {14.4f,3.17f,.19f},{5.85f,1.71f,-2.22f},39.f},
    {61.0f, {3.8f,3.04f,-1.05f},{-7.18f,2.05f,-2.44f},39.f},
    {64.5f, {-7.77f,3.34f,-2.07f},{-21.80f,1.83f,-6.45f},38.f},
    {67.55f, {-12.84f,3.65f,-2.36f},{-28.72f,2.45f,-15.82f},34.f},
    {72.0f, {-15.19f,4.33f,-3.32f},{-30.44f,4.6f,-25.15f},41.f}
};
inline Shot camera(float t){
    constexpr int n=int(sizeof(cuts)/sizeof(*cuts));
    int i=0;
    while(i<n-2 && t>cuts[i+1].t)++i;
    const Shot &a=cuts[i>0?i-1:0], &b=cuts[i], &c=cuts[i+1], &d=cuts[i+2<n?i+2:n-1];
    float dt=c.t-b.t,k=saturate((t-b.t)/dt);
    float l=k*k*(3.f-2.f*k), m0=(1.f-k)*(1.f-k)*k*dt/(c.t-a.t),m1=(k-1.f)*k*k*dt/(d.t-b.t);
    return {t,mix(b.eye,c.eye,l)+(c.eye-a.eye)*m0+(d.eye-b.eye)*m1,
            mix(b.look,c.look,l)+(c.look-a.look)*m0+(d.look-b.look)*m1,mix(b.fovy,c.fovy,l)};
}
struct Story {
    float energy=0.f, release=0.f, joinedAt=-1.f, sign=0.f, age=0.f, inspect=0.f, pan=0.f, tilt=0.f;
    bool initialized=false;
    float signAt=-1.f;
    Shot waiting{};
    void evaluate(Frame& out,float t,float dt,int flags,float mx,float my,int w,int h,float jx,float jy) {
        const bool film=(flags&Film)!=0;
        const bool restart=!initialized || flags&Reset;
        if(restart){*this=Story{};initialized=true;}
        if(flags&Pause)dt=0;
        dt=clamp(dt,0.f,.10f);
        float travel,opening,reunion,pressed;
        float tease=.40f*(1.f-smoothstep(0.f,2.15f,t))+.012f*(1.f+cos(1.54f*t));
        Shot shot{};
        if(film){
            shot=camera(t);
            travel=t-50.f;
            opening=tease+.57f*smoothstep(19.55f,20.18f,t)*(1.f-smoothstep(20.18f,21.08f,t));
            opening=mix(opening,1.f,smoothstep(32.f,33.49f,t))*(1.f-smoothstep(40.f,41.46f,t));
            reunion=smoothstep(32.78f,34.f,t);
            pressed=((t>=19.55f&&t<20.1f)||(t>=32&&t<40))?1.f:0.f;
        } else {
            bool down=(flags&Hold)!=0;
            pressed=down?1.f:0.f;
            age+=dt;
            if ((flags&Sign) && !(flags&Pause) && !down && signAt<0.f) signAt=t+.68f;
            const float drag=1.f-exp(-7.f*dt);
            inspect=mix(inspect,((flags&Inspect)&&!down)?1.f:0.f,1.f-exp(-4.5f*dt));
            pan=mix(pan,down?0.f:clamp(mx,-1.f,1.f),drag);
            tilt=mix(tilt,down?0.f:clamp(my,-1.f,1.f),drag);
            sign=mix(sign,((flags&Sign)&&!down)?1.f:0.f,1.f-exp(-3.5f*dt));
            if(joinedAt<0){
                energy=saturate(energy+dt*(down?.56f:-1.0f));
                if(energy>=1.f)joinedAt=t;
            }
            // The interaction step is capped, but the duet follows the
            // scene clock even when a frame takes more than 100 ms.
            const float elapsed=joinedAt<0?-1.f:t-joinedAt;
            travel=elapsed<0?min(-16.001f,t-50.f):elapsed-16.f;
            opening=mix(tease,1.f,smoothstep(0.f,.81f,energy))*(1.f-smoothstep(6.f,7.46f,elapsed));
            reunion=smoothstep(.36f,1.f,energy);
            if(elapsed<0){
                // Keep the departure board in the composition until the
                // viewer commits. The inspection orbit slides forward, clear
                // of the columns, and stays above the tactile paving.
                const float intro=smoothstep(0.f,8.0f,age);
                const float close=smoothstep(.035f,.985f,energy);
                V3 place=mix(cuts[0].eye,V3{4.35f+.21f*sin(t*.27f),1.45f+.10f*sin(t*.5f),6.23f},intro);
                V3 aim=mix(cuts[0].look,V3{-.06f,2.49f,-.38f},intro);
                place.x+=pan*.37f;place.y+=tilt*.16f;
                // Move through the gap between the two foreground kelps
                // before sliding sideways. A straight lerp clips the stipes.
                V3 end{1.12f+5.27f*pan,1.93f+1.37f*tilt,3.85f-.52f*pan*pan};
                V3 a{2.61f,place.y,6.17f}, b{.88f,end.y,3.36f};
                V3 mid=mix(a,b,inspect);
                place=mix(mix(mix(place,a,inspect),mid,inspect),mix(mid,mix(b,end,inspect),inspect),inspect);
                aim=mix(aim,V3{.04f+.35f*pan,2.05f+.38f*tilt,-.15f},inspect);
                shot={t,mix(place,V3{-.14f,1.78f,2.38f},close),
                         mix(aim,V3{0.f,1.928f,-.22f},close),mix(48.f,29.8f,close)};
                float cue=sign*(1.f-close);
                shot.eye=mix(shot.eye,cuts[5].eye,cue);shot.look=mix(shot.look,cuts[5].look,cue);
                float leftFrond=1.f-smoothstep(.38f,2.40f,abs(shot.eye.x+1.21f));
                shot.eye.z-=leftFrond*max(0.f,shot.eye.z-3.91f);
                shot.fovy=mix(shot.fovy,cuts[5].fovy,cue);
                waiting=shot;
            } else {
                shot=camera(elapsed+34.f);
                float blend=smoothstep(0.f,.77f,elapsed);
                shot.eye=mix(waiting.eye,shot.eye,blend);shot.look=mix(waiting.look,shot.look,blend);
                shot.fovy=mix(waiting.fovy,shot.fovy,blend);
            }
        }
        float z=max(travel,0.f);
        float trainX=-.195f*z*z;
        shot.eye+=V3{.026f*sin(t*.5f),.029f*cos(t*.68f),.017f*sin(t*.29f)};
        V3 forward=normalize(shot.look-shot.eye);
        V3 right=normalize(cross(forward,V3{0,1,0}));
        V3 up=cross(right,forward);
        const float a=shot.fovy*PI/360.f;
        Frame newFrame{};
        newFrame.right=v4(right,sin(a)/cos(a));
        newFrame.up=v4(up,float(w)/float(h));
        newFrame.forward=v4(forward,.59f);
        newFrame.eye=v4(shot.eye,t);
        newFrame.time={opening,reunion,travel,trainX};
        newFrame.lens={float(w),float(h),jx,jy};
        // light.w is the split-flap start clock for the board and its Foley.
        newFrame.light=v4(normalize(V3{-.423f+.041f*sin(t*.19f),.82f,-.27f}),film?11.22f:signAt);
        newFrame.modes={flags&HDR?1.f:0.f,flags&Light?1.f:0.f,film?1.f:0.f,float(flags)};
        auto& prior=restart?newFrame:out;
        newFrame.prevRight=prior.right;newFrame.prevUp=prior.up;
        newFrame.prevForward=prior.forward;newFrame.prevEye=prior.eye;
        newFrame.prevTime=prior.time;newFrame.prevLens=prior.lens;
        newFrame.extra={pressed,film?0.f:energy,1.f-smoothstep(20.f,22.f,travel),restart?0.f:1.f};
        newFrame.misc={length(shot.look-shot.eye),sign,dt,age};
        out=newFrame;
    }
};
} // namespace train
