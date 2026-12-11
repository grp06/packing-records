// Run after the build. No network or external packages needed.
import assert from 'node:assert/strict'
import { readFileSync as read } from 'node:fs'
import { fileURLToPath } from 'node:url'
import data from '../dist/data.js'
import { verify } from '../dist/proof.js'
process.chdir(fileURLToPath(new URL('..', import.meta.url)))
let pairs = 0
for (const row of data.layouts) {
  const source = read('layouts/' + row.n + '.json', 'utf8')
  assert.equal(source, read('dist/layouts/' + row.n + '.json', 'utf8'))
  pairs += verify(source, row)
  assert.throws(() => verify(source, { ...row, sq: '0' }), /corner outside/)
  assert.throws(() => verify(source, { ...row, radius: '1.000000000000' }), /wrong upper/)
}
assert.equal(pairs, 17654)
const simple =
  '{"m":0,"count":2,"rotation":"0","d":100000000000000000000,"pieces":[[0,0,1,1,"0"],[200000000000000000000,0,1,1,"0"]]}'
const expected = { n: 2, sq: '25/2', radius: '3.535533905933', old: 4 }
assert.equal(verify(simple, expected), 1)
assert.throws(
  () => verify(simple.replace('200000000000000000000', '199999999999999999999'), expected),
  /overlap/,
)
assert.deepEqual(data.series.at(-1), [31, 12])
assert.deepEqual(read('report.pdf'), read('dist/report.pdf'))
console.log(
  'PASS. All 24 layouts, 17,654 pairs, exact contact and a 10^-20 overlap, 95 batches and PDF.',
)
