import { createRequire } from "node:module";
import { createHash } from "node:crypto";
import { mkdir, readdir, readFile, stat, unlink, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const requireHere = createRequire(import.meta.url);
const reactEntry = requireHere.resolve("@lottiefiles/dotlottie-react");
const requireReact = createRequire(reactEntry);
const webEntry = requireReact.resolve("@lottiefiles/dotlottie-web");

let cursor = dirname(webEntry);
let root;
let manifest;
while (true) {
  try {
    manifest = JSON.parse(await readFile(join(cursor, "package.json"), "utf8"));
    if (manifest.name === "@lottiefiles/dotlottie-web") {
      root = cursor;
      break;
    }
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
  }
  const parent = dirname(cursor);
  if (parent === cursor) throw new Error("Cannot resolve dotlottie-web package");
  cursor = parent;
}

const candidates = [];
try {
  candidates.push(requireReact.resolve("@lottiefiles/dotlottie-web/dotlottie-player.wasm"));
} catch {
  // Older package layouts may not export the binary directly.
}
candidates.push(join(root, "dist", "dotlottie-player.wasm"));
candidates.push(join(dirname(webEntry), "dotlottie-player.wasm"));

let source;
for (const candidate of new Set(candidates)) {
  try {
    if ((await stat(candidate)).isFile()) {
      source = candidate;
      break;
    }
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
  }
}
if (!source) throw new Error("Software WASM missing for dotlottie-web " + manifest.version);

const wasm = await readFile(source);
if (!wasm.subarray(0, 4).equals(Buffer.from([0, 97, 115, 109])))
  throw new Error("Invalid dotLottie WASM header");

const hash = createHash("sha256").update(wasm).digest("hex");
const name = "player-" + hash.slice(0, 16) + ".wasm";
const publicFolder = fileURLToPath(new URL("../public/vendor/dotlottie/", import.meta.url));
const generatedFolder = fileURLToPath(new URL("../src/generated/", import.meta.url));
await mkdir(publicFolder, { recursive: true });
await mkdir(generatedFolder, { recursive: true });
for (const entry of await readdir(publicFolder)) {
  if (entry.startsWith("player-") && entry.endsWith(".wasm") && entry !== name) {
    await unlink(join(publicFolder, entry));
  }
}
await writeFile(join(publicFolder, name), wasm);
await writeFile(
  join(generatedFolder, "dotlottie-runtime.ts"),
  `// Generated. Do not edit.\nexport const LOTTIE_WASM_URL = ${JSON.stringify("/vendor/dotlottie/" + name)} as const;\nexport const LOTTIE_RUNTIME_VERSION = ${JSON.stringify(manifest.version)} as const;\n`,
);
console.log("dotLottie", manifest.version, name, wasm.length, "bytes");
