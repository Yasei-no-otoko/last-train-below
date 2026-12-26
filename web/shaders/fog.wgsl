@group(0) @binding(1) var sunAtlas:texture_2d<f32>;
@group(0) @binding(2) var sunDepth:texture_depth_2d;
@group(0) @binding(3) var integrated:texture_storage_2d<rgba16float,write>;
struct Beacon { center:vec4f, orientation:vec4f, motion:vec4f }
@group(0) @binding(4) var<storage,read> lead:array<Beacon>;
struct Glow { at:f32, amplitude:vec3f, width:f32 }
// A forward-scattering lobe around a fish. Factor the 3-D Gaussian into
// perpendicular and axial terms. Integrating down a ray avoids flicker
// when the two lights slip between froxel planes during departure.
fn projectLight(ray:vec3f,pos:vec3f,width:f32,energy:vec3f)->Glow{
    let d=pos-f.eye.xyz;
    let t=dot(ray,d);
    let off=d-t*ray;
    let fall=exp(-dot(off,off)/(width*width))*smoothstep(-.1,.25,t);
    return Glow(t,energy*fall*seaT(max(.0,t)),width);
}
fn column(g:Glow,d:f32,silt:f32)->vec3f{
    let z=clamp((d-g.at)/g.width,-1.6,1.6);
    let axial=smoothstep(-1.6,1.6,z);
    return g.amplitude*axial*exp(-silt);
}
fn streak(p:vec3f)->f32{
    // The projection is stationary in water space, so a moving fish cannot
    // drag a highlight along. Gaps in the canopy modulate the diffuse field.
    let q=causticSpace(p)*18.;
    let k0=noise2D(q*.35+vec2f(f.eye.w*.042,.0));
    let k1=noise2D(q*vec2f(1.25,.42)+vec2f(2.21,.03*f.eye.w));
    let slit=sin(q.x*1.72+q.y*.38+1.57*k1+.24*f.eye.w);
    let bands=smoothstep(.46,.97,k0*.41+k1*.44+slit*.435);
    let crack=smoothstep(.72,1.,slit)*smoothstep(.42,.79,k0);
    let veil=.076+1.53*bands*bands+3.45*crack;
    // As the canopy opens, a broad shaft reaches the far side of the
    // canyon. Its footprint stays fixed on the sea surface, in metres.
    let gap=(q+vec2f(54.,47.))*vec2f(.051,.055);
    let skylight=(1.-smoothstep(.025,1.,dot(gap,gap)))*smoothstep(5.8,13.1,p.y);
    return (veil+1.75*skylight*smoothstep(14.9,17.3,f.time.z))*(.57+.53*min(2.75,readCaustic(p)));
}
@compute @workgroup_size(8,8) fn fogCS(@builtin(global_invocation_id) id:vec3u) {
    let rows=select(4u,12u,f.misc.w<0.);
    let steps=i32(rows)*8;
    let dims=textureDimensions(integrated)/vec2u(8,rows);
    if(any(id.xy>=dims)){return;}
    let uv=(vec2f(id.xy)+.5)/vec2f(dims);
    let ray=normalize(rayVector(uv*f.lens.xy));
    let sun=f.light.xyz;
    let c=max(-.99999,min(1.,dot(sun,ray)));
    let phase=.61+.36*pow(max(.1,1.3969-1.26*c),-1.5);
    let cold=mix(vec3f(.0016,.014,.041),vec3f(.007,.129,.217),smoothstep(-.32,.8,ray.y));
    let warm=mix(vec3f(.009,.059,.072),vec3f(.114,.417,.526),smoothstep(-.21,.77,ray.y));
    let route=smoothstep(-.53,1.25,f.time.z);
    let kiss=exp(-2.25*(f.time.z+16.)*(f.time.z+16.))*f.time.y;
    let delta=f.time.z-16.;
    let wink=exp(-18.*delta*delta);
    let pairGlow=mix(vec3f(.159,.044,.004)*(.80+.42*kiss),vec3f(.64,.011,.006)*(1.+2.2*wink),route);
    let size=.212+.041*kiss+.062*route;
    let one=projectLight(ray,lead[0].center.xyz,size,pairGlow);
    let two=projectLight(ray,lead[1].center.xyz,size,pairGlow*vec3f(1.,1.34,1.));
    var L=vec3f(0.);
    var tau=0.;
    var prevT=vec3f(1.);
    var d0=0.;
    var lastLight=1.;
    let grain=hash2D(vec2f(id.xy)*.671+f.lens.zw);
    for(var j=0;j<steps;j++){
        let slice=f32(j+1)*(1./f32(steps));
        let d1=slice*slice*FAR_WATER;
        // Sweep the full interval over the exposure. A golden-ratio
        // rotation separates successive depths without screen-space noise.
        let u=fract(-f.misc.w+f32(j)*.618033989);
        // First-order inverse CDF at a representative extinction of .055/m.
        let offset=select(.482+.036*grain,u-.0275*(d1-d0)*u*(1.-u),f.misc.w<0.);
        let p=f.eye.xyz+ray*mix(d0,d1,offset);
        let nearDoor=(p-vec3f(0,1.32,-.23))*vec3f(.81,.977,1.42);
        var silt=0.;
        if(abs(p.x)<3.8 && abs(p.z)<2.6 && f.time.x>.02){
            let t=f.eye.w;
            let flow=noise2D(p.xy*2.65+vec2f(.16*t,p.z-t*.21));
            silt=.245*f.time.x*exp(-1.25*dot(nearDoor,nearDoor))*smoothstep(.30,.90,flow);
        }
        tau+=silt*(d1-d0);
        let T=seaT(d1)*exp(-tau);
        // Preserve the density and thin silhouettes when optically thick.
        // Reuse only slowly varying illumination at low transmission.
        if(f.misc.w<0. || !(silt>.08 && T.g<.38 && (j%2)==1)){
            lastLight=mix(.09,1.,sunVisible(p,.044))*streak(p);
        }
        let glow=cold+warm*lastLight*phase;
        let depthFade=clamp(1.+p.y*.033,.48,1.61);
        var pools=vec3f(0.);
        if(p.z>-.70 && p.z<3.26 && p.y>1.15 && p.y<6.5){
            let nearest=min(min(min(abs(p.x+16.4),abs(p.x+12.3)),min(abs(p.x+7.45),abs(p.x+1.07))),
                    min(min(abs(p.x-7.65),abs(p.x-11.1)),abs(p.x-16.96)));
            let line=length(vec2f(nearest,p.z-1.28));
            let down=4.605-p.y;
            let cup=exp(-5.5*(line*line+down*down));
            let cone=exp(-line*line*3.8/(.23+max(0.,down)*1.14))*smoothstep(-.26,.4,down)/(1.+.63*down*down);
            let sign=vec3f(max(.0,abs(p.x+4.30)-2.3),p.y-3.17,p.z-.83);
            // Let the cone read against the carriage as the camera slides
            // under a lamp. Limit the broad veil within a metre of the lens.
            let nearField=.19+.81*smoothstep(.18,1.76,mix(d0,d1,offset));
            pools=vec3f(1.,.44,.095)*((4.2*cup+1.38*cone)*nearField+.73*exp(-6.4*dot(sign,sign)));
        }
        let scatter=glow*depthFade+silt*vec3f(.077,.114,.111)+pools;
        L+=max(vec3f(0.),prevT-T)*scatter;
        textureStore(integrated,fogCoord(vec2i(id.xy),j,vec2i(dims)),vec4f(L+column(one,d1,tau)+column(two,d1,tau),tau));
        d0=d1;prevT=T;
    }
}
