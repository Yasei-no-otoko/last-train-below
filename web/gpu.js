// SPDX-License-Identifier: MIT
// Last Train Below, WebGPU companion to core/graph.hpp.
import {createPipelines} from './gpu-pipelines.js';
import {createScene, createSurface, QUERY_COUNT} from './gpu-resources.js';

function encode(device, context, programs, scene, surface, slot, retry) {
  const {w, h, dx, dy, fx, fy, cw, textures, view, gate} = surface;
  const groups = surface.groups[slot.id];
  const bands = slot.bands;
  surface.configure(slot, bands);
  const {results, read} = slot.feedback;
  device.queue.writeBuffer(slot.config, 0, new Uint32Array([dx, dy, bands.length, +retry]));
  const encoder = device.createCommandEncoder({label:'Last Train Below'});
  const labels = [];
  function timing(label) {
    if (!scene.querySet || labels.length * 2 >= QUERY_COUNT) return undefined;
    const i = 2 * labels.length;
    labels.push(label);
    return {querySet:scene.querySet, beginningOfPassWriteIndex:i, endOfPassWriteIndex:i + 1};
  }
  function compute(label) {
    return encoder.beginComputePass({label, timestampWrites:timing(label)});
  }
  function dispatch(pass, name, group, x, y) {
    pass.setPipeline(programs[name]);
    pass.setBindGroup(0, group);
    pass.dispatchWorkgroups(x, y);
  }
  function single(name, x, y) {
    const pass = compute(name);
    dispatch(pass, name, groups[name], x, y);
    pass.end();
  }
  const attachment = view => ({view, loadOp:'clear', storeOp:'store', clearValue:[0,0,0,0]});
  function draw(name, band, paramOffset) {
    const transparent = name === 'layer';
    const depthStencilAttachment = transparent ?
      {view:view.depth, depthReadOnly:true} :
      {view:name === 'shadow' ? view.shadow : view.depth,
        depthClearValue:1, depthLoadOp:'clear', depthStoreOp:'store'};
    const colorAttachments = name === 'world' ?
      [view.direct, view.normal, view.indirect, view.motion].map(attachment) : [];
    const label = transparent ? (paramOffset % (2 * scene.stride) ? 'scatter' : 'count') : name;
    const pass = encoder.beginRenderPass({
      label, colorAttachments, depthStencilAttachment, timestampWrites:timing(label),
    });
    pass.setPipeline(programs[name]);
    pass.setVertexBuffer(0, scene.vertex);
    pass.setIndexBuffer(scene.index, 'uint32');
    if (transparent) {
      pass.setScissorRect(band.x, band.y, band.w, band.h);
      pass.setBindGroup(1, groups.oit, [paramOffset]);
    }
    const start = transparent ? 6 : 0;
    for (let i = start; i < start + 6; i++) {
      const first = slot.sections[4 * i], count = slot.sections[4 * i + 1];
      const instances = slot.sections[4 * i + 3];
      if (!count || !instances) continue;
      pass.setBindGroup(0, groups[name], [i * scene.stride]);
      // The vertex shader adds the base instance from Batch.
      pass.drawIndexed(count, instances, first, 0, 0);
    }
    pass.end();
  }

  encoder.clearBuffer(surface.flux);
  single('refractCS', cw / 8, cw / 4);
  single('causticCS', cw / 8, cw / 8);
  draw('shadow');
  single('probeCS', 32, 4);
  draw('world');
  const ao = compute('ambientOcclusion');
  dispatch(ao, 'aoPack', groups.aoPack, dx, dy);
  for (let level = 1; level <= 5; level++) {
    dispatch(ao, 'aoMip', groups.mips[level - 1],
      Math.ceil((w >> level) / 8), Math.ceil((h >> level) / 8));
  }
  dispatch(ao, 'aoMain', groups.aoMain, Math.ceil(w / 16), Math.ceil(h / 16));
  dispatch(ao, 'aoFilter', groups.aoFilter, dx, dy);
  ao.end();
  single('fogCS', Math.ceil(fx / 8), Math.ceil(fy / 8));

  for (let i = 0; i < bands.length; i++) {
    const band = bands[i];
    const pixels = band.w * band.h;
    const blocks = Math.ceil(pixels / 256), tops = Math.ceil(blocks / 256);
    const countOffset = 2 * i * scene.stride;
    const scatterOffset = countOffset + scene.stride;
    encoder.clearBuffer(surface.counts, 0, pixels * 4);
    encoder.clearBuffer(surface.feedback);
    draw('layer', band, countOffset);
    const scan = compute('scan');
    scan.setBindGroup(0, groups.scan);
    scan.setBindGroup(1, groups.oit, [countOffset]);
    for (const [name, n] of [['oitScanPixels', blocks], ['oitScanBlocks', tops],
      ['oitScanGroups', 1], ['oitScanAdd', blocks]]) {
      scan.setPipeline(programs[name]);
      scan.dispatchWorkgroups(n);
    }
    scan.end();
    draw('layer', band, scatterOffset);
    const water = compute('waterCS');
    water.setPipeline(programs.waterCS);
    water.setBindGroup(0, groups.waterCS);
    water.setBindGroup(1, groups.oit, [scatterOffset]);
    // The shared shader tests absolute coordinates against oitContains.
    water.dispatchWorkgroups(dx, dy);
    water.end();
    encoder.copyBufferToBuffer(surface.feedback, 0, results, 32 * i, 32);
  }
  single('validateBands', 1, 1);

  // Zero dispatch counts on overflow leave resolved/idNow and present
  // untouched. Blitting that retained image is safe even on a new swap image.
  function conditional(pass, name, level, group = name) {
    pass.setPipeline(programs[name]);
    pass.setBindGroup(0, groups[group]);
    pass.dispatchWorkgroupsIndirect(gate, level * 16);
  }
  const temporal = compute('temporalCS');
  conditional(temporal, 'temporalCS', 0);
  temporal.end();
  encoder.copyTextureToTexture({texture:textures.resolved}, {texture:textures.history}, [w,h]);
  encoder.copyTextureToTexture({texture:textures.idNow}, {texture:textures.idHistory}, [w,h]);
  const post = compute('bloom');
  conditional(post, 'glareCS', 1);
  conditional(post, 'blurCS', 2, 'blurB');
  conditional(post, 'blurCS', 3, 'blurC');
  post.end();
  const finish = compute('finish');
  conditional(finish, 'finishCS', 0);
  conditional(finish, 'displayCS', 0);
  finish.end();
  const blit = encoder.beginRenderPass({
    label:'blit', colorAttachments:[attachment(context.getCurrentTexture().createView())],
    timestampWrites:timing('blit'),
  });
  blit.setPipeline(programs.blit);
  blit.setBindGroup(0, groups.blit);
  blit.draw(3);
  blit.end();

  const bytes = bands.length * 32;
  encoder.copyBufferToBuffer(results, 0, read, 0, bytes);
  encoder.copyBufferToBuffer(gate, 0, read, bytes, 16);
  if (labels.length) {
    encoder.resolveQuerySet(scene.querySet, 0, labels.length * 2, scene.queryResults, 0);
    encoder.copyBufferToBuffer(scene.queryResults, 0, read, bytes + 16, labels.length * 16);
  }
  device.queue.submit([encoder.finish()]);
  return labels;
}

