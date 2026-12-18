/* The shared UI transport must never replace a newer query with an older response. */
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const context = vm.createContext({});
vm.runInContext(fs.readFileSync("backend/app/dashboard/static/opportunity-query.js", "utf8"), context);
const Search = vm.runInContext("OpportunitySearch", context);
(async () => {
  const requests = [], rendered = [], errors = [], busy = [];
  const search = new Search((path, query) => new Promise((resolve, reject) => requests.push({path, query, resolve, reject})));
  const first = search.run({text:"old"}, r=>rendered.push(r), e=>errors.push(e), b=>busy.push(b));
  const second = search.run({text:"new"}, r=>rendered.push(r), e=>errors.push(e), b=>busy.push(b));
  assert(requests.every(r=>r.path === "/api/product/opportunities/query"));
  requests[1].resolve({items:["new"]}); await second;
  requests[0].resolve({items:["old"]}); await first;
  assert.deepEqual(rendered, [{items:["new"]}]); assert.deepEqual(busy,[true,true,false]);
  const failed = search.run({}, ()=>assert.fail(), e=>errors.push(e));
  requests[2].reject(Error("Unavailable")); await failed;
  assert.equal(errors.length,1); assert.equal(requests.length,3);
  let calls=0, reloads=0, replaced;
  const recover = new Search(async (path, query) => {
    calls++;
    if(calls===1) { const error=Error("Stale"); error.code="stale_version_reload"; throw error; }
    assert.equal(query.expected_version,4); return {items:["fresh"]};
  });
  await recover.run({expected_version:3},r=>assert.deepEqual(r.items,["fresh"]),()=>assert.fail(),()=>{},async()=>{reloads++;return {version:4,packages:["retained"]};},s=>{replaced=s;});
  assert.equal(calls,2); assert.equal(reloads,1); assert.deepEqual(replaced.packages,["retained"]);
  let staleCalls=0, staleReloads=0, staleErrors=0;
  const stale = new Search(async () => {
    staleCalls++; const error=Error("Still stale"); error.code="stale_version_reload"; throw error;
  });
  await stale.run({expected_version:1},()=>assert.fail(),()=>{staleErrors++;},()=>{},async()=>{staleReloads++;return {version:2};},()=>{});
  assert.equal(staleCalls,2); assert.equal(staleReloads,1); assert.equal(staleErrors,1);
  console.log("Shared query transport: newest response wins; errors visible; stale read refresh bounded to one.");
})().catch(e=>{console.error(e); process.exitCode=1;});
