// SPDX-License-Identifier: MIT
// Interactive, single-sample reconstruction. Accumulate in linear light.
// Use compressed YCoCg only for neighborhood statistics and history clipping.
@group(0) @binding(1) var nowTex:texture_2d<f32>;
@group(0) @binding(2) var currentNZ:texture_2d<f32>;
@group(0) @binding(3) var flowID:texture_2d<f32>;
@group(0) @binding(4) var history:texture_2d<f32>;
@group(0) @binding(5) var idHistory:texture_2d<f32>;
@group(0) @binding(6) var resolvedFrame:texture_storage_2d<rgba16float,write>;
@group(0) @binding(7) var nextID:texture_storage_2d<rgba16float,write>;

fn tmYCoCg(c:vec3f)->vec3f {
    let y=dot(c,vec3f(.25,.5,.25));
    return vec3f(y,.5*(c.r-c.b),c.g-y)/(1.+.5*y);
}
fn unYCoCg(c:vec3f)->vec3f {
    return max(vec3f(0.),vec3f(c.x+c.y-c.z,c.x+c.z,c.x-c.y-c.z))/max(.006,1.-.5*c.x);
}
fn packNormal(v:vec3f)->vec2f {
    let n=v/max(dot(abs(v),vec3f(1.)),.00001);
    return select((1.-abs(n.yx))*select(vec2f(-1.),vec2f(1.),n.xy>=vec2f(0.)),n.xy,n.z>=0.);
}
fn unpackNormal(xy:vec2f)->vec3f {
    let z=1.-abs(xy.x)-abs(xy.y);
    return normalize(vec3f(xy+min(z,0.)*select(vec2f(-1.),vec2f(1.),xy>=vec2f(0.)),z));
}

// Eight by eight output tile, plus one pixel of halo on each side.
var<workgroup> local:array<vec4f,100>;
@compute @workgroup_size(8,8)
fn temporalCS(@builtin(global_invocation_id) i:vec3u,
              @builtin(local_invocation_id) id:vec3u,
              @builtin(local_invocation_index) lane:u32) {
    let p=vec2i(i.xy);
    let dims=vec2i(f.lens.xy);
    let origin=p-vec2i(id.xy)-1;
    for(var k=lane;k<100u;k+=64u){
        let q=clamp(origin+vec2i(i32(k%10u),i32(k/10u)),vec2i(0),dims-1);
        let rgb=textureLoad(nowTex,q,0).rgb;
        let y=dot(rgb,vec3f(.25,.5,.25));
        local[k]=vec4f(rgb,1./(1.+.5*y));
    }
    workgroupBarrier();
    if(any(p>=dims)){return;}
    let nz=textureLoad(currentNZ,p,0);
    let flow=textureLoad(flowID,p,0);
    let centre=id.x+10u*id.y+11u;
    let now=local[centre].rgb;
    let debugging=(u32(f.modes.w)&512u)!=0u;
    // Metadata = identity, octahedral world normal, positive view depth.
    // A diagnostic frame must never supply color to the next normal frame.
    textureStore(nextID,p,vec4f(select(flow.z,0.,debugging),packNormal(nz.xyz),nz.w));

    // Motion vectors connect jittered projections. History lives on the stable pixel grid.
    let velocity=flow.xy+(f.lens.zw-f.prevLens.zw);
    let prev=vec2f(p)+velocity;
    let current=tmYCoCg(now);
    var mean=vec3f(0.);
    var square=vec3f(0.);
    var low=current;var high=current;
    // A three-tap kernel on each axis with unit sum and first moment j.
    // Keep all lobes nonnegative even at the largest explicit subpixel offsets.
    let j=clamp(f.lens.zw,vec2f(-.5),vec2f(.5));
    let variance=max(.1575+.37*j*j,abs(j)-j*j);
    let left=.5*(variance+j*j-j);
    let right=.5*(variance+j*j+j);
    let mid=1.-left-right;
    let wx=vec3f(left.x,mid.x,right.x);
    let wy=vec3f(left.y,mid.y,right.y);
    var currentFiltered=vec3f(0.);
    var minRGB=now; var maxRGB=now;
    for(var y=0u;y<3u;y++){
        for(var x=0u;x<3u;x++){
            let cell=local[centre-11u+y*10u+x];
            let lum=dot(cell.rgb,vec3f(.25,.5,.25));
            let v=vec3f(lum,.5*(cell.r-cell.b),cell.g-lum)*cell.w;
            currentFiltered+=cell.rgb*(wx[x]*wy[y]);
            mean+=v;square+=v*v;
            minRGB=min(minRGB,cell.rgb);maxRGB=max(maxRGB,cell.rgb);
            low=min(low,v);high=max(high,v);
        }
    }
    mean*=1./9.;
    let jump=f.eye.xyz-f.prevEye.xyz;
    let valid=f.extra.w>.5 && !debugging && abs(f.eye.w-f.prevEye.w)<.101 &&
              all(f.prevLens.xy==f.lens.xy) && dot(jump,jump)<4. && dot(f.forward.xyz,f.prevForward.xyz)>.85;
    var result=select(now,currentFiltered,valid);
    var count=1.;
    if(valid && nz.w>0. && flow.w>.045 && all(prev>=vec2f(-.5)) && all(prev<f.lens.xy-.5)){
        let xy=vec2i(floor(prev));
        let frac=fract(prev);
        let t=mix(frac,frac*frac*(3.-2.*frac),.24);
        var sum=vec4f(0.);
        var total=0.;
        // Reject taps individually before interpolation. Test against the
        // previous projected depth of this vertex, including deformation.
        let tolerance=.014+flow.w*(.004+1.75*f.right.w/f.lens.y);
        for(var k=0;k<4;k++){
            let offset=vec2i(k&1,k>>1);
            let q=clamp(xy+offset,vec2i(0),dims-1);
            let old=textureLoad(idHistory,q,0);
            let sample=textureLoad(history,q,0);
            let w=select(1.-t,t,offset!=vec2i(0));
            let accepted=old.x==flow.z && abs(old.w-flow.w)<tolerance && dot(nz.xyz,unpackNormal(old.yz))>.80;
            let weight=select(0.,w.x*w.y,accepted);
            sum+=weight*sample;
            total+=weight;
        }
        if(total>.08){
            let prior=sum/total;
            let sigma=sqrt(max(vec3f(0.),square/9.-mean*mean))+.0008;
            let old=tmYCoCg(prior.rgb);
            let lo=max(low,min(current,mean-1.6*sigma));
            let hi=min(high,max(current,mean+1.6*sigma));
            let confined=clamp(old,lo,hi);
            let reactive=smoothstep(.012,.160,abs(confined.x-old.x));
            let stable=1./(1.+.055*length(velocity));
            let confidence=smoothstep(.08,.85,total)*(1.-.85*reactive);
            let weight=min(prior.a/(2.+prior.a),mix(.17,.36,stable))*confidence;
            // Restore fine detail on continuous surfaces. A low history cap
            // limits trails on transparent layers that share opaque motion.
            let recovered=mix(currentFiltered,now,.30*confidence);
            result=clamp(mix(recovered,unYCoCg(confined),weight),minRGB,maxRGB);
            count=min(10.,1.+prior.a*confidence);
        }
    }
    // Post-processing reads RGB. Alpha tracks supported history length.
    textureStore(resolvedFrame,p,vec4f(result,count));
}
