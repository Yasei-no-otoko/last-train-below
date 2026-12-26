@group(0) @binding(1) var litTex:texture_2d<f32>;
@group(0) @binding(2) var nzTex:texture_2d<f32>;
@group(0) @binding(3) var indirectTex:texture_2d<f32>;
@group(0) @binding(4) var aoTex:texture_2d<f32>;
@group(0) @binding(5) var inscatter:texture_2d<f32>;
@group(0) @binding(6) var waterImage:texture_storage_2d<rgba16float,write>;
fn fogBilinear(uv:vec2f,j:i32,dims:vec2i)->vec4f{
    if(j<0){return vec4f(0);}
    let p=clamp(uv*vec2f(dims)-.5,vec2f(0.),vec2f(dims)-1.0001);
    let a=fogCoord(vec2i(p),j,dims);let w=fract(p);
    return mix(mix(textureLoad(inscatter,a,0),textureLoad(inscatter,a+vec2i(1,0),0),w.x),
        mix(textureLoad(inscatter,a+vec2i(0,1),0),textureLoad(inscatter,a+1,0),w.x),w.y);
}
fn samplePrefix(pixel:vec2u,d:f32)->vec4f{
    if(d<=0.){return vec4f(0.);}
    let rows=select(4,12,f.misc.w<0.);
    let steps=8*rows;
    let dims=vec2i(textureDimensions(inscatter))/vec2i(8,rows);
    let uv=(vec2f(pixel)+.5)/f.lens.xy;
    let pos=min(sqrt(d/FAR_WATER),1.)*f32(steps);
    let b=min(steps-1,i32(pos));
    let a=b-1;
    let x=f32(b);
    let w=clamp((pos*pos-x*x)/(x+x+1.),0.,1.);
    return mix(fogBilinear(uv,a,dims),fogBilinear(uv,b,dims),w);
}
fn oitMedium(pixel:vec2u,begin:f32,end:f32)->OitMedium {
    let start=samplePrefix(pixel,begin);
    let finish=samplePrefix(pixel,end);
    let inv=1./max(vec3f(1.e-8),seaT(begin)*exp(-start.a));
    return OitMedium(max(vec3f(0.),finish.rgb-start.rgb)*inv,min(vec3f(1.),seaT(end)*exp(-finish.a)*inv));
}
fn underside(ray:vec3f)->vec3f {
    let t=f.eye.w;
    let xz=f.eye.xz+ray.xz*(20.-f.eye.y)/max(ray.y,.001);
    let a=noise2D(xz*.21+t*.073);
    let b=noise2D(xz*vec2f(.56,1.1)+vec2f(.11,-.142)*t+a*.61);
    let glitter=pow(max(0.,dot(f.light.xyz,ray)),65.)*(.24+2.37*b);
    let ripples=vec3f(.067,.31,.56)*(.37+a*.44+1.9*b*b)+vec3f(2.67,2.31,1.38)*glitter;
    return mix(vec3f(.0008,.013,.041),ripples,smoothstep(.15,.71,ray.y));
}
@compute @workgroup_size(8,8) fn waterCS(@builtin(global_invocation_id) i:vec3u){
    let p=i.xy;
    if(any(p>=vec2u(f.lens.xy))||!oitContains(p)){return;}
    let nz=textureLoad(nzTex,p,0);
    let rv=rayVector(vec2f(p)+.5);
    let ray=normalize(rv);
    var d=FAR_WATER;
    var color=vec3f(0);
    var ao=textureLoad(aoTex,p,0);
    let flags=u32(f.modes.w);
    if(nz.w>0.){
        d=nz.w*length(rv);
        let direct=textureLoad(litTex,p,0).rgb;
        let indirect=textureLoad(indirectTex,p,0).rgb;
        if((flags&2048u)!=0u){ao=vec4f(nz.xyz,1.);}
        let bentTint=clamp(1.+.33*(ao.y-nz.y),.65,1.32);
        color=direct+indirect*(ao.w*bentTint);
    }else{
        color=underside(ray);
        if(ray.y>0.){d=min(d,(20.-f.eye.y)/ray.y);}
    }
    if(f.misc.w<0.){
        // The off-axis film camera uses axial depth, independent of the
        // length of this pixel's ray. Sky is focused at infinity.
        let invZ=select(0.,1./max(.01,nz.w),nz.w>0.);
        let invFocus=1./max(.15,f.misc.x);
        let limit=min(256.,f.extra.y*abs(invZ-invFocus));
        oitLens=vec3f(f.extra.y*length(rv),f.extra.y*invFocus,limit);
    }
    var through=oitResolve(p,d,color);
    if((flags&512u)!=0u){through=vec3f(ao.w);}
    let support=select(1.,-oitLens.z,f.misc.w<0.);
    textureStore(waterImage,p,vec4f(clamp(through,vec3f(0),vec3f(240)),support));
}
