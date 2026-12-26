"""Evaluate the real WGSL plant motion, bubble optics and ocean camera clearance."""
import argparse
import json
from pathlib import Path
import subprocess

import numpy as np
import wgpu

ROOT = Path(__file__).resolve().parents[1]
SHADERS = ROOT / "web/shaders"
BU = wgpu.BufferUsage

# Read the freestanding test module, including the real film camera. No
# screenshots, browser profile or persistent GPU state are needed.
NODE = r"""
const fs=require("node:fs");
const wasm=new WebAssembly.Module(fs.readFileSync(process.argv[1]));
const api=new WebAssembly.Instance(wasm).exports;
const times=JSON.parse(fs.readFileSync(0,"utf8"));
if(api.ocean_build() || api.ocean_check())throw Error("CPU verification failed");
const oceanCount=api.ocean_count(0);
if(api.ocean_append_station())throw Error("Station mesh exceeds test capacity");
const sizes=new Uint32Array([oceanCount,api.ocean_count(0),api.ocean_count(1)]);
const vertices=Buffer.from(api.memory.buffer,api.ocean_vertices(),64*sizes[1]);
const indices=Buffer.from(api.memory.buffer,api.ocean_indices(),4*sizes[2]);
const poses=times.map((t,i)=>{
    const pose=Buffer.from(new Uint8Array(api.memory.buffer,api.ocean_frame(t),256));
    const targets=Buffer.from(new Uint8Array(api.memory.buffer,api.ocean_subjects(),32));
    return Buffer.concat([pose,targets,Buffer.from(new Uint32Array([i,0,0,0]).buffer)]);
});
process.stdout.write(Buffer.concat([Buffer.from(sizes.buffer),vertices,indices,...poses]));
"""
CHECK = """
struct Wire { a:vec4f,b:vec4f,c:vec4f,d:vec4f }
@group(0) @binding(1) var<storage,read> oceanIn:array<Wire>;
@group(0) @binding(2) var<storage,read_write> metrics:array<atomic<u32>>;
fn railDistance(p:vec3f)->f32 {
    if(p.x>=-12.){return abs(p.z+2.);}
    let q=p.xz+vec2f(12.,19.);
    let a=vec2f(cos(1.27),sin(1.27));
    if(dot(q,a)<0.){return abs(17.+dot(q,vec2f(a.y,-a.x)));}
    return abs(length(q)-17.);
}
@compute @workgroup_size(128)
fn checkOcean(@builtin(global_invocation_id) tid:vec3u) {
    let i=tid.x;
    if(i>=arrayLength(&oceanIn)){return;}
    let u=oceanIn[i];
    if(u.d.x<20.){posed[i]=vec4f(u.a.xyz,u.d.x);return;}
    let v=VertexIn(u.a.xyz,vec3f(u.a.w,u.b.xy),u.b.zw,u.c,u.d);
    let s=oceanVertex(v,f.eye.w);
    let q=f.eye.xyz-s.p;
    let k=s.aux.x;
    posed[i]=vec4f(s.p,k);
    if(k==32.&&length(q)<2.){atomicMin(&sight[8u*subject.index+6u],bitcast<u32>(length(q)));}
    if(!all(abs(s.p)<vec3f(500.))||!(abs(length(s.n)-1.)<.002)) {
        atomicAdd(&metrics[0],1u);
    }
    if(f.eye.w==0.||k>=31.&&k<=33.) {
        let mat=oceanMaterial(s,normalize(q),f.eye.w);
        if(!all(abs(mat.albedo+mat.glow)<vec3f(500.))||
           !(mat.alpha>=0.&&mat.alpha<=1.)||!(abs(length(mat.normal)-1.)<.002)) {
            atomicAdd(&metrics[1],1u);
        }
    }
    if(k>=31.&&k<=33.){return;}
    if(s.p.y>19.){atomicMax(&metrics[2],bitcast<u32>(s.p.y));}
    if(length(q)<2.) {
        atomicMin(&metrics[3],bitcast<u32>(length(q)));
        atomicMin(&sight[8u*subject.index+7u],bitcast<u32>(length(q)));
    }
    let p=s.p;
    if(p.x>=-2.3&&p.x<=3.&&p.y>=0.&&p.y<=3.5&&p.z>=-1.&&p.z<=1.7) {
        atomicAdd(&metrics[4],1u);
    }
    if(all(abs(p-vec3f(-4.3,4.105,.83))<vec3f(2.55,.99,.25))){
        atomicAdd(&metrics[5],1u);
    }
    if(p.y>=-.42&&p.y<=4.4) {
        let d=railDistance(p);
        if(d<4.){atomicMin(&metrics[6],bitcast<u32>(d));}
    }
    if(i<4u) {
        let sinTheta=array<f32,4>(0.,.67,.753,.94)[i];
        let n=vec3f(sinTheta,0.,sqrt(1.-sinTheta*sinTheta));
        let sphere=Surface(vec3f(0.),n,n.xy,vec4f(1.),vec4f(32.,.02,.25,1.));
        let b=ocBubble(sphere,vec3f(0,0,1),f.light.xyz);
        atomicStore(&metrics[7u+i],bitcast<u32>(b.alpha));
    }
}
"""


