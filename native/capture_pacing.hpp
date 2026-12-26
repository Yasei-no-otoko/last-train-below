// SPDX-License-Identifier: MIT
#pragma once
#include "runtime.hpp"
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <stdexcept>
#include <thread>
#include <windows.h>
#include <pdh.h>

namespace player {

// Voluntary handoff only. Never use this for errors or a failed GPU wait.
struct CapturePressure final {};

// Query the single adapter that NRI selected. No process enumeration or
// elevated permissions. This complements DXGI's per-process memory budget.
class AdapterMemory {
    PDH_HQUERY query{};
    PDH_HCOUNTER counter{};
    uint64_t capacity=0, lastFree=0;
    using Clock=std::chrono::steady_clock;
    Clock::time_point next{};
public:
    AdapterMemory()=default;
    ~AdapterMemory() {if (query) PdhCloseQuery(query);}
    AdapterMemory(const AdapterMemory&)=delete;
    AdapterMemory& operator=(const AdapterMemory&)=delete;

    void open(const DeviceInfo& device) {
        const auto& id=device.uid;
        if (id.size()!=32 || id.compare(0,16,"0000000000000000") ||
            device.dedicatedBytes<(4ull<<30))
            throw std::runtime_error("GPU sharing needs a Windows adapter with 4 GiB or more");
        capacity=device.dedicatedBytes;
        std::string path="\\GPU Adapter Memory(luid_0x"+id.substr(16,8)+
                         "_0x"+id.substr(24,8)+"_phys_0)\\Dedicated Usage";
        if (query || PdhOpenQueryW(nullptr,0,&query)!=ERROR_SUCCESS ||
            PdhAddEnglishCounterW(query,std::wstring(path.begin(),path.end()).c_str(),0,&counter)!=ERROR_SUCCESS)
            throw std::runtime_error("Could not open adapter memory counter");
    }
    uint64_t available(bool fresh=false) {
        auto now=Clock::now();
        if (!fresh && now<next) return lastFree;
        PDH_FMT_COUNTERVALUE value{};
        if (!counter || PdhCollectQueryData(query)!=ERROR_SUCCESS ||
            PdhGetFormattedCounterValue(counter,PDH_FMT_LARGE|PDH_FMT_NOCAP100,nullptr,&value)!=ERROR_SUCCESS ||
            value.CStatus>1 || value.largeValue<0)
            throw std::runtime_error("Could not read adapter memory counter");
        next=now+std::chrono::milliseconds(250);
        lastFree=capacity-std::min(capacity,uint64_t(value.largeValue));
        return lastFree;
    }
};

inline void waitForMemory(const DeviceInfo& device, int readings) {
    AdapterMemory adapter;
    adapter.open(device);
    int ready=0;
    for (int elapsed=0;elapsed<3600;++elapsed) {
        auto room=adapter.available();
        if (room>=(3072ull<<20)) ++ready;
        else {
            ready=0;
            // A transient lull between two busy scenes is not a good
            // time to allocate a new full-resolution working set.
            readings=40;
        }
        if (ready>=readings) return;
        if (elapsed%60==0) {
            std::fprintf(stderr,"Waiting for GPU memory, %llu MiB free, %d checks\n",
                         static_cast<unsigned long long>(room>>20),elapsed+1);
            std::fflush(stderr);
        }
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }
    throw std::runtime_error("No room for the scene after one hour");
}

// This is a pacing target for our graphics queue timestamps. It is not a
// system-wide load cap. Pause only after the GPU has completed the work.
// Start each group with a fresh clock so a stall cannot earn a later burst.
class CapturePacing {
    using Clock=std::chrono::steady_clock;
    Clock::time_point start{};
    double lastGpuMs=0;
    int duty;
    HANDLE timer{};
public:
    explicit CapturePacing(int percent):duty(percent) {
        if (duty) {
            constexpr DWORD access=TIMER_MODIFY_STATE|SYNCHRONIZE;
            timer=CreateWaitableTimerExW(nullptr,nullptr,CREATE_WAITABLE_TIMER_HIGH_RESOLUTION,access);
            if (!timer) timer=CreateWaitableTimerExW(nullptr,nullptr,0,access);
            if (!timer) throw std::runtime_error("Capture timer unavailable");
            start=Clock::now();
        }
    }
    ~CapturePacing() { if (timer) CloseHandle(timer); }
    CapturePacing(const CapturePacing&)=delete;
    CapturePacing& operator=(const CapturePacing&)=delete;

    // Called after a completed group's checkpoint and before the next
    // group. An idle gap cannot count toward the next group's duty.
    void restartClock() { start=Clock::now(); }
    void limit(int maximum) { duty=maximum; }

    void checkpoint(int completed, int total, double gpuMs) {
        if (!duty || (completed%4 && completed!=total)) return;
        const auto wall=std::chrono::duration<double,std::milli>(Clock::now()-start).count();
        // GPU timestamp intervals can include other work on a busy machine.
        // Bound the delay even if the timestamp clock jumps.
        const double active=std::clamp(gpuMs-lastGpuMs,0.,wall);
        const double rest=std::min(1000.,active*100./duty-wall);
        if (rest>.05) {
            LARGE_INTEGER deadline{};
            deadline.QuadPart=-static_cast<LONGLONG>(rest*10000.);
            if (!SetWaitableTimer(timer,&deadline,0,nullptr,nullptr,FALSE) ||
                WaitForSingleObject(timer,3000)!=WAIT_OBJECT_0)
                throw std::runtime_error("Capture timer wait failed");
        }
        start=Clock::now();
        lastGpuMs=gpuMs;
    }
};
} // namespace player
