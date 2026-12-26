// SPDX-License-Identifier: MIT
#include "camera_framing.h"

namespace train::camera_test {
constexpr float dt=1.f/60.f;
void fixtures(Scene& scene){
    // A known positive hit prevents an empty/broken spatial query from
    // appearing to pass every clearance and visibility test.
    scene.begin(0);
    // Use the bare lower part of the plate for the 5 cm fixture. Even
    // at rest the bottom edges of the split flaps project past its face.
    V3 sign=(scene.board.lo+scene.board.hi)*.5f-V3{0,.25f,0};
    V3 p=sign+V3{0,0,.05f};
    Hit h=scene.trace(p,sign-V3{0,0,.10f});
    require(h.material==3&&abs(h.metres-.05f)<.0001f,"missing board intersection");
    require(abs(scene.nearest(p,.2f).metres-.05f)<.0001f,"board proximity");
    require(scene.railClearance({0,.154f,-2.f+.7175f})<.001f,"rail head proximity");
    const auto& first=scene.cards.front();
    V3 hinge=(first.lo+first.hi)*.5f;
    // Sample the first click just before the moving card is horizontal.
    scene.begin(.045f,0);
    Hit card=scene.trace(hinge+V3{0,.028f,.3f},hinge+V3{0,.028f,-.001f});
    require(card.material==5&&card.metres<.20f,"split-flap did not turn");
    // Bound all four levels of detail. Include the maximum height and
    // lateral stretch, the tail wave and the separate pectoral fin sweep.
    for(int k:{2,3,4,5,8,9,10,11}){
        auto batch=sections[k];
        for(u32 i=batch.firstIndex;i<batch.firstIndex+batch.indexCount;++i){
            const auto& v=allVerts[allIndices[i]];
            float u=.5f-v.p.x;
            float fin=int(v.aux.x)==sardine::Fin?.023f*abs(v.uv.y):0.f;
            V3 box{abs(v.p.x)+.23f*fin,1.56f*abs(v.p.y)+.71f*fin,
                   1.15f*abs(v.p.z)+1.32f*(.0057f+.099f*u*u)+fin+.0027f};
            require(length(box)<=.72f,"mesh exceeds school clearance envelope");
        }
    }
}

struct Touch {
    int longest=0,current=0;
    float low=100,high=-100,peak=0;
    void observe(const Frame& f,Sample at) {
        const auto& a=sardine::poses[0];
        const auto& b=sardine::poses[1];
        float gap=length(snout(a)-snout(b));
        const float age=f.time.z+16;
        const bool touching=gap<.005f&&dot(xyz(a.dir),xyz(b.dir))<-.98f;
        current=touching?current+1:0;
        longest=std::max(longest,current);
        if(age>=0&&age<=.62f) {
            require(touching,"reunion interrupted",at);
            float y=.5f*(a.pos.y+b.pos.y);
            low=min(low,y);high=max(high,y);
            peak=max(peak,gap);
        }
    }
    void report(float seconds)const{
        std::printf("  nose contact %.3f s, first .62 s max gap %.4f m, lift %.4f m\n",
                    longest*seconds,peak,high-low);
        require(longest*seconds>=.60f&&longest*seconds<=1.15f,"contact duration outside tolerance");
        require(high-low>.005f&&high-low<.025f,"missing or excessive nod");
    }
};

void film(Scene& scene) {
    Story movie{};
    Frame f{};
    Composition result{};
    Touch contact{};
    for(int i=0;i<4320;++i) {
        float t=i/60.f;
        Frame prior=f;
        movie.evaluate(f,t,dt,Film|(i==0?Reset:0),0,0,3840,2160,0,0);
        Sample at{t,0,0,xyz(f.eye),"film"};
        require(history(f,i?prior:f),"film history",at);
        if(i){
            require(length(at.eye-xyz(prior.eye))<.25f&&dot(xyz(f.forward),xyz(prior.forward))>.995f,
                    "film camera step",at);
        }
        bool board=t>=10.6f&&t<=14.65f;
        int mask=t<7.5f||t>=17.8f?3:0;
        if(t>=23&&t<28)mask=1;
        result.frame(scene,at,f,board,mask,true);
        contact.observe(f,at);
    }
    result.report("Film");
    contact.report(dt);
    require(result.frames==4320&&result.boardFrames>=240&&result.subjects>6000,
            "film coverage");
}

struct Live {
    Story run{};
    Frame f{};
    float clock=0;
    void step(int flags,float x,float y,float delta=dt){
        if(!(flags&Pause))clock+=delta;
        Frame prior=f;
        const bool first=!run.initialized||(flags&Reset);
        run.evaluate(f,clock,delta,flags,x,y,1920,1080,0,0);
        require(history(f,first?f:prior),"live history",{clock,x,y,xyz(f.eye),"input"});
    }
    void check(Scene& scene,Composition& result,const char* stage,float x,float y){
        int mask=f.misc.y<.04f?3:0;
        bool board=f.misc.y>.995f&&f.extra.y<.04f;
        result.frame(scene,{clock,x,y,xyz(f.eye),stage},f,board,mask,false);
    }
    // Both players stop the presentation clock on P. Exercise the ABI's
    // pause bit too, including releasing Space without advancing time.
    void freeze(){
        const Frame saved=f;
        const Story copy=run;
        for(int keys:{Hold|Sign,Inspect|Sign,0,Hold|Inspect}){
            step(Pause|keys,-1,1,.1f);
            require(equal(saved.eye,f.eye)&&equal(saved.forward,f.forward)&&
                    equal(saved.right,f.right)&&equal(saved.up,f.up)&&equal(saved.time,f.time)&&
                    copy.joinedAt==run.joinedAt&&copy.energy==run.energy&&copy.age==run.age&&
                    copy.sign==run.sign&&copy.inspect==run.inspect&&copy.pan==run.pan&&
                    copy.tilt==run.tilt&&f.misc.z==0,"P changed the camera, door or clock");
        }
    }
};

void crossings(Scene& scene){
    Composition results{};
    for(int fps:{10,24,30,60,120}){
        const float delta=1.f/fps;
        Live s{};
        s.step(Reset,0,0,0);
        // A held sign and Shift must both yield to the door. A short hold
        // cancels, even when interrupted by P. Timeouts cannot auto-join.
        for(int i=0;i<fps*55;++i)s.step(0,0,0,delta);
        require(s.f.time.z < -16&&s.f.time.w==0,"idle train departed");
        for(int i=0;i<fps*3;++i){
            int flags=i<fps?Inspect:i<2*fps?Sign:Sign|Inspect;
            s.step(flags,-.625f,-.5f,delta);
            s.check(scene,results,"overlap",-.625f,-.5f);
        }
        for(int i=0;i<fps/2;++i){
            s.step(Sign|Inspect|Hold,1,1,delta);
            s.check(scene,results,"tap",1,1);
        }
        s.freeze();
        for(int i=0;i<fps;++i){
            s.step(0,0,0,delta);
            s.check(scene,results,"cancel",0,0);
        }
        require(s.run.joinedAt<0&&s.f.extra.y==0&&s.f.time.y==0,"short hold failed to cancel");
        for(int i=0;i<fps*2;++i){
            s.step(Sign,1,1,delta);
            s.check(scene,results,"sign",1,1);
        }
        float pressed=s.clock;
        for(int i=0;i<2*fps&&s.run.joinedAt<0;++i){
            if(s.run.energy+.56f*delta>=1)s.freeze();
            auto before=s.f;
            s.step(Hold|Sign|Inspect,-1,1,delta);
            s.check(scene,results,"commit",-1,1);
            require(s.f.extra.y>before.extra.y&&s.f.misc.y<=before.misc.y,
                    "hold failed to take priority");
        }
        float duration=s.run.joinedAt-pressed;
        require(duration>=1.78f&&duration<1.79f+delta&&s.f.time.z==-16&&
                s.f.time.x==1&&s.f.time.y==1,"join timing");
        s.freeze();
        Touch contact{};
        for(int i=0;i<38*fps;++i){
            const int input=i%7==0?Hold|Sign:Inspect;
            s.step(input,1,-1,delta);
            float age=s.clock-s.run.joinedAt;
            require(s.f.time.y==1&&s.f.extra.y==1&&s.f.time.z==age-16,"rejoined or lost progress");
            s.check(scene,results,"joined",1,-1);
            contact.observe(s.f,{s.clock,1,-1,xyz(s.f.eye),"joined"});
            if(i==fps*16)s.freeze();
        }
        std::printf("Hold @ %d Hz  accepted after %.4f s\n",fps,duration);
        contact.report(delta);
        s.step(Reset,0,0,0);
        require(s.run.joinedAt<0&&s.f.time.z<-16&&s.f.extra.y==0&&s.f.extra.w==0&&
                s.f.misc.w==0&&s.f.time.y==0&&s.f.time.w==0,"reset retained join/history");
    }
    results.report("Pause, hold and live departure");
}

void timebase(){
    Live p{};
    p.step(Reset,0,0,0);
    p.step(Hold,0,0,.36f);
    require(p.f.misc.z==.10f&&abs(p.run.energy-.056f)<.00001f,"uncapped input after a stall");
    for(int i=0;i<17;++i)p.step(Hold,0,0,.1f);
    require(p.run.joinedAt==p.clock&&p.f.time.z==-16,"join used interaction age");
    p.freeze();
    p.step(0,0,0,.35f);
    require(abs(p.f.time.z+15.65f)<.0001f&&p.f.misc.z==.10f,"duet lost the presentation clock");
}

// A different wait changes the phase of kelp motion and camera bob. Seek
// directly into the last turn after the transition out of the waiting pose.
void lateTrains(Scene& scene){
    Composition results{};
    for(int joined=2;joined<=178;++joined){
        Live p{};
        p.run.initialized=true;
        p.run.energy=1;
        p.run.joinedAt=float(joined);
        for(int tick=61*30;tick<=72*30;++tick){
            float age=tick/30.f-34;
            p.clock=joined+age;
            p.run.age=p.clock;
            if(tick==61*30)p.run.evaluate(p.f,p.clock,0,0,0,0,1920,1080,0,0);
            p.run.evaluate(p.f,p.clock,0,0,0,0,1920,1080,0,0);
            require(abs(p.f.time.z-(age-16))<.00005f,"late replay time");
            p.check(scene,results,"late",0,0);
        }
    }
    results.report("Departure phase sweep");
}

void sweep(Scene& scene,Composition& result){
    // Native receives the pointer directly. Web applies another time-based
    // ease before passing it to the camera. Exercise both input histories.
    for(bool web:{false,true})for(int period:{1,5,13,37,119}){
        Live p{};
        float x=0,y=0;
        for(int i=0;i<60*24;++i){
            int phase=(i/period)%6;
            int mode=phase==0?Inspect:phase==1?Sign:phase==2?Inspect:phase==3?0:
                     phase==4?Sign:Hold;
            if(mode==Hold&&i%period>30)mode=Inspect;
            float weight=web?1-exp(-dt*5.8f):1;
            x=mix(x,mode==Hold?0:sin(p.clock*2.03f),weight);
            y=mix(y,mode==Hold?0:cos(p.clock*3.51f),weight);
            p.step(mode,x,y);
            p.check(scene,result,web?"web pan":"raw pan",x,y);
        }
    }
}

void controls(Scene& scene) {
    Composition result{};
    Bounds orbit;
    for(float wait:{0.f,9.f,25.f}) {
        Live seed{};
        for(int i=0;i<int(wait*60);++i)seed.step(0,0,0);
        for(int a=-8;a<=8;++a)for(int b=-2;b<=2;++b) {
            float x=a/8.f,y=b/2.f;
            for(int mode:{0,int(Inspect),int(Sign),int(Sign|Inspect)}) {
                Live path=seed;
                for(int j=0;j<278;++j) {
                    int flags=j<30?0:j>=166?Hold:mode;
                    const char* stage=j<30?"idle":j>=166?"hold":
                                      mode==Inspect?"shift":mode==Sign?"sign":"look";
                    if(flags==(Sign|Inspect)){
                        flags=((j-30)/17)%2?Sign:Inspect;
                        stage="alternate";
                    }
                    path.step(flags,x,y);
                    path.check(scene,result,stage,x,y);
                    if(j==165&&mode==Inspect){
                        require(path.run.inspect>.99f,"Shift did not engage");
                        orbit.include(xyz(path.f.eye));
                    }
                    if(j==165&&mode==Sign)require(path.f.misc.y>.995f,"S did not engage");
                }
            }
        }
    }
    sweep(scene,result);
    const V3 span=orbit.hi-orbit.lo;
    require(span.x>9.f&&span.y>2.4f&&result.boardFrames>5000,"orbit or sign coverage");
    std::printf("Inspect range %.3f m across, %.3f m vertically\n",span.x,span.y);
    result.report("Live input");
}
} // namespace train::camera_test

int main(){
    using namespace train::camera_test;
    try{
        Scene scene;
        fixtures(scene);
        film(scene);
        controls(scene);
        crossings(scene);
        timebase();
        lateTrains(scene);
    }catch(const std::exception& e){
        std::fprintf(stderr,"%s\n",e.what());return 2;
    }
    std::puts(errors?"Camera validation failed":"Camera validation passed");
    return errors?1:0;
}
