// SPDX-License-Identifier: MIT
import {getFile} from './gpu-pipelines.js';

const LAYER_BYTES = 128 * 1024 * 1024;
export const QUERY_COUNT = 128;
const DRAW_COUNT = 12;
const staticMaps = [
  ['letters', 'rail.bin', 2048, 1024, 'rgba8unorm', 4],
  ['occluder', 'ao-occluder.bin', 24, 384, 'r16uint', 2],
  ['bent', 'ao-bent.bin', 256, 256, 'rg8snorm', 2],
];

function arena(device) {
  const live = [];
  function own(resource) { live.push(resource); return resource; }
  function buffer(label, size, usage) {
    return own(device.createBuffer({label, size, usage}));
  }
  function texture(label, format, w, h, usage, mipLevelCount = 1) {
    return own(device.createTexture({label, format, size:[w, h], usage, mipLevelCount}));
  }
  function destroy() {
    for (const resource of live) resource.destroy();
    live.length = 0;
  }
  return {buffer, texture, own, destroy};
}

async function loadScene() {
  const {instance} = await WebAssembly.instantiate(await getFile('assets/scene.wasm'));
  const wasm = instance.exports;
  wasm.init();
  const arrays = Array.from({length:6}, (_, i) => {
    const size = wasm.size_bytes(i);
    if (size < 0) throw new Error('The scene has exceeded the geometry budget');
    return new Uint8Array(wasm.memory.buffer, wasm.data(i), size);
  });
  const [frame, vertices, indices, school, past, draws] = arrays;
  if (frame.length !== 256 || vertices.length % 64 || !vertices.length ||
      indices.length % 12 || !indices.length || school.length !== past.length ||
      school.length % 48 || draws.length !== DRAW_COUNT * 16) {
    throw new Error('Incompatible scene.wasm data layout');
  }
  const uniforms = new Float32Array(frame.buffer, frame.byteOffset, 64);
  return {wasm, uniforms, arrays};
}

async function loadMap([name, file, w, h, , bytes]) {
  if (name === 'letters' && typeof DecompressionStream !== 'undefined') {
    try {
      const packed = await getFile('assets/rail-web.bin', 'blob');
      const decoded = packed.stream().pipeThrough(new DecompressionStream('deflate'));
      const data = await new Response(decoded).arrayBuffer();
      if (data.byteLength === w * h * bytes) return data;
    } catch {
      // A host may have only the original texture or no deflate decoder.
    }
  }
  return getFile('assets/' + file);
}

