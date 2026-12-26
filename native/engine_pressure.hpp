// SPDX-License-Identifier: MIT
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <stdexcept>
#include <string_view>

namespace player::gaps {

// Match only the numbered Video Codec counters observed on this adapter.
// An unknown, localised or ambiguous label stays in the ordinary group.
// Engines such as Compute may share cores with 3D. Include them all.
inline bool numberedCodec(std::wstring_view label) {
    constexpr std::wstring_view prefix=L"_engtype_Video Codec ";
    if (!label.starts_with(prefix)) return false;
    label.remove_prefix(prefix.size());
    return !label.empty() && std::all_of(label.begin(),label.end(),
        [](wchar_t c){return c>=L'0' && c<=L'9';});
}

struct EnginePressure {
    double ordinary=0, codec=0;
};

// PDH exposes per-client instances. Group by physical engine before
// taking a maximum. A mixed label on any one engine cancels its
// exception, even if the ordinary instance is currently at zero.
class EngineTotals {
public:
    static constexpr std::size_t capacity=256;
private:
    struct Bucket {double rate=0; bool ordinary=false;};
    std::array<Bucket,capacity> buckets{};
    bool hasOrdinary=false;
public:
    void add(std::size_t index,std::wstring_view label,double value) {
        if (index>=capacity || !(value>=0.) || !std::isfinite(value))
            throw std::runtime_error("Invalid GPU engine sample");
        auto& b=buckets[index];
        b.rate+=value;
        if (!numberedCodec(label)) b.ordinary=hasOrdinary=true;
    }
    EnginePressure pressure() const {
        EnginePressure p;
        for (const auto& b:buckets) {
            double& high=(b.ordinary || !hasOrdinary)?p.ordinary:p.codec;
            high=std::max(high,b.rate);
        }
        return p;
    }
};
} // namespace player::gaps
