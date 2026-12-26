// SPDX-License-Identifier: MIT
// Exercise the public frame ABI in the actual browser, independently of the UI.
import assert from 'node:assert/strict';

async function exercise({light}) {
  const {createRenderer} = await import('/gpu.js');
  const canvas = document.querySelector('canvas');
  canvas.width = 513;
  canvas.height = 287;
  const progress = [], lost = [];
  const r = await createRenderer(canvas, {
    light, onLost:e => lost.push(e.message), onProgress:(fraction, label) => progress.push({fraction,label}),
  });
  try {
    let time = 0;
    async function step(flags, dt = .1) {
      time += dt;
      const data = r.render({time, dt, flags:flags | (light ? 16 : 0), x:.1, y:-.05, jx:.125, jy:-.25});
      if (!data?.every(Number.isFinite)) throw Error('Invalid or missing frame');
      const start = performance.now();
      while (r.stats.queueDepth) {
        if (performance.now() - start > 15000) throw Error('Queue stalled');
        await new Promise(resolve => setTimeout(resolve, 2));
      }
      if (r.stats.errors) throw Error(JSON.stringify(r.stats));
      return {time:data[15], energy:data[57], opening:data[16], reunion:data[17], travel:data[18],
        pressed:data[56], sign:data[61], dt:data[62], age:data[63],
        lens:[...data.slice(20,24)], flags:data[31], light:data[29]};
    }
    const reset = await step(4, 0);
    const sign = await step(256);
    const tap = await step(1);
    const paused = await step(1 | 32);
    const release = await step(0);
    await step(4, 0);
    let held;
    for (let i = 0; i < 18; i++) held = await step(1);
    const joined = await step(0);
    const restarted = await step(4, 0);
    r.resize(3840,2160);
    const capped = [canvas.width,canvas.height];
    r.resize(512,288);
    await step(128);
    await step(512);
    await step(1024);
    await step(2048);
    const stats = structuredClone(r.stats);
    r.device.destroy();
    await r.device.lost;
    const afterLoss = r.render({time, dt:0, flags:0}) === null;
    return {reset, sign, tap, paused, release, held, joined, restarted, capped, stats, progress, lost, afterLoss};
  } finally {
    r.dispose();
  }
}

export async function exerciseControls(page, options) {
  const result = await page.evaluate(exercise, options);
  const {reset, sign, tap, paused, release, held, joined, restarted, stats, progress} = result;
  assert.deepEqual(reset.lens, [513,287,.125,-.25]);
  assert.equal(reset.light, options.light ? 1 : 0);
  assert.equal(reset.energy, 0);
  assert.ok(sign.sign > 0);
  assert.ok(tap.energy > 0 && tap.energy < 1);
  assert.equal(tap.pressed, 1);
  assert.equal(paused.age, tap.age);
  assert.equal(paused.energy, tap.energy);
  assert.equal(paused.dt, 0);
  assert.equal(release.pressed, 0);
  assert.equal(release.energy, 0);
  assert.equal(held.energy, 1);
  assert.equal(held.opening, 1);
  assert.equal(held.reunion, 1);
  assert.ok(joined.travel > held.travel && joined.reunion === 1);
  assert.equal(restarted.energy, 0);
  assert.equal(restarted.reunion, 0);
  assert.deepEqual(result.capped, [1920,1080]);
  assert.equal(stats.timestamps, false);
  assert.equal(stats.gpuMs, null);
  assert.equal(stats.errors, 0);
  assert.equal(stats.frames, stats.completed);
  assert.equal(stats.drops, 0);
  assert.equal(progress.at(-1).fraction, 1);
  assert.ok(progress.every((v,i) => i === 0 || v.fraction >= progress[i - 1].fraction));
  assert.equal(result.lost.length, 1);
  assert.equal(result.afterLoss, true);
  const rejected = await page.evaluate(async () => {
    const {createRenderer} = await import('/gpu.js');
    Object.defineProperty(navigator, 'gpu', {value:undefined, configurable:true});
    try {
      await createRenderer(document.querySelector('canvas'));
      return false;
    } catch (error) { return /WebGPU/.test(error.message); }
  });
  assert.equal(rejected, true);
  console.log('Interactive control, pause, reset, size limit, loss and adapter checks passed');
  return {...result, missingWebGPU:rejected};
}
