// SPDX-License-Identifier: MIT
// Legacy control only. Archived Last Train Below caustic field from the
// earlier project build. This module never replaces the production shader.
// A periodic 18 m patch. Project a bundle refracted by the wind waves to
// four depths. The determinant is the footprint of the bundle in metres.
// The denominator smooths a finite sun instead of producing infinities.
@group(0) @binding(1) var focused:texture_storage_2d<rgba16float,write>;
fn waveHessian(uv:vec2f,k:vec2f,a:f32,t:f32,phase:f32)->vec3f{
    let m=k*(TAU/18.);
    let phaseSpeed=sqrt(9.81*length(m));
    let value=-a*cos(TAU*dot(uv,k)+phaseSpeed*t+phase);
    return vec3f(m.x*m.x,m.y*m.y,m.x*m.y)*value;
}
fn bundle(uv:vec2f,t:f32)->vec4f{
    var h=waveHessian(uv,vec2f(2,3),.044,t,.4);
    h+=waveHessian(uv,vec2f(7,-2),.016,t,1.12);
    h+=waveHessian(uv,vec2f(3,9),.010,t,2.88);
    h+=waveHessian(uv,vec2f(-5,7),.0115,t,3.21);
    h+=waveHessian(uv,vec2f(13,3),.0041,t,1.84);
    h+=waveHessian(uv,vec2f(8,12),.00265,t,5.69);
    h+=waveHessian(uv,vec2f(-6,16),.00195,t,.84);
    h+=waveHessian(uv,vec2f(20,-7),.00092,t,2.77);
    h+=waveHessian(uv,vec2f(17,16),.00061,t,3.78);
    let d=vec4f(7.,13.,18.,24.)*(1.-1./1.335);
    let jacobian=(1.-h.x*d)*(1.-h.y*d)-h.z*h.z*d*d;
    let area=abs(jacobian);
    let irradiance=1.0/sqrt(jacobian*jacobian+.029);
    return irradiance*(.52+.45*smoothstep(vec4f(.04),vec4f(.9),area))+.11;
}
@compute @workgroup_size(8,8) fn causticCS(@builtin(global_invocation_id) i:vec3u) {
    let uv=(vec2f(i.xy)+.5)/vec2f(textureDimensions(focused));
    let lensDist=vec2f(sin(uv.y*TAU*3.+f.eye.w*.34),cos(uv.x*TAU*2.-f.eye.w*.29))*.011;
    textureStore(focused,i.xy,bundle(uv+lensDist,f.eye.w*.30));
}
