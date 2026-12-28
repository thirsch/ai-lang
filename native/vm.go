// Independent reader for trusted format-1 archives. Only program.json is read.
package main

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strconv"
)

var (
	entry                       string
	records, unions, signatures = Map{}, Map{}, Map{}
	tests                       List
	functions                   = map[string]func(*Host, List) V{}
	methods                     = map[string]method{}
	limit                       int64
)

type method struct {
	Params json.RawMessage
	Result V
	Code   []List
	Slots  int
}

func init() { hostMain = executeArchive }

// Field and argument order is part of the wire format.
func ordered(data json.RawMessage, pairs bool) List {
	dec := json.NewDecoder(bytes.NewReader(data))
	first, err := dec.Token()
	if err != nil || first != json.Delim('{') {
		panic("expected ordered fields")
	}
	out := List{}
	for dec.More() {
		name, err := dec.Token()
		if err != nil {
			panic(err)
		}
		var t V
		if err := dec.Decode(&t); err != nil {
			panic(err)
		}
		if pairs {
			t = List{name, t}
		}
		out = append(out, t)
	}
	return out
}

func executeArchive() {
	if len(os.Args) < 2 {
		panic("usage: ai-vm FILE.pyz [args] [--replay steps] [--limit N]")
	}
	z, err := zip.OpenReader(os.Args[1])
	if err != nil {
		panic(err)
	}
	defer z.Close()
	file, err := z.Open("program.json")
	if err != nil {
		panic(err)
	}
	defer file.Close()
	var image struct {
		Format    int
		Entry     string
		Records   map[string]json.RawMessage
		Unions    Map
		Functions map[string]method
		Tests     List
	}
	dec := json.NewDecoder(file)
	dec.UseNumber()
	if err := dec.Decode(&image); err != nil {
		panic(err)
	}
	if dec.Decode(new(V)) != io.EOF || image.Format != 1 {
		panic("invalid or unsupported bytecode")
	}
	entry, unions, methods, tests = image.Entry, image.Unions, image.Functions, image.Tests
	if entry == "" && tests == nil {
		panic("missing entry point")
	}
	for name, fields := range image.Records {
		records[name] = ordered(fields, true)
	}
	for name, fn := range methods {
		signatures[name] = List{ordered(fn.Params, false), fn.Result}
		for _, ins := range fn.Code {
			switch ins[0] {
			case "const":
				if n, ok := ins[1].(json.Number); ok {
					ins[1] = integer(n.String())
				}
			case "decimal":
				ins[0], ins[1] = "const", Decimal{wide(integer(ins[1].(json.Number).String()))}
			}
		}
		key := name
		if len(fn.Code) > 0 {
			functions[key] = func(h *Host, args List) V { return machine(h, key, args) }
		}
	}
	args := []string{}
	for i := 2; i < len(os.Args); i++ {
		if os.Args[i] == "--limit" {
			i++
			if i >= len(os.Args) {
				panic("missing instruction limit")
			}
			limit, err = strconv.ParseInt(os.Args[i], 10, 64)
			if err != nil || limit <= 0 {
				panic("instruction limit must be positive")
			}
		} else {
			args = append(args, os.Args[i])
		}
	}
	runCLI(args)
}

func index(v V) int {
	n, err := strconv.Atoi(v.(json.Number).String())
	if err != nil || n < 0 {
		panic("invalid bytecode index")
	}
	return n
}

type frame struct {
	name          string
	code          []List
	pc            int
	locals, stack List
}

func start(name string, args List) frame {
	fn := methods[name]
	if fn.Slots < len(args) || len(fn.Code) == 0 {
		panic("invalid function " + name)
	}
	locals := make(List, fn.Slots)
	copy(locals, args)
	return frame{name, fn.Code, 0, locals, nil}
}

func (f *frame) push(x V) { f.stack = append(f.stack, x) }
func (f *frame) take(n int) List {
	i := len(f.stack) - n
	values := f.stack[i:len(f.stack):len(f.stack)]
	f.stack = f.stack[:i:i]
	return values
}
func (f *frame) pop() V {
	i := len(f.stack) - 1
	value := f.stack[i]
	f.stack[i] = nil
	f.stack = f.stack[:i]
	return value
}

type interval struct{ end V }
type iterator struct {
	xs     List
	i, end V
}

func iterate(v V) *iterator {
	if r, ok := v.(interval); ok {
		return &iterator{nil, int64(0), r.end}
	}
	xs := v.(List)
	return &iterator{xs, int64(0), int64(len(xs))}
}
func (it *iterator) next() V {
	if compare(it.i, it.end) >= 0 {
		return nil
	}
	i := it.i
	it.i = binary("+", i, int64(1))
	if it.xs == nil {
		return i
	}
	return it.xs[i.(int64)]
}

