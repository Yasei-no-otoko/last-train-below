#pragma once
#include "fish_mesh.h"
#include "fish_school.h"

namespace train {
// pos.w length in metres, dir.w bank in radians, anim = tail phase,
// lateral amplitude, stable colour seed, school band + signal strength.
struct FishInstance { V4 pos,dir,anim; };
static_assert(sizeof(FishInstance)==48);

namespace sardine {
inline FishInstance poses[population];
struct Key {float age; V3 a,da,b,db;};
// Position and velocity in metres relative to the central doorway. The
// opposite vertical arcs keep both faces visible as the juveniles cross.
inline constexpr Key duet[]={
    {0,     {.261f,1.93f,-.23f},{-.024f,0,0},   {-.236f,1.93f,-.23f},{.024f,0,0}},
    {.65f,  {.196f,2.13f,-.04f},{-.31f,.49f,.46f},{-.204f,1.73f,-.16f},{.32f,-.47f,.18f}},
    {1.77f, {-.61f,2.31f,.263f},{-.39f,-.38f,-.026f},{.434f,1.51f,.035f},{.28f,.36f,.04f}},
    {2.5f,  {-.64f,1.82f,.053f},{.39f,-.53f,-.184f},{.436f,2.12f,.136f},{-.31f,.61f,.15f}},
    {3.55f, {.025f,1.565f,.020f},{.86f,.29f,.066f},{.038f,2.48f,.24f},{-.88f,-.25f,-.093f}},
    {4.4f,  {.52f,1.88f,.01f},{.28f,.34f,-.07f},{-.48f,2.27f,.068f},{-.03f,-.51f,-.337f}},
    {5.5f,  {.76f,2.30f,.01f},{.28f,.13f,-.01f},{-.12f,1.78f,-.026f},{.61f,-.22f,.01f}},
    {8.0f,  {2.55f,2.25f,.03f},{1.50f,-.29f,.05f},{2.01f,1.82f,.02f},{1.48f,.31f,.05f}},
    {11.3f, {9.1f,1.71f,.09f},{2.29f,.28f,-.04f},{9.35f,2.21f,.04f},{2.84f,-.21f,.05f}},
    {13.5f, {14.74f,2.13f,.04f},{2.67f,-.18f,-.02f},{16.44f,1.79f,.09f},{3.22f,.14f,-.18f}},
    {14.5f, {17.46f,1.81f,-.03f},{2.24f,-.27f,-.22f},{19.04f,1.87f,-.52f},{1.13f,.06f,-1.86f}},
    {15.3f, {18.93f,1.63f,-.56f},{.39f,-.06f,-1.26f},{19.27f,1.75f,-2.57f},{-.93f,-.21f,-1.77f}},
    {16.f,  {18.66f,1.6f,-1.10f},{-.19f,0,0},{18.66f,1.60f,-2.90f},{-.19f,0,0}},
};
inline void together(int which,float age,V3& p,V3& d){
    constexpr int last=int(sizeof(duet)/sizeof(Key))-1;
    int j=1;
    while(j<last && age>duet[j].age)++j;
    const Key& a=duet[j-1]; const Key& b=duet[j];
    float dt=b.age-a.age, u=saturate((age-a.age)/dt), v=1-u;
    V3 from=which?a.b:a.a, to=which?b.b:b.a, v0=which?a.db:a.da, v1=which?b.db:b.da;
    p=mix(from,to,u*u*(3-2*u))+(v0*v-v1*u)*(dt*u*v);
    d=normalize((to-from)*(6*v*u/dt)+v0*(v*(1-3*u))+v1*(u*(3*u-2)));
}
inline void juvenile(int which,float t,float trainX,float open,float reunion,float depart){
    float size=which?.472f:.522f, phase=which?3.51f:.26f;
    float rise=sin(1.69f*t+phase), shift=sin(.91f*t+.63f*phase);
    float age=depart+16, tail=smoothstep(-1.f,.1f,depart);
    V3 p,d;
    if(age<0){
        float coax=smoothstep(.03f,.91f,open), meet=smoothstep(0,1,reunion);
        V3 idle=which?V3{-.516f+.028f*shift,2.461f+.094f*rise,-.782f+.035f*shift}
                     :V3{.98f+.167f*shift,1.635f+.114f*rise,.589f+.116f*shift};
        V3 approach=which?V3{-.515f,2.057f,-.704f}:V3{.586f,1.812f,.308f};
        p=mix(mix(idle,approach,coax),which?duet[0].b:duet[0].a,meet);
        float k=which?1.f:-1.f;
        d=normalize(V3{k,(-.126f*k+.081f*shift)*(1-meet),
                        (.284f+.16f*coax+.085f*rise)*k*(1-meet)});
    }else{
        // Ease into the first turn without normalizing a near-zero velocity
        // into a one-frame change of heading. Preserve the pose at the join.
        // Let the first bell decay before either fish breaks contact. The
        // circular duet catches the original departure cue at 5.5 seconds.
        float departTouch=max(0.f,age-.695f);
        float q=saturate(departTouch/1.59f);
        float ballet=departTouch*q*(2-q)+.695f*smoothstep(1.48f,5.50f,age);
        together(which,ballet,p,d);
        float nod=smoothstep(0.f,.41f,age)*(1.f-smoothstep(.41f,.99f,age));
        p.y+=.012f*nod;
        d=normalize(mix(V3{which?1.f:-1.f,0,0},d,smoothstep(.02f,.911f,departTouch)));
        d=normalize(mix(d,V3{-1,0,0},smoothstep(-.53f,-.026f,depart)));
        float travel=smoothstep(4.8f,7.5f,age)*(1-smoothstep(12.6f,15.4f,age));
        p.y+=.058f*travel*rise+.039f*tail*rise;
        p.z+=.048f*travel*shift+.017f*tail*shift;
        d=normalize(d+V3{0,.084f*travel*shift,.048f*travel*rise});
    }
    p.x+=trainX;p.z+=2;rail(p,d);
    float bank=.117f*sin(2.65f*t+phase)+.24f*d.y;
    float stillness=smoothstep(.72f,1.f,reunion)*(1.f-smoothstep(.66f,1.8f,age));
    poses[which]={v4(p,size),v4(d,bank),{t*(which?13.21f:12.32f)+phase+.56f*rise,
                  (.86f+.195f*open+.26f*tail)*(1.f-.62f*stillness),which?.781f:.198f,float(Poppy+which)+tail*.85f}};
}
inline void school(float t,float trainX,float open,float depart){
    float speed=smoothstep(-.75f,2.5f,depart);
    float age=depart+16;
    float chorus=smoothstep(0,.29f,age)*(1-smoothstep(3.75f,5.64f,age));
    for(u32 i=2;i<population;++i){
        const Slot& a=slots[byDistance[i]];
        float phase=a.phase, seed=a.seed, k=a.drift;
        float wave=sin(a.home.x*1.51f+a.home.y*.98f+t*1.53f);
        float roll=sin(a.home.x*.93f-a.home.y*1.62f+t*1.99f);
        float pulse=sin(phase+t*(1.615f+.776f*seed));
        float breath=sin(seed*18.3f+t*(2.113f-.435f*seed));
        V3 p=a.home+V3{(.065f*wave+.036f*pulse)*k,
                       (.016f*roll+.010f*pulse)*k,
                       (.027f*roll+.023f*breath)*k};
        V3 d=a.heading+V3{.015f*k*roll,.071f*k*breath,.116f*k*pulse};
        float fan=0;
        if(a.band==float(Wisp)){
            // The quiet inner fish give way, opening a pool of still water
            // around the two warm colours as the juveniles approach.
            float peel=smoothstep(.10f+.16f*seed,.86f+.12f*seed,open);
            float signX=a.home.x<0?-1.f:1.f, signY=a.home.y<1.93f?-1.f:1.f;
            p.x+=signX*peel*(.46f+.21f*seed);
            p.y+=signY*peel*(.26f+.22f*seed);
            p.z-=.18f*peel;
            d.y+=signY*(.23f*peel+.11f*wave);
        }
        if(a.gate!=0){
            // First the two layers surge out of their pockets, then part.
            // The wave travels up the door. Every fish keeps its original ID.
            float offset=.062f*(p.y-.62f)+.03f*seed;
            float part=smoothstep(.036f+offset,.89f+.52f*offset,open);
            fan=4*part*(1-part);
            p.x+=a.gate*part*(1.088f+.041f*wave);
            p.z+=.275f*smoothstep(0,.42f,open)+fan*(.061f+.024f*breath);
            p.y+=fan*(.062f*wave+.024f*pulse);
            d.z+=.21f*fan;
            d.y+=.12f*fan*roll;
        }
        // The nose touch sends a single pressure wave through the school.
        // A brief roll exposes each silver flank before the next fish turns.
        float glimmer=0;
        if(chorus>0){
            float r=length(a.home-V3{0,1.93f,1.67f});
            glimmer=chorus*(1-smoothstep(.06f,.83f,abs(r-3.74f*age)))*(.61f+.24f*seed);
            d.z+=.118f*glimmer;
            p.z+=.039f*glimmer;
        }
        p.x+=trainX;
        rail(p,d);
        float bank=.13f*roll+.08f*wave+.16f*k*pulse+.11f*fan+.343f*glimmer;
        float beat=phase+t*(8.06f+seed*4.67f)+.43f*wave+.61f*breath-.403f*trainX+fan;
        poses[i]={v4(p,a.size),v4(normalize(d),bank),
                  {beat,.69f+.22f*seed+.3f*speed+.29f*fan,seed,a.band+glimmer}};
    }
}
} // namespace sardine
inline FishInstance* fish_data(){return sardine::poses;}
inline void fish_init(){sardine::arrange();}
inline void fish_update(float t,float trainX,float open,float reunion,float depart){
    for(int j=0;j<2;++j)sardine::juvenile(j,t,trainX,open,reunion,depart);
    sardine::school(t,trainX,open,depart);
}
} // namespace train
