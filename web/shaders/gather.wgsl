// WebGPU storage atomics may execute before depth rejection. The explicit
// check also keeps the count and scatter passes identical on all drivers.
@group(0) @binding(8) var gatherNormal:texture_2d<f32>;
@fragment fn layerPS(v:LayerVertex){
    let p=vec2u(v.clip.xy);
    let z=textureLoad(gatherNormal,p,0).w;
    if(z>0. && dot(v.viewFromEye,f.forward.xyz)>z){return;}
    oitSubmit(p,length(v.viewFromEye),v.stableId,v.premul);
}
// The scan and gather stages do not traverse the medium. Its real
// implementation is used by the separate resolve stage.
fn oitMedium(pixel:vec2u,begin:f32,end:f32)->OitMedium {
    return OitMedium(vec3f(0.),vec3f(1.));
}
