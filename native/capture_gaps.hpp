// SPDX-License-Identifier: MIT
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <stdexcept>

namespace player::gaps {
constexpr uint64_t MiB=1ull<<20;
constexpr int pollMs=125;
// The user's ceiling can be used in short openings after a pressure
// pause. Sustained work remains capped even on an otherwise idle adapter.
inline int allowedDuty(int ceiling, int64_t sinceResumeMs, double codecPercent=0.) {
    // Codec work can overlap 3D but still competes for memory and power.
    if (codecPercent>=75.) return std::min(ceiling,36);
    if (codecPercent>=25.) return std::min(ceiling,52);
    return std::min(ceiling,sinceResumeMs>=0 && sinceResumeMs<3000?84:64);
}
enum class Phase { Acquire, Setup, Submit };
struct Reading {
    uint64_t freeBytes, usedBytes, budgetBytes;
    double otherPercent=0;
    double codecPercent=0;
};
struct Outcome {
    bool handoff;
    int64_t elapsedMs;
    unsigned sleeps;
};
inline void validateCompletion(uint64_t serial, uint64_t completed, bool errors, bool deviceOK) {
    if (!deviceOK || completed==UINT64_MAX || completed!=serial || errors)
        throw std::runtime_error("Capture gap requires a healthy device and a completed fence");
}

// No driver or clock dependencies. The owner provides a fresh, checked
// adapter reading and sleeps only with a completed fence. One observation
// suffices in an open window. Reopening requires sustained headroom.
class MemoryGate {
    uint64_t peakBytes=0;
public:
    template<class Read, class Millis, class Sleep>
    Outcome awaitRoom(Phase phase, Read read, Millis millis, Sleep sleep) {
        const bool acquire=phase==Phase::Acquire;
        const int64_t limit=acquire?3'600'000:120'000;
        int64_t lowSince=-1;
        const int64_t start=millis();
        int64_t previous=start;
        unsigned good=0, sleeps=0;
        for (;;) {
            const Reading r=read(); // telemetry or device errors propagate
            const int64_t now=millis();
            if (now<previous || (sleeps && now==previous))
                throw std::runtime_error("Invalid capture gap clock");
            if (!r.budgetBytes)
                throw std::runtime_error("Missing capture gap budget");
            if (!std::isfinite(r.otherPercent) || r.otherPercent<0. ||
                !std::isfinite(r.codecPercent) || r.codecPercent<0.)
                throw std::runtime_error("Missing engine activity reading");
            const bool fresh=now-previous<=3*pollMs;
            if (!fresh) good=0;
            const int64_t elapsed=now-start;
            if (elapsed>=limit) return {true,elapsed,sleeps};
            const auto spare=r.budgetBytes-std::min(r.budgetBytes,r.usedBytes);
            bool ready=false;
            if (acquire) {
                // No large allocations yet. Never count shared memory.
                ready=r.freeBytes>=3072*MiB && spare>=2048*MiB &&
                      r.otherPercent<25. && r.codecPercent<80.;
            } else {
                // A genuine process budget problem or near exhaustion
                // releases the scene immediately. Sleeping reserves no
                // right to keep submitting while a resource is paged out.
                if (spare<512*MiB || r.freeBytes<512*MiB)
                    return {true,elapsed,sleeps};
                peakBytes=std::max(peakBytes,r.usedBytes);
                const auto restore=peakBytes-r.usedBytes;
                const auto room=r.freeBytes-std::min(r.freeBytes,restore);
                const auto reserve=spare-std::min(spare,restore);
                // A busy engine alone need not cause us to discard a
                // partial exposure. Long memory pressure is different.
                if (room<1024*MiB || reserve<512*MiB) {
                    if (lowSince<0) lowSince=now;
                    if (now-lowSince>=12'000) return {true,elapsed,sleeps};
                } else lowSince=-1;
                const bool media=r.codecPercent>=25.;
                if (fresh && !sleeps && room>=(media?2304:1664)*MiB &&
                    reserve>=(media?768:512)*MiB && r.otherPercent<40. && r.codecPercent<85.)
                    return {false,elapsed,0};
                ready=room>=(media?2560:1792)*MiB && reserve>=(media?896:640)*MiB &&
                      r.otherPercent<25. && r.codecPercent<80.;
            }
            good=ready && fresh?good+1:0;
            if (good>=(acquire?4u:3u)) return {false,elapsed,sleeps};
            previous=now;
            sleep(pollMs);
            ++sleeps;
        }
    }
};
} // namespace player::gaps
