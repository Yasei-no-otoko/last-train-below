// Adapted from CORTAO v1.0.3. Copyright (c) 2026 Daniel Isheden.
// SPDX-License-Identifier: MIT. See ../assets/ao-license.txt.

// Bind *one* source level and its non-overlapping destination level per dispatch.
@group(0) @binding(0) var previous: texture_2d<u32>;
@group(0) @binding(1) var reduced: texture_storage_2d<r32uint, write>;

@compute @workgroup_size(8, 8)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let p = id.xy;
    if any(p >= textureDimensions(reduced)) { return; }
    // Upstream's representative selection, expressed as a gather. For a fixed
    // seed with low 16 bits clear, source parity is the swapped parent parity.
    // Never average normals and depths from different surfaces.
    let q = min(2u * p + (p.yx & vec2u(1u)), textureDimensions(previous, 0) - vec2u(1u));
    textureStore(reduced, p, textureLoad(previous, q, 0));
}
