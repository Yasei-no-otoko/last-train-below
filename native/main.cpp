// SPDX-License-Identifier: MIT
#include "runtime.hpp"
#include "audio/engine.hpp"
#include "telemetry.hpp"
#include "capture_pacing.hpp"
#include "hud.hpp"
#include <algorithm>
#include <fstream>

#include <windowsx.h>
#include <fcntl.h>
#include <io.h>
#include <chrono>
#include <cmath>
#include <cwctype>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <string_view>

namespace {
namespace fs=std::filesystem;
using namespace player;
using Clock=std::chrono::steady_clock;
using namespace std::string_view_literals;
constexpr int inspectFlag=128, signFlag=256, aoOnly=512, conventional=1024, noAO=2048;

struct Launch {
    Options opt;
    int controls=0;
    float mouseX=0, mouseY=0;
    bool holding=false, fullscreen=false, hidden=false, help=false, automatic=true;
};

fs::path executableDir() {
    std::wstring path(32768,L'\0');
    auto length=GetModuleFileNameW(nullptr,path.data(),DWORD(path.size()));
    if (!length || length>=path.size()) throw std::runtime_error("Cannot resolve application path");
    path.resize(length);
    return fs::path(path).parent_path();
}

void printHelp() {
    std::cout << R"(Last Train Below
  --api dx12|vulkan   GPU backend. Default follows preferred-api.txt next to the executable.
  --width W --height H   Window or capture size. Default window size is 1920 x 1080.
  --film              Play the authored 72-second camera and interaction track.
  --fullscreen        Borderless at native resolution. Default for interactive playback.
  --windowed          Open a window. --light uses this mode unless overridden.
  --hdr --sdr         Interactive playback tries scRGB on active HDR displays.
  --light --mute --no-vsync
  --no-hud            Hide the interactive prompts and loop after departure.
  --inspect --sign --hold --mouse-x X --mouse-y Y
  --ao-only --no-ao --conventional   Diagnostic shading modes.

Offline and measurement options
  --start N --frames N --fps F      Zero-based frame number, count and fixed rate (default 60).
  --capture FILE|-                  Top-down little-endian RGBA16F. No header or row padding.
  --capture-source NAME             Default scene is linear Rec.709, diffuse white = 1.0.
                                     Use present for encoded SDR or linear scRGB display output.
  --samples N --shutter DEGREES     Film capture only. FP32 accumulation with shutter jitter.
  --capture-duty PERCENT            Pace offline film samples using the GPU clock (1 to 99).
  --share-gpu                       Wait for adapter memory and yield it under pressure.
  --capture-gaps                    DX12 only. Pause between sample groups with --share-gpu.
  --benchmark FILE.json             Headless fixed-rate run. Specify --film to follow the film.
  --warmup N --profile              Unmeasured warmup and optional per-pass GPU timestamps.
  --strict-oit                      Check every layer batch before starting postprocessing.
  --shaders DIR --assets DIR        Override shader and asset roots.
  --probe --validation --api-validation --hidden

Controls
  Hold Space or the left button to open the doors. Move the mouse to look around.
  Hold Shift to inspect or S to focus the sign. R restarts. F switches film and live play.
  L switches light window and full quality. P pauses. M toggles audio. H toggles HDR.
  F11 toggles fullscreen. Esc closes the window.
)";
}

