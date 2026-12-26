struct Sample {index:u32, count:u32, width:u32, height:u32}
@group(0) @binding(0) var<uniform> sampleInfo: Sample;
@group(0) @binding(1) var sceneImage:texture_2d<f32>;
@group(0) @binding(2) var<storage,read_write> totals:array<vec4f>;
@group(0) @binding(3) var resolved:texture_storage_2d<rgba16float, write>;
@compute @workgroup_size(8,8) fn filmAccumulate(@builtin(global_invocation_id) i:vec3u) {
    if(i.x>=sampleInfo.width || i.y>=sampleInfo.height){ return; }
    let ix=i.y*sampleInfo.width+i.x;
    var v=textureLoad(sceneImage,i.xy,0);
    if(sampleInfo.index>0u){
        let prior=totals[ix];
        // Alpha carries negative defocus radius. Preserve the sharpest
        // surface that contributed to this pixel during the exposure.
        v=vec4f(v.rgb+prior.rgb,max(v.a,prior.a));
    }
    if(sampleInfo.index+1u==sampleInfo.count){
        let n=f32(sampleInfo.count);
        textureStore(resolved,i.xy,vec4f(v.rgb/n,v.a));
    } else { totals[ix]=v; }
}
