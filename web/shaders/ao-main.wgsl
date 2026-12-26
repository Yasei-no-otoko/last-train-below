// Adapted from CORTAO v1.0.3. Copyright (c) 2026 Daniel Isheden.
// SPDX-License-Identifier: MIT. See ../assets/ao-license.txt.

// Matches the beginning of the scene's Frame buffer.
struct AoFrame {
    right: vec4f,   // w = tan(vertical FOV / 2)
    up: vec4f,      // w = aspect
    forward: vec4f, // w = maximum world radius in metres
    eye: vec4f,
    time: vec4f,
    lens: vec4f,    // zw = jitter pixels, positive right/down
    light: vec4f,
    modes: vec4f,   // w = control flags, bit 6 = offline accumulation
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

@group(0) @binding(2) var packedData: texture_2d<u32>;
@group(0) @binding(3) var occluderLut: texture_2d<u32>; // 24 * (24 * 16), R16_UINT
@group(0) @binding(4) var bentLut: texture_2d<f32>;     // 256 * 256, R8G8_SNORM
@group(0) @binding(5) var rawOut: texture_storage_2d<rgba16float, write>;

struct AoContext {
    projection: mat3x3f,
    tangent: mat3x3f,
    unproject: vec4f,
    viewPos: vec3f,
    eyeDir: vec3f,
    radius: f32,
    bias: f32,
    dither: f32,
    lastMip: f32,
}

// Frisvad basis oriented as in the reference. The pole case is only needed
// for normals that face away from the camera, e.g. thin double-sided fins.
fn aoBasis(n: vec3f) -> mat3x3f {
    if n.z < -0.99999 {
        let t = normalize(cross(vec3f(0.0, 1.0, 0.0), n));
        return mat3x3f(t, cross(n, t), n);
    }
    let a = 1.0 / (1.0 + n.z);
    let b = n.x * n.y * a;
    return mat3x3f(vec3f(n.x * n.x * a - 1.0, b, n.x),
                   vec3f(b, n.y * n.y * a - 1.0, n.y), n);
}

fn aoUnpackNormal(word: u32) -> vec3f {
    // Sign-extend two five-bit fields. Clamping the radicand avoids a
    // negative sqrt if dithering rounded a grazing vector over the rim.
    let q = (vec2u(word, word >> 5u) & vec2u(31u)) ^ vec2u(16u);
    let xy = (vec2f(q) - 16.0) * (1.0 / 15.0);
    let z = max(0.0, 1.0 - dot(xy, xy));
    return vec3f(2.0 * xy * sqrt(z), 2.0 * z - 1.0);
}

fn aoDisk(ctx: AoContext, spiral: vec4f, weight: f32, mipOffset: f32) -> u32 {
    let offs = spiral.xy + ctx.dither * spiral.zw;
    let pos = ctx.projection * vec3f(offs, 1.0);
    let uv = pos.xy / pos.z;
    if any(uv < vec2f(0.0)) || any(uv >= vec2f(1.0)) { return 0u; }
    let lod = u32(clamp(floor(ctx.bias + mipOffset + 0.5), 0.0, ctx.lastMip));
    let xy = vec2u(uv * vec2f(textureDimensions(packedData, lod)));
    let word = textureLoad(packedData, xy, lod).x;
    let depth = bitcast<f32>(word);
    let dp = vec3f(uv * ctx.unproject.xy + ctx.unproject.zw, -1.0) * depth - ctx.viewPos;
    let dist2 = dot(dp, dp);
    if dist2 >= ctx.radius * ctx.radius || dot(dp, ctx.tangent[2]) <= 0.0 || dist2 < 1e-16 {
        return 0u;
    }
    let invDist = inverseSqrt(dist2);
    var dir = dp * invDist;
    let sn = aoUnpackNormal(word);
    let slope = inverseSqrt(max(dot(sn, ctx.eyeDir), 0.25));
    let apparent = ctx.radius * weight * (slope * invDist);
    // backfaceThreshold=0.5, backfaceBoost=0.0. Offset only front faces
    // into the object. Thin occluders still block from their reverse side.
    if dot(sn, dir) < 0.5 {
        let shift = apparent / max(1.0 - 0.5 * apparent * apparent, 1e-6);
        dir = normalize(dir - sn * shift);
    }
    let hemi = dir * ctx.tangent;
    if hemi.z <= -0.99 { return 0u; }
    let sphere = hemi.xy * inverseSqrt(8.0 * hemi.z + 8.0) + 0.5;
    let coord = vec3f(sphere, apparent * 0.7071067812) * vec3f(24.0, 24.0, 16.0);
    let ijk = vec3i(clamp(coord, vec3f(0.0), vec3f(23.0, 23.0, 15.0)));
    return textureLoad(occluderLut, vec2i(ijk.x, ijk.y + 24 * ijk.z), 0).x;
}

fn aoTrace(ctx: AoContext) -> u32 {
    // Statically expand the 16 samples to keep sin/pow/log out of the
    // disk loop even on compilers without an unroll hint. For sample i:
    // s = (cos,sin)(i * pi * (3-sqrt(5))), a=(i/16)^1.75, b=((i+1)/16)^1.75.
    // Arguments: (a*s,(b-a)*s), sqrt(b*b-a*a), log2(b).
    var bits = 0u;
    bits |= aoDisk(ctx, vec4f(0.0, 0.0, 0.007812500000, 0.0), 0.007812500000, -7.000000000);
    bits |= aoDisk(ctx, vec4f(-0.005760694360, 0.005277267924, -0.01361589459, 0.01247327479), 0.02508981486, -5.250000000);
    bits |= aoDisk(ctx, vec4f(0.002297374329, -0.02617739554, 0.002373427776, -0.02704398534), 0.04651664013, -4.226315624);
    bits |= aoDisk(ctx, vec4f(0.03250642212, 0.04239887140, 0.02127248344, 0.02774618770), 0.07041426152, -3.500000000);
    bits |= aoDisk(ctx, vec4f(-0.08703719787, -0.01539565478, -0.04157952019, -0.007354831665), 0.09616311559, -2.936625834);
    bits |= aoDisk(ctx, vec4f(0.1102056979, -0.07010384406, 0.04141944729, -0.02634766196), 0.1234229835, -2.476315624);
    bits |= aoDisk(ctx, vec4f(-0.04665160700, 0.1735416527, -0.01444590006, 0.05373802819), 0.1519732906, -2.087128886);
    bits |= aoDisk(ctx, vec4f(-0.1084738183, -0.2088597363, -0.02855465999, -0.05498026022), 0.1816573393, -1.750000000);
    bits |= aoDisk(ctx, vec4f(0.2792618922, 0.1019859951, 0.06392333955, 0.02334470108), 0.2123571027, -1.452631247);
    bits |= aoDisk(ctx, vec4f(-0.3377137782, 0.1394033383, -0.06837817882, 0.02822551821), 0.2439799672, -1.186625834);
    bits |= aoDisk(ctx, vec4f(0.1862079051, -0.3979154774, 0.03379849416, -0.07222541886), 0.2764510209, -0.9459946674);
    bits |= aoDisk(ctx, vec4f(0.1553497406, 0.4952794526, 0.02555107044, 0.08146083885), 0.3097082323, -0.7263156237);
    bits |= aoDisk(ctx, vec4f(-0.5229730973, -0.3030735996, -0.07863411552, -0.04557007725), 0.3436992648, -0.5242304933);
    bits |= aoDisk(ctx, vec4f(0.6791118554, -0.1493008363, 0.09403947583, -0.02067431496), 0.3783792822, -0.3371288864);
    bits |= aoDisk(ctx, vec4f(-0.4552811647, 0.6475906069, -0.05842564707, 0.08310447077), 0.4137093810, -0.1629414577);
    bits |= aoDisk(ctx, vec4f(-0.1147860175, -0.8857957751, -0.01372467227, -0.1059123486), 0.4496554404, 0.0);
    return bits;
}

@compute @workgroup_size(16, 16)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let p = id.xy;
    let dims = textureDimensions(normalZ);
    if any(p >= dims) { return; }
    let depth = bitcast<f32>(textureLoad(packedData, p, 0).x);
    if depth <= 0.0 {
        textureStore(rawOut, p, vec4f(0.0, 0.0, 0.0, 1.0));
        return;
    }
    let v2w = aoViewToWorld();
    let normal = normalize(textureLoad(normalZ, p, 0).xyz * v2w);
    let tanY = frame.right.w;
    let tanX = frame.up.w * tanY;
    if frame.forward.w <= 0.0 {
        textureStore(rawOut, p, vec4f(v2w * normal, 1.0));
        return;
    }

