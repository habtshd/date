// Rebuilds the two generated files the 3D games load:
//   public/game3d/vendor/three.min.mjs  (only the parts of three.js the games use)
//   public/game3d/assets/models.bin     (Kenney CC0 models, welded + quantized into one file)
// Only needed when upgrading three.js or adding a model:
//   npm i --no-save three@0.188.0 esbuild
//   node scripts/build-game-assets.mjs <folder with .glb files> [more folders]
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const OUT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'public', 'game3d');
const MODULES = process.env.GAME_BUILD_MODULES || process.cwd(); // where three + esbuild are installed
const require = createRequire(path.join(MODULES, 'x.js'));

const THREE_EXPORTS = [
  'WebGLRenderer', 'Scene', 'PerspectiveCamera', 'Group', 'Object3D', 'Mesh', 'InstancedMesh', 'Points', 'Sprite',
  'SpriteMaterial', 'PointsMaterial', 'MeshStandardMaterial', 'MeshPhysicalMaterial', 'MeshBasicMaterial', 'ShaderMaterial',
  'BufferGeometry', 'BufferAttribute', 'Float32BufferAttribute', 'BoxGeometry', 'PlaneGeometry', 'CircleGeometry', 'RingGeometry',
  'CylinderGeometry', 'ConeGeometry', 'SphereGeometry', 'TorusGeometry', 'LatheGeometry', 'TubeGeometry', 'ExtrudeGeometry',
  'Shape', 'CatmullRomCurve3', 'Vector2', 'Vector3', 'Matrix4', 'Quaternion', 'Euler', 'Color', 'Box3', 'Plane', 'Raycaster',
  'HemisphereLight', 'DirectionalLight', 'PointLight', 'Fog', 'CanvasTexture', 'PMREMGenerator', 'ACESFilmicToneMapping',
  'PCFShadowMap', 'SRGBColorSpace', 'RepeatWrapping', 'DoubleSide', 'BackSide', 'AdditiveBlending', 'DynamicDrawUsage',
];

async function buildThree() {
  const esbuild = require('esbuild');
  fs.mkdirSync(path.join(OUT, 'vendor'), { recursive: true });
  await esbuild.build({
    stdin: {
      contents: `export { ${THREE_EXPORTS.join(', ')} } from 'three';
export { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
export { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
export { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';`,
      resolveDir: MODULES,
    },
    bundle: true,
    minify: true,
    format: 'esm',
    target: 'es2020',
    legalComments: 'eof',
    outfile: path.join(OUT, 'vendor', 'three.min.mjs'),
  });
}

const COMP = { 5121: [Uint8Array, 1], 5123: [Uint16Array, 2], 5125: [Uint32Array, 4], 5126: [Float32Array, 4] };
const WIDTH = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };

function readGlb(file) {
  const buf = fs.readFileSync(file);
  const jsonLen = buf.readUInt32LE(12);
  const json = JSON.parse(buf.subarray(20, 20 + jsonLen).toString('utf8'));
  const bin = buf.subarray(20 + jsonLen + 8);
  const read = (index) => {
    const a = json.accessors[index];
    const view = json.bufferViews[a.bufferView];
    const [Type, size] = COMP[a.componentType];
    const width = WIDTH[a.type];
    const stride = view.byteStride || width * size;
    const out = new Float64Array(a.count * width);
    const base = (view.byteOffset || 0) + (a.byteOffset || 0);
    for (let i = 0; i < a.count; i += 1) {
      for (let k = 0; k < width; k += 1) {
        const at = base + i * stride + k * size;
        out[i * width + k] =
          Type === Float32Array ? bin.readFloatLE(at) : size === 1 ? bin[at] : size === 2 ? bin.readUInt16LE(at) : bin.readUInt32LE(at);
      }
    }
    return out;
  };
  return { json, read };
}

