// SPDX-License-Identifier: MIT
// A signed half-precision velocity, a depth-changing object, and three kinds
// of disocclusion. Run with Playwright installed or on NODE_PATH.
const path = require('node:path');
const {readFileSync} = require('node:fs');
const {chromium} = require('playwright');
const source = ['frame', 'temporal']
  .map(part => readFileSync(path.join(__dirname, '..', 'web', 'shaders', part + '.wgsl'), 'utf8'))
  .join('\n');

async function probe(code) {
  const a = await navigator.gpu.requestAdapter({powerPreference: 'high-performance'});
  if (!a || a.info.isFallbackAdapter) throw Error('Hardware WebGPU unavailable');
  const d = await a.requestDevice();
  const errors = [];
  d.onuncapturederror = e => errors.push(e.error.message);
  d.pushErrorScope('validation');
  const pipeline = await d.createComputePipelineAsync({
    layout: 'auto', compute: {module: d.createShaderModule({code}), entryPoint: 'temporalCS'}
  });
  // Both dimensions require a partial final workgroup.
  const w = 33, h = 17, stride = 512, mid = 8 * (stride / 2) + 16 * 4;
  const U = GPUTextureUsage, B = GPUBufferUsage;
  const tex = Array.from({length: 7}, (_, i) => d.createTexture({
    size: [w,h], format: 'rgba16float', usage: i < 5 ? U.COPY_DST | U.TEXTURE_BINDING : U.COPY_SRC | U.STORAGE_BINDING
  }));
  const frame = d.createBuffer({size: 256, usage: B.COPY_DST | B.UNIFORM});
  const read = d.createBuffer({size: stride * h * 2, usage: B.COPY_DST | B.MAP_READ});
  const group = d.createBindGroup({
    layout: pipeline.getBindGroupLayout(0),
    entries: [{binding: 0, resource: {buffer: frame}}, ...tex.map((t, i) => ({binding: i+1, resource: t.createView()}))]
  });
  function upload(slot, sample) {
    const values = new Float16Array(4*w*h);
    for (let y=0;y<h;y++) for (let x=0;x<w;x++) values.set(sample(x,y), (x+y*w)*4);
    d.queue.writeTexture({texture: tex[slot]}, values, {bytesPerRow: w*8}, [w,h]);
  }
  const rgb = (value, alpha=1) => [value,value,value,alpha];
  const assert = (cond, what) => { if (!cond) throw Error(what); };
  const token = (1024+14)/16777216;
  async function render({valid=1,dt=1/30,diag=0,other=false,badN=false,priorZ=5,priorColor=.39,
                        dx=0,j=.125,flat=false,split=false,leak=.92,shifted=false,
                        rotate=false,jump=0,resize=false} = {}) {
    const f = new Float32Array(64);
    f[3]=.35; f[15]=dt; f[20]=w; f[21]=h; f[22]=j; f[31]=diag;
    f[10]=1; f[42]=rotate?-1:1; f[44]=jump;
    f[52]=resize ? w+1 : w; f[53]=h; f[54]=-j; f[59]=valid;
    d.queue.writeBuffer(frame,0,f);
    upload(0, (x,y) => rgb(flat || (x===16 && y===8) ? .5 : ((x+y)&1) ? .75 : .25));
    upload(1, () => [0,0,1,9]);
    upload(2, () => [dx-2*j,0,token,5]);
    upload(3, x => rgb((split || shifted) && (x&1) ? leak : priorColor,8));
    upload(4, x => [other || (split && (x&1)) ? 2*token : token, +badN,+badN,priorZ]);
    const enc = d.createCommandEncoder();
    const p = enc.beginComputePass();
    p.setPipeline(pipeline);
    p.setBindGroup(0, group);
    p.dispatchWorkgroups(Math.ceil(w/8), Math.ceil(h/8));
    p.end();
    for (let k=0;k<2;k++) {
      enc.copyTextureToBuffer({texture: tex[5+k]}, {buffer:read, bytesPerRow:stride, offset:k*stride*h}, [w,h]);
    }
    d.queue.submit([enc.finish()]);
    await read.mapAsync(GPUMapMode.READ);
    const image = new Float16Array(read.getMappedRange());
    assert(image.every(Number.isFinite), 'non-finite color, confidence or metadata');
    const meta = mid + stride*h/2;
    assert(image[meta] === (diag ? 0 : token) && image[meta+3]===9, 'wrong token or depth');
    const pair = [image[mid], image[mid+3]];
    read.unmap();
    return pair;
  }
  const reset = await render({valid:0});
  const cut = await render({dt:.2});
  const ao = await render({diag:512});
  const rotate = await render({rotate:true}), jump = await render({jump:3}), resize = await render({resize:true});
  for (const [c,n] of [reset, cut, ao, rotate, jump, resize]) {
    assert(c===.5 && n===1, 'reset, cut or diagnostic altered the current sample');
  }
  const motion = await render();
  assert(motion[1]>1 && motion[0]<.5, 'predicted previous depth rejected a moving object');
  const stationary = await render({shifted:true,leak:1.2});
  assert(stationary[0]===motion[0], 'jitter leaked into physical velocity');
  const wrongObject = await render({other:true});
  const wrongDepth = await render({priorZ:9});
  const wrongNormal = await render({badN:true});
  const offScreen = await render({dx:73});
  for (const [c,n] of [wrongObject, wrongDepth, wrongNormal, offScreen]) {
    assert(n===1 && c===wrongObject[0], 'invalid history contributed');
  }
  const dark = await render({dx:.5,split:true,leak:0});
  const bright = await render({dx:.5,split:true,leak:100});
  assert(dark[1]>1 && dark[0]===bright[0], 'a rejected bilinear tap contaminated the foreground');
  const brightTrail = await render({flat:true,priorColor:140});
  assert(brightTrail[0]===.5, 'history clipping left a specular trail');
  const validation = await d.popErrorScope();
  if (validation) errors.push(validation.message);
  d.destroy();
  assert(!errors.length, errors.join('\n'));
  return {gpu:[a.info.vendor,a.info.architecture],reset,cut,ao,rotate,jump,resize,motion,stationary,wrongObject,wrongDepth,
          wrongNormal,offScreen,dark,bright,brightTrail,errors};
}
async function main() {
  const browser = await chromium.launch({
    channel:process.env.TAA_BROWSER || 'msedge',headless:true,args:['--enable-gpu','--disable-sync']
  });
  try {
    const page = await browser.newPage();
    const url = 'http://localhost/taa';
    await page.route(url, route => route.fulfill({contentType:'text/html',body:'<!doctype html>'}));
    await page.goto(url);
    console.log(JSON.stringify({browser:browser.version(),...(await page.evaluate(probe,source))},null,2));
  } finally { await browser.close(); }
}
main().catch(e => { console.error(e); process.exitCode = 1; });
