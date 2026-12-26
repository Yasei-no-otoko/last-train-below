// SPDX-License-Identifier: MIT
// Phase screen at mean y=20 m. Splat rays before any scene occlusion.
// 18 m periodic physical tile, on the same shear as causticSpace().
@group(0) @binding(1) var<storage,read_write> photonFlux:array<atomic<u32>>;

const SNELL_ETA = 1.0/1.335;
const SNELL_POWER = 4096.0;

fn swell(uv:vec2f, t:f32, cycles:vec2f, amplitude:f32, offset:f32)->vec3f{
    let k=cycles*(TAU/18.);
    let phase=TAU*dot(uv,cycles)-sqrt(9.81*length(k))*t+offset;
    return amplitude*vec3f(cos(phase),-sin(phase)*k);
}

// Integer wave vectors close exactly across the tile. Height and both
// partial derivatives are in metres and metres per metre respectively.
// The simulation clock is slowed for the camera.
fn seaLens(uv:vec2f,t:f32)->vec3f{
    var h=swell(uv,t,vec2f(3,2),0.0166493,4.45792);
    h+=swell(uv,t,vec2f(6,5),0.0070760,0.86423);
    h+=swell(uv,t,vec2f(6,-3),0.0049948,0.31891);
    h+=swell(uv,t,vec2f(-5,9),0.0038293,2.71849);
    h+=swell(uv,t,vec2f(2,12),0.0032882,1.70480);
    h+=swell(uv,t,vec2f(11,9),0.0028304,4.06849);
    h+=swell(uv,t,vec2f(-12,-11),0.0009990,4.77678);
    h+=swell(uv,t,vec2f(19,-3),0.0019147,4.31050);
    h+=swell(uv,t,vec2f(14,-16),0.0014984,2.91254);
    h+=swell(uv,t,vec2f(9,23),0.0007492,0.11961);
    h+=swell(uv,t,vec2f(-9,26),0.0004995,1.36751);
    h+=swell(uv,t,vec2f(22,19),0.0005827,4.06854);
    h+=swell(uv,t,vec2f(26,-17),0.0005411,1.56779);
    h+=swell(uv,t,vec2f(33,9),0.0004995,4.26849);
    h+=swell(uv,t,vec2f(-6,37),0.0002164,5.95552);
    h+=swell(uv,t,vec2f(-14,36),0.0001707,4.21076);
    h+=swell(uv,t,vec2f(22,-39),0.0001540,3.99134);
    h+=swell(uv,t,vec2f(48,3),0.0001165,5.79109);
    h+=swell(uv,t,vec2f(-29,-43),0.0000832,4.24027);
    h+=swell(uv,t,vec2f(12,57),0.0000832,1.98245);
    return h;
}

fn transmission(ci:f32,ct:f32)->f32{
    let r=(vec2f(SNELL_ETA,1.)*ci-vec2f(1.,SNELL_ETA)*ct)/
          (vec2f(SNELL_ETA,1.)*ci+vec2f(1.,SNELL_ETA)*ct);
    return 1.-.5*dot(r,r);
}

fn deposit(q:vec2f,n:u32,layer:u32,power:u32){
    // Integer splitting keeps the sum exactly equal at every depth.
    let w=fract(q);
    let b=vec2u(vec2i(floor(q))) & vec2u(n-1u);
    let c=(b+1u)&vec2u(n-1u);
    let top=b.y*n;
    let bottom=c.y*n;
    let right=u32(f32(power)*w.x+.5);
    let left=power-right;
    let south=vec2u(vec2f(f32(left),f32(right))*w.y+.5);
    atomicAdd(&photonFlux[(top+b.x)*4u+layer],left-south.x);
    atomicAdd(&photonFlux[(top+c.x)*4u+layer],right-south.y);
    atomicAdd(&photonFlux[(bottom+b.x)*4u+layer],south.x);
    atomicAdd(&photonFlux[(bottom+c.x)*4u+layer],south.y);
}

@compute @workgroup_size(8,8) fn refractCS(@builtin(global_invocation_id) id:vec3u){
    let n=select(512u,256u,f.modes.y>.5);
    // Two displaced square lattices form one rotated lattice. Separate
    // dispatch rows avoid adjacent lanes fighting over the same counters.
    let uv=(vec2f(id.xy & vec2u(n-1u)) + select(.25,.75,id.y>=n))/f32(n);
    let h=seaLens(uv,f.eye.w*.30);
    let face=vec3f(-h.y,1.,-h.z);
    let normal=normalize(face);
    // The scene already stores the underwater direction toward the light.
    // Invert flat Snell first, with a safety margin for a grazing light.
    let axis=f.light.xz/SNELL_ETA;
    let air=axis*min(1.,.985*inverseSqrt(max(1.e-6,dot(axis,axis))));
    let wi=vec3f(air.x,sqrt(1.-dot(air,air)),air.y);
    let flat=air*SNELL_ETA;
    let flatCos=sqrt(1.-dot(flat,flat));
    let ray=refract(-wi,normal,SNELL_ETA);
    let slope=ray.xz/(-ray.y);
    let ci=max(0.,dot(wi,normal));
    let ct=-dot(normal,ray);
    // Per horizontal surface cell, relative projected area times unpolarized
    // Fresnel transmission, normalized to a flat water interface.
    let flux=max(0.,dot(wi,face))/wi.y*transmission(ci,ct)/transmission(wi.y,flatCos);
    let power=u32(flux*(SNELL_POWER/2.0)+.5);
    // Subtract the nominal refracted drift already in the receiver lookup.
    let start=(uv+slope*(h.x/18.))*f32(n)-.5;
    let delta=(slope+flat/flatCos)*(f32(n)/18.);
    deposit(start+delta*7.,n,0u,power);
    deposit(start+delta*13.,n,1u,power);
    deposit(start+delta*18.,n,2u,power);
    deposit(start+delta*20.,n,3u,power);
}