async function packModels(dirs) {
  const { Matrix4, Vector3, Quaternion, Matrix3 } = await import(
    pathToFileURL(path.join(path.dirname(require.resolve('three')), 'three.module.js')).href
  );
  const index = {};
  const chunks = [];
  let offset = 0;
  const push = (typed) => {
    const b = Buffer.from(typed.buffer, typed.byteOffset, typed.byteLength);
    const pad = (4 - (b.length % 4)) % 4;
    chunks.push(b, Buffer.alloc(pad));
    const at = offset;
    offset += b.length + pad;
    return at;
  };

  for (const file of dirs.flatMap((d) => fs.readdirSync(d).filter((f) => f.endsWith('.glb')).map((f) => path.join(d, f)))) {
    const { json, read } = readGlb(file);
    const verts = new Map();
    const pos = [];
    const nor = [];
    const col = [];
    const idx = [];
    const visit = (nodeIndex, parent) => {
      const node = json.nodes[nodeIndex];
      const local = node.matrix
        ? new Matrix4().fromArray(node.matrix)
        : new Matrix4().compose(
            new Vector3(...(node.translation || [0, 0, 0])),
            new Quaternion(...(node.rotation || [0, 0, 0, 1])),
            new Vector3(...(node.scale || [1, 1, 1]))
          );
      const world = parent.clone().multiply(local);
      if (node.mesh !== undefined) {
        const nm = new Matrix3().getNormalMatrix(world);
        for (const prim of json.meshes[node.mesh].primitives) {
          const p = read(prim.attributes.POSITION);
          const n = read(prim.attributes.NORMAL);
          const c = json.materials?.[prim.material]?.pbrMetallicRoughness?.baseColorFactor || [1, 1, 1, 1];
          for (const i of read(prim.indices)) {
            const v = new Vector3(p[i * 3], p[i * 3 + 1], p[i * 3 + 2]).applyMatrix4(world);
            const w = new Vector3(n[i * 3], n[i * 3 + 1], n[i * 3 + 2]).applyMatrix3(nm).normalize();
            const rgb = c.slice(0, 3).map((x) => Math.round(Math.min(1, Math.max(0, x)) * 255));
            const key = [v.x.toFixed(4), v.y.toFixed(4), v.z.toFixed(4), w.x.toFixed(2), w.y.toFixed(2), w.z.toFixed(2), ...rgb].join();
            let at = verts.get(key);
            if (at === undefined) {
              at = pos.length / 3;
              verts.set(key, at);
              pos.push(v.x, v.y, v.z);
              nor.push(w.x, w.y, w.z);
              col.push(...rgb);
            }
            idx.push(at);
          }
        }
      }
      for (const child of node.children || []) visit(child, world);
    };
    for (const root of json.scenes[json.scene || 0].nodes) visit(root, new Matrix4());

    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    pos.forEach((v, i) => {
      min[i % 3] = Math.min(min[i % 3], v);
      max[i % 3] = Math.max(max[i % 3], v);
    });
    const count = pos.length / 3;
    if (count > 65535) throw new Error(`${file}: too many vertices`);
    const qp = new Uint16Array(count * 3);
    pos.forEach((v, i) => {
      const k = i % 3;
      qp[i] = Math.round(((v - min[k]) / (max[k] - min[k] || 1)) * 65535);
    });
    index[path.basename(file, '.glb')] = {
      n: count,
      i: idx.length,
      min: min.map((v) => +v.toFixed(4)),
      max: max.map((v) => +v.toFixed(4)),
      p: push(qp),
      q: push(Int8Array.from(nor, (v) => Math.round(v * 127))),
      c: push(Uint8Array.from(col)),
      x: push(Uint16Array.from(idx)),
    };
  }

  let head = Buffer.from(JSON.stringify(index));
  head = Buffer.concat([head, Buffer.alloc((4 - (head.length % 4)) % 4, 32)]);
  const size = Buffer.alloc(4);
  size.writeUInt32LE(head.length);
  fs.mkdirSync(path.join(OUT, 'assets'), { recursive: true });
  fs.writeFileSync(path.join(OUT, 'assets', 'models.bin'), Buffer.concat([size, head, ...chunks]));
  return index;
}

await buildThree();
const dirs = process.argv.slice(2);
if (dirs.length) {
  const index = await packModels(dirs);
  for (const [name, m] of Object.entries(index)) {
    console.log(name.padEnd(24), m.max.map((v, k) => (v - m.min[k]).toFixed(2)).join(' x '), `${m.i / 3} tris`);
  }
}
