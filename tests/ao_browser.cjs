// Hardware WebGPU readback and optional timestamps for a synthetic two-wall scene.
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const web = path.resolve(__dirname, "..", "web");
const manifest = JSON.parse(fs.readFileSync(path.join(web, "pipeline.json"), "utf8"));
const src = {};
for (const key of ["aoPack", "aoMip", "aoMain", "aoFilter"]) {
  const { parts, rename, entry } = manifest[key];
  let code = parts.map(p => fs.readFileSync(path.join(web, "shaders", p + ".wgsl"), "utf8")).join("\n");
  src[key] = rename ? code.replace("fn main(", "fn " + entry[0] + "(") : code;
}
const bins = ["ao-occluder", "ao-bent"].map(name =>
  fs.readFileSync(path.join(web, "assets", name + ".bin")).toString("base64")
);

async function exercise({ src, bins }) {
  const adapter = await navigator.gpu?.requestAdapter();
  if (!adapter || adapter.info.isFallbackAdapter) throw Error("Hardware WebGPU adapter unavailable");
  const timing = adapter.features.has("timestamp-query");
  const d = await adapter.requestDevice({ requiredFeatures: timing ? ["timestamp-query"] : [] });
  const q = d.queue;
  const t = GPUTextureUsage;
  const b = GPUBufferUsage;
  const failures = [];
  d.addEventListener("uncapturederror", e => failures.push(e.error.message));
  console.log(adapter.info.vendor + " " + adapter.info.architecture);
  const pipes = {};
  for (const entryPoint in src) {
    const module = d.createShaderModule({ code: src[entryPoint] });
    pipes[entryPoint] = await d.createComputePipelineAsync({
      layout: "auto", compute: { module, entryPoint }
    });
  }
  function lut(i, width, height, format) {
    const tex = d.createTexture({
      size: [width, height], format, usage: t.TEXTURE_BINDING | t.COPY_DST
    });
    const data = Uint8Array.from(atob(bins[i]), c => c.charCodeAt(0));
    q.writeTexture({ texture: tex }, data, { bytesPerRow: width * 2 }, [width, height]);
    return tex.createView();
  }
  const luts = [lut(0, 24, 384, "r16uint"), lut(1, 256, 256, "rg8snorm")];
  const frame = d.createBuffer({ size: 256, usage: b.UNIFORM | b.COPY_DST });

  for (const [w, h] of [[193, 129], [1920, 1080], [3840, 2160]]) {
    const u = new Float32Array(64);
    u.set([1, 0, 0, .5, 0, 1, 0, w/h, 0, 0, -1, 1.5]);
    u.set([w, h, .375, -.125], 20);
    q.writeBuffer(frame, 0, u);
    const rw = t.TEXTURE_BINDING | t.STORAGE_BINDING | t.COPY_SRC;
    const tex = (format, mipLevelCount = 1, usage = rw) =>
      d.createTexture({ size: [w, h], format, mipLevelCount, usage });
    const g = tex("rgba16float", 1, t.TEXTURE_BINDING | t.COPY_DST);
    const packed = tex("r32uint", 6);
    const raw = tex("rgba16float");
    const out = tex("rgba16float");
    const row = new Float16Array(w * 4);
    let corner = -1;
    for (let x = 0; x < w; x++) {
      const ray = (x + .5 - .375 - .5 * w) / h;
      if (ray > .08) {
        if (corner < 0) corner = x;
        row.set([-1, 0, 0, .4 / ray], 4 * x);
      } else {
        row.set([0, 0, 1, 5], 4 * x);
      }
    }
    const pixels = new Float16Array(w * h * 4);
    for (let y = 0; y < h; y++) pixels.set(row, 4 * w * y);
    q.writeTexture({ texture: g }, pixels, { bytesPerRow: 8 * w }, [w, h]);

    const jobs = [];
    function job(name, resources, group = 8, level = 0) {
      const pipeline = pipes[name];
      const bindings = d.createBindGroup({
        layout: pipeline.getBindGroupLayout(0),
        entries: resources.map((resource, binding) => ({ binding, resource }))
      });
      jobs.push([pipeline, bindings, Math.ceil((w >> level) / group), Math.ceil((h >> level) / group)]);
    }
    const mip = i => packed.createView({ baseMipLevel: i, mipLevelCount: 1 });
    job("aoPack", [{ buffer: frame }, g.createView(), mip(0)]);
    for (let i = 1; i < 6; i++) job("aoMip", [mip(i - 1), mip(i)], 8, i);
    job("aoMain", [{ buffer: frame }, g.createView(), packed.createView(), ...luts, raw.createView()], 16);
    job("aoFilter", [g.createView(), raw.createView(), out.createView()]);

    function dispatch(encoder, options) {
      const pass = encoder.beginComputePass(options);
      for (const [pipe, bg, x, y] of jobs) {
        pass.setPipeline(pipe);
        pass.setBindGroup(0, bg);
        pass.dispatchWorkgroups(x, y);
      }
      pass.end();
    }

    if (w === 193) {
      const e = d.createCommandEncoder();
      dispatch(e, {});
      const pitch = Math.ceil(w * 8 / 256) * 256;
      const view = d.createBuffer({ size: pitch * h, usage: b.MAP_READ | b.COPY_DST });
      e.copyTextureToBuffer({ texture: out }, { buffer: view, bytesPerRow: pitch }, [w, h]);
      q.submit([e.finish()]);
      await view.mapAsync(GPUMapMode.READ);
      const result = new Float16Array(view.getMappedRange());
      let count = 0, contact = 0, far = 0;
      for (let y = 16; y < h - 16; y++) {
        for (let x = corner - 3; x < corner; x++) {
          const i = y * pitch / 2 + x * 4 + 3;
          contact += result[i];
          far += result[i - 60 * 4];
          count++;
        }
      }
      view.unmap();
      view.destroy();
      console.log("Contact " + contact/count + ", distant wall " + far/count);
      if (!(Math.abs(contact/count - .721) < .025 && far/count > .995))
        throw Error("Unexpected corner visibility");
    } else if (timing) {
      const runs = 80;
      const qs = d.createQuerySet({ type: "timestamp", count: 2 * runs });
      const resolve = d.createBuffer({ size: 16 * runs, usage: b.QUERY_RESOLVE | b.COPY_SRC });
      const read = d.createBuffer({ size: 16 * runs, usage: b.MAP_READ | b.COPY_DST });
      for (let i = -6; i < runs; i++) {
        const e = d.createCommandEncoder();
        dispatch(e, i < 0 ? {} : { timestampWrites: {
          querySet: qs, beginningOfPassWriteIndex: 2 * i, endOfPassWriteIndex: 2 * i + 1
        } });
        if (i === runs - 1) {
          e.resolveQuerySet(qs, 0, runs * 2, resolve, 0);
          e.copyBufferToBuffer(resolve, 0, read, 0, 16 * runs);
        }
        q.submit([e.finish()]);
      }
      await read.mapAsync(GPUMapMode.READ);
      const ticks = new BigUint64Array(read.getMappedRange());
      const times = Array.from({ length: runs }, (_, i) =>
        Number(ticks[2*i+1] - ticks[2*i]) / 1e6
      ).sort((a, b) => a - b);
      read.unmap();
      const median = (times[runs / 2 - 1] + times[runs / 2]) / 2;
      const p95 = times[Math.ceil(runs * .95) - 1];
      console.log(w + "x" + h + " AO, 80 samples, " + median.toFixed(3) + " ms median, " +
                  p95.toFixed(3) + " ms p95");
      for (const resource of [resolve, read, qs]) resource.destroy();
    }
    for (const resource of [g, packed, raw, out]) resource.destroy();
    if (!timing) break;
  }
  await q.onSubmittedWorkDone();
  d.destroy();
  if (failures.length) throw Error(failures.join("\n"));
}

async function main() {
  const browser = await chromium.launch({
    channel: process.env.AO_BROWSER || "msedge", headless: true, args: ["--enable-gpu"]
  });
  try {
    console.log(browser.version());
    const page = await browser.newPage();
    page.on("console", m => console.log(m.text()));
    // Serve a secure localhost origin in memory. No test server or external requests.
    const url = "http://localhost/ao-check";
    await page.route(url, route => route.fulfill({ contentType: "text/html", body: "<!doctype html>" }));
    await page.goto(url);
    await page.evaluate(exercise, { src, bins });
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
