// All distances are metres. Right-handed world, Y up. Positive forward depth.
struct Frame {
    right: vec4f, up: vec4f, forward: vec4f, eye: vec4f,
    time: vec4f, lens: vec4f, light: vec4f, modes: vec4f,
    prevRight: vec4f, prevUp: vec4f, prevForward: vec4f, prevEye: vec4f,
    prevTime: vec4f, prevLens: vec4f, extra: vec4f, misc: vec4f
}
@group(0) @binding(0) var<uniform> f: Frame;
const PI: f32 = 3.141592653589793;
const TAU: f32 = 6.283185307179586;
fn toClip(p: vec3f, r:vec4f, u:vec4f, fw:vec4f, e:vec4f, lens:vec4f) -> vec4f{
    let v=p-e.xyz;
    let z=dot(fw.xyz,v);
    let clip=vec2f(dot(r.xyz,v)/u.w,dot(u.xyz,v))/r.w+lens.zw*vec2f(2.,-2.)/lens.xy*z;
    return vec4f(clip,(z-0.045)*1.00022505,z);
}
fn project(p:vec3f)->vec4f {return toClip(p,f.right,f.up,f.forward,f.eye,f.lens);}
fn rayVector(px:vec2f)->vec3f {
    let q=((px-f.lens.zw)/f.lens.xy-0.5)*vec2f(2.,-2.)*f.right.w;
    return f.forward.xyz + f.right.xyz*(q.x*f.up.w)+f.up.xyz*q.y;
}
fn screenRay(pixel:vec2u)->vec3f { return normalize(rayVector(vec2f(pixel)+0.5)); }
