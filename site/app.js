import data from './data.js'
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)]
const NS = 'http://www.w3.org/2000/svg'
const colors = [
  '#ff733d',
  '#f5552b',
  '#ffb16c',
  '#f98b4a',
  '#ffcc8f',
  '#ee4924',
  '#ff9659',
  '#ff7643',
]
const ink = '#27231e',
  red = '#db491f',
  paper = '#fbfaf6',
  pi = Math.PI
const clamp = (v, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v))
const reduced = matchMedia('(prefers-reduced-motion: reduce)')
const shape = 'M-.5 -.5H1.5V.5H.5V1.5H-.5Z'
const vertices = [
  [-0.5, -0.5],
  [1.5, -0.5],
  [1.5, 0.5],
  [0.5, 0.5],
  [0.5, 1.5],
  [-0.5, 1.5],
]
const rotate = (x, y, t) => [x * Math.cos(t) - y * Math.sin(t), x * Math.sin(t) + y * Math.cos(t)]
const corners = ([x, y, h, k, t]) =>
  vertices.map(([a, b]) => {
    let [u, v] = rotate(a * h, b * k, t)
    return [x + u, y + v]
  })
const matrix = ([x, y, h, k, t], s, away = 1) =>
  'translate(' +
  s * x * away +
  ' ' +
  -s * y * away +
  ') rotate(' +
  (-t * 180) / pi +
  ') scale(' +
  s * h +
  ' ' +
  -s * k +
  ')'
const style = 'stroke="' + ink + '" vector-effect="non-scaling-stroke" stroke-linejoin="round"'
const piece = (tr, fill, sw = 1.55) =>
  '<path transform="' +
  tr +
  '" d="' +
  shape +
  '" fill="' +
  fill +
  '" ' +
  style +
  ' stroke-width="' +
  sw +
  '"/>'
const controlIcon = (id) => '<svg class="icon" aria-hidden="true"><use href="#' + id + '"/></svg>'
const drawText = (x, y, t, options = '') =>
  '<text x="' +
  x +
  '" y="' +
  y +
  '" font-family="Plex,monospace" fill="' +
  ink +
  '" font-size="13" ' +
  options +
  '>' +
  t +
  '</text>'
const ring = (x, y, r, opts = '') =>
  '<circle cx="' + x + '" cy="' + y + '" r="' + r + '" ' + opts + '/>'
const line = (x1, y1, x2, y2, opts = '') =>
  '<path d="M' + x1 + ' ' + y1 + 'L' + x2 + ' ' + y2 + '" stroke="' + ink + '" ' + opts + '/>'
const hair = 'fill="none" stroke="' + ink + '" stroke-width="1.7"'
function activate(buttons, current) {
  buttons.forEach((b, i) => b.setAttribute('aria-pressed', i === current))
}
function player(id, draw, ms, { loopBack = false } = {}) {
  const root = $('#' + id),
    play = root.querySelector('button'),
    slider = root.querySelector('input')
  const end = +slider.max,
    label = play.ariaLabel || play.getAttribute('aria-label')
  let request = 0,
    value = +slider.value / end,
    direction = 1
  const stop = () => {
    cancelAnimationFrame(request)
    request = 0
    play.innerHTML = controlIcon(value === 1 && !loopBack ? 'restart' : 'triangle')
    play.setAttribute(
      'aria-label',
      value === 1
        ? loopBack
          ? id === 'unpack'
            ? 'Pack the tiles'
            : 'Join the parts'
          : 'Replay animation'
        : label,
    )
    play.title = play.getAttribute('aria-label')
  }
  function set(next) {
    value = clamp(next)
    slider.value = Math.round(value * end)
    slider.style.setProperty('--pos', 100 * value + '%')
    draw(value)
  }
  function to(next, duration) {
    stop()
    if (reduced.matches || next === value || duration === 0) {
      set(next)
      stop()
      return
    }
    const start = performance.now(),
      from = value
    play.innerHTML = controlIcon('stop')
    play.setAttribute('aria-label', 'Pause')
    play.title = 'Pause'
    const tick = (now) => {
      const p = clamp((now - start) / duration)
      set(from + (next - from) * (p * p * (3 - 2 * p)))
      if (p < 1) request = requestAnimationFrame(tick)
      else stop()
    }
    request = requestAnimationFrame(tick)
  }
  play.onclick = () => {
    if (request) {
      stop()
      return
    }
    if (value === 1) {
      if (loopBack) direction = -1
      else set(0)
    }
    if (value === 0) direction = 1
    const target = direction === 1 ? 1 : 0
    to(target, Math.max(240, ms * Math.abs(target - value)))
  }
  slider.oninput = () => {
    set(+slider.value / end)
    direction = 1
    stop()
  }
  set(value)
  stop()
  return to
}
const menu = $('#hamburger'),
  nav = $('#nav')
