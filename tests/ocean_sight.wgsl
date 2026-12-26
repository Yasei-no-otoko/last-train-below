// Five short line segments per subject. The endpoints are the actual
// juvenile centre and a small cross in its projected image plane.
struct OceanSubject {
    fish:array<vec4f,2>,
    index:u32,
}
@group(0) @binding(3) var<uniform> subject:OceanSubject;
@group(0) @binding(4) var<storage,read_write> posed:array<vec4f>;
@group(0) @binding(5) var<storage,read> tris:array<u32>;
// 8 words per pose, six masks (ocean, bubbles and station per fish),
// followed by the closest bubble and the closest opaque ocean vertex.
@group(0) @binding(6) var<storage,read_write> sight:array<atomic<u32>>;

fn rayHits(a:vec3f,e1:vec3f,e2:vec3f,d:vec3f)->bool {
    let p=cross(d,e2);
    let det=dot(e1,p);
    if(abs(det)<1.e-10){return false;}
    let u=dot(-a,p)/det;
    if(u<0.||u>1.){return false;}
    let q=cross(-a,e1);
    let v=dot(d,q)/det;
    if(v<0.||u+v>1.){return false;}
    let depth=dot(e2,q)/det;
    return depth>0.&&depth<1.;
}
@compute @workgroup_size(128)
fn checkSight(@builtin(global_invocation_id) id:vec3u) {
    let index=id.x*3u;
    if(index+2u>=arrayLength(&tris)){return;}
    let point=posed[tris[index]];
    if(point.w==31.||point.w==33.){return;}
    let a=point.xyz-f.eye.xyz;
    let b=posed[tris[index+1u]].xyz-f.eye.xyz;
    let c=posed[tris[index+2u]].xyz-f.eye.xyz;
    let e1=b-a;
    let e2=c-a;
    let maxEdge=max(dot(e1,e1),dot(e2,e2));
    for(var j=0u;j<2u;j++) {
        let loc=subject.fish[j];
        let d=loc.xyz-f.eye.xyz;
        let h=clamp(dot(a,d)/dot(d,d),0.,1.);
        let offset=a-h*d;
        // Conservative sphere around the first vertex, expanded for the
        // largest edge and the sampling cross. Reject only outside it.
        if(dot(offset,offset)>2.*maxEdge+.08){continue;}
        let dx=f.right.xyz*(.27*loc.w);
        let dy=f.up.xyz*(.13*loc.w);
        var mask=0u;
        if(rayHits(a,e1,e2,d)){mask|=1u;}
        if(rayHits(a,e1,e2,d-dx)){mask|=2u;}
        if(rayHits(a,e1,e2,d+dx)){mask|=4u;}
        if(rayHits(a,e1,e2,d-dy)){mask|=8u;}
        if(rayHits(a,e1,e2,d+dy)){mask|=16u;}
        let kind=select(select(0u,2u,point.w==32.),4u,point.w<20.);
        if(mask!=0u){atomicOr(&sight[subject.index*8u+kind+j],mask);}
    }
}
