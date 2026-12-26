// Five motor groups start 49 ms apart, in step with the recorded clicks.
// Each module exposes the next letter at the top as the old leaf falls.
// The back of that same leaf completes the new lower half.
fn splitFlap(v:VertexIn,t:f32)->Surface {
    let boarding=array<u32,13>(13,14,22,26,1,14,0,17,3,8,13,6,26);
    let destination=array<u32,13>(18,0,13,26,5,17,0,13,2,8,18,2,14);
    let col=u32(v.aux.y);
    let motor=min(4u,col*5u/13u);
    let count=6u+2u*motor;
    let start=f.light.w;
    // Last stop of each ratchet relative to the first click, in seconds.
    let stops=array<f32,5>(.49126,.74177,.93571,1.14619,1.41093);
    let delay=.049*f32(motor);
    let phase=select(0.,clamp((t-start-delay)/(stops[motor]-delay),0.,1.)*f32(count),start>=0.);
    let step=u32(phase);
    let spin=fract(phase);
    let turning=step<count;
    let head=select((step*7u+11u*col)%26u,boarding[col],step==0u);
    let before=select(destination[col],head,turning);
    let after=select(((step+1u)*7u+11u*col)%26u,destination[col],step+1u>=count);
    // A short pause against the stop after every release.
    let progress=min(1.,spin*1.10);
    let angle=PI*progress*(.26+.74*progress);
    let moving=v.aux.z==2.;
    let dx=select(select(1.,-1.,v.aux.z==1.),cos(angle),moving);
    let dz=select(0.,sin(angle),moving);
    let upper=dx>=0.;
    let front=moving&&upper;
    let index=select(destination[col],select(before,after,select(upper,!front,moving)),v.n.z>0.);
    let point=v.p+vec3f(0.,dx*v.uv.y,dz*v.uv.y+select(0.,.0028,moving));
    let n=vec3f(0.,-dz,dx*v.n.z)*select(-1.,1.,upper);
    let texel=vec2f(f32(index%13u)*116.+3.+v.uv.x*110.,
                    f32(index/13u)*168.+84.+select(1.,-1.,upper)*v.uv.y*(662./1.53));
    let shade=select(select(1.,.88,upper),.29+.71*abs(dx),moving);
    return Surface(point,n,texel/vec2f(2048.,1024.),vec4f(shade,shade,shade,1.),
                   vec4f(5.,.38,.05,v.aux.w));
}

// Rough cast metal, porcelain wayfinding, tactile stone and luminous enamel.
fn stationMaterial(s:Surface,view:vec3f)->Material{
    let k=s.aux.x;
    let p=s.p;
    let v=p.xz+vec2f(.80,.37)*p.y;
    let paint=noise2D(v*4.4)*.56+noise2D(v*23.)*.29+noise2D(v*152.)*.15;
    let norm=normalize(s.n);
    var color=s.color.rgb;
    var n=norm;
    var roughness=max(.05,s.aux.y);
    var metallic=s.aux.z;
    var glow=s.color.rgb*s.aux.w;
    if(k==1.) {
        let grain=noise2D(v*182.+paint);
        let salt=noise2D(v*16.);
        let patina=smoothstep(.50,.70,salt+.2*paint);
        color*=.58+.46*paint+.39*grain;
        color=mix(color,color*vec3f(.50,.73,.54),patina*.49);
        n=normalize(n+vec3f(grain-.5,paint-.5,salt-.5)*.14);
    }else if(k==2.) {
        color*=.79+.41*paint;
        roughness+=.19*(paint-.5);
    }else if(k==3. || k==4. || k==5.) {
        let dims=vec2f(textureDimensions(letters));
        let p2=clamp(s.uv*dims-.5,vec2f(0.),dims-2.);
        let pos=vec2i(floor(p2));
        let w=fract(p2);
        let c=mix(mix(textureLoad(letters,pos,0),textureLoad(letters,pos+vec2i(1,0),0),w.x),
           mix(textureLoad(letters,pos+vec2i(0,1),0),textureLoad(letters,pos+vec2i(1,1),0),w.x),w.y);
        color=pow(max(c.rgb,vec3f(0)),vec3f(2.2));
        if(k==5.){
            color=mix(vec3f(.010,.026,.029),vec3f(1.,.888,.565),c.a)*s.color.x;
        }
        glow=color*s.aux.w;
        roughness=.51;
    }
    return Material(color,s.color.a,n,roughness,metallic,glow);
}
