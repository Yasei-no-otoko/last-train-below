// Thin test scene appended to the production OIT library.
@group(0) @binding(0) var<storage, read> spans: array<vec2u>;
@group(0) @binding(1) var<storage, read> samples: array<vec4u>;
@group(0) @binding(2) var<storage, read_write> outputValues: array<vec4f>;

fn oitMedium(pixel: vec2u, begin: f32, end: f32) -> OitMedium {
    // Dry cabin, water, then a dense stratum. Independent of scheduling.
    let b = max(0.0, begin - 1.25) + max(0.0, begin - 7.5) * 1.75;
    let e = max(0.0, end - 1.25) + max(0.0, end - 7.5) * 1.75;
    let t = exp(-vec3f(0.42, 0.18, 0.077) * (e-b));
    let tint = vec3f(0.065 + f32(pixel.x % 3u) * 0.01, 0.22, 0.39);
    return OitMedium(tint * (1.0-t), t);
}

struct OitTestVertex {
    @builtin(position) pos: vec4f,
    @location(0) @interpolate(flat) k: u32,
}

@vertex
fn oitTestVS(@builtin(vertex_index) v: u32,
             @builtin(instance_index) k: u32) -> OitTestVertex {
    let p = vec2f(f32((v << 1u) & 2u), f32(v & 2u));
    return OitTestVertex(vec4f(2.0*p-1.0, 0.5, 1.0), k);
}

@fragment
fn oitTestPS(v: OitTestVertex) -> @location(0) f32 {
    let p = vec2u(v.pos.xy);
    if (oitContains(p)) {
        let span = spans[oitIndex(p)];
        if (v.k < span.y) {
            let layer = samples[span.x + v.k];
            oitSubmit(p, bitcast<f32>(layer.x), layer.y,
                vec4f(unpack2x16float(layer.z), unpack2x16float(layer.w)));
        }
    }
    return 0.0;
}

@compute @workgroup_size(8,8)
fn oitTestResolve(@builtin(global_invocation_id) gid: vec3u) {
    let p = gid.xy + oitParams.origin;
    if (!oitContains(p)) { return; }
    let result = oitResolve(p, 12.0, vec3f(2.0, 0.7, 0.55));
    outputValues[oitIndex(p)] = vec4f(result, 1);
}

// Native graph exercise. A projected red and blue pair cross in the foreground.
// Another triangle covers a subset of pixels, with 22 identical records crossing
// several batch boundaries, colour ties and a descending sequence behind them.
@group(0) @binding(3) var<uniform> oitNativeTest: vec4u;
@group(0) @binding(4) var oitNativeResult: texture_storage_2d<rgba16float, write>;

struct OitNativeVertex {
    @builtin(position) position: vec4f,
    @location(0) eyeVector: vec3f,
    @location(1) @interpolate(flat) id: u32,
    @location(2) premul: vec4f,
}

@vertex
fn oitNativeVS(@builtin(vertex_index) v: u32,
               @builtin(instance_index) instance: u32) -> OitNativeVertex {
    let k = select(instance, 38u-instance, oitNativeTest.x != 0u);
    var p = vec2f(f32((v << 1u) & 2u), f32(v & 2u));
    if (k >= 4u) { p.x *= 0.5; }
    var distanceM = 3.0;
    var id = 11u;
    var rgba = vec4f(0.0625, 0.015625, 0.03125, 0.03125);
    if (k == 0u) {
        distanceM = 1.0 + p.x;
        id = 1u;
        rgba = vec4f(1.0, 0.0, 0.0, 0.5);
    } else if (k == 1u) {
        distanceM = 2.0 - p.x;
        id = 2u;
        rgba = vec4f(0.0, 0.0, 1.0, 0.5);
    } else if (k >= 24u && k < 33u) {
        distanceM = 4.5;
        id = 7u;
        rgba = vec4f(f32(k-23u)/16.0, 0.03125, 0.125, 0.0625);
    } else if (k >= 33u) {
        distanceM = 9.5 - f32(k-33u) * 0.5;
        id = k;
        rgba = vec4f(0.01, 0.25, 0.125, 0.2);
    }
    // Opaque depth should reject k=37. k=38 is a no-op layer.
    let z = select(0.5, 1.0, k == 37u);
    if (k == 38u) { rgba = vec4f(0); }
    return OitNativeVertex(vec4f(2.0*p-1.0, z, 1.0), vec3f(0, 0, distanceM), id, rgba);
}

@compute @workgroup_size(8,8)
fn oitNativeCS(@builtin(global_invocation_id) gid: vec3u) {
    if (!oitContains(gid.xy)) { return; }
    let result = oitResolve(gid.xy, 12.0, vec3f(2.0, 0.7, 0.55));
    textureStore(oitNativeResult, gid.xy, vec4f(result, 1));
}
