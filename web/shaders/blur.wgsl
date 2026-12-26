@group(0) @binding(0) var src:texture_2d<f32>;
@group(0) @binding(1) var dst:texture_storage_2d<rgba16float,write>;
fn downsample(at:vec2u,threshold:bool) {
    if(any(at>=textureDimensions(dst))){return;}
    let hi=vec2i(textureDimensions(src))-1;
    var total=vec3f(0.);
    for(var y=-1;y<=2;y++){
        for(var x=-1;x<=2;x++){
            let uv=clamp(vec2i(at)*2+vec2i(x,y),vec2i(0),hi);
            let c=textureLoad(src,uv,0).rgb;
            let lum=max(c.x,max(c.y,c.z));
            let w=select(1.,3.,x==0||x==1)*select(1.,3.,y==0||y==1);
            let factor=select(1.,smoothstep(.32,1.55,lum),threshold);
            total+=min(c,vec3f(18.0))*factor*w;
        }
    }
    textureStore(dst,at,vec4f(total/64.,1.));
}
@compute @workgroup_size(8,8) fn glareCS(@builtin(global_invocation_id) i:vec3u){downsample(i.xy,true);}
@compute @workgroup_size(8,8) fn blurCS(@builtin(global_invocation_id) i:vec3u){downsample(i.xy,false);}