Launch arguments(int argc, wchar_t** argv) {
    Launch launch;
    auto& o=launch.opt;
    auto base=executableDir();
    o.shaders=base/L"shaders";
    if (base.filename()==L"native-standalone" && !fs::is_directory(o.shaders))
        o.shaders=base.parent_path()/L"native/shaders";
    o.assets=fs::is_directory(base/L"assets")?base/L"assets":(base/L"../../web/assets").lexically_normal();
    o.hudAtlas=fs::is_directory(base/L"assets")?o.assets/L"hud.bin":(base/L"../../native/hud.bin").lexically_normal();
    o.api="auto";
    bool sizeChosen=false, modeChosen=false, rangeChosen=false;
    for (int i=1;i<argc;++i) {
        auto key=std::wstring_view(argv[i]);
        auto arg=[&]() -> std::wstring {
            if (++i>=argc) throw std::invalid_argument("Missing value for "+fs::path(key).string());
            return argv[i];
        };
        auto number=[&](double lo,double hi) {
            auto s=arg();
            size_t pos=0;
            double n=std::stod(s,&pos);
            if (!std::isfinite(n) || pos!=s.size() || n<lo || n>hi)
                throw std::invalid_argument("Out of range: "+fs::path(key).string());
            return n;
        };
        auto integer=[&](int lo, int hi) {
            auto n=number(lo,hi);
            if (std::floor(n)!=n) throw std::invalid_argument("Expected a whole number");
            return int(n);
        };
        if (key==L"--help" || key==L"-h" || key==L"/?") launch.help=true;
        else if (key==L"--api") o.api=fs::path(arg()).string();
        else if (key==L"--width") {o.width=integer(32,8192);sizeChosen=true;}
        else if (key==L"--height") {o.height=integer(32,8192);sizeChosen=true;}
        else if (key==L"--start") o.start=integer(0,100000000);
        else if (key==L"--frames") o.frames=integer(1,1000000);
        else if (key==L"--warmup") o.warmup=integer(0,100000);
        else if (key==L"--samples") o.samples=integer(1,4096);
        else if (key==L"--capture-duty") o.captureDuty=integer(1,99);
        else if (key==L"--share-gpu") o.shareGpu=true;
        else if (key==L"--capture-gaps") o.captureGaps=true;
        else if (key==L"--fps") o.fps=number(1,240);
        else if (key==L"--shutter") o.shutter=number(0,360);
        else if (key==L"--capture") o.capture=arg();
        else if (key==L"--capture-source") o.captureSource=fs::path(arg()).string();
        else if (key==L"--benchmark") o.benchmark=arg();
        else if (key==L"--assets") {o.assets=arg();o.hudAtlas=o.assets/L"hud.bin";}
        else if (key==L"--shaders") o.shaders=arg();
        else if (key==L"--film") o.film=true;
        else if (key==L"--light") o.light=true;
        else if (key==L"--mute") o.mute=true;
        else if (key==L"--no-hud") o.noHud=true;
        else if (key==L"--hdr" || key==L"--sdr") {o.hdr=key==L"--hdr";rangeChosen=true;}
        else if (key==L"--no-vsync") o.vsync=false;
        else if (key==L"--fullscreen" || key==L"--windowed") {
            launch.fullscreen=key==L"--fullscreen"; modeChosen=true;
        }
        else if (key==L"--inspect") launch.controls|=inspectFlag;
        else if (key==L"--sign") launch.controls|=signFlag;
        else if (key==L"--ao-only") launch.controls|=aoOnly;
        else if (key==L"--no-ao") launch.controls|=noAO;
        else if (key==L"--conventional") launch.controls|=conventional;
        else if (key==L"--hold") launch.holding=true;
        else if (key==L"--mouse-x") launch.mouseX=float(number(-1,1));
        else if (key==L"--mouse-y") launch.mouseY=float(number(-1,1));
        else if (key==L"--probe") o.probe=true;
        else if (key==L"--profile") o.profile=true;
        else if (key==L"--strict-oit") o.strictOit=true;
        else if (key==L"--validation") o.validation=true;
        else if (key==L"--api-validation") o.apiValidation=true;
        else if (key==L"--hidden") launch.hidden=true;
        else throw std::invalid_argument("Unknown argument: "+fs::path(key).string());
    }
    if (!o.headless() && !launch.hidden) {
        if (!modeChosen && !sizeChosen && !o.light) launch.fullscreen=true;
        if (!rangeChosen) o.hdr=true;
    }
    launch.automatic=o.api=="auto";
    if (launch.automatic) {
        std::ifstream preference(base/L"preferred-api.txt");
        std::string value;
        preference>>value;
        o.api=value=="vulkan"?"vulkan":"dx12";
    }
    if (o.api!="dx12" && o.api!="vulkan") throw std::invalid_argument("--api must be dx12 or vulkan");
    if (o.samples!=1 && (!o.film || o.capture.empty() || o.captureSource!="scene"))
        throw std::invalid_argument("Multiple samples require --film --capture FILE with scene output");
    if (o.captureDuty && (!o.film || o.capture.empty() || o.captureSource!="scene" ||
                          !o.benchmark.empty() || o.probe || o.warmup))
        throw std::invalid_argument("Capture pacing requires an offline film without benchmarking");
    if (o.shareGpu && (!o.captureDuty || o.samples<2 || o.width>3840 || o.height>2160))
        throw std::invalid_argument("--share-gpu needs paced multi-sample capture up to 3840 x 2160");
    if (o.captureGaps && (!o.shareGpu || o.api!="dx12" || launch.automatic))
        throw std::invalid_argument("--capture-gaps needs --share-gpu and explicit --api dx12");
    if (o.benchmark==L"-" || (!o.benchmark.empty() && o.benchmark==o.capture))
        throw std::invalid_argument("Use a distinct JSON file for --benchmark");
    if (launch.hidden && !o.frames) throw std::invalid_argument("--hidden requires --frames N");
    // Each native OIT record is addressed with a 32-bit byte offset.
    if (uint64_t(o.width)*o.height*128>UINT32_MAX)
        throw std::invalid_argument("Resolution exceeds the native layer address range");
    if (!o.frames && o.headless()) o.frames=o.benchmark.empty()?1:int(std::ceil(72*o.fps));
    return launch;
}