function split(band) {
  const {x, y, w, h} = band;
  if (h > 1) {
    const top = h >> 1;
    return [{x,y,w,h:top}, {x,y:y+top,w,h:h-top}];
  }
  if (w > 1) {
    const left = w >> 1;
    return [{x,y,w:left,h}, {x:x+left,y,w:w-left,h}];
  }
  throw new Error('A single transparent pixel exceeds the WebGPU fragment pool');
}

function timingResults(buffer, offset, labels) {
  const stamps = new BigUint64Array(buffer, offset, labels.length * 2);
  const times = {};
  for (let i = 0; i < labels.length; i++) {
    const ms = Number(stamps[i * 2 + 1] - stamps[i * 2]) / 1e6;
    times[labels[i]] = (times[labels[i]] || 0) + Math.max(0, ms);
  }
  const spanMs = Math.max(0, Number(stamps[stamps.length - 1] - stamps[0]) / 1e6);
  return {times, spanMs};
}

export async function createRenderer(canvas, {onProgress, onLost, light = false, uhd = false, timestamps = false} = {}) {
  const progress = (value, label) => onProgress?.(value, label);
  progress(.02, 'Finding a graphics device');
  const adapter = await navigator.gpu?.requestAdapter({powerPreference:'high-performance'});
  if (!adapter || adapter.info?.isFallbackAdapter || adapter.isFallbackAdapter) {
    throw new Error('A hardware WebGPU adapter is required');
  }
  const timing = timestamps && adapter.features.has('timestamp-query');
  const info = adapter.info || {};
  const gpu = info.description || [info.vendor, info.architecture].filter(Boolean).join(' ') || 'WebGPU';
  const device = await adapter.requestDevice({label:'Last Train Below',
    requiredFeatures:timing ? ['timestamp-query'] : []});
  const context = canvas.getContext('webgpu');
  const format = navigator.gpu.getPreferredCanvasFormat();
  const stats = {
    gpu, format, light, timestamps:timing, width:0, height:0, submissions:0, frames:0, completed:0,
    drops:0, queueDepth:0, retries:0, errors:0, oitMax:0, oitRecords:0, oitPeak:0,
    oitOverflows:0, oitBands:1, gpuMs:null, gpuSpanMs:null, timings:{}, timingComplete:false,
  };
  const pending = [];
  let scene, surface, programs, bind;
  let disposed = false, failed = false, recovering = false, ready = false;
  function fail(reason) {
    if (disposed || failed) return;
    failed = true;
    pending.length = stats.queueDepth = 0;
    stats.errors++;
    const err = reason instanceof Error ? reason : new Error(String(reason));
    stats.lastError = err.message;
    if (ready) onLost?.(err);
  }
  device.lost.then(info => fail('WebGPU device lost: ' + (info.message || info.reason)));
  device.addEventListener('uncapturederror', event => {
    event.preventDefault();
    fail(event.error.message);
  });
  function dispose() {
    if (disposed) return;
    disposed = true;
    pending.length = stats.queueDepth = 0;
    surface?.destroy();
    scene?.destroy();
    context?.unconfigure();
    device.destroy();
  }
  function resize(width, height) {
    if (failed || disposed) return;
    if (!Number.isFinite(width + height) || width <= 0 || height <= 0) return;
    const factor = uhd && !light ? 2 : 1;
    const scale = Math.min(1, factor * 1920 / width, factor * 1080 / height);
    const w = Math.max(32, Math.round(width * scale)), h = Math.max(32, Math.round(height * scale));
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
    if (surface?.w === w && surface.h === h) return;
    surface?.destroy();
    stats.width = w;
    stats.height = h;
    surface = createSurface(device, bind, scene, w, h, light);
    stats.oitBands = 1;
  }
  function submit(slot, retry) {
    const labels = encode(device, context, programs, scene, surface, slot, retry);
    stats.submissions++;
    if (retry) stats.retries++;
    const {read} = slot.feedback;
    const bytes = slot.bands.length * 32 + 16 + labels.length * 16;
    read.mapAsync(GPUMapMode.READ, 0, bytes).then(() => {
      if (disposed) return;
      if (failed) { read.unmap(); return; }
      const values = read.getMappedRange(0, bytes).slice(0);
      read.unmap();
      slot.ready = {values, labels};
      drain();
    }).catch(fail);
  }
  function accept(slot) {
    const {values, labels} = slot.ready;
    const row = new Uint32Array(values, 0, slot.bands.length * 8 + 4);
    const overflow = new Set();
    let records = 0;
    for (let i = 0; i < slot.bands.length; i++) {
      const base = 8 * i;
      if (row[base + 1]) overflow.add(i);
      for (let k = 3; k < 8; k++) {
        if (row[base + k]) throw new Error(`OIT validation failed (counter ${k}, band ${i}, value ${row[base + k]})`);
      }
      records += row[base];
      stats.oitMax = Math.max(stats.oitMax, row[base + 2]);
      stats.oitPeak = Math.max(stats.oitPeak, row[base]);
    }
    const blocked = row[row.length - 1] !== 0;
    if (overflow.size || blocked) {
      if (overflow.size) {
        stats.oitOverflows++;
        // A second queued snapshot may still refer to the old, coarser plan.
        // Reuse the refined plan before splitting any of its bands again.
        if (surface.bands === slot.bands) {
          surface.bands = slot.bands.flatMap((band, i) => overflow.has(i) ? split(band) : [band]);
        }
        stats.oitBands = surface.bands.length;
      }
      // Keep display and history ordered. If a following frame was already
      // queued, its predicate withheld it until this replay succeeds.
      recovering = true;
      slot.bands = surface.bands;
      slot.ready = null;
      submit(slot, true);
      return false;
    }
    if (labels.length) {
      const {times, spanMs} = timingResults(values, row.byteLength, labels);
      stats.timings = times;
      stats.timingComplete = labels[labels.length - 1] === 'blit';
      // Individual pass durations may quantize to zero. The span includes
      // copies and transitions between the first and last timestamp pair.
      stats.gpuMs = stats.timingComplete ? Object.values(times).reduce((a,b) => a + b, 0) : null;
      stats.gpuSpanMs = stats.timingComplete ? spanMs : null;
    }
    stats.oitRecords = records;
    stats.completed++;
    return true;
  }
  function drain() {
    while (pending[0]?.ready) {
      const slot = pending[0];
      if (slot.surface === surface && !accept(slot)) return;
      slot.surface = slot.ready = null;
      pending.shift();
      stats.queueDepth = pending.length;
    }
    if (!pending.length) recovering = false;
  }
  function render(input) {
    if (disposed || failed) return null;
    if (pending.length >= 2 || recovering) {
      stats.drops++;
      return null;
    }
    try {
      const slot = scene.slots.find(s => !s.surface);
      const data = scene.update(slot, surface.w, surface.h, surface.fresh, input);
      surface.fresh = false;
      slot.surface = surface;
      slot.bands = surface.bands;
      pending.push(slot);
      stats.queueDepth = pending.length;
      submit(slot, false);
      stats.frames++;
      return data;
    } catch (err) {
      fail(err);
      throw err;
    }
  }
  try {
    if (!context) throw new Error('Cannot create a WebGPU canvas');
    device.pushErrorScope('out-of-memory');
    device.pushErrorScope('validation');
    context.configure({device, format, alphaMode:'opaque'});
    progress(.12, 'Loading the station and the school');
    const [assets, pipelines] = await Promise.all([
      createScene(device, timing), createPipelines(device, format, progress),
    ]);
    scene = assets;
    ({programs, bind} = pipelines);
    stats.oitCapacity = scene.capacity;
    progress(.88, 'Setting up the underwater light');
    if (uhd && !light) resize(3840, 2160);
    else resize(canvas.width || 960, canvas.height || 540);
    const validation = await device.popErrorScope();
    const memory = await device.popErrorScope();
    if (validation || memory || failed) throw new Error(validation?.message || memory?.message || stats.lastError);
    ready = true;
    progress(1, 'Ready');
    return {render, resize, dispose, stats, device};
  } catch (error) {
    dispose();
    throw error;
  }
}
