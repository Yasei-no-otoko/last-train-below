// Both halves receive the same interpolated optical surface properties.
@group(0) @binding(0) var<uniform> demoFrame: vec4f;
@group(0) @binding(1) var unsorted: texture_2d<f32>;
@group(0) @binding(2) var sceneOut: texture_storage_2d<rgba16float, write>;

struct KnotVertex {
    @location(0) p: vec3f,
    @location(1) n: vec3f,
    @location(2) uv: vec2f,
    @location(3) color: vec4f,
    @location(4) aux: vec4f,
}
struct KnotSample {
    @builtin(position) clip: vec4f,
    @location(0) eyeVector: vec3f,
    @location(1) @interpolate(flat) id: u32,
    @location(2) rgba: vec4f,
}

fn demoRotate(v: vec2f, angle: f32) -> vec2f {
    let c = cos(angle);
    let s = sin(angle);
    return vec2f(c*v.x-s*v.y, s*v.x+c*v.y);
}

fn knotView(v: vec3f, phase: f32) -> vec3f {
    let yaw = 0.18 + 1.03 * (0.5-0.5*cos(phase));
    let pitch = 0.16 + 0.28*sin(phase+0.65);
    let a = vec3f(demoRotate(v.xz, yaw), v.y).xzy;
    let b = vec3f(a.x, demoRotate(a.yz, pitch));
    return vec3f(demoRotate(b.xy, phase*0.25+0.27), b.z);
}

fn softStrip(x: f32, width: f32) -> f32 {
    let v = x / width;
    return exp(-v*v);
}

fn knotGlass(s: KnotVertex, viewDir: vec3f, normal: vec3f, tangent: vec3f) -> vec4f {
    let cosView = dot(normal, viewDir);
    let nv = abs(cosView);
    let rim = pow(1.0 - saturate(nv), 3.0);
    let front = select(0.22, 1.0, cosView > 0.0);
    let n = select(-normal, normal, cosView > 0.0);
    let refl = reflect(-viewDir, n);
    let hue = s.uv.x * 6.2831853;
    let depthColor = smoothstep(-0.11, 0.15, sin(hue+0.5));
    let brass = vec3f(1.0, 0.54, 0.14);
    let amber = vec3f(1.0, 0.135, 0.009);
    let turquoise = mix(vec3f(0.002, 0.85, 0.70), vec3f(0.002, 0.22, 0.62),
                        smoothstep(0.42, 1.0, sin(3.0*hue-0.4)));
    let tint = mix(mix(brass, amber, smoothstep(-0.4, 0.52, sin(2.0*hue+1.0))),
                   turquoise, depthColor);
    let key = normalize(vec3f(-0.62, 0.75, -0.59));
    let sky = saturate(0.5+0.5*dot(n,key));
    let lateral = dot(n,normalize(cross(tangent,viewDir)));
    let upper = dot(refl, normalize(vec3f(0.07, 0.95, 0.30)));
    let side = dot(refl, normalize(vec3f(0.82, 0.25, -0.32)));
    let topBox = softStrip(upper-0.62,0.10) * (0.16+0.84*sky);
    let keyBar = softStrip(side+0.44,0.061) * pow(sky,2.0);
    let glint = pow(max(0.0,dot(refl,key)),24.0);
    let hair = softStrip(lateral+0.85,0.027) * (1.0-abs(dot(tangent,key)));
    let edge = softStrip(abs(lateral)-0.965,0.017);
    let collar = softStrip(1.0-cos(8.0*hue+1.8),0.0003);
    let tintLight = mix(tint,vec3f(1.0,0.56,0.18),collar);
    let alpha = clamp(0.23 + front*(0.35+0.14*sky) + 0.42*rim + 0.28*collar, 0.0, 0.99);
    let vein = 0.12+0.88*pow(sin(s.uv.y*12.56637+hue*1.0)*0.5+0.5,3.0);
    let caustic = softStrip(lateral-0.59,0.25)+0.24*softStrip(lateral+0.56,0.25);
    let light = (0.11+1.2*pow(sky,3.5)) * (0.42+0.58*vein);
    let body = tintLight*(light+0.68*edge+0.36*rim+0.59*collar+0.67*caustic);
    let env = mix(vec3f(0.84,0.97,1.0), tintLight, 0.38);
    let spec = env*(1.95*topBox+1.35*keyBar+5.2*glint+0.92*hair);
    let rgb = body*alpha + front*spec*(0.43+rim) + env*edge*0.22;
    return vec4f(rgb,alpha);
}

@vertex
fn knotVS(s: KnotVertex) -> KnotSample {
    let phase = demoFrame.x * (6.2831853/8.0);
    let push = smoothstep(1.6, 4.0, demoFrame.x) * (1.0-smoothstep(4.7,7.45,demoFrame.x));
    let p = knotView(s.p, phase);
    let camera = vec3f(-0.22*push,0.19*push,9.5);
    let toPoint = p + camera;
    let scale = 2.71 + 2.77*push;
    let projection = toPoint.xy * vec2f(scale,scale*demoFrame.w) + demoFrame.yz*toPoint.z;
    let clip = vec4f(projection, toPoint.z-0.15, toPoint.z);
    let rgba = knotGlass(s,-normalize(toPoint),knotView(s.n,phase),knotView(s.aux.xyz,phase));
    return KnotSample(clip, toPoint, u32(s.aux.w), rgba);
}

fn oitMedium(pixel: vec2u, begin: f32, end: f32) -> OitMedium {
    return OitMedium(vec3f(0.0), exp(-vec3f(0.024,0.012,0.008)*(end-begin)));
}

@fragment
fn unsortedPS(s: KnotSample) -> @location(0) vec4f {
    // In a pure absorber, attenuating each fragment by its full eye path
    // is algebraically equivalent to multiplying interval transmissions.
    let t = oitMedium(vec2u(s.clip.xy),0.0,length(s.eyeVector)).transmittance;
    return vec4f(t*s.rgba.rgb,s.rgba.a);
}

@compute @workgroup_size(8,8)
fn knotCS(@builtin(global_invocation_id) gid: vec3u) {
    let wh = textureDimensions(unsorted);
    let p = gid.xy;
    if (any(p>=wh) || !oitContains(p)) { return; }
    let a = textureLoad(unsorted,p,0).rgb;
    let b = oitResolve(p,32.0,vec3f(0.0));
    textureStore(sceneOut, p, vec4f(a,1));
    textureStore(sceneOut, p+vec2u(wh.x,0), vec4f(b,1));
}