std::string quotedString(std::string_view s) {
    std::ostringstream out;
    out << '"';
    for (unsigned char b:s) {
        if (b=='"' || b=='\\') out << '\\' << char(b);
        else if (b<32) out << "\\u00" << std::hex << std::setw(2) << std::setfill('0') << unsigned(b);
        else out << char(b);
    }
    out << '"';
    return out.str();
}

struct Summary {
    double mean, p50, p95, p99, worst;
    explicit Summary(std::vector<double> values) {
        if (values.empty()) throw std::logic_error("No benchmark frames");
        std::sort(values.begin(),values.end());
        mean=std::accumulate(values.begin(),values.end(),0.)/double(values.size());
        auto q=[&](double fraction){return values.at(size_t(std::ceil(fraction*double(values.size())))-1);};
        p50=q(.50); p95=q(.95); p99=q(.99); worst=values.back();
    }
    std::string json() const {
        std::ostringstream s;
        s << std::fixed << std::setprecision(6) << "{\"meanMs\":" << mean << ",\"p50Ms\":" << p50
          << ",\"p95Ms\":" << p95 << ",\"p99Ms\":" << p99 << ",\"maxMs\":" << worst
          << ",\"fps\":" << (mean>0?1000/mean:0) << "}";
        return s.str();
    }
};

