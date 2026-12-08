// Price elasticity per product: slope of log(quantity) on log(price) across weeks.
const elasticity = weeks => { const pts = weeks.filter(([p, q]) => p > 0 && q > 0).map(([p, q]) => [Math.log(p), Math.log(q)]);
  const n = pts.length; if (n < 12) return null;
  const mx = pts.reduce((s, p) => s + p[0], 0) / n, my = pts.reduce((s, p) => s + p[1], 0) / n;
  let sxy = 0, sxx = 0, syy = 0; for (const [x, y] of pts) { sxy += (x - mx) * (y - my); sxx += (x - mx) ** 2; syy += (y - my) ** 2; }
  if (sxx < 1e-4) return null; const b = sxy / sxx; return { e: b, r2: syy ? (sxy * sxy) / (sxx * syy) : 0, n, spread: Math.sqrt(sxx / n) }; };