function closeMenu() {
  nav.classList.remove('open')
  menu.setAttribute('aria-expanded', 'false')
}
menu.onclick = () => menu.setAttribute('aria-expanded', nav.classList.toggle('open'))
document.addEventListener('click', (e) => {
  if (!menu.contains(e.target)) closeMenu()
})
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && nav.classList.contains('open')) {
    closeMenu()
    menu.focus()
  }
})

// Choose contrasting tones for tiles whose centers are close.
function palette(tiles) {
  const fills = []
  for (const [i, [x, y, h, k, t]] of tiles.entries()) {
    const [u, v] = rotate(h / 3, k / 3, t),
      near = []
    for (let j = 0; j < i; j++) {
      const [a, b, p, q, r] = tiles[j],
        [c, d] = rotate(p / 3, q / 3, r)
      if (Math.hypot(a + c - x - u, b + d - y - v) < 2.61) near.push(fills[j])
    }
    const picks = colors.filter((f) => !near.includes(f))
    fills.push(
      (picks.length ? picks : colors)[
        Math.floor((Math.sin(i * 2.44 + 1) + 1) * 0.499 * (picks.length || colors.length))
      ],
    )
  }
  return fills
}
// A small repeating screen-print texture, independent of any coordinates.
function grain() {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 136
  const ctx = canvas.getContext('2d'),
    img = ctx.createImageData(136, 136)
  let seed = 4567
  for (let i = 0; i < img.data.length; i += 4) {
    seed = (seed * 16807) % 2147483647
    img.data[i] = img.data[i + 1] = img.data[i + 2] = seed % 2 ? 255 : 15
    img.data[i + 3] = seed % 35
  }
  ctx.putImageData(img, 0, 0)
  return canvas.toDataURL()
}
const grainURL = grain()
function hero() {
  const row = data.layouts.find((r) => r.n === 46),
    art = $('#heroArt'),
    r = 245
  const fills = palette(row.tiles)
  art.innerHTML =
    '<defs><pattern id="grain" patternUnits="userSpaceOnUse" width="90" height="90"><image href="' +
    grainURL +
    '" width="90" height="90"/></pattern></defs>' +
    '<g id="ticks">' +
    [0, 90, 180, 270]
      .map(
        (a) =>
          '<g transform="rotate(' + a + ')">' + line(r + 6, 0, r + 17, 0, 'opacity=".65"') + '</g>',
      )
      .join('') +
    '</g>' +
    '<g id="dish"><circle r="' +
    r +
    '" fill="' +
    paper +
    '"/>' +
    row.tiles.map((t, i) => piece(matrix(t, r / row.radius), fills[i], 1.65)).join('') +
    ring(0, 0, r, 'fill="url(#grain)" pointer-events="none"') +
    ring(0, 0, r, hair + ' vector-effect="non-scaling-stroke"') +
    '</g>' +
    '<g id="radius-note">' +
    ring(160, -185.54, 3.2, 'fill="' + ink + '"') +
    '<path d="M160 -185.54L198 -234H289" stroke="' +
    ink +
    '" fill="none" stroke-width="1.1"/>' +
    drawText(288, -243, 'r = ' + row.rounded, 'text-anchor="end" style="font-size:15px"') +
    '</g>'
  const paths = $$('#dish path')
  const unpack = player(
    'unpack',
    (p) => {
      const scale = 1 / (1 + 1.25 * p)
      $('#dish circle').style.opacity = Math.max(0, 1 - p * 3)
      paths.forEach((a, i) =>
        a.setAttribute('transform', matrix(row.tiles[i], (r / row.radius) * scale, 1 / scale)),
      )
      $('#radius-note').style.opacity = $('#ticks').style.opacity = Math.max(0, 1 - p * 5)
      $('#dish circle:nth-last-child(2)').style.opacity = Math.max(0, 1 - 4 * p)
      $('#dish circle:last-child').style.opacity = Math.max(0, 1 - p * 3)
    },
    1800,
    { loopBack: true },
  )
  if (!reduced.matches && !location.hash && scrollY === 0) {
    unpack(0.27, 0)
    unpack(0, 1250)
  }
}
hero()

