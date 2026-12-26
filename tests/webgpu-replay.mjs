// SPDX-License-Identifier: MIT
// Test-only harness used by webgpu-smoke.mjs --replay. Copy the exact canvas
// bytes after each submit, including provisional frames, before presentation.
import assert from 'node:assert/strict';

async function capture({light, secondTime}) {
  const {createRenderer} = await import('/gpu.js');
  const canvas = document.querySelector('canvas');
  canvas.width = 385;
  canvas.height = 221;
  const pending = [], lost = [];
  const context = canvas.getContext('webgpu');
  const configure = context.configure.bind(context);
  context.configure = desc => configure({...desc, usage:GPUTextureUsage.RENDER_ATTACHMENT | GPUTextureUsage.COPY_SRC});
  const r = await createRenderer(canvas, {light, timestamps:true, onLost:e => lost.push(String(e))});
  const d = r.device;
  const submit = d.queue.submit.bind(d.queue);
  d.queue.submit = commands => {
    const source = context.getCurrentTexture();
    const {width, height} = source;
    const bytesPerRow = Math.ceil(width * 4 / 256) * 256;
    const read = d.createBuffer({size:bytesPerRow * height, usage:GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ});
    const enc = d.createCommandEncoder();
    enc.copyTextureToBuffer({texture:source}, {buffer:read, bytesPerRow}, [width,height]);
    submit([...commands, enc.finish()]);
    pending.push(read.mapAsync(GPUMapMode.READ).then(async () => {
      const rows = new Uint8Array(read.getMappedRange());
      const image = new Uint8Array(width * height * 4);
      for (let y = 0; y < height; y++) {
        const i = y * bytesPerRow;
        image.set(rows.subarray(i, i + width * 4), y * width * 4);
      }
      read.unmap();
      read.destroy();
      const hash = await crypto.subtle.digest('SHA-256', image);
      return Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2,'0')).join('');
    }));
  };
  const frame = (time, flags = 2) => r.render({
    time, dt:1/60, flags:flags | (light ? 16 : 0), x:0, y:0, jx:.125, jy:-.25,
  });
  async function finish() {
    const begin = performance.now();
    while (r.stats.queueDepth) {
      if (r.stats.errors || performance.now() - begin > 60000) throw Error(JSON.stringify(r.stats));
      await new Promise(resolve => setTimeout(resolve, 5));
    }
    return structuredClone(r.stats);
  }
  try {
    frame(52, 6);
    const initial = await finish();
    const first = [...frame(34, 6)];
    const second = frame(secondTime);
    const full = r.stats.queueDepth;
    const rejected = frame(12, 6) === null;
    const current = [...second];
    const final = await finish();
    const images = await Promise.all(pending);
    const result = {initial, firstTime:first[15], secondTime:current[15], full, rejected, final, images, lost};
    // Retire an outstanding frame across a resize. All passes must tolerate
    // odd workgroup boundaries. Keep the story alive and clear TAA only.
    r.resize(193,129);
    frame(0, 4);
    r.resize(321,181);
    const moving = [...frame(1/60, 1)];
    const resized = await finish();
    result.resize = {width:moving[20], height:moving[21], energy:moving[57], errors:resized.errors};
    await Promise.all(pending);
    r.dispose();
    r.dispose();
    result.disposed = frame(0) === null;
    return result;
  } finally {
    r.dispose();
  }
}

export async function exerciseReplay(browser, origin, light) {
  async function run(records, secondTime = 34 + 1/60) {
    const page = await browser.newPage({viewport:{width:385,height:221}});
    try {
      if (records) {
        // Reduce the pool only in this test response. Repository inputs,
        // application shaders and per-frame data remain unchanged.
        await page.route('**/gpu-resources.js', async route => {
          const response = await route.fetch();
          const source = await response.text();
          const body = source.replace('const LAYER_BYTES = 128 * 1024 * 1024;',
            'const LAYER_BYTES = ' + (records * 16) + ';');
          if (body === source) throw Error('Test pool override did not match');
          await route.fulfill({response, body});
        });
      }
      await page.goto(origin);
      const result = await page.evaluate(capture, {light, secondTime});
      assert.deepEqual(result.lost, []);
      assert.equal(result.full, 2);
      assert.equal(result.rejected, true);
      assert.equal(result.firstTime, 34);
      assert.ok(Math.abs(result.secondTime - secondTime) < .0001);
      assert.equal(result.final.frames, 3);
      assert.equal(result.final.completed, 3);
      assert.equal(result.final.drops, 1);
      assert.equal(result.final.errors, 0);
      assert.equal(result.final.queueDepth, 0);
      assert.equal(result.final.submissions, result.images.length);
      assert.equal(result.resize.width, 321);
      assert.equal(result.resize.height, 181);
      assert.ok(result.resize.energy > 0);
      assert.equal(result.resize.errors, 0);
      assert.equal(result.disposed, true);
      return result;
    } finally { await page.close(); }
  }
  const baseline = await run();
  assert.equal(baseline.final.oitCapacity, 8388608);
  assert.equal(baseline.final.oitOverflows, 0);
  assert.equal(new Set(baseline.images).size, 3);
  const capacity = Math.max(baseline.initial.oitRecords + 1,
    Math.ceil(baseline.final.oitPeak / 3), baseline.final.oitMax * 2);
  assert.ok(capacity < baseline.final.oitPeak, 'The chosen frames no longer trigger the overflow fixture');
  function verify(reference, actual) {
    assert.equal(actual.final.oitCapacity, capacity);
    assert.ok(actual.final.oitOverflows > 0);
    assert.ok(actual.final.oitBands > 1);
    assert.equal(actual.final.oitRecords, reference.final.oitRecords);
    assert.equal(actual.final.oitMax, reference.final.oitMax);
    assert.equal(actual.images[1], reference.images[0], 'The first failed gather changed the visible image');
    assert.equal(actual.images[2], reference.images[0], 'A queued frame bypassed the replay');
    const committed = actual.images.filter((hash, i) => !i || hash !== actual.images[i - 1]);
    assert.deepEqual(committed, reference.images, 'Replays changed frame contents or order');
  }
  const replay = await run(capacity);
  verify(baseline, replay);
  // A frame that fits in the original pool must also wait if the frame
  // ahead of it is invalid. This case exercises the GPU predicate's carry.
  const quiet = await run(undefined, 70);
  assert.ok(quiet.final.oitRecords < capacity, 'The queued frame must fit without splitting');
  const blocked = await run(capacity, 70);
  verify(quiet, blocked);
  assert.equal(blocked.final.retries, blocked.final.oitOverflows + 1);
  console.log('Verified ordered, byte-identical replay', replay.final);
  return {baseline, replay, quiet, blocked};
}
