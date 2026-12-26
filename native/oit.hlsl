// Last Train Below — nearest-eight OIT gather, shared by D3D12 and Vulkan.
// OitResolve in web/shaders/oit.wgsl owns the resumable optical state.
// The draw uses early opaque depth tests with depth writes disabled.
cbuffer oitParams : register(b0, space1) {
    uint2 origin;
    uint2 size;
    uint capacity;
    uint mode;
    uint2 pad;
};
// Keep storage coherent in addition to ordering the invocations. On RDNA2
// a non-coherent UAV can expose stale data to a later overlapping fragment.
globallycoherent RasterizerOrderedByteAddressBuffer oitCounts : register(u1, space1);
globallycoherent RasterizerOrderedByteAddressBuffer oitLayers : register(u3, space1);
globallycoherent RasterizerOrderedByteAddressBuffer oitScratch : register(u4, space1);
RWByteAddressBuffer oitStats : register(u5, space1);

// Positive IEEE distances sort by their unsigned bits. Equal-depth records
// are ordered by their stable ID and then by all the stored colour bits.
bool oitLess(uint4 a, uint4 b) {
    if (a.x != b.x) return a.x < b.x;
    if (a.y != b.y) return a.y < b.y;
    if (a.z != b.z) return a.z < b.z;
    return a.w < b.w;
}

bool oitInReplay(uint addr, uint4 layer) {
    uint2 cursor = oitScratch.Load2(addr);
    if (cursor.x == ~0u) return false; // A previous pass finished this ray.
    uint4 last = uint4(cursor, oitScratch.Load2(addr + 32));
    if (any(layer != last)) return oitLess(last, layer);

    // Indexed geometry can produce several exactly identical records.
    // Skip only those already integrated at this key, even across many passes.
    uint consumed = oitScratch.Load(addr + 40);
    uint encountered = oitScratch.Load(addr + 44);
    if (encountered >= consumed) return true;
    oitScratch.Store(addr + 44, encountered + 1);
    return false;
}

void oitInsert(uint base, uint count, uint4 layer) {
    // Shift the nearest records in order. Once full, the incoming record
    // either evicts the previous farthest or remains for the next replay.
    uint slot = min(count, 8u);
    [loop] while (slot > 0) {
        uint4 prev = oitLayers.Load4(base + (slot - 1) * 16);
        if (!oitLess(layer, prev)) break;
        if (slot < 8) oitLayers.Store4(base + slot * 16, prev);
        --slot;
    }
    if (slot < 8) oitLayers.Store4(base + slot * 16, layer);
}

#ifdef __spirv__
#define OIT_LOCATION(n) [[vk::location(n)]]
#else
#define OIT_LOCATION(n)
#endif
struct OitVaryings {
    OIT_LOCATION(0) float3 viewFromEye : LOC0;
    OIT_LOCATION(1) nointerpolation uint stableId : LOC1;
    OIT_LOCATION(2) float4 premul : LOC2;
    // Naga puts built-ins after all user varyings in the DXIL VS signature.
    float4 position : SV_Position;
};

[earlydepthstencil]
void OitInsertPS(OitVaryings v) {
    uint2 xy = uint2(v.position.xy) - origin;
    uint pixel = xy.y * size.x + xy.x;
    float d = length(v.viewFromEye);
    uint4 h = f32tof16(v.premul);
    uint4 layer = uint4(asuint(d), v.stableId, h.x | (h.y << 16), h.z | (h.w << 16));

    // Scissor exactly to the tile. Keep a single, unconditional ROV region:
    // early exits can generate unmatched SPIR-V interlock instructions in DXC.
    // 0 empty, 1 inline, 2 requests a new page, 3 done, 4+slot pooled.
    // The inline record becomes a full 32-bit count after promotion.
    uint tag = oitCounts.Load(pixel * 4);
    uint pixels = size.x * size.y;
    uint addr = pixel * 16;
    if (pixel >= pixels || capacity == 0 || mode < 6 || mode > 8) {
        oitStats.InterlockedAdd(5 * 4, 1);
    } else if (!(d > 0 && asuint(d) < 0x7f800000u && all(abs(v.premul) <= 65504.0)
          && v.premul.a >= 0 && v.premul.a <= 1)) {
        oitStats.InterlockedAdd(3 * 4, 1);
    } else if (any(v.premul != 0.0)) {
        if (tag >= 4) {
            uint slot = tag - 4;
            bool take = true;
            if (mode == 7) take = oitInReplay(slot * 48, layer);
            if (take) {
                uint count = oitLayers.Load(addr);
                oitInsert(pixels * 16 + slot * 128, count, layer);
                if (count == ~0u) oitStats.InterlockedAdd(6 * 4, 1);
                oitLayers.Store(addr, count + 1);
            }
        } else if (mode != 7) {
            if (tag == 0) {
                oitLayers.Store4(addr, layer);
                tag = 1;
            } else if (tag == 1) {
                uint slot;
                oitStats.InterlockedAdd(0, 1, slot);
                tag = 2;
                if (slot < capacity) {
                    uint base = pixels * 16 + slot * 128;
                    uint4 first = oitLayers.Load4(addr);
                    bool before = oitLess(layer, first);
                    oitLayers.Store4(base, before ? layer : first);
                    oitLayers.Store4(base + 16, before ? first : layer);
                    oitLayers.Store(addr, 2);
                    tag = 4 + slot;
                }
            }
        }
    }
    oitCounts.Store(pixel * 4, tag);
}
