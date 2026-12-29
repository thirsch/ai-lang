# Inventory API

From the repository root, run `./ai test samples/inventory` and start
`./ai serve samples/inventory inventory::handle --db stock.sqlite --port 8080`.
Use an empty database. This local example has no authentication.

```sh
curl http://127.0.0.1:8080/stock
curl -H 'Content-Type: application/json' -d '{"version":0,"lines":[{"sku":"A","qty":5}]}' http://127.0.0.1:8080/receive
curl -H 'Content-Type: application/json' -d '{"version":1,"lines":[{"sku":"A","qty":3}]}' http://127.0.0.1:8080/orders
```

The last result is `{"version":2,"items":{"A":2}}`. Repeating that request
returns 409. Each change uses a single compare-and-save operation. A bad line
rejects the entire change (422). Malformed requests return 400.

`./ai ctx samples/inventory inventory::adjust` gives the stock calculation
and its examples. `./ai impact samples/inventory inventory::adjust` selects
ten of the thirteen tests, including the HTTP handler and ordered storage replay.

Add `--vm` or `--native` to the serve command to change backend. For optional
PHP with SQLite3, transpile with `./ai transpile samples/inventory --http inventory::handle -o inventory.php`
and run `AI_DB=stock.sqlite php -S 127.0.0.1:8080 inventory.php` locally.
