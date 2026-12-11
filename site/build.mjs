// A static edition of the experiment. The repository is the only source of coordinates.
import { readFileSync as read, writeFileSync as save, cpSync, mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'
process.chdir(fileURLToPath(new URL('..', import.meta.url)))
const lines = (path) =>
  read(path, 'utf8')
    .trim()
    .split(/\r?\n/)
    .slice(1)
    .map((s) => s.split(','))
const json = (path) => JSON.parse(read(path, 'utf8'))
mkdirSync('dist', { recursive: true })
for (const f of [
  'index.html',
  'style.css',
  'app.js',
  'proof.js',
  'font.css',
  'cover.png',
  'fonts',
  'icon.svg',
])
  cpSync('site/' + f, 'dist/' + f, { recursive: true })
for (const f of ['report.pdf', 'results.csv', 'layouts', 'example.png'])
  cpSync(f, 'dist/' + f, { recursive: true })
const layouts = lines('results.csv').map(([n, listed, author, radius, rounded, percent, sq]) => {
  const w = json('layouts/' + n + '.json')
  assert.equal(w.pieces.length, +n)
  return {
    n: +n,
    author,
    listed,
    old: parseFloat(listed),
    radius,
    rounded,
    percent,
    sq,
    tiles: w.pieces.map(([x, y, h, k, t]) => {
      const [p, q = 1] = t.split('/')
      return [x / w.d, y / w.d, h, k, 2 * Math.atan(p / q)]
    }),
  }
})
const motion = json('motion/path.json'),
  start = json('motion/vel-40-9-1.json').selected
const paths = start.map(([x, y, h, k, L, H, B, T], i) => {
  const [a, b] = motion.ends[i],
    twice = 2 * motion.inverse_step
  return [x, y, h, k, (L + H) / twice, (B + T) / twice, (L - H) / twice, a / motion.d, b / motion.d]
})
const batches = json('experiment/batches.json')
let shared = 0,
  budget = 0,
  attempts = 0,
  errors = 0,
  openings = 0
const totals = [0, 0],
  series = [[0, 0]]
for (const b of batches) {
  const byKey = new Map(b.rows.map((r) => [r.key, r]))
  attempts += b.rows.length
  errors += b.rows.filter((r) => r.first.status === 'error').length
  openings += b.rows.filter((r) => r.first.status === 'hit').length
  const ranked = b.order.slice().sort((a, c) => byKey.get(c).pairs - byKey.get(a).pairs)
  assert.equal(b.limit, Math.floor(b.order.reduce((s, k) => s + byKey.get(k).first.ns, 0) / 4))
  budget += b.limit
  const wins = new Set()
  for (const [i, name] of ['neighbors', 'current'].entries()) {
    let paid = b.fees[name]
    for (const key of i ? b.order : ranked) {
      if (paid >= b.limit) break
      const r = byKey.get(key)
      paid += r.retry.ns
      if (paid > b.limit) break
      if (r.retry.status === 'hit' && !r.known) {
        totals[i]++
        if (wins.has(key)) shared++
        wins.add(key)
      }
    }
  }
  series.push([...totals])
}
assert.deepEqual(
  [layouts.length, series.length, attempts, openings, errors, ...totals, shared, budget],
  [24, 96, 2250, 132, 5, 31, 12, 10, 223674909000],
)
save('dist/data.js', 'export default ' + JSON.stringify({ layouts, paths, series }) + '\n')
console.log('Built', layouts.length, 'layouts and', batches.length, 'matched batches.')
