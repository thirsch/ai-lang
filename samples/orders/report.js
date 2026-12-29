"use strict";

function report(lines) {
  const bySku = Object.create(null);
  let units = 0, cents = 0;
  for (const { sku, qty, cents: price } of lines) {
    if (!sku) return { err: "missing sku" };
    if (qty < 1) return { err: "invalid quantity" };
    if (price < 0) return { err: "negative price" };
    const cost = price * qty;
    bySku[sku] = (bySku[sku] ?? 0) + cost;
    units += qty;
    cents += cost;
  }
  return { ok: { units, cents, bySku } };
}

console.log(JSON.stringify(JSON.parse(process.argv[2]).map(report)));
