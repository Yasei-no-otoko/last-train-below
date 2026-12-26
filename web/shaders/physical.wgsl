fn hash2D(v:vec2f)->f32{
    var a=fract(vec3f(v.xyx)*vec3f(.1031,.1030,.0973));
    a+=dot(a,a.yzx+33.33);
    return fract((a.x+a.y)*a.z);
}
fn noise2D(q:vec2f)->f32{
    let i=floor(q); let r=fract(q); let w=r*r*(3.-2.*r);
    return mix(mix(hash2D(i),hash2D(i+vec2f(1,0)),w.x),mix(hash2D(i+vec2f(0,1)),hash2D(i+1.),w.x),w.y);
}
fn shadowProject(p:vec3f)->vec3f{
    let sun=f.light.xyz;
    let r=normalize(cross(vec3f(0.,1.,0.),sun));
    let u=cross(sun,r);
    let origin=mix(vec3f(-2.,3.,-4.),vec3f(-18.,3.,-12.),smoothstep(6.,16.,f.time.z));
    let d=p-origin;
    let offset=select(vec2f(0.),f.misc.yz,f.misc.w<0.);
    return vec3f(vec2f(dot(d,r)/27.,dot(d,u)/28.)+offset,.53-dot(d,sun)/78.);
}
fn waterIrradiance(h:f32)->vec3f{
    return exp(-max(0.,20.-h)*vec3f(.093,.039,.030));
}
fn causticSpace(p:vec3f)->vec2f{
    let lightDir=f.light.xyz;
    return (p.xz+lightDir.xz/lightDir.y*(20.-p.y))*.055555556;
}
fn roughSky(ray:vec3f,blur:f32)->vec3f{
    let y=ray.y;
    let star=pow(max(0.,dot(ray,f.light.xyz)),mix(380.,11.,blur));
    let hot=vec3f(1.04,2.07,2.56)*star*(3.1-2.5*blur);
    let sky=mix(vec3f(.002,.007,.016),vec3f(.078,.291,.41),smoothstep(-.13,1.,y));
    let fres=smoothstep(.37,.92,y);
    return sky + hot+vec3f(.32,.55,.65)*fres*fres;
}