void writeBenchmark(const Launch& launch, const Renderer& renderer,
                    const std::vector<Trace>& log, int64_t startUnixUs) {
    const auto& o=launch.opt;
    const auto& info=renderer.info();
    std::vector<double> gpu,wall;
    uint32_t iterations=0, maxDepth=0, overflow=0;
    uint64_t peakUsage=0, minBudget=UINT64_MAX;
    size_t vramSamples=0;
    std::vector<double> updates, waits;
    for (const auto& t:log) {
        gpu.push_back(t.gpuMs); wall.push_back(t.wallMs);
        updates.push_back(t.updateMs); waits.push_back(t.waitMs);
        if (t.vramAvailable) {
            peakUsage=std::max(peakUsage,t.vramBytes);
            minBudget=std::min(minBudget,t.budgetBytes);
            ++vramSamples;
        }
        iterations=std::max(iterations,t.iterations);
        maxDepth=std::max(maxDepth,t.maxLayers);
        overflow=std::max(overflow,t.overflowPixels);
    }
    Summary device(gpu),complete(wall);
    std::ofstream f(o.benchmark,std::ios::binary|std::ios::trunc);
    if (!f) throw std::runtime_error("Cannot open benchmark output");
    f << std::fixed << std::setprecision(6) << std::boolalpha
      << "{\n  \"api\":" << quotedString(o.api) << ",\"gpu\":" << quotedString(info.adapter)
      << ",\"deviceUid\":" << quotedString(info.uid) << ",\"driver\":" << info.driver
      << ",\"deviceId\":" << info.deviceId << ",\"videoMemoryBytes\":" << info.dedicatedBytes
      << ",\"nriVersion\":" << info.nriVersion << ",\"orderedViews\":" << info.orderedViews
      << ",\"timestampHz\":" << info.timestampHz << ",\n"
      << "  \"startUnixUs\":" << startUnixUs << ",\"measuredSpanMs\":" << log.back().elapsedMs << ",\n"
      << "  \"width\":" << o.width << ",\"height\":" << o.height << ",\"start\":" << o.start
      << ",\"frames\":" << log.size() << ",\"timelineFps\":" << o.fps << ",\"warmup\":" << o.warmup
      << ",\"film\":" << o.film << ",\"samples\":" << o.samples << ",\"shutter\":" << o.shutter
      << ",\"offline\":" << o.offline() << ",\"light\":" << o.light << ",\"hdr\":" << o.hdr
      << ",\"controls\":" << launch.controls << ",\"holding\":" << launch.holding
      << ",\"mouse\":[" << launch.mouseX << "," << launch.mouseY << "],\"profile\":" << o.profile
      << ",\"validation\":" << o.validation << ",\"apiValidation\":" << o.apiValidation
      << ",\"deferredOit\":" << renderer.deferredOit()
      << ",\"validationErrors\":" << renderer.validationErrors() << ",\n"
      << "  \"method\":\"Fixed simulation timestamps. Graphics queue timestamps summed over all OIT replays. "
         "Wall includes updates, uploads, readback of OIT counters and GPU completion. No display sync or file I/O.\",\n"
      << "  \"gpuTime\":" << device.json() << ",\"wallTime\":" << complete.json() << ",\n"
      << "  \"updateTime\":" << Summary(updates).json() << ",\"fenceWait\":" << Summary(waits).json() << ",\n"
      << "  \"vram\":{\"method\":\"DXGI local segment for the player process on adapter node 0, "
         "sampled after each measured frame. Budget is assigned by the OS.\",\"samples\":" << vramSamples
      << ",\"peakUsageBytes\":" << (vramSamples?std::to_string(peakUsage):"null")
      << ",\"minBudgetBytes\":" << (vramSamples?std::to_string(minBudget):"null") << "},\n"
      << "  \"oit\":{\"maxIterations\":" << iterations << ",\"peakLayers\":" << maxDepth
      << ",\"peakOverflowPixels\":" << overflow << "},\n";
    if (o.profile) {
        f << "  \"passes\":[";
        for (size_t i=0;i<renderer.passNames().size();++i) {
            if (i) f << ',';
            f << quotedString(renderer.passNames()[i]);
        }
        f << "],\n";
    }
    f << "  \"measurements\":[\n";
    for (size_t i=0;i<log.size();++i) {
        const auto& t=log[i];
        f << "    {\"frame\":" << o.start+i << ",\"gpuMs\":" << t.gpuMs << ",\"wallMs\":" << t.wallMs
          << ",\"elapsedMs\":" << t.elapsedMs << ",\"updateMs\":" << t.updateMs << ",\"waitMs\":" << t.waitMs << ",\"submissions\":" << t.submissions
          << ",\"vramBytes\":" << (t.vramAvailable?std::to_string(t.vramBytes):"null")
          << ",\"vramBudgetBytes\":" << (t.vramAvailable?std::to_string(t.budgetBytes):"null")
          << ",\"iterations\":" << t.iterations << ",\"maxLayers\":" << t.maxLayers
          << ",\"oitPages\":" << t.oitPages << ",\"multiLayerPixels\":" << t.multiLayerPixels
          << ",\"overflowPixels\":" << t.overflowPixels;
        if (o.profile) {
            f << ",\"passMs\":[";
            for (size_t p=0;p<t.passes.size();++p) {
                if (p) f << ',';
                f << t.passes[p];
            }
            f << ']';
        }
        f << '}' << (i+1==log.size()?"\n":",\n");
    }
    f << "  ]\n}\n";
    f.close();
    if (!f) throw std::runtime_error("Benchmark write failed");
    std::fprintf(stderr,"%zu frames, GPU mean %.3f ms p95 %.3f ms, wall mean %.3f ms p95 %.3f ms, peak %u layers / %u rounds\n",
                 log.size(),device.mean,device.p95,complete.mean,complete.p95,maxDepth,iterations);
}

Input frameInput(const Launch& l, int frame, bool reset) {
    Input i;
    i.time=double(frame)/l.opt.fps; i.dt=1/l.opt.fps;
    i.mouseX=l.mouseX; i.mouseY=l.mouseY;
    i.holding=l.holding; i.reset=reset; i.film=l.opt.film; i.controls=l.controls;
    return i;
}

