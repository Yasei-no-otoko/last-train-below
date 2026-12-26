@group(0) @binding(0) var canvasImage: texture_2d<f32>;
@vertex fn blitVS(@builtin(vertex_index) index:u32) -> @builtin(position) vec4f{
    let b = vec2f(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4f(b * 2.0 - 1.0, 0.0, 1.0);
}
@fragment fn blitPS(@builtin(position) p:vec4f) -> @location(0) vec4f{
    return textureLoad(canvasImage,vec2i(p.xy),0);
}
