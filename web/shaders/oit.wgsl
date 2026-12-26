// Last Train Below. Scene code supplies oitMedium(pixel, begin, end).
// The WebGPU count and scatter draws must sample identical geometry.
struct OitParams {
    origin: vec2u,
    size: vec2u,
    capacity: u32,
    mode: u32,
    pad: vec2u,
}
@group(1) @binding(0) var<uniform> oitParams: OitParams;
@group(1) @binding(1) var<storage, read_write> oitCounts: array<atomic<u32>>;
@group(1) @binding(2) var<storage, read_write> oitOffsets: array<u32>;
@group(1) @binding(3) var<storage, read_write> oitLayers: array<vec4u>;
@group(1) @binding(4) var<storage, read_write> oitScratch: array<u32>;
@group(1) @binding(5) var<storage, read_write> oitStats: array<atomic<u32>>;

fn oitContains(pixel: vec2u) -> bool {
    if (any(pixel < oitParams.origin) || any(pixel - oitParams.origin >= oitParams.size)) { return false; }
    // Web modes 0/1 and the dense CPU-fed test modes 3/4 cover the whole tile.
    // Sparse native replays leave the resolved water texture intact elsewhere.
    if (oitParams.mode < 7u) { return true; }
    let tag = atomicLoad(&oitCounts[oitIndex(pixel)]);
    if (oitParams.mode == 7u) { return tag >= 4u; }
    return tag != 0u && tag != 3u;
}

fn oitIndex(pixel: vec2u) -> u32 {
    let p = pixel - oitParams.origin;
    return p.y * oitParams.size.x + p.x;
}

fn oitSubmit(pixel: vec2u, metres: f32, stableId: u32, premul: vec4f) {
    if (!oitContains(pixel) || all(premul == vec4f(0))) { return; }
    if (!(metres > 0.0 && bitcast<u32>(metres) < 0x7f800000u &&
          all(abs(premul) <= vec4f(65504.0)) && premul.a >= 0.0 && premul.a <= 1.0)) {
        atomicAdd(&oitStats[3], 1u);
        return;
    }
    let p = oitIndex(pixel);
    let slot = atomicAdd(&oitCounts[p], 1u);
    if (oitParams.mode == 0u) { return; }
    let base = oitOffsets[p];
    let stop = oitOffsets[p+1u];
    // Never write a neighbour's range, even for a mismatched scatter draw.
    if (slot < stop - base && stop <= oitParams.capacity && base <= stop) {
        oitLayers[base + slot] = vec4u(bitcast<u32>(metres), stableId,
            pack2x16float(premul.rg), pack2x16float(premul.ba));
    }
}

// Hierarchical exclusive scan. Four dispatches cover up to 65535 blocks.
// Each 256-lane workgroup scans one level of a Blelloch tree.
var<workgroup> oitTree: array<u32, 256>;
var<workgroup> oitPeak: atomic<u32>;

fn oitExclusive(lane: u32, value: u32) -> u32 {
    oitTree[lane] = value;
    for (var stride = 1u; stride < 256u; stride *= 2u) {
        workgroupBarrier();
        let j = (lane + 1u) * 2u * stride - 1u;
        if (j < 256u) {
            let a = oitTree[j];
            let sum = a + oitTree[j-stride];
            if (sum < a) { atomicAdd(&oitStats[6], 1u); }
            oitTree[j] = sum;
        }
    }
    workgroupBarrier();
    if (lane == 0u) { oitTree[255] = 0u; }
    for (var stride = 128u; stride > 0u; stride /= 2u) {
        workgroupBarrier();
        let j = (lane + 1u) * 2u * stride - 1u;
        if (j < 256u) {
            let left = oitTree[j-stride];
            oitTree[j-stride] = oitTree[j];
            oitTree[j] += left;
        }
    }
    workgroupBarrier();
    return oitTree[lane];
}

fn oitPixelCount() -> u32 { return oitParams.size.x * oitParams.size.y; }
fn oitBlockCount() -> u32 { return (oitPixelCount() + 255u) / 256u; }

@compute @workgroup_size(256)
fn oitScanPixels(@builtin(global_invocation_id) gid: vec3u,
                 @builtin(local_invocation_index) lane: u32) {
    var count = 0u;
    if (gid.x < oitPixelCount()) { count = atomicLoad(&oitCounts[gid.x]); }
    if (lane == 0u) { atomicStore(&oitPeak, 0u); }
    workgroupBarrier();
    if (count > 0u) { atomicMax(&oitPeak, count); }
    let prefix = oitExclusive(lane, count);
    if (gid.x < oitPixelCount()) { oitOffsets[gid.x] = prefix; }
    if (lane == 255u) {
        oitScratch[gid.x / 256u] = prefix + count;
        atomicMax(&oitStats[2], atomicLoad(&oitPeak));
    }
}

@compute @workgroup_size(256)
fn oitScanBlocks(@builtin(global_invocation_id) gid: vec3u,
                 @builtin(local_invocation_index) lane: u32) {
    let blocks = oitBlockCount();
    var count = 0u;
    if (gid.x < blocks) { count = oitScratch[gid.x]; }
    let prefix = oitExclusive(lane, count);
    if (gid.x < blocks) { oitScratch[gid.x] = prefix; }
    if (lane == 255u) { oitScratch[blocks + gid.x/256u] = prefix + count; }
}