std::unique_ptr<Renderer> openRenderer(Launch& launch, HWND window) {
    if (window && !launch.opt.noHud && !launch.opt.film) {
        std::error_code ec;
        auto bytes=fs::file_size(launch.opt.hudAtlas,ec);
        if (ec || bytes!=hudWidth*hudHeight)
            throw std::runtime_error("Missing or damaged assets/hud.bin. Restore the file or use --no-hud.");
    }
    try {
        return std::make_unique<Renderer>(launch.opt,window);
    } catch (const std::exception& e) {
        if (!launch.automatic || launch.opt.captureDuty) throw;
        launch.opt.api=launch.opt.api=="vulkan"?"dx12":"vulkan";
        std::fprintf(stderr,"%s. Trying %s instead.\n",e.what(),launch.opt.api.c_str());
        return std::make_unique<Renderer>(launch.opt,window);
    }
}

void headless(Launch& launch) {
    auto& opt=launch.opt;
    auto renderer=openRenderer(launch,nullptr);
    if (opt.probe) {
        const auto& d=renderer->info();
        std::cout << std::boolalpha << "{\"api\":" << quotedString(opt.api)
                  << ",\"gpu\":" << quotedString(d.adapter) << ",\"deviceUid\":" << quotedString(d.uid)
                  << ",\"driver\":" << d.driver << ",\"deviceId\":" << d.deviceId
                  << ",\"videoMemoryBytes\":" << d.dedicatedBytes << ",\"nriVersion\":" << d.nriVersion
                  << ",\"orderedViews\":" << d.orderedViews << ",\"timestampHz\":" << d.timestampHz << "}\n";
        if (!d.orderedViews || !d.timestamps || !d.timestampHz)
            throw std::runtime_error("This adapter lacks required native capabilities");
        return;
    }
    std::vector<Trace> log;
    VideoTelemetry telemetry;
    if (!opt.benchmark.empty()) {
        log.reserve(opt.frames);
        telemetry.open(renderer->info());
    }
    for (int i=0;i<opt.warmup;i++)
        renderer->render(frameInput(launch,opt.start+i%opt.frames,i==0));
    std::unique_ptr<std::FILE,int(*)(std::FILE*)> file(nullptr,&std::fclose);
    std::FILE* stream=nullptr;
    if (opt.capture==L"-") {
        if (_setmode(_fileno(stdout),_O_BINARY)==-1) throw std::runtime_error("No capture pipe");
        stream=stdout;
    } else if (!opt.capture.empty()) {
        std::FILE* fp=nullptr;
        if (_wfopen_s(&fp,opt.capture.c_str(),L"wb")) throw std::runtime_error("Could not open capture file");
        file.reset(fp);
        stream=fp;
    }
    const auto startUnixUs=std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
    const auto measuredStart=Clock::now();
    int yields=0;
    for (int i=0;i<opt.frames;++i) {
        if (opt.captureDuty) {
            std::fprintf(stderr,"Capture frame %d, %d samples, duty %d%%\n",
                         opt.start+i,opt.samples,opt.captureDuty);
            std::fflush(stderr);
        }
        auto input=frameInput(launch,opt.start+i,i==0);
        Trace t;
        for (;;) {
            try {
                t=renderer->render(input);
                // The gap check just before readback may yield. No bytes
                // have been written at that point. Write errors stay fatal.
                if (stream && opt.captureGaps) renderer->capture(stream);
                break;
            } catch (const CapturePressure&) {
                // A voluntary handoff, with no outstanding GPU commands.
                // No partial image has been sent down the capture pipe.
                const auto before=renderer->info();
                renderer.reset();
                if (!opt.shareGpu || ++yields>4)
                    throw std::runtime_error("GPU memory pressure persisted");
                std::fprintf(stderr,"Released scene at frame %d, handoff %d of 4\n",opt.start+i,yields);
                std::fflush(stderr);
                // A fresh acquisition in gap mode already needs four
                // consecutive quiet samples and the full setup margin.
                if (!opt.captureGaps) waitForMemory(before,40);
                else std::this_thread::sleep_for(std::chrono::seconds(1));
                opt.captureUid=before.uid;
                opt.captureDriver=before.driver;
                renderer=openRenderer(launch,nullptr);
                const auto& after=renderer->info();
                if (after.uid!=before.uid || after.driver!=before.driver)
                    throw std::runtime_error("Capture adapter or driver changed");
                input.reset=true;
            }
        }
        if (opt.captureDuty) {
            std::fprintf(stderr,"Exposure %d GPU %.2f ms, wall %.2f ms, wait %.2f ms, local %llu/%llu MiB\n",
                         opt.start+i,t.gpuMs,t.wallMs,t.waitMs,
                         static_cast<unsigned long long>(t.vramBytes>>20),
                         static_cast<unsigned long long>(t.budgetBytes>>20));
            std::fflush(stderr);
        }
        t.elapsedMs=std::chrono::duration<double,std::milli>(Clock::now()-measuredStart).count();
        telemetry.sample(t);
        if (stream && !opt.captureGaps) renderer->capture(stream);
        if (!opt.benchmark.empty()) log.push_back(std::move(t));
        if ((i+1)%120==0) std::fprintf(stderr,"%d/%d\n",i+1,opt.frames);
    }
    if (stream && std::fflush(stream)) throw std::runtime_error("Capture flush failed");
    if (!log.empty()) writeBenchmark(launch,*renderer,log,startUnixUs);
}