function puzzle() {
  const art = $('#game'),
    unit = 47,
    limit = Math.sqrt(8.5)
  const target = [
    [-2, -1, 1, 1],
    [-1, 1, -1, -1],
    [0, -2, -1, 1],
    [0, 2, -1, -1],
    [1, 0, -1, -1],
    [1, 1, 1, 1],
  ]
  const base = target.map((t) => [...t])
  base[0] = [-4, -2, 1, 1]
  base[5] = [4, 2, -1, -1]
  let tiles,
    selected = 5,
    drag = null,
    revealed = false
  const cells = ([x, y, h, k]) => [
    [x, y],
    [x + h, y],
    [x, y + k],
  ]
  let grid = ''
  for (let x = -4.5; x <= 4.5; x++)
    for (let y = -3.5; y <= 3.5; y++) grid += ring(x * unit, y * unit, 1.55, 'fill="#c9c4b9"')
  art.innerHTML =
    ring(0, 0, limit * unit, 'fill="#f4f1e8" stroke="' + ink + '" stroke-width="1.8"') +
    grid +
    [1, 3, 4, 2, 0, 5]
      .map(
        (c, i) =>
          '<g role="button" aria-label="Tile ' +
          (i + 1) +
          '" tabindex="0" class="piece" data-i="' +
          i +
          '">' +
          piece('', colors[c], 1.75) +
          '<circle r="4.6" fill="#34271f" class="pivot" stroke="' +
          paper +
          '" stroke-width="1.4"/></g>',
      )
      .join('')
  const pieces = $$('#game .piece')
  function paint() {
    const spots = tiles.map(cells),
      taken = new Map()
    for (const group of spots)
      for (const c of group) taken.set(String(c), (taken.get(String(c)) || 0) + 1)
    let score = 0,
      collision = false
    pieces.forEach((g, i) => {
      const [x, y, h, k] = tiles[i]
      const overlaps = spots[i].some((c) => taken.get(String(c)) > 1)
      const fits = spots[i].every(
        ([a, b]) => (Math.abs(a) + 0.5) ** 2 + (Math.abs(b) + 0.5) ** 2 <= 8.5,
      )
      if (overlaps) collision = true
      if (fits && !overlaps) score++
      g.setAttribute('transform', 'translate(' + unit * x + ',' + -unit * y + ')')
      const path = g.querySelector('path')
      path.setAttribute('transform', 'scale(' + unit * h + ',' + -unit * k + ')')
      path.setAttribute('stroke', overlaps ? '#a21f10' : ink)
      path.setAttribute('stroke-width', overlaps ? 3.3 : 1.7)
      g.style.opacity = overlaps ? 0.69 : 1
      g.querySelector('.pivot').style.opacity = i === selected ? 1 : 0
      g.setAttribute(
        'aria-label',
        'Tile ' + (i + 1) + (overlaps ? ', overlapping' : fits ? ', inside' : ', outside'),
      )
      g.setAttribute('aria-pressed', i === selected)
    })
    $('#count').textContent = collision
      ? 'Tiles overlap'
      : score === 6
        ? revealed
          ? 'One possible solution'
          : 'You got all six inside!'
        : score + ' of 6 inside'
    $('#count').className = collision ? 'error' : score === 6 ? 'good' : ''
  }
  function constrain(t) {
    t[0] = clamp(t[0], -4 + (t[2] < 0 ? 1 : 0), 4 - (t[2] > 0 ? 1 : 0))
    t[1] = clamp(t[1], -3 + (t[3] < 0 ? 1 : 0), 3 - (t[3] > 0 ? 1 : 0))
  }
  function turn() {
    const t = tiles[selected]
    ;[t[2], t[3]] = [t[3], -t[2]]
    constrain(t)
    revealed = false
    paint()
  }
  const local = (e) =>
    new DOMPoint(e.clientX, e.clientY).matrixTransform(art.getScreenCTM().inverse())
  for (const [i, g] of pieces.entries()) {
    g.addEventListener('pointerdown', (e) => {
      if (drag || e.button !== 0) return
      selected = i
      const p = local(e)
      drag = { id: e.pointerId, p, x: tiles[i][0], y: tiles[i][1], moved: false }
      g.setPointerCapture(e.pointerId)
      paint()
    })
    g.onpointermove = (e) => {
      if (e.pointerId !== drag?.id || selected !== i) return
      const p = local(e),
        dx = p.x - drag.p.x,
        dy = p.y - drag.p.y
      if (Math.hypot(dx, dy) > 6) drag.moved = true
      if (!drag.moved) return
      tiles[i][0] = drag.x + Math.round(dx / unit)
      tiles[i][1] = drag.y - Math.round(dy / unit)
      constrain(tiles[i])
      revealed = false
      paint()
    }
    g.onpointerup = (e) => {
      if (e.pointerId === drag?.id) {
        if (!drag.moved) turn()
        drag = null
      }
    }
    g.onlostpointercapture = g.onpointercancel = () => {
      drag = null
    }
    g.onfocus = () => {
      selected = i
      paint()
    }
    g.onkeydown = (e) => {
      const off = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowDown: [0, -1], ArrowUp: [0, 1] }[
        e.key
      ]
      if (!off && ![' ', 'Enter'].includes(e.key)) return
      e.preventDefault()
      selected = i
      revealed = false
      if (!off) {
        turn()
        return
      }
      tiles[i][0] += off[0]
      tiles[i][1] += off[1]
      constrain(tiles[i])
      paint()
    }
  }
  $('#rotate').onclick = turn
  function set(list, solution) {
    tiles = list.map((t) => t.slice())
    drag = null
    selected = 5
    revealed = solution
    paint()
  }
  $('#solve').onclick = () => set(target, true)
  $('#reset').onclick = () => set(base, false)
  set(base, false)
}
puzzle()

