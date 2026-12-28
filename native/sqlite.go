package main

import (
	"database/sql"
	"errors"
	"net/url"
	"path/filepath"
	"unicode/utf8"

	_ "modernc.org/sqlite"
)

func init() { connect = openStore }

func openStore(path string) (Store, error) {
	abs, err := filepath.Abs(path)
	if err != nil {
		return nil, err
	}
	name := filepath.ToSlash(abs)
	if name[0] != '/' {
		name = "/" + name
	}
	uri := url.URL{Scheme: "file", Path: name}
	db, err := sql.Open("sqlite", uri.String()+"?_pragma=busy_timeout(5000)")
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	if _, err := db.Exec("CREATE TABLE IF NOT EXISTS ai_entries (key TEXT PRIMARY KEY, version INTEGER NOT NULL, data TEXT NOT NULL)"); err != nil {
		db.Close()
		return nil, err
	}
	return &sqliteStore{db}, nil
}

type sqliteStore struct{ *sql.DB }

func (db *sqliteStore) load(key string) V {
	var version int64
	var data string
	err := db.QueryRow("SELECT version,data FROM ai_entries WHERE key=?", key).Scan(&version, &data)
	if errors.Is(err, sql.ErrNoRows) {
		return Tag{"none", nil}
	}
	if err != nil {
		panic(err)
	}
	if !utf8.ValidString(data) {
		panic("invalid UTF-8 in store")
	}
	return Tag{"some", Object{[]string{"version", "data"}, Map{"version": version, "data": data}}}
}

func (db *sqliteStore) save(key string, expected V, data string) bool {
	n, ok := expected.(int64)
	if !ok || n < 0 || n == 1<<63-1 {
		return false
	}
	var result sql.Result
	var err error
	if n == 0 {
		result, err = db.Exec("INSERT OR IGNORE INTO ai_entries(key,version,data) VALUES (?,1,?)", key, data)
	} else {
		result, err = db.Exec("UPDATE ai_entries SET version=version+1,data=? WHERE key=? AND version=?", data, key, n)
	}
	if err != nil {
		panic(err)
	}
	count, err := result.RowsAffected()
	if err != nil {
		panic(err)
	}
	return count == 1
}
