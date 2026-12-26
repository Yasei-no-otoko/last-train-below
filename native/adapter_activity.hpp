// SPDX-License-Identifier: MIT
#pragma once
#include "runtime.hpp"
#include "engine_pressure.hpp"
#include <chrono>
#include <cstddef>
#include <cwchar>
#include <cmath>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>
#include <windows.h>
#include <pdh.h>
#include <pdhmsg.h>

namespace player {
// A pressure signal for our optional offline mode. Sum other clients on
// each physical engine of our adapter. No process handles, names, command
// lines or counter instance strings are retained in logs or output.
class AdapterActivity {
    using Clock=std::chrono::steady_clock;
    PDH_HQUERY query{};
    PDH_HCOUNTER engines{};
    std::wstring deviceMatch, self;
    std::vector<std::max_align_t> scratch;
    Clock::time_point next{};
    gaps::EnginePressure cached{100.,100.};
    unsigned invalidIntervals=0;
public:
    AdapterActivity()=default;
    ~AdapterActivity() { if (query) PdhCloseQuery(query); }
    AdapterActivity(const AdapterActivity&)=delete;
    AdapterActivity& operator=(const AdapterActivity&)=delete;

    void open(const DeviceInfo& device) {
        const auto& id=device.uid;
        if (id.size()!=32 || id.compare(0,16,"0000000000000000")!=0)
            throw std::runtime_error("Missing Windows adapter identity");
        auto needle="_luid_0x"+id.substr(16,8)+"_0x"+id.substr(24,8)+"_phys_0_eng_";
        deviceMatch.assign(needle.begin(),needle.end());
        self=L"pid_"+std::to_wstring(GetCurrentProcessId())+L"_";
        if (query || PdhOpenQueryW(nullptr,0,&query)!=ERROR_SUCCESS ||
            PdhAddEnglishCounterW(query,L"\\GPU Engine(*)\\Utilization Percentage",0,&engines)!=ERROR_SUCCESS ||
            PdhCollectQueryData(query)!=ERROR_SUCCESS)
            throw std::runtime_error("Could not initialize adapter activity");
        // Rate counters need two samples before the first estimate.
        next=Clock::now()+std::chrono::milliseconds(120);
    }
    double codecPercent() const { return cached.codec; }
    gaps::EnginePressure pressure() {
        const auto now=Clock::now();
        if (now<next) return cached;
        if (!engines || PdhCollectQueryData(query)!=ERROR_SUCCESS)
            throw std::runtime_error("Could not collect adapter activity");
        for (int attempt=0;attempt<5;++attempt) {
            DWORD bytes=DWORD(scratch.size()*sizeof(std::max_align_t)), count=0;
            auto* values=bytes?reinterpret_cast<PDH_FMT_COUNTERVALUE_ITEM_W*>(scratch.data()):nullptr;
            const auto status=PdhGetFormattedCounterArrayW(engines,PDH_FMT_DOUBLE|PDH_FMT_NOCAP100,&bytes,&count,values);
            if (status==PDH_CSTATUS_INVALID_DATA && ++invalidIntervals<5) {
                // A rate sample can be missing during instance churn.
                // Block work, reacquire a fresh interval and fail closed
                // if readings don't recover within four more samples.
                next=now+std::chrono::milliseconds(120);
                return cached={100.,100.};
            }
            if (status==PDH_MORE_DATA) {
                // A new instance may appear between the size and data requests.
                if (values) scratch.clear();
                else if (bytes>0 && bytes<=32u*1024*1024) scratch.resize(1+bytes/sizeof(std::max_align_t));
                else break;
                continue;
            }
            if (status!=ERROR_SUCCESS || !values || !count || count>bytes/sizeof(*values)) break;
            gaps::EngineTotals use;
            bool seen=false, missing=false;
            for (DWORD i=0;i<count;++i) {
                const auto& item=values[i];
                if (!item.szName) continue;
                const std::wstring_view name=item.szName;
                const auto at=name.find(L"_luid_");
                if (at==name.npos || _wcsnicmp(item.szName+at,deviceMatch.c_str(),deviceMatch.size())) continue;
                auto tail=name.substr(at+deviceMatch.size());
                size_t engine=0;
                if (tail.empty() || tail.front()<L'0' || tail.front()>L'9') continue;
                while (!tail.empty() && tail.front()>=L'0' && tail.front()<=L'9') {
                    engine=engine*10+size_t(tail.front()-L'0');
                    if (engine>=use.capacity) throw std::runtime_error("GPU engine index out of range");
                    tail.remove_prefix(1);
                }
                if (!tail.starts_with(L"_engtype_")) continue;
                if (name.starts_with(self)) {
                    if (item.FmtValue.CStatus<=1) seen=true;
                    continue;
                }
                // Instance churn can leave a new external client without
                // two observations. Treat an unknown rate as busy for
                // this interval. The next sample can reopen the gate.
                if (item.FmtValue.CStatus>1) { missing=true; continue; }
                const auto value=item.FmtValue.doubleValue;
                if (!std::isfinite(value) || value<0) { missing=true; continue; }
                seen=true;
                use.add(engine,tail,value);
            }
            if (!seen && !missing) break;
            invalidIntervals=0;
            next=now+std::chrono::milliseconds(120);
            cached=missing?gaps::EnginePressure{100.,100.}:use.pressure();
            return cached;
        }
        throw std::runtime_error("No usable engine data for this adapter");
    }
};
} // namespace player
