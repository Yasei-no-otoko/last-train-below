fn shadowTest(q:vec2i,d:f32)->f32{
    return select(.0,1.,textureLoad(sunDepth,q,0)>=d);
}
fn sunVisible(p:vec3f,bias:f32)->f32{
    let sc=shadowProject(p);
    let uv=sc.xy*vec2f(.5,-.5)+.5;
    if(any(uv<vec2f(.003))||any(uv>vec2f(.997))){return 1.;}
    let at=uv*vec2f(textureDimensions(sunDepth))-.5;
    let cell=vec2i(floor(at));let w=fract(at);
    let z=sc.z-bias/78.;
    return mix(mix(shadowTest(cell,z),shadowTest(cell+vec2i(1,0),z),w.x),
        mix(shadowTest(cell+vec2i(0,1),z),shadowTest(cell+vec2i(1,1),z),w.x),w.y);
}
fn readCaustic(p:vec3f)->f32{
    let dim=vec2i(textureDimensions(sunAtlas));
    let q=fract(causticSpace(p))*vec2f(dim)-.5;
    let coord=vec2i(floor(q))+dim;
    let w=fract(q);
    let am=dim-1;
    let a=textureLoad(sunAtlas,coord&am,0);
    let b=textureLoad(sunAtlas,(coord+vec2i(1,0))&am,0);
    let c=textureLoad(sunAtlas,(coord+vec2i(0,1))&am,0);
    let d=textureLoad(sunAtlas,(coord+1)&am,0);
    let e=mix(mix(a,b,w.x),mix(c,d,w.x),w.y);
    let z=20.-p.y;
    return mix(mix(e.x,e.y,smoothstep(7.,13.,z)),mix(e.z,e.w,smoothstep(18.,20.,z)),smoothstep(13.,18.,z));
}
fn probeOrigin(lod:i32)->vec3f{
    return select(vec3f(0.,1.8,-1.5),vec3f(-4.,1.5,-4.),lod!=0);
}
fn probeSpacing(lod:i32)->f32{return select(.89,4.8,lod!=0);}
