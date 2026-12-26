@group(0) @binding(5) var sunAtlas:texture_2d<f32>;
@group(0) @binding(6) var sunDepth:texture_depth_2d;
@group(0) @binding(7) var volumes:texture_2d<f32>;
struct LightPair {direct:vec3f,indirect:vec3f}
fn lightProbe(lod:i32,p:vec3f)->vec3f{
    let grid=clamp((p-probeOrigin(lod))/probeSpacing(lod)+7.5,vec3f(0),vec3f(14.999));
    let cell=vec3i(floor(grid));
    let w=fract(grid);
    let uv=vec2i(cell.x+cell.z*16,cell.y+lod*16);
    let r=vec2i(1,0);let y=vec2i(0,1);let z=vec2i(16,0);
    return mix(
      mix(mix(textureLoad(volumes,uv,0),textureLoad(volumes,uv+r,0),w.x),mix(textureLoad(volumes,uv+y,0),textureLoad(volumes,uv+y+r,0),w.x),w.y),
      mix(mix(textureLoad(volumes,uv+z,0),textureLoad(volumes,uv+z+r,0),w.x),mix(textureLoad(volumes,uv+z+y,0),textureLoad(volumes,uv+z+y+r,0),w.x),w.y),w.z).rgb;
}
fn irradiance(p:vec3f)->vec3f{
    let d=abs(p-probeOrigin(0));
    let w=smoothstep(4.8,6.3,max(d.x,max(d.y,d.z)));
    if(w>=1.){return lightProbe(1,p);}
    let a=lightProbe(0,p);
    if(w<.001){return a;}
    return mix(a,lightProbe(1,p),w);
}
// Brass housings with a wide pool of warm light beneath each lamp.
fn platformFill(p:vec3f,N:vec3f,V:vec3f,spec:vec3f,diffuse:vec3f)->vec3f{
    if(p.z < -2.01 || p.z>6. || p.x>19. || p.x< -19.){return vec3f(0.);}
    let a=select(-16.4,-12.3,p.x> -14.35);
    let b=select(-7.45,-1.07,p.x> -4.26);
    let c=select(7.65,select(11.1,16.96,p.x>14.03),p.x>9.375);
    let nearest=select(select(a,b,p.x> -9.875),c,p.x>3.29);
    let offset=vec3f(nearest,4.579,1.28)-p;
    let d2=dot(offset,offset);
    let light=offset*inverseSqrt(max(.001,d2));
    let cone=smoothstep(.05,.81,light.y);
    let fade=1.-smoothstep(17.,32.,d2);
    let L=vec3f(1.82,.72,.157)*(.33+.87*cone)*fade/(.62+d2);
    let specular=pow(max(.0,dot(N,normalize(light+V+.00001))),36.);
    return L*(diffuse*max(.0,dot(N,light))+spec*specular*3.7);
}
fn illuminate(mat:Material,s:Surface,V:vec3f,isLayer:bool)->LightPair{
    let N=select(-mat.normal,mat.normal,dot(mat.normal,V)>0.);
    let L=f.light.xyz;
    let H=normalize(V+L+vec3f(.00001));
    let nv=clamp(dot(N,V),.002,1.);
    let nl=dot(N,L);
    let nh=clamp(dot(N,H),0.,1.);
    let vh=clamp(dot(V,H),0.,1.);
    let m=mat.metal;
    let rough=max(.115,mat.roughness);
    let alpha2=rough*rough*rough*rough;
    let denom=nh*nh*(alpha2-1.)+1.;
    let dist=alpha2/max(.000025,PI*denom*denom);
    let k=.5*rough*rough;
    let vis=.25/(mix(nv,1.,k)*mix(max(.002,nl),1.,k));
    let F0=mix(vec3f(.025),mat.albedo,m);
    let F=F0+(vec3f(1.)-F0)*pow(1.-vh,5.);
    let g=mix(.031,.089,1.-abs(nl));
    let shade=.021+.979*sunVisible(s.p+N*.011,g);
    let caustic=readCaustic(s.p);
    let sun=vec3f(5.2,4.62,4.15)*waterIrradiance(s.p.y)*shade*(.15+.79*caustic);
    let leaf=s.aux.x>=20. && s.aux.x<=29.;
    let silver=s.aux.x>=10. && s.aux.x<=19.;
    // The school inside the train receives only a little bounced skylight.
    if(silver && (u32(s.aux.y+.01)==5u || u32(s.aux.y+.01)==10u)){
        return LightPair(mat.glow,mat.albedo*vec3f(.10,.22,.31));
    }
    let scatter=select(0.,.62*max(0.,-nl),leaf||isLayer);
    let lambert=mat.albedo*(1.-m)*(.31831*(max(0.,nl)+scatter));
    let glint=min(vec3f(12.),F*(vis*dist*max(.0,nl)));
    let reflected=roughSky(reflect(-V,N),rough);
    let sheen=(F0+(.91-F0)*pow(1.-nv,4.5))*(1.-.49*rough)*reflected;
    let ambient=irradiance(s.p+N*.29)*mat.albedo*(1.-.66*m)*(.53+.47*N.y*.75);
    let rim=select(vec3f(0.),vec3f(.025,.107,.148)*pow(1.-nv,3.),silver);
    let pickup=platformFill(s.p,N,V,F0,mat.albedo*(1.-m));
    let band=u32(s.aux.y+.01);
    let juvenile=silver && (band==8u || band==9u);
    let coat=select(vec3f(1.),vec3f(1.04,.94,.91),juvenile);
    let direct=sun*(lambert+glint)+mat.glow*coat+rim+pickup;
    return LightPair(max(direct,vec3f(0)),max(vec3f(0.),ambient+sheen));
}
