// Coordinates stay integers. Each oriented unit square has a center and two
// perpendicular half-edges, all expressed over one positive denominator.
const abs = (x) => (x < 0n ? -x : x)
function need(test, why) {
  if (!test) throw new Error(why)
}
function squares([X, Y, H, K, t], d) {
  const x = BigInt(X),
    y = BigInt(Y),
    h = BigInt(H),
    k = BigInt(K)
  need(abs(h) === 1n && abs(k) === 1n, 'invalid arm')
  const [p, q = 1n] = t.split('/').map(BigInt)
  need(q > 0n, 'invalid angle')
  const c = q * q - p * p,
    s = 2n * p * q,
    f = q * q + p * p
  const u = [d * c, d * s],
    v = [-d * s, d * c]
  return [
    [0n, 0n],
    [h, 0n],
    [0n, k],
  ].map(([a, b]) => ({
    x: 2n * (f * x + a * u[0] + b * v[0]),
    y: 2n * (f * y + a * u[1] + b * v[1]),
    den: 2n * d * f,
    u,
    v,
  }))
}
function separated(a, b) {
  const dx = b.den * a.x - a.den * b.x,
    dy = b.den * a.y - a.den * b.y
  if (dx * dx + dy * dy >= 2n * (a.den * b.den) ** 2n) return true
  // Separation on either square's edge normals suffices. Equality is contact.
  for (const [x, y] of [a.u, a.v, b.u, b.v]) {
    const half = (s) => abs(x * s.u[0] + y * s.u[1]) + abs(x * s.v[0] + y * s.v[1])
    if (abs(dx * x + dy * y) >= b.den * half(a) + a.den * half(b)) return true
  }
  return false
}
export function verify(text, { n, sq, radius, old }) {
  // Quote large integer tokens before JSON.parse can convert them to doubles.
  const layout = JSON.parse(text.replace(/(-?\d{16,})(?=\s*[,}])/g, '"$1"'))
  const d = BigInt(layout.d),
    tiles = layout.pieces
  need(
    layout.m === 0 && layout.rotation === '0' && d > 0n && n === layout.count && n === tiles.length,
    'invalid layout',
  )
  const parts = tiles.map((tile) => squares(tile, d))
  const [num, den = 1n] = sq.split('/').map(BigInt)
  let touched = false,
    count = 0
  for (const [i, group] of parts.entries()) {
    for (let j = 0; j < i; j++) {
      count++
      for (const a of group) for (const b of parts[j]) need(separated(a, b), 'overlap')
    }
    for (const a of group)
      for (const i of [-1n, 1n])
        for (const j of [-1n, 1n]) {
          const x = a.x + i * a.u[0] + j * a.v[0],
            y = a.y + i * a.u[1] + j * a.v[1]
          const gap = num * a.den * a.den - den * (x * x + y * y)
          need(gap >= 0n, 'corner outside circle')
          if (gap === 0n) touched = true
        }
  }
  need(touched, 'wrong squared radius')
  const upper = BigInt(radius.replace('.', '')),
    scale = 10n ** 12n
  need(
    upper ** 2n * den >= num * scale ** 2n && (upper - 1n) ** 2n * den < num * scale ** 2n,
    'wrong upper bound',
  )
  need(upper < BigInt(old.toFixed(5).replace('.', '')) * 10n ** 7n, 'table comparison failed')
  return count
}
if (typeof self !== 'undefined')
  self.onmessage = async ({ data }) => {
    let pairs = 0,
      count = 0
    try {
      need(data.length === 24 && new Set(data.map((r) => r.n)).size === 24, 'incomplete results')
      const texts = await Promise.all(
        data.map(async (r) => {
          const response = await fetch('layouts/' + r.n + '.json')
          need(response.ok, 'missing coordinates')
          return response.text()
        }),
      )
      for (const [i, r] of data.entries()) {
        pairs += verify(texts[i], r)
        self.postMessage({ count: ++count, pairs })
      }
      need(pairs === 17654, 'unexpected pair count')
      self.postMessage({ done: true, pairs })
    } catch (e) {
      self.postMessage({ error: 'Check failed after ' + count + ' layouts. ' + e.message })
    }
  }
