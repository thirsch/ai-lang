"""Reference calculation for a batch of orders. Inputs and outputs are JSON."""
import json
import sys


def report(lines):
    units = cents = 0
    amounts = {}
    for line in lines:
        sku, qty, price = line["sku"], line["qty"], line["cents"]
        if not sku:
            return {"err": "missing sku"}
        if qty < 1:
            return {"err": "invalid quantity"}
        if price < 0:
            return {"err": "negative price"}
        units += qty
        cents += price * qty
        amounts[sku] = amounts.get(sku, 0) + price * qty
    return {"ok": {"units": units, "cents": cents, "bySku": amounts}}


if __name__ == "__main__":
    print(json.dumps([report(lines) for lines in json.loads(sys.argv[1])]))
