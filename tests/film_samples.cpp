// SPDX-License-Identifier: MIT
// Standalone check of the runtime lookup, independent of Python and the renderer.
#include "../native/film_samples.hpp"
#include <array>
#include <cmath>
#include <cstdio>

static bool check(unsigned n) {
    std::array<double, 5> mean{};
    double moment[5][5]{};
    for (unsigned i = 0; i < n; ++i) {
        film_samples::Sample a{}, b{};
        if (!film_samples::lookup(i, n, a) || !film_samples::lookup(n - 1 - i, n, b)) return false;
        if (a.sensorX != -b.sensorX || a.sensorY != -b.sensorY ||
            a.pupilX != -b.pupilX || a.pupilY != -b.pupilY) return false;
        if (std::abs(a.sensorX) >= .5f || std::abs(a.sensorY) >= .5f ||
            a.pupilX * a.pupilX + a.pupilY * a.pupilY > 1.f) return false;
        const double z[] = {a.sensorX, a.sensorY, a.pupilX, a.pupilY, (i + .5) / n - .5};
        for (unsigned j = 0; j < 5; ++j) {
            mean[j] += z[j] / n;
            for (unsigned k = 0; k < 5; ++k) moment[j][k] += z[j] * z[k] / n;
        }
    }
    const double variance[] = {1./12, 1./12, .25, .25, (1. - 1./(n*n)) / 12};
    for (unsigned j = 0; j < 5; ++j) {
        if (std::abs(mean[j]) > 1.e-12) return false;
        for (unsigned k = 0; k < 5; ++k) {
            const double expected = j == k ? variance[j] : 0.;
            if (std::abs(moment[j][k] - expected) > 2.e-8) return false;
        }
    }
    film_samples::Sample guard{1,2,3,4};
    if (film_samples::lookup(n,n,guard) || film_samples::lookup(0,n-1,guard)) return false;
    return guard.sensorX == 1 && guard.sensorY == 2 && guard.pupilX == 3 && guard.pupilY == 4;
}

int main() {
    static_assert(sizeof(film_samples::samples) == 16128);
    for (auto n : {32u, 64u, 128u, 256u, 512u, 1024u}) {
        if (!check(n)) {
            std::fprintf(stderr, "Invalid camera samples at %u spp\n", n);
            return 1;
        }
        std::printf("%u samples passed\n", n);
    }
    return 0;
}
