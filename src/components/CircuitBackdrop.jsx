// Decorative homepage background: a faint neural network, circuit traces with a travelling
// signal, and a few outlined geometric shapes, in navy and gold. Pure SVG + CSS (see home.css),
// so it costs no extra libraries; it is aria-hidden and never intercepts pointer events.

const VARIANTS = {
  // Behind the college & department introduction. The network gathers around the emblem
  // (left) and the outer corners, leaving the text column clear.
  intro: {
    viewBox: '0 0 1440 900',
    nodes: [
      [64, 190, 'navy'], [188, 118, 'gold'], [132, 318, 'navy'], [286, 96, 'navy'], [74, 486, 'gold'],
      [218, 612, 'navy'], [92, 742, 'navy'], [318, 820, 'gold'], [488, 846, 'navy'], [612, 778, 'navy'],
      [1188, 88, 'navy'], [1302, 148, 'gold'], [1392, 70, 'navy'], [1372, 268, 'navy'], [1238, 236, 'navy'],
      [1124, 842, 'navy'], [1254, 778, 'gold'], [1392, 842, 'navy'], [1332, 648, 'navy'], [706, 64, 'gold'],
    ],
    links: [
      [0, 1], [0, 2], [1, 3], [1, 2], [2, 4], [4, 5], [4, 6], [5, 6], [5, 7], [6, 7], [7, 8], [8, 9],
      [10, 11], [11, 12], [11, 13], [11, 14], [10, 14], [13, 14], [15, 16], [16, 17], [16, 18], [17, 18], [3, 19],
    ],
    traces: [
      'M0 404 H112 L142 374 H232',
      'M1440 402 H1344 L1314 432 H1226',
      'M760 900 V858 L790 828 H900',
      'M880 0 V36 L910 66 H1012',
    ],
    pads: [[232, 374], [1226, 432], [900, 828], [1012, 66]],
    shapes: [
      { kind: 'hex', x: 590, y: 872, r: 24 },
      { kind: 'diamond', x: 420, y: 866, r: 14 },
      { kind: 'ring', x: 40, y: 604, r: 22 },
    ],
  },
  // Behind the SLTC hero: light traces in the outer corners continue the intro's language.
  hero: {
    viewBox: '0 0 1440 900',
    nodes: [
      [48, 112, 'navy'], [164, 60, 'gold'], [120, 236, 'navy'], [54, 808, 'navy'], [176, 856, 'gold'],
      [1398, 826, 'navy'], [1300, 870, 'gold'],
    ],
    links: [[0, 1], [0, 2], [1, 2], [3, 4], [5, 6]],
    traces: ['M0 620 H76 L106 650 H196', 'M560 900 V860 L590 830 H676'],
    pads: [[196, 650], [676, 830]],
    shapes: [],
  },
  // A thin strip along the footer's lower edge, kept to the outer corners.
  footer: {
    viewBox: '0 0 1440 160',
    nodes: [[22, 44, 'navy'], [74, 70, 'gold'], [1418, 44, 'navy'], [1366, 70, 'gold']],
    links: [[0, 1], [2, 3]],
    traces: ['M0 134 H50 L74 110 H108', 'M1440 134 H1390 L1366 110 H1332'],
    pads: [[108, 110], [1332, 110]],
    shapes: [],
  },
}

function shapePoints(kind, x, y, r) {
  if (kind === 'hex') {
    return Array.from({ length: 6 }, (_, i) => {
      const angle = (Math.PI / 3) * i - Math.PI / 6
      return `${(x + r * Math.cos(angle)).toFixed(1)},${(y + r * Math.sin(angle)).toFixed(1)}`
    }).join(' ')
  }
  return `${x},${y - r} ${x + r},${y} ${x},${y + r} ${x - r},${y}`
}

export default function CircuitBackdrop({ variant = 'intro', className = '' }) {
  const design = VARIANTS[variant] || VARIANTS.intro
  return (
    <svg
      className={`circuit-backdrop circuit-backdrop-${variant} ${className}`.trim()}
      viewBox={design.viewBox}
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
      focusable="false"
    >
      <g className="cb-links">
        {design.links.map(([a, b]) => (
          <line
            key={`${a}-${b}`}
            x1={design.nodes[a][0]}
            y1={design.nodes[a][1]}
            x2={design.nodes[b][0]}
            y2={design.nodes[b][1]}
          />
        ))}
      </g>
      <g className="cb-traces">
        {design.traces.map((d) => (
          <g key={d}>
            <path className="cb-trace" d={d} />
            <path className="cb-signal" d={d} pathLength="100" />
          </g>
        ))}
        {design.pads.map(([x, y]) => (
          <circle key={`${x}-${y}`} className="cb-pad" cx={x} cy={y} r="4.5" />
        ))}
      </g>
      <g className="cb-shapes">
        {design.shapes.map(({ kind, x, y, r }) =>
          kind === 'ring' ? (
            <circle key={`${kind}-${x}`} className="cb-shape" cx={x} cy={y} r={r} />
          ) : (
            <polygon key={`${kind}-${x}`} className="cb-shape" points={shapePoints(kind, x, y, r)} />
          ),
        )}
      </g>
      <g className="cb-nodes">
        {design.nodes.map(([x, y, tone], index) => (
          <circle
            key={`${x}-${y}`}
            className={`cb-node cb-node-${tone}`}
            cx={x}
            cy={y}
            r={tone === 'gold' ? 5 : 3.6}
            style={{ animationDelay: `${(index % 6) * 0.7}s` }}
          />
        ))}
      </g>
    </svg>
  )
}
