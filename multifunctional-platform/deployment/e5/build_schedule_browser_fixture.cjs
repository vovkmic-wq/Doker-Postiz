/* Compile the tracked Postiz component and controller for a read-only Chromium fixture. */
const fs = require('node:fs');
const path = require('node:path');
const out = process.argv[2];
const profile = process.argv[3] || 'recipes';
if (!['recipes','finance'].includes(profile)) throw Error('Unknown fixture profile');
if (!out) throw Error('Supply a new fixture directory.');
fs.mkdirSync(out, {recursive: false});
const project = path.resolve(__dirname, '../../..');
const sources = path.join(project, 'deployment/postiz-max');
const tools = process.env.EDITORIAL_TOOLING || path.join(project, 'data/postiz-editorial-tooling/node_modules');
const ts = require(path.join(tools,'typescript'));
const manifest = require(path.join(sources, 'editorial-manifest.json')).adapter_sources;
function compile(file) {
  const source = fs.readFileSync(path.join(sources,file),'utf8').replace(/\r\n/g,'\n');
  if (require('node:crypto').createHash('sha256').update(source).digest('hex') !== manifest[file]) throw Error('Unexpected source hash');
  const result = ts.transpileModule(source,{fileName:file,reportDiagnostics:true,compilerOptions:{
    target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,experimentalDecorators:true,
  }});
  if (result.diagnostics.some(d => d.category === ts.DiagnosticCategory.Error)) throw Error('TypeScript transpilation failed.');
  return result.outputText;
}
const modules = {
  react:'react/cjs/react.production.js','react/jsx-runtime':'react/cjs/react-jsx-runtime.production.js',
  scheduler:'scheduler/cjs/scheduler.production.js','react-dom':'react-dom/cjs/react-dom.production.js',
  'react-dom/client':'react-dom/cjs/react-dom-client.production.js',
};
const code = Object.entries(modules).map(([name,file]) => [name,fs.readFileSync(path.join(tools,file),'utf8')]);
code.push(['panel',compile('profiles-panel.tsx')]);
const bundle = 'const modules={'+code.map(([name,js]) => JSON.stringify(name)+':function(exports,require,module){\n'+js+'\n}').join(',')+'};\n'+
  'const cache={};function require(n){if(!cache[n]){const m=cache[n]={exports:{}};modules[n](m.exports,require,m)}return cache[n].exports}\n'+
  `require('react-dom/client').createRoot(document.getElementById('root')).render(require('react').createElement(require('panel').ProfileInstancesPanel,{instanceId:'${profile}-template',profile:'${profile}'}));`;
fs.writeFileSync(path.join(out,'panel.js'),bundle);
fs.writeFileSync(path.join(out,'controller.cjs'),compile('editorial.controller.ts'));
