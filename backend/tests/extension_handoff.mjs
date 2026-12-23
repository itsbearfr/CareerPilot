import assert from 'node:assert/strict'
import { listing, transfers, fillPractice } from '../../extension/logic.mjs'

const item=JSON.parse(listing('https://board.invalid/x','Campus','Intern','SQL'))[0]
const origin={origin:'http://127.0.0.1:8022',url:'http://127.0.0.1:8022/v2/#/companies',frameId:0}
let now=0
const vault=transfers(()=>now)
const key=vault.offer(item)
assert.equal(vault.claim(key,{...origin,frameId:1}),null)
assert.equal(vault.claim(key,{...origin,origin:'http://localhost:8022'}),null)
assert.equal(vault.claim(key,{...origin,url:origin.url.replace('/v2/','/operator/')}),null)
assert.equal(vault.claim(key,{...origin,url:'http://127.0.0.1:8022/v2/?q=private'}),null)
assert.equal(vault.claim('bad',origin),null)
assert.deepEqual(vault.claim(key,origin),item)
assert.equal(vault.claim(key,origin),null)
const second=vault.offer(item)
vault.revoke()
assert.equal(vault.claim(second,origin),null)
const third=vault.offer(item)
now=120001
assert.equal(vault.claim(third,origin),null)
assert.throws(()=>vault.offer({...item,route:'invited_email'}))
assert.throws(()=>vault.offer({...item,application_url:'http://localhost:8022/capture'}))
globalThis.location=new URL('http://127.0.0.1:8017/mock/careerpilot')
let submits=0
const field={type:'text'}
globalThis.document={querySelector:()=>field,submit:()=>submits++}
assert.equal(fillPractice('Backend'),true)
assert.equal(field.value,'Backend')
assert.equal(submits,0)
console.log('Single use, exact origin, expiry, revoke, route denial and practice control passed.')
