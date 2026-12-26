@group(0) @binding(1) var baseImage:texture_2d<f32>;
@group(0) @binding(2) var haloNear:texture_2d<f32>;
@group(0) @binding(3) var haloMid:texture_2d<f32>;
@group(0) @binding(4) var haloFar:texture_2d<f32>;
@group(0) @binding(5) var imageOut:texture_storage_2d<rgba16float,write>;
fn bilinear(img:texture_2d<f32>, uv:vec2f)->vec3f{
    let dim=vec2f(textureDimensions(img));
    let xy=clamp(uv*dim-.5,vec2f(0.),dim-1.0001);
    let p=vec2i(xy);let w=fract(xy);
    return mix(mix(textureLoad(img,p,0).rgb,textureLoad(img,p+vec2i(1,0),0).rgb,w.x),
        mix(textureLoad(img,p+vec2i(0,1),0).rgb,textureLoad(img,p+1,0).rgb,w.x),w.y);
}
@compute @workgroup_size(8,8) fn finishCS(@builtin(global_invocation_id) i:vec3u){
    let p=i.xy;
    if(any(p>=vec2u(f.lens.xy))){return;}
    let uv=(vec2f(p)+.5)/f.lens.xy;
    let base=textureLoad(baseImage,p,0);
    var c=base.rgb;
    let q=(uv-.5)*vec2f(1.,.80);
    if((u32(f.modes.w)&512u)==0u){
        var bloom=bilinear(haloNear,uv)*.053+bilinear(haloMid,uv)*.082+bilinear(haloFar,uv)*.156;
        let delta=vec2f(1.7,.8)/vec2f(textureDimensions(haloFar));
        bloom+=.035*(bilinear(haloFar,uv+delta)+bilinear(haloFar,uv-delta));
        let vignette=1.-.53*smoothstep(.045,.41,dot(q,q));
        let graded=c+bloom;
        let value=dot(graded,vec3f(.23,.65,.12));
        let toe=.60+.40*smoothstep(.0,.20,value);
        c=max(vec3f(.0001),mix(vec3f(value),graded,1.038)*toe)*vignette*f.extra.z;
    }
    textureStore(imageOut,p,vec4f(c,select(1.,base.a,f.misc.w<0.)));
}
