import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { performance } from "node:perf_hooks";

const wasm = new WebAssembly.Module(readFileSync(new URL("../build/fish/test.wasm", import.meta.url)));
assert.deepEqual(WebAssembly.Module.imports(wasm), []);
const scene = new WebAssembly.Instance(wasm).exports;
assert.equal(scene.fish_build(), 0, "Formation or mesh invariant failed");
assert.equal(scene.fish_verify(), 0, "Motion invariant failed");

const population = scene.fish_count(2);
const triangles = scene.fish_count(3);
assert.equal(population, 16384);
assert.ok(triangles <= 1_100_000);
const pose = (t, x, open, meet, depart) => {
  const p = scene.fish_step(t, x, open, meet, depart);
  return new Float32Array(scene.memory.buffer, p, population * 12).slice();
};

const closed = pose(5, 0, 0, 0, -45);
const touch = pose(34, 0, 1, 1, -16);
const shut = pose(34, 0, 0, 0, -16.001);
const wake = pose(34.5, 0, 1, 1, -15.5);
const tail = pose(66, -49.92, 0, 1, 16);
assert.ok(closed[2] > 0 && closed[14] < -.55);
assert.ok(Math.abs(touch[0] - touch[12] - .497) < .001);
assert.ok(tail[2] < -8 && tail[14] < -8);
assert.ok(tail[11] > 8.8 && tail[23] > 9.8);

let lit = 0, recess = 0, peeling = 0;
for (let i = 2; i < population; ++i) {
  const k = i * 12;
  const band = Math.floor(touch[k + 11] + .001);
  assert.equal(closed[k + 3], tail[k + 3], "Fish length changed");
  assert.equal(closed[k + 10], tail[k + 10], "Fish identity changed");
  if (band !== 5 && band !== 10 && wake[k + 11] - closed[k + 11] > .25) ++lit;
  if (band === 10 && Math.abs(touch[k]) < 1.95 && touch[k + 2] < -1.) ++recess;
  if (band === 11) {
    const radius = p => Math.hypot(p[k], p[k + 1] - 1.93);
    assert.ok(radius(touch) - radius(shut) > .30, "A fish obstructs the opening");
    ++peeling;
  }
  if (Math.abs(touch[k]) < 5.9 && touch[k + 1] < 2.4) {
    assert.ok(band !== 3 && band !== 13, "A gold marker competes with the juveniles");
  }
}
assert.ok(recess >= 650, "Insufficient dark school behind the opening");
assert.equal(peeling, 20, "The inner school lost members");
assert.ok(lit > 50 && lit < population / 3, "Response wave lost its local extent");
assert.ok(pose(5, 0, 0, 0, -45).every((x, i) => Object.is(x, closed[i])), "Seek changed a pose");
console.log({ population, triangles, respondingAtHalfSecond: lit, recess, peeling });

if (process.argv.includes("--benchmark")) {
  const start = performance.now();
  for (let i = 0; i < 600; ++i) scene.fish_step(i / 60, 0, 0, 0, -40);
  console.log("Mean milliseconds for one pose update, excluding rendering", (performance.now() - start) / 600);
}
