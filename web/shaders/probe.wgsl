// Two nested 16^3 irradiance volumes. Direct caustics are evaluated at
// the surface. Probes carry only the lower-frequency secondary illumination.
@group(0) @binding(1) var sunAtlas:texture_2d<f32>;
@group(0) @binding(2) var sunDepth:texture_depth_2d;
@group(0) @binding(3) var volumeOut:texture_storage_2d<rgba16float,write>;
@compute @workgroup_size(8,8) fn probeCS(@builtin(global_invocation_id) i:vec3u){
    let lod=i32(i.y/16u);
    let cell=vec3f(f32(i.x%16u),f32(i.y%16u),f32(i.x/16u));
    let p=probeOrigin(lod)+(cell-7.5)*probeSpacing(lod);
    let vis=.25*(sunVisible(p,.1)+sunVisible(p+vec3f(.49,.19,-.35),.1)+sunVisible(p+vec3f(-.41,.03,-.48),.1)+sunVisible(p+vec3f(.09,.32,.5),.1));
    let floorNear=exp(-abs(p.y+3.)*.26);
    let underDeck=(1.-smoothstep(-.15,.05,p.y))*smoothstep(0.,.25,p.z)*(1.-smoothstep(7.,8.,p.z));
    let skylight=vec3f(.049,.171,.257)*(.31+.69*vis);
    let bounce=vec3f(.053,.052,.025)*floorNear*(.29+.71*vis)*(.75+.25*readCaustic(p));
    let rail=vec3f(.43,.148,.027)*exp(-.54*abs(p.x+4.3)-.72*abs(p.y-4.1)-.85*abs(p.z-.83));
    let indirect=(skylight+bounce+rail)*mix(vec3f(.59),vec3f(1.32),waterIrradiance(p.y))*(1.-.69*underDeck);
    textureStore(volumeOut,i.xy,vec4f(indirect,vis));
}
