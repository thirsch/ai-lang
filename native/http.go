// Optional loopback HTTP host. Only compiled for native HTTP builds.
package main

import (
	"crypto/rand"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"time"
	"unicode/utf8"
)

type Store interface {
	load(string) V
	save(string, V, string) bool
	Close() error
}

var connect func(string) (Store, error)

func init() { hostMain = listen }

func ports(db Store) func(string, List) V {
	return func(name string, args List) V {
		switch name {
		case "server::load":
			return db.load(args[0].(string))
		case "server::save":
			return db.save(args[0].(string), args[1], args[2].(string))
		case "server::now":
			return time.Now().UnixMilli()
		case "server::random":
			n, ok := args[0].(int64)
			if !ok || n <= 0 {
				return Tag{"none", nil}
			}
			value, err := rand.Int(rand.Reader, wide(n))
			if err != nil {
				panic(err)
			}
			return Tag{"some", value.Int64()}
		}
		panic("unknown port")
	}
}

func dispatch(r *http.Request, db Store) (status int, body string, html bool) {
	defer func() {
		if recover() != nil {
			status, body, html = 500, `{"error":"server error"}`, false
		}
	}()
	const limit = 1 << 20
	if r.ContentLength > limit {
		return 413, `{"error":"body too large"}`, false
	}
	if len(r.TransferEncoding) > 0 {
		return 400, `{"error":"invalid request"}`, false
	}
	data, err := io.ReadAll(io.LimitReader(r.Body, limit+1))
	if err != nil || !utf8.Valid(data) || len(data) > limit {
		return 400, `{"error":"invalid request"}`, false
	}
	headers := Map{"host": r.Host}
	for k, values := range r.Header {
		headers[strings.ToLower(k)] = values[len(values)-1]
	}
	path, _, _ := strings.Cut(r.RequestURI, "?")
	req := Map{"method": r.Method, "path": path, "headers": headers, "body": string(data)}
	h := Host{live: ports(db)}
	result := finish(&h, functions[entry](&h, arguments(entry, List{req}))).(Object).Fields
	n := result["status"].(int64)
	if n < 200 || n > 599 {
		panic("invalid status")
	}
	return int(n), result["body"].(string), result["html"] == true
}

func listen() {
	port := flag.Int("port", 8080, "loopback port (0 selects a free port)")
	path := flag.String("db", "", "SQLite file")
	flag.Parse()
	if flag.NArg() != 0 || *port < 0 || *port > 65535 {
		panic("expected --port 0..65535 and optional --db FILE")
	}
	var db Store
	if connect != nil {
		if *path == "" {
			panic("--db is required for server::load or server::save")
		}
		var err error
		db, err = connect(*path)
		if err != nil {
			panic(err)
		}
		defer db.Close()
	}
	listener, err := net.Listen("tcp4", fmt.Sprintf("127.0.0.1:%d", *port))
	if err != nil {
		panic(err)
	}
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		status, body, html := dispatch(r, db)
		mime := "application/json"
		if html {
			mime = "text/html"
		}
		w.Header().Set("Content-Type", mime+"; charset=utf-8")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Content-Length", fmt.Sprint(len(body)))
		w.WriteHeader(status)
		if r.Method != "HEAD" {
			io.WriteString(w, body)
		}
	})
	server := http.Server{Handler: handler, ReadTimeout: 15 * time.Second, WriteTimeout: 30 * time.Second, IdleTimeout: 60 * time.Second}
	fmt.Printf("http://%s -> %s\n", listener.Addr(), entry)
	if err := server.Serve(listener); err != nil && err != http.ErrServerClosed {
		panic(err)
	}
}