struct Window {
    HWND hwnd=nullptr;
    Launch& launch;
    bool quit=false, refresh=false, replay=true, paused=false, inactive=false, ended=false;
    bool space=false, mouse=false, inspect=false, sign=false, lightPreset=false;
    float mx{}, my{};

    explicit Window(Launch& prefs):launch(prefs),mx(prefs.mouseX),my(prefs.mouseY) {
        WNDCLASSW wc{};
        wc.lpfnWndProc=procedure;
        wc.hInstance=GetModuleHandleW(nullptr);
        wc.hIcon=LoadIconW(wc.hInstance,MAKEINTRESOURCEW(1));
        wc.hCursor=LoadCursorW(nullptr,IDC_ARROW);
        wc.hbrBackground=static_cast<HBRUSH>(GetStockObject(BLACK_BRUSH));
        wc.lpszClassName=L"LastTrainBelow.Playback";
        if (!RegisterClassW(&wc) && GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)
            throw std::runtime_error("Could not register player window");
        hwnd=CreateWindowExW(0,wc.lpszClassName,L"Last Train Below",WS_POPUP,
            0,0,launch.opt.width,launch.opt.height,nullptr,nullptr,wc.hInstance,this);
        if (!hwnd) throw std::runtime_error("Could not create player window");
    }
    ~Window(){if (hwnd) DestroyWindow(hwnd);}
    void position(int w,int h) {
        const auto display=MonitorFromWindow(hwnd,MONITOR_DEFAULTTONEAREST);
        MONITORINFO info{sizeof(info)};
        if (!GetMonitorInfoW(display,&info)) throw std::runtime_error("Display unavailable");
        if (lightPreset) {w=1920; h=1080;}
        RECT work=info.rcWork;
        DWORD style=WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX;
        RECT frame{0,0,w,h};
        AdjustWindowRectExForDpi(&frame,style,FALSE,0,GetDpiForWindow(hwnd));
        int outerW=frame.right-frame.left, outerH=frame.bottom-frame.top;
        if (launch.fullscreen) {
            work=info.rcMonitor;
            style=WS_POPUP;
            outerW=w=work.right-work.left; outerH=h=work.bottom-work.top;
        } else if (launch.hidden) {
            // A diagnostic swap chain must not lose rows to the caption
            // when the requested client area fills the desktop.
            style=WS_POPUP;
            outerW=w; outerH=h;
        } else if (outerW>work.right-work.left || outerH>work.bottom-work.top) {
            int xmargin=outerW-w, ymargin=outerH-h;
            double scale=std::min(double(work.right-work.left-xmargin)/w,double(work.bottom-work.top-ymargin)/h);
            w=std::max(32,int(w*scale)); h=std::max(32,int(h*scale));
            outerW=w+xmargin; outerH=h+ymargin;
        }
        int left=(work.left+work.right-outerW)/2;
        int top=(work.top+work.bottom-outerH)/2;
        SetWindowLongPtrW(hwnd,GWL_STYLE,LONG_PTR(style | (IsWindowVisible(hwnd)?WS_VISIBLE:0)));
        SetWindowPos(hwnd,nullptr,left,top,outerW,outerH,SWP_NOACTIVATE|SWP_FRAMECHANGED|SWP_NOZORDER);
        RECT client{};
        GetClientRect(hwnd,&client);
        launch.opt.width=client.right-client.left;
        launch.opt.height=client.bottom-client.top;
        if ((launch.hidden || launch.fullscreen) && (launch.opt.width!=w || launch.opt.height!=h))
            throw std::runtime_error("Window client size differs from requested resolution");
    }
    void title(bool hdr) {
        const bool jp=PRIMARYLANGID(GetUserDefaultUILanguage())==LANG_JAPANESE;
        std::wstring t=L"Last Train Below";
        t+=launch.opt.api=="dx12"?L"   ·   DirectX 12":L"   ·   Vulkan";
        if (hdr) t+=L" HDR";
        if (launch.opt.light) t+=jp?L"   ·   軽量  [L]":L"   ·   Light  [L]";
        if (paused) t+=jp?L"   ·   P で再開":L"   ·   P to resume";
        else if (ended) t+=jp?L"   ·   F で映像を再生":L"   ·   F to watch the film";
        else if (launch.opt.film) t+=jp?L"   ·   F で操作に戻る":L"   ·   F to take control";
        else t+=jp?L"   ·   クリックまたはスペース長押しで扉を開ける":L"   ·   Hold Space or click and hold to open the doors";
        t+=jp?L"   ·   R で最初から":L"   ·   R to restart";
        if (launch.opt.mute) t+=jp?L"   ·   消音":L"   ·   Muted";
        SetWindowTextW(hwnd,t.c_str());
    }
    static LRESULT CALLBACK procedure(HWND wnd, UINT msg, WPARAM key, LPARAM data) {
        Window* self=reinterpret_cast<Window*>(GetWindowLongPtrW(wnd,GWLP_USERDATA));
        if (msg==WM_NCCREATE) {
            self=static_cast<Window*>(reinterpret_cast<CREATESTRUCTW*>(data)->lpCreateParams);
            SetWindowLongPtrW(wnd,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(self));
        }
        if (!self) return DefWindowProcW(wnd,msg,key,data);
        auto& w=*self;
        switch(msg) {
            case WM_CLOSE: w.quit=true; return 0;
            case WM_ACTIVATEAPP:
                w.inactive=!key;
                if (w.inactive) {
                    w.space=w.mouse=w.inspect=w.sign=false;
                    if (GetCapture()==wnd) ReleaseCapture();
                }
                return 0;
            case WM_MOUSEMOVE: {
                RECT box{};
                GetClientRect(wnd,&box);
                if (box.right && box.bottom) {
                    w.mx=std::clamp(2.f*GET_X_LPARAM(data)/float(box.right)-1.f,-1.f,1.f);
                    w.my=std::clamp(1.f-2.f*GET_Y_LPARAM(data)/float(box.bottom),-1.f,1.f);
                }
                return 0;
            }
            case WM_LBUTTONDOWN:w.mouse=true; SetCapture(wnd);return 0;
            case WM_LBUTTONUP:w.mouse=false; if (GetCapture()==wnd) ReleaseCapture();return 0;
            case WM_CAPTURECHANGED:w.mouse=false;return 0;
            case WM_KEYUP:
                if (key==VK_SPACE) w.space=false;
                if (key==VK_SHIFT) w.inspect=false;
                if (key=='S') w.sign=false;
                return 0;
            case WM_KEYDOWN:
                if (data&(1ll<<30)) return 0;
                switch(key) {
                    case VK_ESCAPE:w.quit=true;break;
                    case VK_SPACE:w.space=true;break;
                    case VK_SHIFT:w.inspect=true;break;
                    case 'S':w.sign=true;break;
                    case 'F':
                        w.launch.opt.film=!w.launch.opt.film;
                        if (!w.launch.opt.noHud) w.refresh=true;
                        [[fallthrough]];
                    case 'R':w.replay=true;w.ended=false;w.paused=false;break;
                    case 'P':if (!w.ended) w.paused=!w.paused;break;
                    case 'M':w.launch.opt.mute=!w.launch.opt.mute;break;
                    case 'H':w.launch.opt.hdr=!w.launch.opt.hdr;w.refresh=true;break;
                    case 'L':
                        w.launch.opt.light=!w.launch.opt.light;
                        w.lightPreset=w.launch.opt.light;
                        w.launch.fullscreen=!w.lightPreset;
                        w.refresh=true;
                        break;
                    case VK_F11:w.launch.fullscreen=!w.launch.fullscreen;w.refresh=true;break;
                }
                return 0;
        }
        return DefWindowProcW(wnd,msg,key,data);
    }
};

