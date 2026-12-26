// Adapted from CORTAO v1.0.3. Copyright (c) 2026 Daniel Isheden.
// SPDX-License-Identifier: MIT. See ../assets/ao-license.txt.

// Matches the beginning of the scene's Frame buffer.
struct AoFrame {
    right: vec4f,   // w = tan(vertical FOV / 2)
    up: vec4f,      // w = aspect
    forward: vec4f, // w = maximum world radius in metres
}
@group(0) @binding(0) var<uniform> frame: AoFrame;
@group(0) @binding(1) var normalZ: texture_2d<f32>;

// Tangent bases, disk tests and the normal encoding use a camera looking down -Z.
fn aoViewToWorld() -> mat3x3f {
    return mat3x3f(frame.right.xyz, frame.up.xyz, -frame.forward.xyz);
}

// The low 16 bits are zero, fixing the upstream mip-dither phase at every
// level. Different high and low halves decorrelate radial and angular jitter.
const AO_SEED = 0x91e10000u;
fn aoPixelSeed(p: vec2u) -> u32 {
    return (1597334677u * p.x) ^ (3812015801u * p.y);
}

@group(0) @binding(2) var packedOut: texture_storage_2d<r32uint, write>;

fn aoPackNormal(n: vec3f, p: vec2u) -> u32 {
    let seed = aoPixelSeed(p) + AO_SEED;
    let rnd = seed * (seed ^ (seed >> 15u));
    let dither = vec2f(f32(rnd & 65535u), f32(rnd >> 16u)) * (1.0 / 65535.0);
    // Spheremap, with an explicit antipodal value for two-sided geometry.
    let xy = select(vec2f(1.0, 0.0), n.xy * inverseSqrt(max(1e-7, 2.0 + 2.0 * n.z)), n.z > -0.999999);
    let q = vec2i(clamp(floor(xy * 15.0 + dither), vec2f(-15.0), vec2f(15.0)));
    let bits = bitcast<vec2u>(q) & vec2u(31u);
    return bits.x | (bits.y << 5u);
}

@compute @workgroup_size(8, 8)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let p = id.xy;
    if any(p >= textureDimensions(packedOut)) { return; }
    let g = textureLoad(normalZ, p, 0);
    var word = 0u;
    if g.w > 0.0 && dot(g.xyz, g.xyz) > 1e-8 {
        let n = normalize(g.xyz * aoViewToWorld());
        // Positive view depth already arrives in metres. The lower 10 bits
        // of the expanded half-float mantissa are available for the normal.
        word = (bitcast<u32>(g.w) & 0xfffffc00u) | aoPackNormal(n, p);
    }
    textureStore(packedOut, p, vec4u(word, 0u, 0u, 0u));
}