// Two exact covers of a 3 by 2 rectangle. The six cells stay put as the seams change.
function groups() {
  const art = $('#groupArt'),
    btns = $$('.steps button')
  const covers = [
    [
      [0, 0],
      [1, 0],
      [0, 1],
    ],
    [
      [2, 1],
      [1, 1],
      [2, 0],
    ],
    [
      [0, 1],
      [0, 0],
      [1, 1],
    ],
    [
      [2, 0],
      [2, 1],
      [1, 0],
    ],
  ]
  const u = 78
  const to = player(
    'regroup',
    (p) => {
      const split = clamp(p * 3),
        join = clamp(p * 3 - 1),
        move = clamp(p * 3 - 2)
      const apart = Math.sin((pi * (split + join)) / 2)
      const second = p >= 1 / 3,
        space = apart * 12
      const fills = ['#ff7845', '#ffca8d']
      let html = ''
      for (let j = 0; j < 2; j++) {
        const side = j * 2 - 1,
          x0 = side * move * 30,
          y0 = -side * move * 39
        const cells = covers[(second ? 2 : 0) + j]
        const [a, b] = cells[0]
        const pose =
          'translate(' +
          ((a - 1) * u + x0) +
          ' ' +
          ((b - 0.5) * u + y0) +
          ') scale(' +
          u * -side +
          ' ' +
          u * (b ? -1 : 1) +
          ')'
        html += '<g opacity="' + (1 - clamp(apart * 6)) + '">' + piece(pose, fills[j], 2) + '</g>'
        html += '<g opacity="' + clamp(apart * 6) + '">'
        for (const [x, y] of cells)
          html +=
            '<rect x="' +
            ((x - 1) * (u + space) - u / 2 + x0) +
            '" y="' +
            ((y - 0.5) * (u + space) - u / 2 + y0) +
            '" width="' +
            u +
            '" height="' +
            u +
            '" fill="' +
            fills[j] +
            '" stroke="' +
            ink +
            '" stroke-width="1.8"/><rect x="' +
            ((x - 1) * (u + space) - u / 2 + x0) +
            '" y="' +
            ((y - 0.5) * (u + space) - u / 2 + y0) +
            '" width="' +
            u +
            '" height="' +
            u +
            '" fill="#fbe5bf" opacity="' +
            apart +
            '"/>'
        html += '</g>'
      }
      art.innerHTML = html
      activate(btns, Math.round(p * 3))
    },
    4700,
  )
  btns.forEach((b, i) => (b.onclick = () => to(i / 3, 500)))
}
groups()

