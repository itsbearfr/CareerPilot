import assert from 'node:assert/strict'
import {listing,fillPractice} from '../../extension/logic.mjs'
assert.throws(()=>listing('https://127.0.0.1/', 'A','B',''))
assert.throws(()=>listing('https://example.invalid/?private=x', 'A','B',''))
assert.equal(JSON.parse(listing('https://example.invalid/','Example','Intern','Test'))[0].title,'Intern')
globalThis.location = new URL('https://example.invalid/')
const field={type:'text'}
globalThis.document={querySelector:()=>field}
assert.equal(fillPractice('Role'),false)
globalThis.location=new URL('http://127.0.0.1:8017/mock/careerpilot')
assert.equal(fillPractice('Role'),true)
assert.equal(field.value,'Role')
