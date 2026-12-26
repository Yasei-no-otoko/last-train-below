// SPDX-License-Identifier: MIT
// Explicit layouts mirror core/graph.hpp. Every texture is accessed with
// textureLoad or textureStore. The only use of filtering is in scene code.

const vertexBuffers = [{
  arrayStride: 64,
  attributes: ['float32x3', 'float32x3', 'float32x2', 'float32x4', 'float32x4']
    .map((format, shaderLocation) => ({
      shaderLocation, format, offset: [0, 12, 24, 32, 48][shaderLocation],
    })),
}];

export async function getFile(path, kind = 'arrayBuffer') {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) throw new Error(`Could not load ${path} (HTTP ${response.status})`);
  return response[kind]();
}

// A failed gather must not poison temporal history or the display image.
// A subsequent queued frame also waits for the failed frame to be replayed.
// The WebGPU-only predicate writes four indirect dispatch triples, one for
// each downsample level. Word 3 signals a blocked frame to the CPU.
const predicate = `
struct Result { counts: vec4u, errors: vec4u }
@group(0) @binding(0) var<uniform> config: vec4u;
@group(0) @binding(1) var<storage, read> results: array<Result>;
@group(0) @binding(2) var<storage, read_write> args: array<vec4u, 4>;
@compute @workgroup_size(1) fn validateBands() {
  var failed = config.w == 0u && args[0].w != 0u;
  for (var i = 0u; i < config.z; i++) {
    let s = results[i];
    failed = failed || s.counts.y != 0u || s.counts.w != 0u || any(s.errors != vec4u(0u));
  }
  var groups = config.xy;
  for (var level = 0u; level < 4u; level++) {
    args[level] = vec4u(select(groups.x, 0u, failed), groups.y, 1u, u32(failed));
    groups = (groups + 1u) / 2u;
  }
}
`;

async function compile(device, label, code) {
  const shader = device.createShaderModule({label, code});
  const info = await shader.getCompilationInfo();
  const errors = info.messages.filter(m => m.type === 'error');
  if (errors.length) {
    throw new Error(errors.map(m => `${label} ${m.lineNum}:${m.linePos} ${m.message}`).join('\n'));
  }
  return shader;
}

async function loadModules(device) {
  const manifest = await getFile('pipeline.json', 'json');
  const pieces = new Map();
  const modules = new Map();
  function fragment(name) {
    if (!pieces.has(name)) pieces.set(name, getFile('shaders/' + name + '.wgsl', 'text'));
    return pieces.get(name);
  }
  await Promise.all(Object.entries(manifest).map(async ([name, desc]) => {
    if (name === 'film' || desc.nativeOnly) return;
    let code = (await Promise.all(desc.parts.map(fragment))).join('\n');
    if (desc.rename) code = code.replace('fn main(', 'fn ' + desc.entry[0] + '(');
    const module = await compile(device, name, code);
    for (const entry of desc.entry) {
      if (modules.has(entry)) throw new Error('Duplicate shader entry point ' + entry);
      modules.set(entry, module);
    }
  }));
  modules.set('validateBands', await compile(device, 'WebGPU transparency predicate', predicate));
  return entryPoint => {
    const module = modules.get(entryPoint);
    if (!module) throw new Error('Missing shader entry point ' + entryPoint + ' in pipeline.json');
    return {entryPoint, module};
  };
}

