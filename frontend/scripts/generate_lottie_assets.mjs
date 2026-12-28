import { mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const output = fileURLToPath(new URL("../public/animations/", import.meta.url));
await mkdir(output, { recursive: true });

const val = (k) => ({ a: 0, k });
const transform = () => ({
  ty: "tr",
  p: val([48, 48]),
  a: val([0, 0]),
  s: val([100, 100]),
  r: val(0),
  o: val(100),
  sk: val(0),
  sa: val(0),
});
const green = [0.22, 0.72, 0.67, 1];
const muted = [0.31, 0.39, 0.46, 1];
const circle = () => ({ ty: "el", p: val([0, 0]), s: val([64, 64]), d: 1 });
const stroke = (color, width) => ({
  ty: "st",
  c: val(color),
  o: val(100),
  w: val(width),
  lc: 2,
  lj: 2,
  ml: 4,
});
const group = (name, content) => ({ ty: "gr", nm: name, it: [...content, transform()] });
const animation = (name, frames, shapes) => ({
  v: "5.12.2",
  nm: name,
  fr: 30,
  ip: 0,
  op: frames,
  w: 96,
  h: 96,
  ddd: 0,
  assets: [],
  layers: [{
    ddd: 0,
    ind: 1,
    ty: 4,
    nm: name,
    sr: 1,
    ks: { o: val(100), r: val(0), p: val([48, 48, 0]), a: val([0, 0, 0]), s: val([100, 100, 100]) },
    ao: 0,
    shapes,
    ip: 0,
    op: frames,
    st: 0,
    bm: 0,
  }],
});

const processing = animation("Import processing", 60, [
  group("Track", [circle(), stroke(muted, 4)]),
  group("Progress arc", [
    circle(),
    stroke(green, 5),
    { ty: "tm", s: val(0), e: val(24), o: { a: 1, k: [{ t: 0, s: [0], e: [360], i: { x: [0.67], y: [0.67] }, o: { x: [0.33], y: [0.33] } }, { t: 60, s: [360] }] }, m: 1 },
  ]),
]);
const completed = animation("Import completed", 38, [
  group("Border", [circle(), stroke(muted, 3)]),
  group("Check", [
    { ty: "sh", ks: val({ c: false, v: [[-15, 0], [-4, 11], [18, -13]], i: [[0, 0], [0, 0], [0, 0]], o: [[0, 0], [0, 0], [0, 0]] }) },
    stroke(green, 5),
  ]),
]);

await writeFile(join(output, "import-processing.json"), JSON.stringify(processing) + "\n");
await writeFile(join(output, "import-completed.json"), JSON.stringify(completed) + "\n");
