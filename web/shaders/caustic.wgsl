// SPDX-License-Identifier: MIT
// A 4.652 mrad angular disk projected through flat water, circularized at
// the nominal incidence angle. Nonnegative, normalized weights account for
// the bilinear tent already present in each deposited photon footprint.
@group(0) @binding(1) var focused:texture_storage_2d<rgba16float,write>;
@group(0) @binding(2) var<storage,read> incidentFlux:array<vec4u>;
var<workgroup> lensTile:array<vec4f,196>;

@compute @workgroup_size(8,8) fn causticCS(@builtin(global_invocation_id) gid:vec3u,
            @builtin(local_invocation_id) local:vec3u,@builtin(local_invocation_index) li:u32){
    let n=textureDimensions(focused).x;
    // Film integrates over the disk in the FP32 exposure accumulator.
    // Applying the real-time footprint as well would spread the beam twice.
    if(f.misc.w<0.){
        textureStore(focused,gid.xy,vec4f(incidentFlux[gid.y*n+gid.x])*(1./4096.));
        return;
    }
    let light=f.modes.y>.5;
    for(var j=li;j<196u;j+=64u){
        let src=(gid.xy-local.xy+vec2u(j%14u,j/14u)+vec2u(n-3u)) & vec2u(n-1u);
        lensTile[j]=vec4f(incidentFlux[src.y*n+src.x])*(1./4096.);
    }
    workgroupBarrier();
    let p=(local.y+3u)*14u+local.x+3u;
    var irradiance=vec4f(0);
    irradiance+=select(vec4f(0.546924660,0.151905571,0.066118088,0.056039226),vec4f(0.853481086,0.592735898,0.375589006,0.302697734),light)*
        (lensTile[p]);
    irradiance+=select(vec4f(0.107525875,0.138432412,0.077640053,0.060218212),vec4f(0.036629729,0.098616209,0.134660848,0.141979264),light)*
        (lensTile[p-14u] + lensTile[p-1u] + lensTile[p+1u] + lensTile[p+14u]);
    irradiance+=select(vec4f(0.005742960,0.069579689,0.078059730,0.066765128),vec4f(0.000000000,0.003199817,0.021441900,0.032346303),light)*
        (lensTile[p-15u] + lensTile[p-13u] + lensTile[p+13u] + lensTile[p+15u]);
    irradiance+=select(vec4f(0.000000000,0.004011506,0.041243849,0.046899311),vec4f(0.000000000,0.000000000,0.000000000,0.000000000),light)*
        (lensTile[p-28u] + lensTile[p-2u] + lensTile[p+2u] + lensTile[p+28u]);
    irradiance+=select(vec4f(0.000000000,0.000000000,0.018263423,0.031000212),vec4f(0.000000000,0.000000000,0.000000000,0.000000000),light)*
        (lensTile[p-29u] + lensTile[p-27u] + lensTile[p-16u] + lensTile[p-12u] +
         lensTile[p+12u] + lensTile[p+16u] + lensTile[p+27u] + lensTile[p+29u]);
    irradiance+=select(vec4f(0.000000000,0.000000000,0.000000000,0.000107118),vec4f(0.000000000,0.000000000,0.000000000,0.000000000),light)*
        (lensTile[p-30u] + lensTile[p-26u] + lensTile[p+26u] + lensTile[p+30u]);
    textureStore(focused,gid.xy,irradiance);
}