function verifiedMotion() {
  const art = $('#motionArt'),
    center = [177, 191],
    r0 = Math.sqrt(44.5),
    scale = 157 / r0
  const path = (p) =>
    data.paths.map(([x, y, h, k, vx, vy, w, ex, ey]) => [
      x + p * vx + p * p * (ex - x - vx),
      y + p * vy + p * p * (ey - y - vy),
      h,
      k,
      2 * Math.atan(p * w),
    ])
  const initial = path(0)
  const marks = initial.flatMap((tile, i) =>
    corners(tile).flatMap(([x, y], j) =>
      Math.abs(Math.hypot(x, y) - r0) < 1e-8 ? [{ i, j, x, y, angle: Math.atan2(y, x) }] : [],
    ),
  )
  marks.sort(
    (a, b) => ((pi / 2 - a.angle + 2 * pi) % (2 * pi)) - ((pi / 2 - b.angle + 2 * pi) % (2 * pi)),
  )
  if (marks.length !== 8) throw new Error('Expected eight corners on the starting rim')
  const fills = palette(initial)
  let selected = 0,
    u = 0
  function render(p) {
    u = p
    const tiles = path(p),
      active = marks[selected],
      cx = 449,
      cy = 179,
      zoom = 65000
    const points = tiles.map(corners)
    const r = Math.max(...points.flat().map(([x, y]) => Math.hypot(x, y)))
    const [x, y] = points[active.i][active.j],
      angle = Math.atan2(y, x),
      gap = r0 - Math.hypot(x, y)
    // Turn the chosen radius vertical and follow its direction, preserving physical scale.
    const lens = points[active.i]
      .map(([a, b]) => {
        const [xx, yy] = rotate(a, b, pi / 2 - angle)
        return cx + zoom * xx + ',' + (cy + zoom * (r0 - yy))
      })
      .join(' ')
    const mx = center[0] + scale * active.x,
      my = center[1] - scale * active.y
    const originalArc = Array.from({ length: 43 }, (_, i) => {
      const dx = (i - 21) * 5
      return cx + dx + ',' + (cy + zoom * (r0 - Math.sqrt(r0 * r0 - (dx / zoom) ** 2)))
    }).join(' ')
    art.innerHTML =
      '<defs><clipPath id="focus">' +
      ring(cx, cy, 91) +
      '</clipPath></defs>' +
      '<g transform="translate(' +
      center +
      ')">' +
      ring(0, 0, r0 * scale, hair) +
      tiles.map((t, i) => piece(matrix(t, scale), active.i === i ? red : '#eedbbc', 1.1)).join('') +
      marks
        .map((m, i) =>
          ring(
            m.x * scale,
            -m.y * scale,
            i === selected ? 6.6 : 5,
            'stroke="' + paper + '" stroke-width="1.8" fill="' + (i === selected ? ink : red) + '"',
          ),
        )
        .join('') +
      '</g>' +
      line(mx, my, cx, cy, 'stroke-dasharray="4 4" opacity=".65"') +
      ring(cx, cy, 91, 'fill="' + paper + '"') +
      '<g clip-path="url(#focus)"><polyline points="' +
      originalArc +
      '" fill="none" stroke="' +
      ink +
      '" stroke-width="1.6"/>' +
      '<polygon points="' +
      lens +
      '" fill="#f87545" stroke="' +
      ink +
      '" stroke-width="1.6"/>' +
      ring(cx, cy + zoom * gap, 3.8, 'fill="' + ink + '"') +
      drawText(cx, cy - 14, 'Original rim', 'text-anchor="middle"') +
      '</g>' +
      ring(cx, cy, 91, hair) +
      drawText(cx, 58, 'CORNER ' + (selected + 1), 'text-anchor="middle"') +
      drawText(cx, 301, 'Distance inward', 'text-anchor="middle"') +
      drawText(cx, 325, Math.max(0, gap).toFixed(8), 'style="font-size:18px" text-anchor="middle"') +
      drawText(cx, 349, '≈ 2,760× zoom', 'text-anchor="middle"')
    $('#motionRadius').textContent = r.toFixed(10)
    $('#cornerLabel').textContent = selected + 1
  }
  player('move', render, 4200)
  $('#nextCorner').onclick = () => {
    selected = (selected + 1) % 8
    render(u)
  }
  art.onclick = (e) => {
    const { x, y } = new DOMPoint(e.clientX, e.clientY).matrixTransform(art.getScreenCTM().inverse())
    const hit = marks.findIndex(
      (m) => Math.hypot(x - center[0] - scale * m.x, y - center[1] + scale * m.y) < 19,
    )
    if (hit >= 0) {
      selected = hit
      render(u)
    }
  }
}
verifiedMotion()

