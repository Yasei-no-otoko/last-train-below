@group(0) @binding(1) var displayInput:texture_2d<f32>;
@group(0) @binding(2) var displayOutput:texture_storage_2d<rgba16float,write>;
fn shoulder(c:vec3f,k:f32,p:f32)->vec3f{
    let x=max(max(c.x,c.y),c.z);
    if(x<=k){return c;}
    return c*((k+(p-k)*(1.0-exp(-(x-k)/(p-k))))/x);
}
fn srgb(s:vec3f)->vec3f{
    return select(1.055*pow(s,vec3f(1./2.4))-.055,12.92*s,s<=vec3f(.0031308));
}
@compute @workgroup_size(8,8) fn displayCS(@builtin(global_invocation_id) id:vec3u) {
    if(any(id.xy>=vec2u(f.lens.xy))){return;}
    let c=max(vec3f(0),textureLoad(displayInput,id.xy,0).rgb);
    let hdr=shoulder(c,1.,1000./203.);
    var col=srgb(shoulder(hdr,.4,1.));
    if(f.modes.x>0.5){col=hdr*(203./80.);}
    textureStore(displayOutput,id.xy,vec4f(col,1.));
}
