// Holt-Winters (additive, weekly season) with a small grid search; days with no trading stay at zero.
const hw = (y, a, b, g, m = 7) => {
  let L = y.slice(0, 14).reduce((s, v) => s + v, 0) / 14, T = 0;
  const Sx = Array.from({ length: m }, (_, i) => { const v = [], o = []; for (let k = i; k < 28; k += m) v.push(y[k]); return v.reduce((s, x) => s + x, 0) / v.length - L; });
  const fit = []; let sse = 0, n = 0;
  for (let t = 0; t < y.length; t++) { const s = Sx[t % m], f = L + T + s; fit.push(f);
    if (t >= y.length - 84) { sse += (y[t] - f) ** 2; n++; }
    const L0 = L; L = a * (y[t] - s) + (1 - a) * (L + T); T = b * (L - L0) + (1 - b) * T; Sx[t % m] = g * (y[t] - L) + (1 - g) * s; }
  return { L, T, S: Sx, sse, rmse: Math.sqrt(sse / Math.max(n, 1)), len: y.length };
};
const best = y => { let top = null;
  for (const a of [0.1, 0.2, 0.3, 0.5]) for (const b of [0, 0.02, 0.05, 0.1]) for (const g of [0.05, 0.1, 0.2, 0.3]) { const r = hw(y, a, b, g); if (!top || r.sse < top.sse) top = { ...r, a, b, g }; }
  return top; };
const closed = (y, m = 7) => Array.from({ length: m }, (_, i) => { let z = 0, c = 0; for (let t = y.length - 1 - ((y.length - 1 - i) % m) ; t >= Math.max(0, y.length - 56); t -= m) { c++; if (y[t] === 0) z++; } return c > 0 && z / c > 0.7; });
const ahead = (M, y, h, m = 7) => { const shut = closed(y, m); return Array.from({ length: h }, (_, k) => { const t = M.len + k, i = t % m;
  const v = shut[i] ? 0 : Math.max(0, M.L + (k + 1) * M.T + M.S[i]); const w = shut[i] ? 0 : 1.96 * M.rmse * Math.sqrt(1 + k * 0.15);
  return { yhat: Math.round(v * 100) / 100, lo: Math.round(Math.max(0, v - w) * 100) / 100, hi: Math.round((v + w) * 100) / 100 }; }); };