def verify(module, step, full_departure, full_film):
    times = sorted(set([0., 14.2, 20.18, 33.5, 43.8, 44., 57.5, 64.5, 67.55, 72.]
                       + [round(k * step, 6) for k in range(int(72 / step) + 1)]))
    if full_departure or full_film:
        first = 0 if full_film else 50*60
        times = sorted(set(times + [i/60 for i in range(first, 72*60 + 1)]))
    binary = subprocess.check_output(["node", "-e", NODE, str(module)], input=json.dumps(times).encode())
    ocean_count, vertex_count, index_count = map(int, np.frombuffer(binary, "<u4", count=3))
    first_index = 12 + 64*vertex_count
    start = first_index + 4*index_count
    assert len(binary) == start + 304*len(times)
    adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    dev = adapter.request_device_sync()
    print(adapter.info["device"], adapter.info["backend_type"])
    frame = dev.create_buffer(size=256, usage=BU.UNIFORM | BU.COPY_DST)
    verts = dev.create_buffer_with_data(data=binary[12:first_index], usage=BU.STORAGE)
    indices = dev.create_buffer_with_data(data=binary[first_index:start], usage=BU.STORAGE)
    targets = dev.create_buffer(size=48, usage=BU.UNIFORM | BU.COPY_DST)
    deformed = dev.create_buffer(size=16*vertex_count, usage=BU.STORAGE)
    visibility = np.zeros((len(times), 8), dtype="<u4")
    visibility.view(np.float32)[:, 6:] = 2.
    sight = dev.create_buffer_with_data(data=visibility, usage=BU.STORAGE | BU.COPY_SRC)
    initial = np.zeros((11,), dtype=np.uint32)
    initial.view(np.float32)[[3, 6]] = [2., 4.]
    result = dev.create_buffer_with_data(data=initial, usage=BU.STORAGE | BU.COPY_SRC)
    common = (SHADERS / "geometry.wgsl").read_text(encoding="utf8").split("struct FishInstance")[0]
    source = "\n".join([(SHADERS / "frame.wgsl").read_text(encoding="utf8"), common,
                        (SHADERS / "ocean.wgsl").read_text(encoding="utf8"),
                        Path(__file__).with_name("ocean_sight.wgsl").read_text(encoding="utf8"), CHECK])
    shader = dev.create_shader_module(code=source)
    pipeline = dev.create_compute_pipeline(layout="auto", compute={"module": shader,
                                                                  "entry_point": "checkOcean"})
    trace = dev.create_compute_pipeline(layout="auto", compute={"module": shader,
                                                               "entry_point": "checkSight"})
    buffers = (frame, verts, result, targets, deformed, indices, sight)
    def bind(job, inputs):
        entries = [{"binding": i, "resource": {"buffer": buffers[i]}} for i in inputs]
        return dev.create_bind_group(layout=job.get_bind_group_layout(0), entries=entries)
    group = bind(pipeline, [0, 1, 2, 3, 4, 6])
    rays = bind(trace, [0, 3, 4, 5, 6])
    for i, t in enumerate(times):
        offset = start + 304*i
        dev.queue.write_buffer(frame, 0, binary[offset:offset + 256])
        dev.queue.write_buffer(targets, 0, binary[offset + 256:offset + 304])
        encoder = dev.create_command_encoder()
        p = encoder.begin_compute_pass()
        p.set_pipeline(pipeline)
        p.set_bind_group(0, group)
        p.dispatch_workgroups((vertex_count + 127) // 128)
        p.end()
        if t >= 50:
            p = encoder.begin_compute_pass()
            p.set_pipeline(trace)
            p.set_bind_group(0, rays)
            p.dispatch_workgroups((index_count//3 + 127) // 128)
            p.end()
        dev.queue.submit([encoder.finish()])
    stats = np.frombuffer(dev.queue.read_buffer(result), dtype=np.uint32)
    surface, nearest, rails = stats.view(np.float32)[[2, 3, 6]]
    alpha = stats.view(np.float32)[7:]
    print(f"{ocean_count} ocean vertices, {len(times)} film poses, invalid vertices/materials "
          f"{stats[0]}/{stats[1]}, juvenile/sign overlaps {stats[4]}/{stats[5]}")
    print(f"Maximum y {surface:.4f} m, minimum distance to eye {nearest:.4f} m, "
          f"minimum track centre clearance {rails:.4f} m, bubble alphas {alpha}")
    rows = np.frombuffer(dev.queue.read_buffer(sight), dtype="<u4").reshape(-1, 8)
    print(sum(t >= 50 for t in times), "departure poses, five sightlines per fish")
    poses = np.frombuffer(binary, dtype="<f4", offset=start).reshape(-1, 19, 4)
    shots = poses[np.asarray(times) >= 50.]
    delta = shots[:, 16:18, :3] - shots[:, 3:4, :3]
    view = np.einsum("ijk,ilk->ijl", delta, shots[:, :3, :3])
    scale = view[:, :, 2] * shots[:, 0:1, 3]
    xy = view[:, :, :2] / scale[:, :, None]
    xy[:, :, 0] /= shots[:, 1:2, 3]
    print("Maximum absolute projected x and y of departing juveniles", np.abs(xy).max(axis=(0, 1)))
    for j, name in enumerate(("ocean", "bubble", "station")):
        hits = rows[:, 2*j:2*j + 2]
        affected = np.where(hits.any(axis=1))[0]
        print(name, "centre hits", np.count_nonzero(hits & 1), "affected poses", len(affected),
              [(times[i], list(map(int, hits[i]))) for i in affected[:5]])
    for j, name in enumerate(("bubble", "opaque ocean")):
        distance = rows.view(np.float32)[:, j+6]
        print(f"Nearest {name} vertex {np.min(distance):.4f} m at {times[np.argmin(distance)]} s")
    assert not stats[[0, 1, 4, 5]].any()
    assert np.all(scale > 0.) and np.abs(xy).max() < 1., "Departing juvenile outside the frame"
    assert not rows[:, :6].any(), "Juvenile sightline occluded by ocean or station"
    assert np.min(rows.view(np.float32)[:, 6]) > .10
    assert surface < 20 and nearest > .14 and rails > 2.0
    assert .02 < alpha[0] < alpha[1] < .89 and np.allclose(alpha[2:], .902, atol=1e-4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", type=Path, default=ROOT / "build/ocean/ocean.wasm")
    parser.add_argument("--step", type=float, default=.5, help="Film sampling interval in seconds")
    parser.add_argument("--full-departure", action="store_true", help="Include each 60 Hz frame after 50 s")
    parser.add_argument("--full-film", action="store_true", help="Include every 60 Hz film frame")
    args = parser.parse_args()
    if not .05 <= args.step <= 10:
        parser.error("Use a sampling step of 0.05 to 10 seconds.")
    verify(args.module, args.step, args.full_departure, args.full_film)
