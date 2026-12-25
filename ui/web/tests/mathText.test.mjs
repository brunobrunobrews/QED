import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const compile = (mod, file) => mod._compile(ts.transpileModule(readFileSync(file, 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true},
}).outputText, file);
require.extensions['.tsx'] = compile;
const { MathText } = require('../src/lib/components/MathText.tsx');
const { createElement } = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const html = (text) => renderToStaticMarkup(createElement(MathText, {text}));

test('links open on the web, files keep their label, and brackets in prose stay', () => {
  assert.match(html('see [arXiv](https://arxiv.org/abs/1)'), /<a href="https:\/\/arxiv.org\/abs\/1" target="_blank" rel="noreferrer">arXiv<\/a>/);
  assert.match(html('a [certificate](tmp/kempe_32.md)'), /<span title="tmp\/kempe_32.md">certificate<\/span>/);
  assert.match(html('f on [0,1](closed)'), /\[0,1\]\(closed\)/);
});

test('a link cannot carry markup or a script', () => {
  assert.doesNotMatch(html('[x](javascript:alert(1))'), /<a /);
  assert.doesNotMatch(html('[<img src=x>](https://a.b/"onclick="x)'), /<img|" ?onclick="/);
});
