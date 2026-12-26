// SPDX-License-Identifier: MIT
// App-local XAudio2 mixer for Last Train Below. Call CoInitializeEx on the
// owner thread first. No device, invalid assets or a stopped engine are safe.
#pragma once

#include <windows.h>
#include <xaudio2.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <vector>

#ifdef _MSC_VER
#pragma comment(lib, "xaudio2.lib")
#endif

namespace train {

class Audio {
    enum Cue { Station, Aperture, Hold, Release, Home, Board, Prelude, CueCount };
    static constexpr unsigned rate = 24000;
    static constexpr unsigned channels = 2;
    static constexpr unsigned frameSize = channels * sizeof(int16_t);
    static constexpr const char* files[CueCount] = {
        "station.wav", "open.wav", "hold.wav", "release.wav", "home.wav", "board.wav", "prelude.wav"
    };
    static constexpr float masterGain = 0.80f;

    struct Part {
        IXAudio2SourceVoice* voice = nullptr;
        std::vector<BYTE> pcm;

        // Only the canonical PCM RIFF files written by audio/render.py.
        // Never pass unchecked external chunk lengths to the audio driver.
        bool read(const std::filesystem::path& path) {
            std::ifstream file(path, std::ios::binary);
            std::array<BYTE, 44> h{};
            if (!file.read(reinterpret_cast<char*>(h.data()), h.size())) return false;
            auto word = [&](int i) -> unsigned {
                return unsigned(h[i]) | (unsigned(h[i+1]) << 8);
            };
            auto integer = [&](int i) { return word(i) | (word(i+2) << 16); };
            auto bytes = integer(40);
            if (std::memcmp(h.data(), "RIFF", 4) ||
                std::memcmp(h.data()+8, "WAVEfmt ", 8) || integer(16) != 16 ||
                word(20) != WAVE_FORMAT_PCM || word(22) != channels ||
                integer(24) != rate || integer(28) != frameSize * rate ||
                word(32) != frameSize || word(34) != 16 ||
                std::memcmp(h.data()+36, "data", 4) ||
                !bytes || bytes > rate * frameSize * 45 || bytes % frameSize ||
                integer(4) != 36u + bytes) return false;
            pcm.resize(bytes);
            return !!file.read(reinterpret_cast<char*>(pcm.data()), bytes);
        }

        void stop() noexcept {
            if (voice) {
                voice->Stop();
                voice->FlushSourceBuffers();
            }
        }

        void play(float gain = 1.0f, bool loop = false, double seconds = 0,
                  const Part* next = nullptr) noexcept {
            if (!voice || pcm.empty()) return;
            stop();
            const auto frames = unsigned(pcm.size() / frameSize);
            const auto length = double(frames) / rate;
            seconds = loop ? std::fmod(seconds, length) : seconds;
            if (!(seconds >= 0 && seconds < length)) return;
            const auto offset = unsigned(seconds * rate) * frameSize;
            if (offset >= pcm.size()) return;
            voice->SetVolume(gain);
            XAUDIO2_BUFFER buf{};
            buf.AudioBytes = UINT32(pcm.size()) - offset;
            buf.pAudioData = pcm.data() + offset;
            buf.Flags = (loop || next) ? 0 : XAUDIO2_END_OF_STREAM;
            if (loop && offset == 0) buf.LoopCount = XAUDIO2_LOOP_INFINITE;
            if (FAILED(voice->SubmitSourceBuffer(&buf))) return;
            // Seeking into a loop plays its suffix exactly once, then wraps.
            if (loop && offset) {
                buf.AudioBytes = UINT32(pcm.size());
                buf.pAudioData = pcm.data();
                buf.LoopCount = XAUDIO2_LOOP_INFINITE;
                if (FAILED(voice->SubmitSourceBuffer(&buf))) return;
            }
            if (next) {
                buf.AudioBytes = UINT32(next->pcm.size());
                buf.pAudioData = next->pcm.data();
                buf.Flags = XAUDIO2_END_OF_STREAM;
                if (FAILED(voice->SubmitSourceBuffer(&buf))) return;
            }
            voice->Start();
        }
    };

    IXAudio2* engine_ = nullptr;
    IXAudio2MasteringVoice* master_ = nullptr;
    std::array<Part, CueCount> parts_{};
    std::filesystem::path preludePath_;
    bool triedPrelude_ = false, hasPrelude_ = false, scripted_ = false;
    bool muted_ = false, paused_ = false, frozen_ = false, stopped_ = false;
    bool held_ = false, joined_ = false, boardStarted_ = false;
    float aperture_ = 0;
    double last_ = -1, joinTime_ = 0, lastPress_ = -1, lastRelease_ = -1;
    using Clock = std::chrono::steady_clock;
    Clock::time_point anchorClock_{};
    double anchorTime_ = -1;

    void syncPause() noexcept {
        const bool suspend = paused_ || frozen_;
        if (!engine_ || stopped_ == suspend) return;
        if (suspend) engine_->StopEngine();
        else if (FAILED(engine_->StartEngine())) return;
        stopped_ = suspend;
        anchorTime_ = -1;
    }

    bool prepare(const std::filesystem::path& directory) {
        preludePath_ = directory / files[Prelude];
        for (int i = 0; i < Prelude; ++i)
            if (!parts_[i].read(directory / files[i])) return false;
        // Reserve up to one second of silent lead-in in memory. Starting at
        // the correct offset lets XAudio2 place the first click between frames.
        auto& board = parts_[Board].pcm;
        board.insert(board.begin(), rate * frameSize, BYTE{});
        if (FAILED(XAudio2Create(&engine_))) return false;
        if (FAILED(engine_->CreateMasteringVoice(&master_))) return false;
        master_->SetVolume(muted_ ? 0 : masterGain);
        const WAVEFORMATEX fmt = {WAVE_FORMAT_PCM, channels, rate, rate*frameSize,
                                 frameSize, 16, 0};
        for (auto& part : parts_)
            if (FAILED(engine_->CreateSourceVoice(&part.voice, &fmt, XAUDIO2_VOICE_NOPITCH)))
                return false;
        return true;
    }

public:
    Audio() = default;
    Audio(const Audio&) = delete;
    Audio& operator=(const Audio&) = delete;
    ~Audio() { close(); }

