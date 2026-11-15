// Bouwt de kaart-app en de stijlen naar src/spoorradar/web/static/dist en kopieert MapLibre.
// Gebruik: `pnpm build` of `pnpm watch`.
import * as esbuild from 'esbuild';
import { cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const staticDir = path.join(root, 'src/spoorradar/web/static');
const dist = path.join(staticDir, 'dist');
const watch = process.argv.includes('--watch');

const maplibre = JSON.parse(await readFile(path.join(root, 'node_modules/maplibre-gl/package.json'), 'utf8'));
const vendorRel = `vendor/maplibre-gl-${maplibre.version}`;

async function copyVendor() {
  const out = path.join(staticDir, vendorRel);
  await mkdir(out, { recursive: true });
  for (const file of ['maplibre-gl.mjs', 'maplibre-gl-worker.mjs', 'maplibre-gl.css']) {
    await cp(path.join(root, 'node_modules/maplibre-gl/dist', file), path.join(out, file));
  }
}

const manifestPlugin = {
  name: 'manifest',
  setup(build) {
    build.onEnd(async (result) => {
      if (!result.metafile) return;
      const manifest = { maplibre: `${vendorRel}/maplibre-gl.mjs`, maplibre_css: `${vendorRel}/maplibre-gl.css` };
      for (const [file, info] of Object.entries(result.metafile.outputs)) {
        if (!info.entryPoint) continue;
        const rel = path.relative(staticDir, path.join(root, file)).split(path.sep).join('/');
        if (info.entryPoint.endsWith('main.ts')) manifest.app = rel;
        if (info.entryPoint.endsWith('pages.ts')) manifest.pages = rel;
        if (info.entryPoint.endsWith('app.css')) manifest.styles = rel;
      }
      await writeFile(path.join(dist, 'manifest.json'), JSON.stringify(manifest, null, 1));
    });
  },
};

const options = {
  entryPoints: {
    app: path.join(root, 'frontend/src/main.ts'),
    pages: path.join(root, 'frontend/src/pages.ts'),
    styles: path.join(root, 'frontend/styles/app.css'),
  },
  bundle: true,
  format: 'esm',
  target: 'es2022',
  minify: !watch,
  sourcemap: watch ? 'inline' : false,
  outdir: dist,
  entryNames: watch ? '[name]' : '[name]-[hash]',
  assetNames: 'assets/[name]-[hash]',
  loader: { '.woff2': 'file' },
  metafile: true,
  absWorkingDir: root,
  logLevel: 'info',
  plugins: [manifestPlugin],
};

await rm(dist, { recursive: true, force: true });
await mkdir(dist, { recursive: true });
await copyVendor();
if (watch) {
  const ctx = await esbuild.context(options);
  await ctx.watch();
} else {
  await esbuild.build(options);
}
