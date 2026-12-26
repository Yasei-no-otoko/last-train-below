// SPDX-License-Identifier: MIT
#pragma once

#include "runtime.hpp"
#include <windows.h>
#include <dxgi1_4.h>
#include <bit>
#include <charconv>

namespace player {

// Both backends use the OS view of the same adapter. Query after the measured
// interval. CurrentUsage and Budget apply only to this process on node 0.
class VideoTelemetry {
    IDXGIAdapter3* adapter{};
public:
    VideoTelemetry()=default;
    ~VideoTelemetry() {if (adapter) adapter->Release();}
    VideoTelemetry(const VideoTelemetry&)=delete;
    VideoTelemetry& operator=(const VideoTelemetry&)=delete;

    void open(const DeviceInfo& device) noexcept {
        const auto& id=device.uid;
        if (id.size()!=32 || id.compare(0,16,"0000000000000000")) return;
        uint64_t low{};
        auto [ptr,err]=std::from_chars(id.data()+16,id.data()+id.size(),low,16);
        if (err!=std::errc() || ptr!=id.data()+id.size()) return;
        IDXGIFactory4* factory{};
        if (FAILED(CreateDXGIFactory2(0,IID_PPV_ARGS(&factory)))) return;
        factory->EnumAdapterByLuid(std::bit_cast<LUID>(low),IID_PPV_ARGS(&adapter));
        factory->Release();
    }
    void sample(Trace& t) const noexcept {
        if (!adapter) return;
        DXGI_QUERY_VIDEO_MEMORY_INFO v{};
        if (FAILED(adapter->QueryVideoMemoryInfo(0,DXGI_MEMORY_SEGMENT_GROUP_LOCAL,&v))) return;
        t.vramAvailable=true;
        t.vramBytes=v.CurrentUsage;
        t.budgetBytes=v.Budget;
    }
};

} // namespace player