function explorer() {
  const links = $('.sizes'),
    buttons = $$('.switch button'),
    art = $('#resultArt')
  links.innerHTML = data.layouts
    .map((r) => '<button aria-label="' + r.n + ' tiles">' + r.n + '</button>')
    .join('')
  let row,
    space = false
  const pct = (v) =>
    v
      .toFixed(v < 0.1 ? 4 : 3)
      .replace(/0+$/, '')
      .replace(/\.$/, '') + '%'
  const show = () => {
    const before = pi * row.old ** 2 - 3 * row.n,
      after = pi * Number(row.radius) ** 2 - 3 * row.n
    const change = 1 - after / before
    const scale = 246 / row.old,
      fills = palette(row.tiles)
    const radius = Number(row.radius) * scale
    const polys = row.tiles
      .map((t, i) => piece(matrix(t, scale), space ? '#f8f6ef' : fills[i], space ? 0.45 : 1.5))
      .join('')
    art.innerHTML =
      ring(0, 0, radius, 'fill="' + (space ? '#ef5c28' : '#fffef9') + '"') +
      polys +
      ring(0, 0, radius, hair) +
      ring(
        0,
        0,
        246,
        'fill="none" stroke="' + ink + '" stroke-width="1" stroke-dasharray="4 4" opacity=".7"',
      )
    art.setAttribute(
      'aria-label',
      row.n + ' Ls at radius ' + row.rounded + (space ? ', unused area in orange' : ''),
    )
    activate(buttons, +space)
    activate([...links.children], data.layouts.indexOf(row))
    $('#before').textContent = row.listed
    $('#after').textContent = row.rounded
    $('#author').textContent = row.author
    const labels = $$('#area output')
    labels[0].textContent = before.toFixed(3) + ' u²'
    labels[1].textContent = after.toFixed(3) + ' u²'
    const bar = $('#area>div:last-child i')
    bar.style.width = (100 * after) / before + '%'
    if (!reduced.matches)
      bar.animate([{ width: '100%' }, { width: bar.style.width }], {
        duration: 800,
        easing: 'ease-out',
      })
    $('#gain').innerHTML =
      'The radius drops by <strong>' +
      pct(+row.percent) +
      '</strong>. That removes <strong>' +
      (change * 100).toFixed(change < 0.001 ? 3 : 2) +
      '%' +
      '</strong> of the empty space' +
      (space ? ', shown in orange.' : '.')
    $('#calculation').textContent =
      'The tiles cover ' +
      3 * row.n +
      ' square units. Subtract that from the circle’s area (π × radius²). The unused area falls from ' +
      before.toFixed(4) +
      ' to ' +
      after.toFixed(4) +
      ' square units. The difference equals the area of ' +
      (before - after).toFixed(3) +
      ' unit squares.'
    $('#precision').textContent =
      'Radius rounded up to 12 places: ' +
      row.radius +
      '. The percentages use this value and the published digits. The dashed outer rim marks the published radius.'
    $('#coords').href = 'layouts/' + row.n + '.json'
    $('#share span').textContent = 'Copy link'
  }
  function load() {
    const target = data.layouts.find((r) => location.hash === '#layout-' + r.n)
    row = target || data.layouts.find((r) => r.n === 46)
    show()
    if (target) requestAnimationFrame(() => $('#results').scrollIntoView({ behavior: 'instant' }))
  }
  load()
  window.addEventListener('hashchange', () => {
    if (location.hash.startsWith('#layout-')) load()
  })
  links.querySelectorAll('button').forEach(
    (b, i) =>
      (b.onclick = () => {
        row = data.layouts[i]
        history.replaceState(null, '', '#layout-' + row.n)
        show()
      }),
  )
  buttons.forEach(
    (b, i) =>
      (b.onclick = () => {
        space = !!i
        show()
      }),
  )
  let timeout
  $('#share').onclick = async () => {
    const url = new URL('#layout-' + row.n, location.href).href
    try {
      await navigator.clipboard.writeText(url)
      $('#share span').textContent = 'Copied'
      clearTimeout(timeout)
      timeout = setTimeout(() => ($('#share span').textContent = 'Copy link'), 1700)
    } catch {
      history.replaceState(null, '', url)
      $('#share span').textContent = 'Link in address bar'
    }
  }
}
explorer()

