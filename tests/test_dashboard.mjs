// Dependency-free tests for the exact local-only preview logic embedded in the page.
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
const html=readFileSync(new URL('../app/dashboard.html',import.meta.url),'utf8');
const preview=html.match(/<script id="preview-logic">([\s\S]*?)<\/script>/)[1];
const ui=html.match(/<script id="workspace-ui">([\s\S]*?)<\/script>/)[1];
// Compile UI without executing browser DOM, and evaluate only the preview's pure functions.
new Function(ui);
runInNewContext(preview+`
const state=seedPreview();
assert.equal(state.cases.length,4);
assert.equal(patientGroups(state.cases).size,4);
assert.ok(describeSlot(state.cases,slots[0]).reserved);
assert.throws(()=>decidePreviewReferral(state,103,'rejectedx'),/Invalid/);
const fields={source:'email',demo_patient:'DEMO-001',requested_slot:slots[0]};
const newCase=createPreviewReferral(state,fields,'test-event','2030-01-14T15:00:00Z');
assert.equal(state.cases.length,5);
assert.equal(patientGroups(state.cases).get('DEMO-001').length,2);
assert.equal(createPreviewReferral(state,fields,'test-event').id,newCase.id);
assert.equal(state.cases.length,5);
assert.throws(()=>createPreviewReferral(state,{...fields,demo_patient:'real-name'},'test-event-2'),/synthetic/);
assert.throws(()=>decidePreviewReferral(state,newCase.id,'approved'),/already reserved/);
assert.equal(newCase.status,'pending');
const length=state.audit.length;
decidePreviewReferral(state,103,'approved');assert.equal(state.audit.length,length+2);
decidePreviewReferral(state,103,'approved');assert.equal(state.audit.length,length+2);
assert.throws(()=>decidePreviewReferral(state,104,'approved'),/already reserved/);
assert.equal(seedPreview().cases.length,4);
`,{assert});
console.log('Dashboard preview logic and UI syntax passed');
