// Adapted from CORTAO v1.0.3. Copyright (c) 2026 Daniel Isheden.
// SPDX-License-Identifier: MIT. See ../assets/ao-license.txt.

// Last Train Below's spatial variant of the depth/normal bilateral filter.
// A tile includes a two-pixel halo so that 13 taps share 144 surface reads.
@group(0) @binding(0) var normalZ: texture_2d<f32>;
@group(0) @binding(1) var rawAo: texture_2d<f32>;
@group(0) @binding(2) var filteredOut: texture_storage_2d<rgba16float, write>;

var<workgroup> aoSurface: array<vec4f, 144>;
var<workgroup> aoLight: array<vec4f, 144>;

fn aoDerivative(neg: f32, center: f32, pos: f32) -> f32 {
    // Prefer the smaller one-sided derivative across a silhouette.
    let a = center - neg;
    let b = pos - center;
    return select(b, a, abs(a) < abs(b));
}

// Track the weight independently of visibility. A fully occluded tap must
// contribute to the denominator even though it contributes no radiance.
fn aoPair(i: u32, offset: u32, g: vec4f, delta: f32, scale: f32, falloff: f32,
          total: ptr<function, f32>) -> vec4f {
    let a = aoSurface[i - offset];
    let b = aoSurface[i + offset];
    let dz = abs(vec2f(a.w - g.w + delta, b.w - g.w - delta));
    let da = a.xyz - g.xyz;
    let db = b.xyz - g.xyz;
    let err = scale * dz + 64.0 * vec2f(dot(da, da), dot(db, db));
    // Preserve scalar conditions through Naga's HLSL translation for DXC 2021.
    let valid = vec2f(select(0.0, 1.0, a.w > 0.0), select(0.0, 1.0, b.w > 0.0));
    let weight = valid * falloff * exp2(-err);
    // A soft symmetry constraint discourages the lit side of an edge
    // from washing out contact shadows on the other side.
    let w = mix(weight, vec2f(min(weight.x, weight.y)), 0.35);
    *total += w.x + w.y;
    let la = aoLight[i - offset];
    let lb = aoLight[i + offset];
    let visible = vec2f(la.w, lb.w);
    let directional = visible * w;
    // Store blocked weight so an entirely unblocked surface stays exactly
    // white after conversion to half float, even with fast reciprocal math.
    return vec4f(la.xyz * directional.x + lb.xyz * directional.y,
                 dot(vec2f(1.0) - visible, w));
}

@compute @workgroup_size(8, 8)
fn main(@builtin(global_invocation_id) id: vec3u,
        @builtin(local_invocation_id) lid: vec3u,
        @builtin(local_invocation_index) linear: u32) {
    let dims = textureDimensions(normalZ);
    let origin = vec2i(id.xy - lid.xy) - vec2i(2);
    for (var j = linear; j < 144u; j += 64u) {
        let pos = origin + vec2i(i32(j % 12u), i32(j / 12u));
        let q = clamp(pos, vec2i(0), vec2i(dims) - vec2i(1));
        aoSurface[j] = textureLoad(normalZ, q, 0);
        aoLight[j] = textureLoad(rawAo, q, 0);
    }
    workgroupBarrier();
    if any(id.xy >= dims) { return; }

    let i = 26u + lid.x + 12u * lid.y;
    let g = aoSurface[i];
    if g.w <= 0.0 || dot(g.xyz, g.xyz) < 1e-8 {
        textureStore(filteredOut, id.xy, vec4f(0.0, 0.0, 0.0, 1.0));
        return;
    }
    let dx = aoDerivative(aoSurface[i - 1u].w, g.w, aoSurface[i + 1u].w);
    let dy = aoDerivative(aoSurface[i - 12u].w, g.w, aoSurface[i + 12u].w);
    let scale = 512.0 / g.w;
    let l = aoLight[i];
    var sum = vec4f(l.xyz * l.w, 1.0 - l.w);
    var total = 1.0;
    sum += aoPair(i,  1u, g, dx,       scale, 0.84, &total);
    sum += aoPair(i, 12u, g, dy,       scale, 0.84, &total);
    sum += aoPair(i, 13u, g, dy + dx,  scale, 0.66, &total);
    sum += aoPair(i, 11u, g, dy - dx,  scale, 0.66, &total);
    sum += aoPair(i,  2u, g, dx * 2.0, scale, 0.40, &total);
    sum += aoPair(i, 24u, g, dy * 2.0, scale, 0.40, &total);

    var bent = normalize(g.xyz);
    if dot(sum.xyz, sum.xyz) > 1e-10 { bent = normalize(sum.xyz); }
    textureStore(filteredOut, id.xy, vec4f(bent, clamp(1.0 - sum.w / total, 0.0, 1.0)));
}
