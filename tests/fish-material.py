"""Read linear fish material samples directly from a WebGPU compute pass."""
from pathlib import Path
import struct
import wgpu

SHADERS = Path(__file__).resolve().parents[1] / "web" / "shaders"


def load(name):
    return (SHADERS / (name + ".wgsl")).read_text(encoding="utf-8")


PROBE = """
@group(0) @binding(1) var<storage, read_write> probes:array<vec4f>;
@compute @workgroup_size(16)
fn sampleFish(@builtin(global_invocation_id) id:vec3u) {
    let i=id.x;
    let eye=i>=16u;
    let band=f32(i%16u);
    let age=select(0.,.85,(band==8. || band==9.) && f.time.z>0.);
    let pose=FishInstance(vec4f(0.,2.,0.,.5),vec4f(1.,0.,0.,0.),vec4f(.1,.76,.5,band+age));
    let uv=select(vec2f(.41,.01),vec2f(.226,.286),eye);
    let point=VertexIn(vec3f(.09,.01,.05),vec3f(0.,0.,1.),uv,vec4f(1.),vec4f(select(10.,12.,eye),0.,0.,0.));
    let s=fishVertex(point,pose,i,f.eye.w);
    let m=fishMaterial(s,normalize(f.eye.xyz-s.p),f.eye.w);
    probes[i]=vec4f(m.glow,m.alpha);
}
"""


def main():
    adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    device = adapter.request_device_sync()
    source = "\n".join((load("frame"), load("geometry").split("struct Batch")[0], load("fish"), PROBE))
    shader = device.create_shader_module(code=source)
    pipeline = device.create_compute_pipeline(layout="auto", compute={"module": shader, "entry_point": "sampleFish"})
    uniform = device.create_buffer(size=256, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST)
    results = device.create_buffer(size=512, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)
    group = device.create_bind_group(layout=pipeline.get_bind_group_layout(0), entries=[
        {"binding": 0, "resource": {"buffer": uniform}}, {"binding": 1, "resource": {"buffer": results}},
    ])

    def sample(t):
        frame = [0.] * 64
        frame[0:4] = [1., 0., 0., .33]
        frame[8:12] = [0., 0., -1., .5]
        frame[12:16] = [0., 2., 3., t]
        frame[18] = t - 50.
        frame[20:22] = [1920., 1080.]
        frame[24:27] = [-.442, .849, -.291]
        device.queue.write_buffer(uniform, 0, struct.pack("<64f", *frame))
        encoder = device.create_command_encoder()
        compute = encoder.begin_compute_pass()
        compute.set_pipeline(pipeline)
        compute.set_bind_group(0, group)
        compute.dispatch_workgroups(2)
        compute.end()
        device.queue.submit([encoder.finish()])
        return list(struct.iter_unpack("<4f", device.queue.read_buffer(results)))

    meet = sample(34.)
    assert max(meet[10][0:3]) < .02
    assert meet[13][0] > .64 and meet[15][1] > .3
    assert meet[9][0] > meet[8][0] > 1.
    assert meet[9][1] > meet[8][1]
    assert min(meet[24][1], meet[25][1]) > 2.8
    moving = sample(53.)
    before, peak, after = sample(65.5), sample(66.), sample(66.5)
    for band in (8, 9):
        for data in (moving, before, peak, after):
            red, green, blue, _ = data[band]
            assert red > 1. and max(green, blue) < .012 * red
        assert peak[band][0] > 2.1 * max(before[band][0], after[band][0])
    assert abs(peak[8][0] - peak[9][0]) < .002
    print(adapter.info["device"], "tail red at 65.5, 66 and 66.5 seconds",
          [round(frame[8][0], 3) for frame in (before, peak, after)])


if __name__ == "__main__":
    main()