@compute @workgroup_size(256)
fn oitScanGroups(@builtin(local_invocation_index) lane: u32) {
    let blocks = oitBlockCount();
    let groups = (blocks + 255u) / 256u;
    var count = 0u;
    if (lane < groups) { count = oitScratch[blocks + lane]; }
    let prefix = oitExclusive(lane, count);
    if (lane < groups) { oitScratch[blocks + lane] = prefix; }
    if (lane == 255u) {
        let total = prefix + count;
        oitOffsets[oitPixelCount()] = total;
        atomicStore(&oitStats[0], total);
        if (oitParams.capacity > arrayLength(&oitLayers) || groups > 256u) {
            atomicAdd(&oitStats[5], 1u);
        }
    }
}

@compute @workgroup_size(256)
fn oitScanAdd(@builtin(global_invocation_id) gid: vec3u) {
    if (gid.x >= oitPixelCount()) { return; }
    let block = gid.x / 256u;
    let base = oitOffsets[gid.x] + oitScratch[block] + oitScratch[oitBlockCount()+block/256u];
    oitOffsets[gid.x] = base;
    let count = atomicExchange(&oitCounts[gid.x], 0u);
    if (count > 0u && base + count > oitParams.capacity) {
        atomicAdd(&oitStats[1], 1u);
    }
}

// The same lexicographic ordering is used by the native ROV insertion.
fn oitLess(a: vec4u, b: vec4u) -> bool {
    if (a.x != b.x) { return a.x < b.x; }
    if (a.y != b.y) { return a.y < b.y; }
    if (a.z != b.z) { return a.z < b.z; }
    return a.w < b.w;
}

// An unusually deep pixel owns a disjoint range of the compact buffer.
// Use in-place heapsort there to keep both stack and scratch bounded.
fn oitSift(base: u32, index: u32, n: u32) {
    var parent = index;
    let item = oitLayers[base + parent];
    loop {
        var child = 2u * parent + 1u;
        if (child >= n) { break; }
        if (child + 1u < n && oitLess(oitLayers[base+child], oitLayers[base+child+1u])) {
            child++;
        }
        let next = oitLayers[base + child];
        if (!oitLess(item, next)) { break; }
        oitLayers[base + parent] = next;
        parent = child;
    }
    oitLayers[base + parent] = item;
}

fn oitHeapSort(base: u32, n: u32) {
    for (var i = n/2u; i > 0u; i--) { oitSift(base, i-1u, n); }
    for (var i = n-1u; i > 0u; i--) {
        let largest = oitLayers[base];
        oitLayers[base] = oitLayers[base+i];
        oitLayers[base+i] = largest;
        oitSift(base, 0u, i);
    }
}

struct OitMedium {
    radiance: vec3f,
    transmittance: vec3f,
}

// Per-invocation metadata for offline reconstruction. XY convert a layer's
// ray distance to defocus radius. Z is the sharpest contributing footprint.
// These lanes start at zero in every other path and never change the colour.
var<private> oitLens: vec3f;

struct OitRay {
    radiance: vec3f,
    throughput: vec3f,
    key: vec4u,
    repeats: u32,
}

fn oitEmptyRay() -> OitRay {
    return OitRay(vec3f(0), vec3f(1), vec4u(0u), 0u);
}

// Light returned by a gap is attenuated by everything closer to the
// camera. A coincident pair of surfaces has no water between them.
fn oitTravel(pixel: vec2u, ray: OitRay, metres: f32) -> OitRay {
    var r = ray;
    let nearMetres = bitcast<f32>(r.key.x);
    if (metres > nearMetres) {
        let medium = oitMedium(pixel, nearMetres, metres);
        r.radiance += r.throughput * medium.radiance;
        r.throughput *= medium.transmittance;
    }
    return r;
}

fn oitSurface(pixel: vec2u, ray: OitRay, layer: vec4u) -> OitRay {
    var r = oitTravel(pixel, ray, bitcast<f32>(layer.x));
    let surface = vec4f(unpack2x16float(layer.z), unpack2x16float(layer.w));
    if (oitLens.x > 0.) {
        let radius = abs(oitLens.x / max(.01, bitcast<f32>(layer.x)) - oitLens.y);
        oitLens.z = min(oitLens.z, radius);
    }
    r.radiance += r.throughput * surface.rgb;
    r.throughput *= 1.0 - surface.a;
    r.repeats = select(1u, r.repeats + 1u, all(layer == r.key));
    r.key = layer;
    return r;
}

fn oitEnd(pixel: vec2u, ray: OitRay, metres: f32, opaque: vec3f) -> vec3f {
    let r = oitTravel(pixel, ray, metres);
    return r.radiance + r.throughput * opaque;
}