    // Matched off-centre projection and inverse, with WebGPU top-left UVs.
    let resolution = vec2f(dims);
    let origin = 0.5 + frame.lens.zw / resolution;
    let scale = vec2f(2.0 * tanX, -2.0 * tanY);
    let uv = (vec2f(p) + 0.5) / resolution;
    let vpos = vec3f((uv - origin) * scale, -1.0) * depth;
    let toEye = -normalize(vpos);
    let biased = vpos + normal * (1.4142135624 * tanX / resolution.x * depth);
    let project = mat3x3f(vec3f(1.0 / scale.x, 0.0, 0.0),
                          vec3f(0.0, 1.0 / scale.y, 0.0), vec3f(-origin, -1.0));

    // Maximum projected radius is 20% of frame height.
    let lim = 0.4 * tanY;
    let radius = min(frame.forward.w, depth * lim * inverseSqrt(1.0 + lim * lim));
    let apparent = radius * inverseSqrt(max(depth * depth - radius * radius, 1e-16));
    let mipBias = log2(apparent * inverseSqrt(toEye.z) * 0.5 * resolution.y / tanY) - 4.0;

    // Interactive playback keeps a stable spiral. For offline integration,
    // stratify the disk and ray rotations across the actual lens samples.
    // The result is independent of the frame number and the order of renders.
    var raySeed = AO_SEED;
    if (u32(frame.modes.w) & 64u) != 0u {
        // An off-axis thin lens can shift the centre by tens of pixels.
        let phase = vec2u(clamp(round(frame.lens.zw * 4096.0) + 8388608.0,
                                vec2f(0.0), vec2f(16777215.0)));
        let z = aoPixelSeed(phase);
        raySeed ^= z * (z ^ (z >> 15u));
    }
    let h = vec2u(aoPixelSeed(p)) + vec2u(raySeed & 65535u, raySeed >> 16u);
    let rnd = h * (h ^ (h >> vec2u(15u)));
    let rotation = f32(rnd.x) * (6.28318530718 / 4294967295.0);
    let dither = f32(rnd.y) * (1.0 / 4294967295.0);
    let spin = f32(rnd.x ^ rnd.y ^ raySeed) * (6.28318530718 / 4294967295.0);
    let basis = aoBasis(toEye);
    let right = select(basis[0], -basis[0], (rnd.x & 1u) == 0u);
    let circle = mat3x3f(right, basis[1], biased);
    let sc = vec2f(sin(rotation), cos(rotation)) * (depth * apparent);
    let rot = mat3x3f(vec3f(sc.x, -sc.y, 0.0), vec3f(sc.y, sc.x, 0.0), vec3f(0.0, 0.0, 1.0));

    let b = aoBasis(normal);
    let s = sin(spin);
    let c = cos(spin);
    let tangent = mat3x3f(c * b[0] + s * b[1], c * b[1] - s * b[0], normal);
    let ctx = AoContext(project * (circle * rot), tangent, vec4f(scale, -origin * scale),
                        biased, toEye, radius, mipBias, dither, f32(textureNumLevels(packedData) - 1u));
    let bits = aoTrace(ctx);
    let visibility = 1.0 - f32(countOneBits(bits)) * 0.0625;
    let xy = textureLoad(bentLut, vec2u(bits & 255u, bits >> 8u), 0).xy;
    let bent = tangent * vec3f(xy, sqrt(max(0.0, 1.0 - dot(xy, xy))));
    textureStore(rawOut, p, vec4f(normalize(v2w * bent), visibility));
}