    bool open(const std::filesystem::path& directory) noexcept {
        close();
        try {
            if (prepare(directory)) return true;
        } catch (...) {
            // Audio is optional even if setup fails due to memory or file I/O.
        }
        close();
        return false;
    }

    void mute(bool enabled) noexcept {
        if (enabled == muted_) return;
        muted_ = enabled;
        if (master_) master_->SetVolume(muted_ ? 0 : masterGain);
    }

    void setPaused(bool paused) noexcept {
        paused_ = paused;
        syncPause();
    }

    void reset() noexcept {
        for (auto& part : parts_) part.stop();
        frozen_ = held_ = joined_ = scripted_ = boardStarted_ = false;
        last_ = lastPress_ = lastRelease_ = anchorTime_ = -1;
        joinTime_ = aperture_ = 0;
        syncPause();
    }

    void close() noexcept {
        for (auto& part : parts_) {
            if (part.voice) part.voice->DestroyVoice();
            part.voice = nullptr;
            part.pcm.clear();
        }
        if (master_) master_->DestroyVoice();
        if (engine_) engine_->Release();
        master_ = nullptr;
        engine_ = nullptr;
        triedPrelude_ = hasPrelude_ = false;
        paused_ = stopped_ = false;
        reset();
    }

    // joined is true on completion of the crossing, rather than its start.
    // The close, three-note chime and departure share a single sample clock.
    void update(double t, bool hold, float openFraction, bool joined,
                double departSeconds, bool film = false, double signAt = -1) noexcept {
        if (!master_ || !std::isfinite(t) || t < 0) return;
        const bool live = !film;
        if (film && !triedPrelude_) {
            triedPrelude_ = true;
            try { hasPrelude_ = parts_[Prelude].read(preludePath_); }
            catch (...) { hasPrelude_ = false; }
        }
        film = film && hasPrelude_;
        if (t < last_ || film != scripted_ || (joined_ && !joined && departSeconds < 0)) reset();
        scripted_ = film;
        frozen_ = (t == last_);
        syncPause();
        if (paused_ || frozen_) return;
        const bool first = last_ < 0;
        const double dt = first ? 0 : t - last_;
        // Animation clamps its step after GPU stalls. Re-anchor the recording
        // if those lost fractions add up to a perceptible offset.
        const auto now = Clock::now();
        const auto wall = std::chrono::duration<double>(now - anchorClock_).count();
        const bool drift = anchorTime_ >= 0 && std::abs((t - anchorTime_) - wall) > .28;
        const bool seek = first || dt > .75 || drift;
        if (seek || anchorTime_ < 0 || (!film && joined && !joined_)) {
            anchorClock_ = now;
            anchorTime_ = t;
        }
        if (film) {
            if (seek) {
                parts_[Prelude].stop();
                parts_[Home].stop();
                // Queue both buffers on the same voice. Frame rate cannot
                // insert a gap at the 34-second hand-off.
                if (t < 34) parts_[Prelude].play(1, false, t, &parts_[Home]);
                else parts_[Home].play(1, false, t - 34);
            }
            last_ = t;
            return;
        }
        if (live && !boardStarted_ && signAt >= 0 && signAt <= t + 1.) {
            boardStarted_ = true;
            // Part::play truncates its offset. Round the scene marker to
            // the nearest PCM frame before entering the silent lead-in.
            parts_[Board].play(1, false, 1. + t - signAt + .5 / rate);
        }
        joined = joined || departSeconds >= 0;
        if (seek) {
            if (!joined) {
                parts_[Station].play(1, true, t);
                parts_[Aperture].play(0, true, t);
            }
        }
        if (joined && (!joined_ || seek)) {
            if (!joined_) joinTime_ = t;
            if (departSeconds >= -16) joinTime_ = t - (16.0 + departSeconds);
            parts_[Home].play(1, false, (std::max)(0., t - joinTime_));
        }
        if (!joined && hold != held_) {
            if (hold && t - lastPress_ > 0.14) {
                parts_[Hold].play();
                lastPress_ = t;
            }
            if (!hold && t - lastRelease_ > 0.14) {
                parts_[Release].play(0.58f + 0.42f * aperture_);
                lastRelease_ = t;
            }
        }
        auto gap = std::isfinite(openFraction) ? std::clamp(openFraction, 0.0f, 1.0f) : 0;
        aperture_ += (gap - aperture_) * (first ? 1.0f : float(1-std::exp(-dt*13)));
        // Clear space for the two glints at +59 and +215 ms. One tone in
        // the opening loop otherwise partly cancels the first glint in mono.
        const auto elapsed = (std::max)(0., t-joinTime_);
        const float fade = !joined ? 1.f : elapsed >= 1.4 ? 0.f :
            float((1.0-elapsed/1.4)*(.27+.73*std::exp(-elapsed/.069)));
        parts_[Station].voice->SetVolume(fade * (1.0f - 0.26f * aperture_));
        parts_[Aperture].voice->SetVolume(fade * aperture_);
        if (joined && t - joinTime_ >= 1.4 && last_ < joinTime_ + 1.4) {
            parts_[Station].stop();
            parts_[Aperture].stop();
        }
        held_ = hold;
        joined_ = joined;
        last_ = t;
    }
};

} // namespace train