void interactive(Launch& launch) {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    const auto initialWidth=launch.opt.width, initialHeight=launch.opt.height;
    Window window(launch);
    train::Audio audio;
    auto& o=launch.opt;
    if (!launch.hidden && !audio.open(o.assets/L"audio"))
        std::fprintf(stderr,"Audio unavailable, continuing silently\n");
    uint32_t count=0;
    double elapsed=double(o.start)/o.fps;
    HoldHint hint;
    bool joined=false;
    while (!window.quit) {
        window.refresh=false;
        window.position(initialWidth,initialHeight);
        auto renderer=openRenderer(launch,window.hwnd);
        o.hdr=renderer->hdrActive();
        window.title(o.hdr);
        std::fprintf(stderr,"Player initialized: %s %d x %d %s %s\n",o.api.c_str(),o.width,o.height,
            o.hdr?"scRGB":"SDR",o.light?"light":"quality");
        if (!launch.hidden) ShowWindow(window.hwnd,SW_SHOWNORMAL);
        auto last=Clock::now();
        audio.setPaused(true);
        bool suspended=true, firstFrame=true;
        while (!window.quit && !window.refresh) {
            MSG msg{};
            bool event=false;
            while (PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)) {
                if (msg.message==WM_QUIT) window.quit=true;
                event|=msg.message==WM_KEYDOWN;
                TranslateMessage(&msg); DispatchMessageW(&msg);
            }
            if (window.quit || window.refresh) break;
            if (event) window.title(o.hdr);
            audio.mute(o.mute);
            bool pause=window.paused || window.ended || (!launch.hidden && (window.inactive || IsIconic(window.hwnd)));
            if (pause!=suspended) {audio.setPaused(pause); suspended=pause;}
            if (pause && !firstFrame) {
                WaitMessage(); last=Clock::now(); continue;
            }
            auto now=Clock::now();
            double dt=launch.hidden?1/o.fps:std::min(.5,std::chrono::duration<double>(now-last).count());
            last=now;
            if (pause) dt=0;
            if (window.replay) {
                joined=false;
                audio.reset();
                if (count) elapsed=0;
            } else elapsed+=dt;
            Input input{};
            input.time=elapsed; input.dt=dt; input.reset=window.replay;
            input.paused=pause; input.discardHistory=firstFrame; firstFrame=false;
            input.mouseX=window.mx; input.mouseY=window.my;
            input.holding=window.space || window.mouse || launch.holding;
            input.film=o.film;
            input.retry=hint.update(elapsed,input.holding,joined,window.replay);
            input.muted=o.mute;
            input.controls=launch.controls | (window.inspect?inspectFlag:0) | (window.sign?signFlag:0);
            renderer->render(input);
            auto state=soundState();
            joined=state.depart>=-16.f;
            audio.update(elapsed,state.pressed>.5f,state.open,joined,state.depart,o.film,state.signAt);
            window.replay=state.depart>=22.25f;
            if (window.replay && !o.film && !o.noHud && !launch.hidden && !o.frames) {
                window.ended=true;
                window.replay=false;
                window.title(o.hdr);
            }
            if (++count==uint32_t(o.frames)) window.quit=true;
        }
        audio.setPaused(true);
    }
}
} // namespace

int wmain(int argc, wchar_t** argv) {
    bool showError=false;
    try {
        Launch launch=arguments(argc,argv);
        if (launch.help) {printHelp();return 0;}
        const bool desktop=!launch.opt.headless();
        if (desktop && !launch.hidden) {
            DWORD pid[2]{};
            if (GetConsoleProcessList(pid,2)==1) {
                if (HWND console=GetConsoleWindow()) ShowWindow(console,SW_HIDE);
                showError=true;
            }
        }
        if (!launch.opt.probe) initScene();
        if (!desktop) headless(launch);
        else {
            HRESULT result=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
            try {interactive(launch);}
            catch (...) {if (SUCCEEDED(result)) CoUninitialize(); throw;}
            if (SUCCEEDED(result)) CoUninitialize();
        }
        return 0;
    } catch (const std::exception& e) {
        std::fprintf(stderr,"Last Train Below: %s\n",e.what());
        if (showError) MessageBoxA(nullptr,e.what(),"Last Train Below",MB_ICONERROR|MB_OK);
        return 1;
    }
}
