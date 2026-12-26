// Test adapter for the unmodified CORTAO 1.0.3 HLSL headers.
// Upstream is Copyright (c) 2026 Daniel Isheden, MIT. See third_party/CORTAO/LICENSE.
#define CORTAO_HLSL 1
#define CORTAO_PERSPECTIVE_PROJECTION 1
#define CORTAO_SAMPLE_COUNT 16
#define CORTAO_RAY_COUNT 16
#define CORTAO_OCCLUDER_LOOKUP_TABLE 1
#define CORTAO_BENT_NORMAL_LOOKUP_TABLE 1
#include "CORTAOMainPass.h"

cbuffer Camera : register(b0) {
    float4 right, up, forward, eye, time, lens;
};
Texture2D<float4> normalZ : register(t1);
Texture2D<uint> packedData : register(t2);
Texture2D<uint> occluderLut : register(t3);
Texture2D<float2> normalLut : register(t4);
[[vk::image_format("rgba16f")]] RWTexture2D<float4> raw : register(u5);
RWTexture2D<uint> masks : register(u6);

float3 cortao_loadNormal(int2 pixel) {
    float3 n = normalZ.Load(int3(pixel, 0)).xyz;
    return normalize(mul(float3x3(right.xyz, up.xyz, -forward.xyz), n));
}

uint cortao_samplePackedData(float2 uv, float level) {
    if (any(uv < 0.0) || any(uv >= 1.0)) return 0;
    uint w, h, levels;
    packedData.GetDimensions(0, w, h, levels);
    uint mip = uint(clamp(floor(level + 0.5), 0.0, float(levels - 1)));
    packedData.GetDimensions(mip, w, h, levels);
    return packedData.Load(int3(int2(uv * float2(w, h)), mip));
}

uint cortao_sampleOccluderLookupTable(float3 uvw) {
    int3 p = int3(clamp(uvw * float3(24, 24, 16), 0, float3(23, 23, 15)));
    return occluderLut.Load(int3(p.x, p.y + p.z * 24, 0));
}

float3 cortao_loadBentNormalLookupTable(uint mask) {
    float2 xy = normalLut.Load(int3(mask & 255, mask >> 8, 0));
    return float3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy))));
}

void cortao_writeResult(int2 p, float visibility, float3 bent, float3x3 basis, uint bits) {
    float3 world = normalize(mul(bent, float3x3(right.xyz, up.xyz, -forward.xyz)));
    raw[p] = float4(world, visibility);
    masks[p] = bits;
}

[numthreads(16,16,1)]
void main(uint3 id : SV_DispatchThreadID) {
    CORTAOMainPassParameters params = (CORTAOMainPassParameters)0;
    float tanY = right.w;
    float tanX = tanY * up.w;
    float2 origin = 0.5 + lens.zw / lens.xy;
    float2 scale = float2(2 * tanX, -2 * tanY);
    params.packedResolution = uint(lens.x) | (uint(lens.y) << 16);
    params.randomSeed = 0x91e10000u;
    params.normalBias = tanX / lens.x * sqrt(2.0);
    params.radius = forward.w;
    params.unprojectParams = float4(scale, -origin * scale);
    params.projectionParams = float4(1.0 / scale, -origin);
    float maxApparent = 0.4 * tanY;
    params.maxApparentCircleRadiusCoefficient = maxApparent * rsqrt(1 + maxApparent * maxApparent);
    params.mipBias = log2(lens.y * 0.5 / tanY) - 4.0;
    params.inverseMaxSlopeCompensation = 0.25;
    params.backfaceThreshold = 0.5;
    params.backfaceBoost = 0.0;
    cortao_mainPass(id.xy, params);
}
