#!/usr/bin/env node
/** Generate the actual R1 example ZIP through the repository's Studio exporter. */
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { resolve, dirname, join } from 'node:path';
import Module from 'node:module';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const target = process.env.FF_PILOT_ZIP;
assert(target, 'FF_PILOT_ZIP must name a new output ZIP');
// Same TS loader strategy as pattern-atlas-export-build-smoke.mjs.
const loadCompiled = Module.createRequire(import.meta.url);
for (const extension of ['.ts', '.tsx']) {
  Module._extensions[extension] = (module, path) => {
    const result = ts.transpileModule(readFileSync(path, 'utf8'), {
      fileName: path, reportDiagnostics: true,
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true }
    });
    assert.equal((result.diagnostics || []).filter(d => d.category === ts.DiagnosticCategory.Error).length, 0, path);
    module._compile(result.outputText, path);
  };
}
const studio = join(root, 'apps/showcase/src/modules/pattern-atlas/studio');
const { parseStudioFile, serializeStudioDocument } = loadCompiled(join(studio, 'model.ts'));
const { addSystemManagementPages } = loadCompiled(join(studio, 'system-management-template.ts'));
const { projectExportFiles, zipTextFiles } = loadCompiled(join(studio, 'exporter.ts'));
const source = readFileSync(join(root, 'examples/product-r1-pilot/equipment-task.atlas.studio.json'), 'utf8');
const document = addSystemManagementPages(parseStudioFile(source)).document;
assert.equal(document.blueprint.pages.length, 9);
const files = projectExportFiles(document);
const project = files.find(f => f.name === 'atlas.studio.json');
assert(project, 'Missing editable project file');
assert.equal(serializeStudioDocument(parseStudioFile(project.text)), serializeStudioDocument(document));
const pkg = JSON.parse(files.find(f => f.name === 'package.json').text);
assert(!Object.keys(pkg.dependencies || {}).some(dep => dep.startsWith('@foundation/')), 'Workspace dependency leaked');
const manifest = JSON.parse(files.find(f => f.name === 'management/page-permissions.json').text);
assert.deepEqual(manifest.pages.map(p => p.id).sort(), ['pilot-devices', 'pilot-tasks']);
const paths = new Set();
for (const file of files) {
  assert.match(file.name, /^(?!\/)(?!.*\.\.)[\w./-]+$/, 'Unsafe ZIP path');
  assert(!paths.has(file.name), 'Duplicate ZIP path');
  paths.add(file.name);
}
const zip = Buffer.from(await zipTextFiles(files).arrayBuffer());
mkdirSync(dirname(resolve(target)), { recursive: true });
writeFileSync(target, zip, { flag: 'wx' });
console.log(`R1 Studio generated ${files.length} files (${zip.length} bytes)`);