func machine(h *Host, key string, args List) V {
	f := start(key, args)
	var callers []frame
	left := limit
	for {
		ins := f.code[f.pc]
		f.pc++
		op, arg := ins[0].(string), ins[1]
		charge := func(size V) {
			if limit == 0 || compare(size, int64(0)) <= 0 {
				return
			}
			if compare(size, left) > 0 {
				panic(fmt.Sprintf("%s:%v: instruction limit exceeded", f.name, ins[2]))
			}
			left -= size.(int64)
		}
		charge(int64(1))
		switch op {
		case "const":
			f.push(arg)
		case "load":
			f.push(f.locals[index(arg)])
		case "store":
			f.locals[index(arg)] = f.pop()
		case "binary":
			y := f.pop()
			f.push(binary(arg.(string), f.pop(), y))
		case "unary":
			x := f.pop()
			if arg == "-" {
				f.push(negate(x))
			} else {
				f.push(!x.(bool))
			}
		case "jump":
			f.pc = index(arg)
		case "unless":
			if !f.pop().(bool) {
				f.pc = index(arg)
			}
		case "and", "or":
			if f.stack[len(f.stack)-1] == (op == "or") {
				f.pc = index(arg)
			} else {
				f.pop()
			}
		case "match":
			tag := f.pop().(Tag)
			branch := arg.(Map)[tag.Name].(List)
			f.pc = index(branch[0])
			if branch[1] != nil {
				f.locals[index(branch[1])] = tag.Value
			}
		case "tag":
			spec := arg.(List)
			tag := Tag{Name: spec[0].(string)}
			if index(spec[1]) != 0 {
				tag.Value = f.pop()
			}
			f.push(tag)
		case "list":
			f.push(f.take(index(arg)))
		case "dict":
			f.push(object(Object{}, f.take(index(arg)), false))
		case "record", "update":
			keys := arg.(List)
			values := f.take(len(keys))
			fields := List{}
			for i, k := range keys {
				fields = append(fields, k, values[i])
			}
			var source Object
			if op == "update" {
				source = f.pop().(Object)
			}
			f.push(object(source, fields, true))
		case "field":
			f.push(f.pop().(Object).Fields[arg.(string)])
		case "parse":
			f.push(parse(arg, f.pop().(string)))
		case "builtin", "port", "call", "tail":
			spec := arg.(List)
			name, params := spec[0].(string), f.take(index(spec[1]))
			switch op {
			case "builtin":
				if name == "range" {
					charge(params[0])
				}
				f.push(builtin(name, params...))
			case "port":
				f.push(h.port(name, params))
			default:
				if op == "call" {
					callers = append(callers, f)
				}
				f = start(name, params)
			}
		case "range_iter":
			f.push(interval{f.pop()})
		case "reduce", "transform":
			right, it := f.pop(), iterate(f.pop())
			charge(it.end)
			if op == "reduce" {
				for x := it.next(); x != nil; x = it.next() {
					right = binary(arg.(string), right, x)
				}
				f.push(right)
			} else {
				spec, result := arg.(List), List{}
				for x := it.next(); x != nil; x = it.next() {
					v := binary(spec[1].(string), x, right)
					if spec[0] == "map" {
						result = append(result, v)
					} else if v.(bool) {
						result = append(result, x)
					}
				}
				f.push(result)
			}
		case "iter":
			var initial V = List{}
			if arg == "fold" {
				initial = f.pop()
			} else if arg == "sort" {
				initial = []Ranked{}
			}
			f.push(iterate(f.pop()))
			f.push(initial)
		case "next":
			spec := arg.(List)
			value := f.stack[len(f.stack)-2].(*iterator).next()
			if value == nil {
				f.pc = index(spec[0])
				continue
			}
			f.locals[index(spec[1])] = value
			if spec[2] != nil {
				f.locals[index(spec[2])] = f.stack[len(f.stack)-1]
			}
		case "collect":
			spec, value := arg.(List), f.pop()
			i := len(f.stack) - 1
			item := f.locals[index(spec[1])]
			switch spec[0] {
			case "fold":
				f.stack[i] = value
			case "map":
				f.stack[i] = append(f.stack[i].(List), value)
			case "keep":
				if value.(bool) {
					f.stack[i] = append(f.stack[i].(List), item)
				}
			case "sort":
				f.stack[i] = append(f.stack[i].([]Ranked), Ranked{value, item})
			}
			f.pc = index(spec[2])
		case "end":
			out := f.pop()
			f.pop()
			if arg == "sort" {
				out = order(out.([]Ranked))
			}
			f.push(out)
		case "unwrap", "return":
			x := f.pop()
			if op == "unwrap" {
				tag := x.(Tag)
				if tag.Name == "some" || tag.Name == "ok" {
					f.push(tag.Value)
					continue
				}
			}
			if len(callers) == 0 {
				return x
			}
			last := len(callers) - 1
			f = callers[last]
			callers[last] = frame{}
			callers = callers[:last]
			f.push(x)
		default:
			panic("unknown opcode " + op)
		}
	}
}