fn oitWebRay(pixel: vec2u, p: u32, farMetres: f32) -> OitRay {
    var r = oitEmptyRay();
    let base = oitOffsets[p];
    let stop = oitOffsets[p+1u];
    let count = stop - base;
    if (stop < base || atomicLoad(&oitCounts[p]) != count) {
        atomicAdd(&oitStats[4], 1u);
        return r;
    }
    if (count == 0u || stop > oitParams.capacity) { return r; }
    var front: array<vec4u, 8>;
    if (count <= 8u) {
        for (var i = 0u; i < count; i++) {
            let item = oitLayers[base+i];
            var j = i;
            while (j > 0u && oitLess(item, front[j-1u])) {
                front[j] = front[j-1u];
                j--;
            }
            front[j] = item;
        }
    } else {
        oitHeapSort(base, count);
    }
    for (var i = 0u; i < count; i++) {
        var layer: vec4u;
        if (count <= 8u) { layer = front[i]; }
        else { layer = oitLayers[base+i]; }
        if (bitcast<f32>(layer.x) > farMetres) { break; }
        r = oitSurface(pixel, r, layer);
    }
    return r;
}

// Native replay ABI in words: distance bits, ID, radiance RGB, transmission
// RGB, packed RG and BA, consumed at this key, encountered on next draw.
fn oitLoadRay(i: u32) -> OitRay {
    return OitRay(
        bitcast<vec3f>(vec3u(oitScratch[i+2u], oitScratch[i+3u], oitScratch[i+4u])),
        bitcast<vec3f>(vec3u(oitScratch[i+5u], oitScratch[i+6u], oitScratch[i+7u])),
        vec4u(oitScratch[i], oitScratch[i+1u], oitScratch[i+8u], oitScratch[i+9u]),
        oitScratch[i+10u]);
}

fn oitStoreRay(i: u32, r: OitRay) {
    oitScratch[i] = r.key.x;
    oitScratch[i+1u] = r.key.y;
    oitScratch[i+2u] = bitcast<u32>(r.radiance.x);
    oitScratch[i+3u] = bitcast<u32>(r.radiance.y);
    oitScratch[i+4u] = bitcast<u32>(r.radiance.z);
    oitScratch[i+5u] = bitcast<u32>(r.throughput.x);
    oitScratch[i+6u] = bitcast<u32>(r.throughput.y);
    oitScratch[i+7u] = bitcast<u32>(r.throughput.z);
    oitScratch[i+8u] = r.key.z;
    oitScratch[i+9u] = r.key.w;
    oitScratch[i+10u] = r.repeats;
    oitScratch[i+11u] = 0u;
}

fn oitResolve(pixel: vec2u, farMetres: f32, opaque: vec3f) -> vec3f {
    if (!oitContains(pixel)) { return opaque; }
    let p = oitIndex(pixel);
    if (oitParams.mode == 1u) {
        return oitEnd(pixel, oitWebRay(pixel, p, farMetres), farMetres, opaque);
    }
    let sparse = oitParams.mode >= 6u && oitParams.mode <= 8u;
    let resume = oitParams.mode == 4u || oitParams.mode == 7u;
    let tag = atomicLoad(&oitCounts[p]);
    var count = tag;
    var base = p * 8u;
    var i = p * 12u;
    if (sparse) {
        if (tag == 2u) {
            // This pixel had no slot. It must submit every fragment anew.
            // The host holds its provisional output until the pool is reused.
            atomicStore(&oitCounts[p], 0u);
            return opaque;
        }
        if (tag >= 4u) {
            let slot = tag - 4u;
            if (slot >= oitParams.capacity) {
                atomicAdd(&oitStats[5], 1u);
                return opaque;
            }
            count = oitLayers[p].x;
            base = oitPixelCount() + slot * 8u;
            i = slot * 12u;
        } else {
            base = p;
        }
    } else if ((oitParams.mode != 3u && oitParams.mode != 4u) || p >= oitParams.capacity/8u) {
        atomicAdd(&oitStats[5], 1u);
        return opaque;
    }
    var r = oitEmptyRay();
    if (resume) {
        // A resumed pixel might have an in-focus layer on an earlier page.
        // Protect all such pixels without extending the replay storage.
        oitLens.z = 0.;
        r = oitLoadRay(i);
        if (r.key.x == 0xffffffffu) { return r.radiance; }
    }
    if (count > 0u) {
        if (!sparse) { atomicAdd(&oitStats[0], count); }
        atomicMax(&oitStats[2], count);
    }
    var more = count > 8u;
    for (var j = 0u; j < min(count, 8u); j++) {
        let layer = oitLayers[base+j];
        if (bitcast<f32>(layer.x) > farMetres) {
            more = false;
            break;
        }
        r = oitSurface(pixel, r, layer);
    }
    let result = oitEnd(pixel, r, farMetres, opaque);
    if (more) {
        atomicAdd(&oitStats[1], 1u);
        if (sparse) { oitLayers[p].x = 0u; }
    } else if (sparse) {
        if (tag != 0u) { atomicStore(&oitCounts[p], 3u); }
        return result;
    } else {
        r.radiance = result;
        r.key.x = 0xffffffffu;
    }
    oitStoreRay(i, r);
    return result;
}