export async function createScene(device, timestamps) {
  const [scene, textures] = await Promise.all([
    loadScene(), Promise.all(staticMaps.map(loadMap)),
  ]);
  const {wasm, uniforms, arrays} = scene;
  const [frame, vertices, indices, school, past, draws] = arrays;
  const B = GPUBufferUsage, T = GPUTextureUsage;
  const {queue, limits} = device;
  const owned = arena(device);
  const stride = Math.max(32, limits.minUniformBufferOffsetAlignment);
  const maps = {};
  staticMaps.forEach(([name, file, width, height, format, size], i) => {
    if (textures[i].byteLength !== width * height * size) throw new Error('Invalid texture size for ' + file);
    const texture = owned.texture(name, format, width, height, T.TEXTURE_BINDING | T.COPY_DST);
    queue.writeTexture({texture}, textures[i], {bytesPerRow:width * size}, [width, height]);
    maps[name] = texture.createView();
  });
  function immutable(name, bytes, usage) {
    const buffer = owned.buffer(name, bytes.byteLength, usage | B.COPY_DST);
    queue.writeBuffer(buffer, 0, bytes);
    return buffer;
  }
  const vertex = immutable('Scene vertices', vertices, B.VERTEX);
  const index = immutable('Scene triangles', indices, B.INDEX);
  const capacity = Math.floor(Math.min(LAYER_BYTES, limits.maxBufferSize, limits.maxStorageBufferBindingSize) / 16);
  const layers = owned.buffer('Transparent fragments', capacity * 16, B.STORAGE);
  const querySet = timestamps ? owned.own(device.createQuerySet({type:'timestamp', count:QUERY_COUNT})) : null;
  const queryResults = timestamps ? owned.buffer('GPU timing', QUERY_COUNT * 8, B.QUERY_RESOLVE | B.COPY_SRC) : null;

  // Separate GPU snapshots allow exact replay even after WASM has advanced
  // into the next frame. The draw constants require uniform-aligned offsets.
  const slots = [0, 1].map(id => ({
    id,
    frame: owned.buffer('Camera', 256, B.UNIFORM | B.COPY_DST),
    school: owned.buffer('School', school.length, B.STORAGE | B.COPY_DST),
    past: owned.buffer('Prior school', past.length, B.STORAGE | B.COPY_DST),
    batches: owned.buffer('Draw ranges', DRAW_COUNT * stride, B.UNIFORM | B.COPY_DST),
    config: owned.buffer('Band control', 16, B.UNIFORM | B.COPY_DST),
    sections: new Uint32Array(DRAW_COUNT * 4),
    upload: new Uint8Array(DRAW_COUNT * stride),
  }));
  const noHistory = new Float32Array([0]);
  function update(slot, width, height, resetHistory,
    {time = 0, dt = 1 / 60, flags = 0, x = 0, y = 0, jx = 0, jy = 0} = {}) {
    wasm.update(time, dt, flags, x, y, width, height, jx, jy);
    queue.writeBuffer(slot.frame, 0, frame);
    // Invalidate temporal feedback on a resize without resetting the story.
    if (resetHistory) queue.writeBuffer(slot.frame, 59 * 4, noHistory);
    queue.writeBuffer(slot.school, 0, school);
    queue.writeBuffer(slot.past, 0, past);
    new Uint8Array(slot.sections.buffer).set(draws);
    for (let i = 0; i < DRAW_COUNT; i++) {
      const [start, count, base, instances] = slot.sections.subarray(4 * i, 4 * i + 4);
      if (start + count > indices.length / 4 || base + instances > school.length / 48) {
        throw new Error('Invalid scene draw range ' + i);
      }
      slot.upload.set(draws.subarray(i * 16, i * 16 + 16), i * stride);
    }
    queue.writeBuffer(slot.batches, 0, slot.upload);
    return uniforms;
  }
  function destroy() {
    for (const slot of slots) slot.feedback?.owned.destroy();
    owned.destroy();
  }
  return {maps, vertex, index, slots, update, capacity, layers, stride, querySet, queryResults, destroy};
}