function chart() {
  const series = data.series,
    art = $('#chartArt'),
    step = 448 / 95
  player(
    'race',
    (p) => {
      const b = Math.round(p * 95),
        x = (i) => 30 + step * i,
        y = (v) => 278 - 7.65 * v
      let s = ''
      for (let v = 0; v <= 30; v += 10)
        s +=
          line(x(0), y(v), x(95), y(v), 'opacity=".2"') +
          drawText(18, y(v) + 4, v, 'text-anchor="end"')
      for (const n of [0, 25, 50, 75, 95]) s += drawText(x(n), 305, n, 'text-anchor="middle"')
      if (b !== 95) s += line(x(b), 12, x(b), 278, 'opacity=".3" stroke-dasharray="3 3"')
      for (let i = 0; i < 2; i++) {
        let d = 'M30 278'
        for (let j = 1; j <= b; j++) d += 'H' + x(j) + 'V' + y(series[j][i])
        const val = series[b][i],
          color = i ? ink : red
        const shift = series[b][0] - series[b][1] < 3 ? (i ? 11 : -9) : 0
        s +=
          '<path d="' +
          d +
          '" fill="none" stroke="' +
          color +
          '" stroke-linejoin="round" stroke-width="3.6" ' +
          (i ? 'stroke-dasharray="7 5"' : '') +
          '/>' +
          ring(x(b), y(val), 4.25, 'fill="' + color + '"') +
          drawText(x(b) + 10, y(val) + 6 + shift, val, 'style="fill:' + color + ';font-size:18px"')
      }
      art.innerHTML = s
      $('#batchNo').textContent = 'Batch ' + b + ' / 95'
      $('#race input').setAttribute(
        'aria-valuetext',
        'Batch ' + b + ', moving neighbors ' + series[b][0] + ', original order ' + series[b][1],
      )
    },
    6450,
  )
}
chart()

function proof() {
  const square = (x, y, w = 56, h = 56, c = '#fb8b51') =>
    '<rect x="' +
    x +
    '" y="' +
    y +
    '" width="' +
    w +
    '" height="' +
    h +
    '" fill="' +
    c +
    '" stroke="#232521" stroke-width="2.5"/>'
  player(
    'separate',
    (p) => {
      const a = 21 * p
      $('#proofArt').innerHTML =
        square(47 - a, 23 - a) +
        square(47 - a, 79) +
        square(103, 79) +
        square(302 - 1.85 * a, 23 - a, 56, 112, '#ffcb82') +
        square(302 + 1.35 * a, 79 + a, 112, 56, '#ff8252') +
        (3.2 * a < 56 ? square(302 + 1.35 * a, 79 + a, 56 - 3.2 * a, 56 - 2 * a, '#f95d29') : '') +
        drawText(
          230,
          86,
          p < 0.01 ? '=' : '',
          'text-anchor="middle" style="font:32px News;fill:#f5edda"',
        ) +
        drawText(102, 169, '3 squares', 'text-anchor="middle" style="fill:#f5edda"') +
        drawText(358, 169, '2 bars', 'text-anchor="middle" style="fill:#f5edda"')
    },
    1200,
    { loopBack: true },
  )
  const button = $('#verify'),
    status = $('#checkstatus')
  button.onclick = () => {
    button.disabled = true
    const worker = new Worker('proof.js', { type: 'module' })
    const finish = (label, note) => {
      worker.terminate()
      button.disabled = false
      button.querySelector('span').textContent = label
      status.textContent = note
    }
    worker.onmessage = ({ data: m }) => {
      if (m.error) finish('Check again', m.error)
      else if (m.done)
        finish(
          'Run again',
          'All 24 fit. ' + m.pairs.toLocaleString('en-US') + ' pairs checked, zero overlaps.',
        )
      else status.textContent = 'Checked ' + m.count + ' of 24 layouts'
    }
    worker.onerror = () =>
      finish(
        'Try again',
        'Couldn’t run the checker. Check your connection or use the Python verifier.',
      )
    status.textContent = 'Loading exact coordinates…'
    worker.postMessage(data.layouts.map(({ n, sq, radius, old }) => ({ n, sq, radius, old })))
  }
}
proof()
