// Standalone order report for the cross-language change benchmark.
package main

import (
	"encoding/json"
	"os"
)

type Line struct {
	SKU   string `json:"sku"`
	Qty   int    `json:"qty"`
	Cents int    `json:"cents"`
}

func report(lines []Line) map[string]any {
	units, cents := 0, 0
	bySKU := map[string]int{}
	for _, line := range lines {
		if line.SKU == "" {
			return map[string]any{"err": "missing sku"}
		}
		if line.Qty < 1 {
			return map[string]any{"err": "invalid quantity"}
		}
		if line.Cents < 0 {
			return map[string]any{"err": "negative price"}
		}
		cost := line.Qty * line.Cents
		units += line.Qty
		cents += cost
		bySKU[line.SKU] += cost
	}
	return map[string]any{"ok": map[string]any{"units": units, "cents": cents, "bySku": bySKU}}
}

func main() {
	var orders [][]Line
	if err := json.Unmarshal([]byte(os.Args[1]), &orders); err != nil {
		panic(err)
	}
	reports := make([]map[string]any, len(orders))
	for i, lines := range orders {
		reports[i] = report(lines)
	}
	if err := json.NewEncoder(os.Stdout).Encode(reports); err != nil {
		panic(err)
	}
}
