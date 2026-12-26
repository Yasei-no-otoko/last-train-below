// SPDX-License-Identifier: MIT
// CPU only. No platform APIs, real sleeps, worker threads, or renderer.
#include "../native/capture_gaps.hpp"
#include "../native/engine_pressure.hpp"
#include <array>
#include <bit>
#include <cstdio>
#include <limits>
#include <string_view>

using namespace player::gaps;
static void expect(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}
template<class F> static void mustFail(F f) {
    bool failed=false;
    try { f(); } catch (const std::runtime_error&) { failed=true; }
    expect(failed,"expected a fatal failure");
}
static Reading memory(uint64_t room, uint64_t usage=1152, uint64_t spare=2048) {
    return {room*MiB,usage*MiB,(usage+spare)*MiB};
}
struct Mock {
    MemoryGate gate;
    int64_t time=0;
    int reads=0, waits=0;
    template<class F> Outcome wait(Phase phase, F reader) {
        return gate.awaitRoom(phase,[&] { ++reads; return reader(time); },
            [&] { return time; },[&](int ms) {
                expect(ms==125,"unexpected polling or spin");
                ++waits; time+=ms;
            });
    }
};

static void codecWindows() {
    constexpr auto codec=L"_engtype_Video Codec 0";
    for (auto unknown:{L"",L"Video Codec 1",L"_engtype_Video Codec ",L"_engtype_Video Codec -1",
                       L"_engtype_Video Codec 1#1",L"_engtype_Video Encode",L"_engtype_High Priority 3D",
                       L"_engtype_Compute 1",L"_engtype_Copy",L"_engtype_Video Codec 2 3D"})
        expect(!numberedCodec(unknown),"ambiguous engine label");
    expect(numberedCodec(codec) && numberedCodec(L"_engtype_Video Codec 12"),"codec labels");
    EngineTotals load;
    load.add(14,codec,31.);
    load.add(14,codec,30.);
    expect(load.pressure().ordinary==61. && !load.pressure().codec,"missing ordinary reading");
    load.add(0,L"_engtype_3D",8.);
    load.add(10,L"_engtype_High Priority 3D",10.);
    load.add(1,L"_engtype_Copy",3.);
    load.add(15,L"_engtype_Video Codec 1",46.);
    expect(load.pressure().ordinary==10. && load.pressure().codec==61.,"wrong maximum per engine");
    load.add(10,L"_engtype_High Priority 3D",32.);
    expect(load.pressure().ordinary==42.,"missed other graphics work");
    load.add(14,L"_engtype_Compute",0.);
    expect(load.pressure().ordinary==61. && load.pressure().codec==46.,"mixed engine index");
    mustFail([&]{load.add(256,codec,1.);});
    for (double x:{-1.,std::numeric_limits<double>::infinity(),std::numeric_limits<double>::quiet_NaN()}) {
        mustFail([&]{load.add(14,codec,x);});
        Mock invalid;
        mustFail([&]{invalid.wait(Phase::Acquire,[&](auto){
            auto r=memory(4096); r.codecPercent=x; return r;
        });});
    }
    auto sample=[](double gpu,double vc,uint64_t room=4096,uint64_t spare=2048) {
        auto r=memory(room,1152,spare); r.otherPercent=gpu; r.codecPercent=vc; return r;
    };
    for (int ceiling=1;ceiling<=99;++ceiling) {
        expect(allowedDuty(ceiling,0,24.99)==std::min(ceiling,84),"idle codec");
        expect(allowedDuty(ceiling,-1,25.)==std::min(ceiling,52),"codec pacing");
        expect(allowedDuty(ceiling,0,74.99)==std::min(ceiling,52),"no boost under video load");
        expect(allowedDuty(ceiling,0,75.)==std::min(ceiling,36),"busy codec");
    }
    Mock start;
    auto acquire=start.wait(Phase::Acquire,[&](auto t) {
        return t<500?sample(8,80):t<1000?sample(25,61):sample(10,61);
    });
    expect(!acquire.handoff && acquire.elapsedMs==1375,"media startup dwell");
    Mock running;
    auto open=running.wait(Phase::Submit,[&](auto){return sample(39,84,2304,768);});
    expect(!open.handoff && !open.sleeps,"lost available media window");
    for (auto blocked:{sample(40,61),sample(8,85),sample(8,61,2303),sample(8,61,4096,767)}) {
        Mock m;
        auto pause=m.wait(Phase::Submit,[&](auto t){
            if (!t) return blocked;
            if (t<500) return sample(10,80);
            if (t<1000) return sample(10,61,2559);
            if (t<1500) return sample(10,61,2560,895);
            return sample(10,61,2560,896);
        });
        expect(!pause.handoff && pause.elapsedMs==1750,"media reopening thresholds");
    }
    Mock busy;
    auto release=busy.wait(Phase::Submit,[&](auto){return sample(12,95);});
    expect(release.handoff && release.elapsedMs==120000,"saturated codec");
}
static void boundaries() {
    for (int ceiling=1;ceiling<100;++ceiling) {
        expect(allowedDuty(ceiling,0)==std::min(ceiling,84),"post-wait ceiling");
        expect(allowedDuty(ceiling,2999)==std::min(ceiling,84),"short window");
        expect(allowedDuty(ceiling,3000)==std::min(ceiling,64),"sustained ceiling");
        expect(allowedDuty(ceiling,-1)==std::min(ceiling,64),"no recent pause");
    }
    Mock active;
    auto restart=active.wait(Phase::Submit,[](auto t){
        auto r=memory(4096);
        r.otherPercent=t<2000?98.:t<3000?25.:12.;
        return r;
    });
    expect(!restart.handoff && active.time==3250,"activity gate or dwell");
    auto closed=active.wait(Phase::Submit,[](auto){
        auto r=memory(4096);
        r.otherPercent=40.;
        return r;
    });
    expect(closed.handoff && closed.elapsedMs==120000,"busy handoff");
    Mock retained;
    auto late=retained.wait(Phase::Submit,[](auto t){
        auto r=memory(t<25000?1350:4096);
        r.otherPercent=t<25000?90.:7.;
        return r;
    });
    expect(!late.handoff && retained.time==25250,"retain sum through a long busy period");
    for(double invalid:{-1.,std::numeric_limits<double>::infinity(),std::numeric_limits<double>::quiet_NaN()}) {
        mustFail([&]{ active.wait(Phase::Submit,[&](auto) {
            auto r=memory(4096);
            r.otherPercent=invalid;
            return r;
        });});
    }
    Mock a;
    auto started=a.wait(Phase::Acquire,[](auto) {return memory(3072,0,2048);});
    expect(!started.handoff && a.time==375 && a.reads==4,"acquire dwell");
    auto open=a.wait(Phase::Setup,[](auto) {return memory(1792,1152,512);});
    expect(!open.handoff && !open.sleeps,"open window");
    Mock b;
    auto unavailable=b.wait(Phase::Acquire,[](auto) {return memory(4096,0,2047);});
    expect(unavailable.handoff && b.time==3600000 && b.waits==28800,"bounded startup");
    for (auto r:{memory(511),memory(4096,1152,511),memory(0),
                 Reading{UINT64_MAX,UINT64_MAX-1,UINT64_MAX},memory(4096,1152,0)}) {
        Mock m;
        auto out=m.wait(Phase::Submit,[&](auto){return r;});
        expect(out.handoff && !out.sleeps,"critical pressure");
    }
    for (auto r:{memory(512),memory(1023),memory(1024),memory(1536),memory(1663)}) {
        Mock m;
        auto out=m.wait(Phase::Submit,[&](auto){return r;});
        const int limit=r.freeBytes<1024*MiB?12000:120000;
        expect(out.handoff && out.elapsedMs==limit && m.waits==limit/pollMs,"bounded handoff");
    }
    Mock m;
    auto transient=m.wait(Phase::Submit,[](auto t) {
        if (t==250 || t==500) return memory(2048);
        if (t>=6000) return memory(2048,1152,640);
        return memory(614);
    });
    expect(!transient.handoff && m.time==6250,"ignore brief spike");
    Mock p;
    p.wait(Phase::Setup,[](auto) {return memory(3072,1280);});
    auto restored=p.wait(Phase::Submit,[](auto t) {
        if (t<2000) return memory(2560,128); // 1152 MiB counted as restoration
        if (t<4000) return memory(4096,128,1550); // only 398 MiB remains
        return memory(3520,128);
    });
    expect(!restored.handoff && restored.elapsedMs==4250,"eviction is not extra capacity");
    Mock jitter;
    auto interrupted=jitter.wait(Phase::Submit,[](auto t){
        return memory((t/pollMs)%3?3900:1024);
    });
    expect(interrupted.handoff && jitter.time==120000,"flickering windows must time out");
    Mock stall;
    auto stale=stall.wait(Phase::Submit,[&](auto t){
        if (!t) stall.time=800;
        return memory(4096);
    });
    expect(!stale.handoff && stale.sleeps==3,"a slow query must not open a window");
}
static void faults() {
    for (int fault=0;fault<7;++fault) {
        Mock m;
        mustFail([&] {
            m.wait(Phase::Submit,[&](auto t) {
                if (t==1000) {
                    if (fault==0) throw std::runtime_error("PDH missing");
                    if (fault==1) throw std::runtime_error("DXGI missing");
                    if (fault==2) return Reading{4096*MiB,0,0};
                    validateCompletion(7,fault==3?UINT64_MAX:fault==4?6:7,fault==5,fault!=6);
                }
                return memory(768);
            });
        });
        expect(m.time==1000 && m.reads==1+1000/pollMs,"fatal error must stop on the first bad observation");
    }
    mustFail([] {validateCompletion(UINT64_MAX,UINT64_MAX,false,true);});
    mustFail([] {
        MemoryGate g;
        g.awaitRoom(Phase::Submit,[]{return memory(800);},[]{return 0;},[](int){});
    });
    validateCompletion(0,0,false,true);
}