export async function createPipelines(device, outputFormat, progress) {
  const shader = await loadModules(device);
  progress(.48, 'Compiling render pipelines');
  const {VERTEX, FRAGMENT, COMPUTE} = GPUShaderStage;
  const draw = VERTEX | FRAGMENT;
  const layouts = {};
  function layout(name, stages, entries) {
    layouts[name] = device.createBindGroupLayout({
      label: name,
      entries: entries.map((entry, binding) => ({visibility: stages, binding, ...entry})),
    });
  }
  const uniform = {buffer: {type: 'uniform'}};
  const dynamic = minBindingSize => ({buffer: {type: 'uniform', hasDynamicOffset: true, minBindingSize}});
  const read = {buffer: {type: 'read-only-storage'}};
  const write = {buffer: {type: 'storage'}};
  const image = {texture: {sampleType: 'unfilterable-float'}};
  const depth = {texture: {sampleType: 'depth'}};
  const uint = {texture: {sampleType: 'uint'}};
  const storage = format => ({storageTexture: {access: 'write-only', format}});
  const rgba = storage('rgba16float');
  const packed = storage('r32uint');
  const geometry = [uniform, dynamic(16), read, read];
  const surfaces = [...geometry, image, image, depth, image];
  layout('shadow', VERTEX, geometry);
  layout('world', draw, surfaces);
  layout('layer', draw, [...surfaces, image]);
  layout('oit', FRAGMENT | COMPUTE, [dynamic(32), write, write, write, write, write]);
  layout('scan', COMPUTE, []);
  layout('refractCS', COMPUTE, [uniform, write]);
  layout('causticCS', COMPUTE, [uniform, rgba, read]);
  layout('probeCS', COMPUTE, [uniform, image, depth, rgba]);
  layout('aoPack', COMPUTE, [uniform, image, packed]);
  layout('aoMip', COMPUTE, [uint, packed]);
  layout('aoMain', COMPUTE, [uniform, image, uint, uint, image, rgba]);
  layout('aoFilter', COMPUTE, [image, image, rgba]);
  layout('fogCS', COMPUTE, [uniform, image, depth, rgba, read]);
  layout('waterCS', COMPUTE, [uniform, image, image, image, image, image, rgba]);
  layout('temporalCS', COMPUTE, [uniform, image, image, image, image, image, rgba, rgba]);
  layout('glareCS', COMPUTE, [image, rgba]);
  layout('blurCS', COMPUTE, [image, rgba]);
  layout('finishCS', COMPUTE, [uniform, image, image, image, image, rgba]);
  layout('displayCS', COMPUTE, [uniform, image, rgba]);
  layout('validateBands', COMPUTE, [uniform, read, write]);
  layout('blit', FRAGMENT, [image]);

  function bind(name, resources) {
    return device.createBindGroup({
      label: name, layout: layouts[name],
      entries: resources.map((resource, binding) => ({binding, resource})),
    });
  }
  function pipelineLayout(name, withOit = false) {
    const bindGroupLayouts = [layouts[name]];
    if (withOit) bindGroupLayouts.push(layouts.oit);
    return device.createPipelineLayout({label: name, bindGroupLayouts});
  }
  const programs = {};
  const jobs = [];
  function compute(name, group = name, withOit = false) {
    jobs.push(device.createComputePipelineAsync({
      label: name, layout: pipelineLayout(group, withOit), compute: shader(name),
    }).then(p => { programs[name] = p; }));
  }
  function raster(name, targets, depthStencil) {
    jobs.push(device.createRenderPipelineAsync({
      label: name, layout: pipelineLayout(name, name === 'layer'),
      vertex: {...shader(name + 'VS'), buffers: name === 'blit' ? [] : vertexBuffers},
      fragment: {...shader(name + 'PS'), targets},
      primitive: {topology: 'triangle-list', cullMode: 'none', frontFace: 'ccw'},
      depthStencil,
    }).then(p => { programs[name] = p; }));
  }
  const depthWrite = {format: 'depth32float', depthWriteEnabled: true, depthCompare: 'less'};
  raster('shadow', [], depthWrite);
  raster('world', Array.from({length: 4}, () => ({format: 'rgba16float'})), depthWrite);
  raster('layer', [], {...depthWrite, depthWriteEnabled: false});
  raster('blit', [{format: outputFormat}]);
  for (const name of ['refractCS', 'causticCS', 'probeCS', 'aoPack', 'aoMip', 'aoMain', 'aoFilter',
    'fogCS', 'validateBands', 'temporalCS', 'glareCS', 'blurCS', 'finishCS', 'displayCS']) {
    compute(name);
  }
  compute('waterCS', 'waterCS', true);
  for (const name of ['oitScanPixels', 'oitScanBlocks', 'oitScanGroups', 'oitScanAdd']) {
    compute(name, 'scan', true);
  }
  await Promise.all(jobs);
  return {programs, bind};
}
