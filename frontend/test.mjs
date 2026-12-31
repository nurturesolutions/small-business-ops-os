import assert from 'node:assert/strict';
import {createParser, Renderer} from '@openuidev/react-lang';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {build} from 'esbuild';
import {unlink} from 'node:fs/promises';
const generated=new URL('./.test-copilot.mjs',import.meta.url);
await build({entryPoints:['copilot.jsx'],format:'esm',outfile:generated.pathname});
const {library,programFor,prompts}=await import(generated.href);
await unlink(generated);
const parser=createParser(library.toJSONSchema(),'Brief');
const sample=[{id:1,demo_patient:'DEMO-001',source:'voice',requested_slot:'2030-01-15 09:00 UTC',status:'pending'}];
for(const [intent] of prompts)for(const cases of [[],sample]){const program=programFor(intent,cases),parsed=parser.parse(program);assert.equal(parsed.root?.typeName,'Brief',JSON.stringify(parsed));assert.equal(parsed.meta.errors.length,0,JSON.stringify(parsed.meta.errors));assert.ok(!program.includes('Mutation('));}
const before=parser.parse(programFor('review',sample));const after=parser.parse(programFor('review',[{...sample[0],status:'approved'}]));assert.equal(before.root.props.items[0].props.value,1);assert.equal(after.root.props.items[0].props.value,0);assert.equal(after.root.props.items[1].props.value,1);
const html=renderToStaticMarkup(createElement(Renderer,{library,response:programFor('review',sample),isStreaming:false}));assert.ok(html.includes('Referral priorities'));assert.ok(html.includes('Open referral board'));
console.log('OpenUI OSS parser and React Renderer validated all 6 synthetic programs and state-dependent approvals');