using Pixel=std::array<float,4>;
static void expose(Pixel& p,int sample) {
    // Non-associative test values covering small and bright contributions.
    for (unsigned channel=0;channel<p.size();++channel) {
        unsigned x=(unsigned(sample)+19u*channel)*1664525u+1013904223u;
        p[channel]+=std::bit_cast<float>(0x32000000u+(x%0x12800000u));
    }
}
enum class Model { Post, Before, Evict };
struct Cycle {
    Model model;
    int peak, busy;
    bool idle(int64_t t) const {return t%10000<4000;}
    Reading operator()(int64_t t) const {
        const int baseline=idle(t)?peak:busy;
        const int use=model==Model::Evict?std::min(1152,std::max(0,baseline-640)):1152;
        const int room=model==Model::Post?baseline:std::max(0,baseline-use);
        return memory(room,use,3072);
    }
};

static bool simulate(Cycle c,int spp,int phase,int gpuPerGroup,int duty,bool verbose) {
    Mock m;
    m.time=phase;
    // The cycle describes memory during the exposure. The gate sees
    // the full working set once before any eviction is simulated.
    m.wait(Phase::Setup,[](auto){return memory(3072);});
    int samples=0,gaps=0,groups=0,spill=0;
    Pixel target{},reference{};
    for (int i=0;i<spp;++i) expose(reference,i);
    auto result=[&](bool complete) {
        if (verbose) std::printf("mode=%s high=%d low=%d spp=%d groups=%d gaps=%d "
            "elapsed_ms=%lld crossing_ms=%d done=%d handoff=%d\n",
            c.model==Model::Post?"loaded":c.model==Model::Before?"before":"evict",
            c.peak,c.busy,spp,groups,gaps,static_cast<long long>(m.time-phase),
            spill,samples,int(!complete));
        if (complete) {
            expect(samples==spp,"incomplete exposure");
            for (unsigned i=0;i<4;++i)
                expect(std::bit_cast<uint32_t>(reference[i])==std::bit_cast<uint32_t>(target[i]),
                       "FP32 sample order changed");
        }
        return complete;
    };
    for (;;) {
        auto decision=m.wait(Phase::Submit,c);
        if (decision.handoff) return result(false);
        if (decision.sleeps) ++gaps;
        expect(c.idle(m.time),"work issued in a low-memory window");
        if (samples==spp) return result(true); // readback gate
        // The admission decision cannot predict a change mid-group.
        spill+=std::max(0,int(m.time%10000)+gpuPerGroup-4000);
        for (int i=0;i<4 && samples<spp;++i) expose(target,samples++);
        ++groups;
        m.time+=gpuPerGroup*100/duty;
    }
}

