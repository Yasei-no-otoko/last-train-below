struct VertexIn {
    @location(0) p:vec3f,
    @location(1) n:vec3f,
    @location(2) uv:vec2f,
    @location(3) color:vec4f,
    @location(4) aux:vec4f
}
struct Surface {p:vec3f, n:vec3f, uv:vec2f, color:vec4f, aux:vec4f}
struct Material {albedo:vec3f, alpha:f32, normal:vec3f, roughness:f32, metal:f32, glow:vec3f}
struct FishInstance {pos:vec4f,dir:vec4f,anim:vec4f}
struct Batch {first:u32, count:u32, base:u32, num:u32}
@group(0) @binding(1) var<uniform> batch:Batch;
@group(0) @binding(2) var<storage,read> school:array<FishInstance>;
@group(0) @binding(3) var<storage,read> lastSchool:array<FishInstance>;
@group(0) @binding(4) var letters:texture_2d<f32>;
fn deform(v:VertexIn, index:u32, t:f32, past:bool) -> Surface {
    if(v.aux.x==5.){return splitFlap(v,t);}
    if(v.aux.x>=20.){return oceanVertex(v,t);}
    if(v.aux.x>=10.){
        if(past){return fishVertex(v,lastSchool[index],index,t);}
        return fishVertex(v,school[index],index,t);
    }
    return Surface(v.p,v.n,v.uv,v.color,v.aux);
}
fn getMaterial(s:Surface, eyeDir:vec3f)->Material{
    if(s.aux.x>=20.){return oceanMaterial(s,eyeDir,f.eye.w);}
    if(s.aux.x>=10.){return fishMaterial(s,eyeDir,f.eye.w);}
    return stationMaterial(s,eyeDir);
}
struct Varying {
    @builtin(position) clip:vec4f,
    @location(0) p:vec3f,
    @location(1) n:vec3f,
    @location(2) uv:vec2f,
    @location(3) color:vec4f,
    @location(4) aux:vec4f,
    @location(5) prev:vec4f,
    @location(6) @interpolate(flat) key:u32
}
@vertex fn worldVS(v:VertexIn,@builtin(instance_index) inst:u32)->Varying {
    let index=batch.base+inst;
    let s=deform(v,index,f.eye.w,false);
    let old=deform(v,index,f.prevEye.w,true);
    let prev=toClip(old.p,f.prevRight,f.prevUp,f.prevForward,f.prevEye,f.prevLens);
    let id=select(32000u+u32(s.aux.x),index+1u,v.aux.x>=10.&&v.aux.x<20.);
    return Varying(project(s.p),s.p,s.n,s.uv,s.color,s.aux,prev,id);
}
@vertex fn shadowVS(v:VertexIn,@builtin(instance_index) inst:u32)->@builtin(position) vec4f {
    let s=deform(v,batch.base+inst,f.eye.w,false);
    return vec4f(shadowProject(s.p),1.);
}
@fragment fn shadowPS(){}
struct LayerVertex {
    @builtin(position) clip:vec4f,
    @location(0) viewFromEye:vec3f,
    @location(1) @interpolate(flat) stableId:u32,
    @location(2) premul:vec4f
}
@vertex fn layerVS(v:VertexIn,@builtin(instance_index) inst:u32,@builtin(vertex_index) vid:u32)->LayerVertex {
    let index=batch.base+inst;
    let s=deform(v,index,f.eye.w,false);
    let view=normalize(f.eye.xyz-s.p);
    let m=getMaterial(s,view);
    let lit=illuminate(m,s,view,true);
    let rgb=lit.direct+lit.indirect;
    let a=clamp(m.alpha,0.,1.);
    let key=vid*2654435761u+index*348353u;
    return LayerVertex(project(s.p),s.p-f.eye.xyz,key,vec4f(rgb*a,a));
}
struct GeometryOut {
    @location(0) direct:vec4f,
    @location(1) normalZ:vec4f,
    @location(2) indirect:vec4f,
    @location(3) velocity:vec4f
}
@fragment fn worldPS(inV:Varying)->GeometryOut {
    let s=Surface(inV.p,normalize(inV.n),inV.uv,inV.color,vec4f(round(inV.aux.x),inV.aux.yzw));
    let view=normalize(f.eye.xyz-s.p);
    let m=getMaterial(s,view);
    let light=illuminate(m,s,view,false);
    let z=dot(s.p-f.eye.xyz,f.forward.xyz);
    let motion=(inV.prev.xy/max(.01,inV.prev.w)*vec2f(.5,-.5)+.5)*f.lens.xy-inV.clip.xy;
    // Exact normal binary16 tokens with space for 16384 fish and 256 station materials.
    // The second channel stores predicted previous depth, including object motion.
    let serial=select(inV.key,16385u+(inV.key&255u),inV.key>=32000u);
    let token=unpack2x16float(1024u+serial).x;
    let bytes=vec2f(f32(inV.key & 255u), f32(inV.key >> 8u));
    let key=select(vec2f(token,inV.prev.w),bytes,(u32(f.modes.w)&64u)!=0u);
    let n=select(-m.normal,m.normal,dot(m.normal,view)>=0.);
    return GeometryOut(vec4f(light.direct,1.),vec4f(n,z),vec4f(light.indirect,1.),vec4f(motion,key));
}