export function createSurface(device, bind, scene, w, h, light) {
  const resources = arena(device);
  const T = GPUTextureUsage, B = GPUBufferUsage;
  const sampled = T.TEXTURE_BINDING;
  const target = T.RENDER_ATTACHMENT | sampled;
  const output = T.STORAGE_BINDING | sampled;
  const textures = {}, view = {};
  function texture(name, usage, width = w, height = h, format = 'rgba16float', mipCount = 1) {
    textures[name] = resources.texture(name, format, width, height, usage, mipCount);
    view[name] = textures[name].createView();
  }
  const shadow = light ? 1536 : w > 1920 ? 3072 : 2048, cw = light ? 256 : 512;
  const fx = Math.ceil(w / 10), fy = Math.ceil(h / 10);
  texture('shadow', target, shadow, shadow, 'depth32float');
  texture('depth', T.RENDER_ATTACHMENT, w, h, 'depth32float');
  for (const name of ['direct','normal','indirect','motion']) texture(name, target);
  for (const name of ['aoRaw','ao','water','scene','present']) texture(name, output);
  for (const name of ['resolved','idNow']) texture(name, output | T.COPY_SRC);
  for (const name of ['history','idHistory']) texture(name, sampled | T.COPY_DST);
  texture('packed', output, w, h, 'r32uint', 6);
  const flux = resources.buffer('Refracted flux', 16 * cw * cw, B.STORAGE | B.COPY_DST);
  texture('caustics', output, cw, cw);
  texture('probes', output, 256, 32);
  texture('fog', output, fx * 8, fy * 4);
  for (const [name, factor] of [['bloomA',2], ['bloomB',4], ['bloomC',8]]) {
    texture(name, output, Math.ceil(w / factor), Math.ceil(h / factor));
  }
  const mip = Array.from({length:6}, (_, baseMipLevel) =>
    textures.packed.createView({baseMipLevel, mipLevelCount:1}));
  const n = w * h, a = Math.ceil(n / 256), b = Math.ceil(a / 256);
  if (a > 65535 || b > 256) throw new Error('Screen exceeds transparency scan limits');
  const counts = resources.buffer('OIT counts', n * 4, B.STORAGE | B.COPY_DST);
  const offsets = resources.buffer('OIT offsets', (n + 1) * 4, B.STORAGE);
  const scratch = resources.buffer('OIT scan', (a + b) * 4, B.STORAGE);
  const feedback = resources.buffer('OIT round', 32, B.STORAGE | B.COPY_DST | B.COPY_SRC);
  const gate = resources.buffer('Validated dispatches', 64, B.STORAGE | B.INDIRECT | B.COPY_SRC);

  const {normal, caustics, probes, fog, water, aoRaw, ao, resolved, motion, bloomA, bloomB, bloomC} = view;
  const {letters, occluder, bent} = scene.maps;
  const common = {
    mips:mip.slice(1).map((to, i) => bind('aoMip', [mip[i], to])),
    aoFilter:bind('aoFilter', [normal, aoRaw, ao]),
    scan:bind('scan', []),
    glareCS:bind('glareCS', [resolved, bloomA]),
    blurB:bind('blurCS', [bloomA, bloomB]),
    blurC:bind('blurCS', [bloomB, bloomC]),
    blit:bind('blit', [view.present]),
  };
  const groups = scene.slots.map(slot => {
    const frame = {buffer:slot.frame};
    const geometry = [frame, {buffer:slot.batches, size:16}, {buffer:slot.school}, {buffer:slot.past}];
    const full = [...geometry, letters, caustics, view.shadow, probes];
    return {
      ...common,
      shadow:bind('shadow', geometry),
      world:bind('world', full),
      layer:bind('layer', [...full, normal]),
      refractCS:bind('refractCS', [frame, {buffer:flux}]),
      causticCS:bind('causticCS', [frame, caustics, {buffer:flux}]),
      probeCS:bind('probeCS', [frame, caustics, view.shadow, probes]),
      aoPack:bind('aoPack', [frame, normal, mip[0]]),
      aoMain:bind('aoMain', [frame, normal, view.packed, occluder, bent, aoRaw]),
      fogCS:bind('fogCS', [frame, caustics, view.shadow, fog, {buffer: slot.school}]),
      waterCS:bind('waterCS', [frame, view.direct, normal, view.indirect, ao, fog, water]),
      temporalCS:bind('temporalCS', [frame, water, normal, motion, view.history, view.idHistory, resolved, view.idNow]),
      finishCS:bind('finishCS', [frame, resolved, bloomA, bloomB, bloomC, view.scene]),
      displayCS:bind('displayCS', [frame, view.scene, view.present]),
    };
  });
  const dx = Math.ceil(w / 8), dy = Math.ceil(h / 8);
  const surface = {
    w, h, dx, dy, cw, fx, fy, flux, counts, feedback, gate, view, textures, groups, fresh:true,
    bands:[{x:0, y:0, w, h}], destroy:resources.destroy,
  };

  // In the ordinary path these buffers and groups live for the whole run.
  // Increase them only if a retry needs additional scissored rectangles.
  surface.configure = (slot, bands) => {
    let f = slot.feedback;
    if (!f || bands.length > f.limit) {
      f?.owned.destroy();
      const limit = 2 ** Math.ceil(Math.log2(bands.length));
      const owned = arena(device);
      const inputSize = limit * 2 * scene.stride;
      const readSize = limit * 32 + 16 + (scene.querySet ? QUERY_COUNT * 8 : 0);
      f = slot.feedback = {
        owned, limit,
        params:owned.buffer('OIT parameters', inputSize, B.UNIFORM | B.COPY_DST),
        words:new Uint32Array(inputSize / 4),
        results:owned.buffer('OIT band results', limit * 32, B.STORAGE | B.COPY_DST | B.COPY_SRC),
        read:owned.buffer('Completion', readSize, B.MAP_READ | B.COPY_DST),
      };
    }
    const g = groups[slot.id];
    if (g.params !== f.params) {
      g.params = f.params;
      g.oit = bind('oit', [{buffer:f.params, size:32}, {buffer:counts}, {buffer:offsets},
        {buffer:scene.layers}, {buffer:scratch}, {buffer:feedback}]);
      g.validateBands = bind('validateBands', [{buffer:slot.config}, {buffer:f.results}, {buffer:gate}]);
    }
    if (f.bands !== bands) {
      f.bands = bands;
      for (let i = 0; i < bands.length; i++) {
        const {x, y, w, h} = bands[i];
        for (let mode = 0; mode < 2; mode++) {
          f.words.set([x, y, w, h, scene.capacity, mode, 0, 0], (2 * i + mode) * scene.stride / 4);
        }
      }
      device.queue.writeBuffer(f.params, 0, f.words, 0, bands.length * 2 * scene.stride / 4);
    }
  };
  for (const slot of scene.slots) surface.configure(slot, surface.bands);
  return surface;
}