// A counter can lag the real pressure. Quantify the residual overlap
// instead of assuming a read protects the following four samples.
static void lagSweep() {
    const Cycle real{Model::Post,4096,768};
    for (int lag:{0,125,250,500}) {
        int startsWhileBusy=0,overlap=0,maxLate=0,starts=0;
        for (int offset=0;offset<10000;offset+=125) {
            Mock m;
            m.time=offset+10000;
            for (int group=0;group<128;++group) {
                auto decision=m.wait(Phase::Submit,[&](auto t){return real(t-lag);});
                expect(!decision.handoff,"lag simulation failed to progress");
                const int pos=int(m.time%10000);
                ++starts;
                if (pos>=4000) ++startsWhileBusy;
                const int busy=std::min(64,std::max(0,pos+64-4000));
                overlap+=busy;
                if (busy) maxLate=std::max(maxLate,pos+64-4000);
                m.time+=160;
            }
        }
        if (!lag) expect(!startsWhileBusy,"unexpected delayed start");
        expect(maxLate<=lag+64,"single-group overlap bound");
        std::printf("lag_ms=%d groups=%d low_starts=%d overlap_ms=%d max_late_ms=%d\n",
                    lag,starts,startsWhileBusy,overlap,maxLate);
    }
}
int main() try {
    codecWindows();
    std::puts("PASS engine grouping, codec pacing, memory headroom and saturated media");
    boundaries();
    faults();
    lagSweep();
    for (int n:{256,512,1024,4096}) {
        for (int lo:{614,1536})
            expect(simulate({Model::Post,4096,lo},n,0,64,40,true),"expected resumable curve");
    }
    for (int offset=0;offset<10000;offset+=73) {
        for (int g:{32,64,120,200}) {
            for (int n:{2,8,256,512,1024}) {
                expect(simulate({Model::Post,3072,1536},n,offset,g,45,false),"post-load sweep");
                expect(simulate({Model::Evict,3072,614},n,offset,g,45,false),"eviction sweep");
            }
        }
    }
    for (int lo:{614,1024,1536})
        expect(!simulate({Model::Before,4096,lo},512,0,64,40,true),"critical floor ignored");
    expect(simulate({Model::Evict,4096,614},512,0,64,40,true),"eviction model");
    expect(simulate({Model::Evict,3072,614},512,0,64,40,true),"low idle headroom");
    std::puts("PASS guard boundaries, failure paths, 5480 phased exposures and FP32 order");
} catch (const std::exception& e) {
    std::fprintf(stderr,"Gap test failed (%s)\n",e.what());
    return 1;
}
