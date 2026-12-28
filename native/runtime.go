// MIT-licensed runtime linked with generated ai-lang functions. No external modules.
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"math/big"
	"os"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"
)

type V = any
type List = []V
type Map = map[string]V
type Object struct {
	Keys   []string
	Fields Map
}
type Tag struct {
	Name  string
	Value V
}
type Decimal struct{ Units *big.Int }
type Ranked struct{ Key, Item V }

var scale = big.NewInt(1000000)
var integerPattern = regexp.MustCompile(`^(0|-?[1-9][0-9]*)$`)
var decimalPattern = regexp.MustCompile(`^-?(0|[1-9][0-9]*)\.[0-9]{1,6}$`)

func integer(s string) V {
	if !integerPattern.MatchString(s) {
		panic("expected integer")
	}
	x, ok := new(big.Int).SetString(s, 10)
	if !ok {
		panic("invalid integer")
	}
	return compact(x)
}

func compact(n *big.Int) V {
	if n.IsInt64() {
		return n.Int64()
	}
	return n
}

func wide(v V) *big.Int {
	if n, ok := v.(int64); ok {
		return big.NewInt(n)
	}
	return v.(*big.Int)
}

func decimal(s string) Decimal {
	if !decimalPattern.MatchString(s) {
		panic("expected decimal string")
	}
	a, b, _ := strings.Cut(s, ".")
	units, _ := new(big.Int).SetString(a+b+strings.Repeat("0", 6-len(b)), 10)
	return Decimal{units}
}

func (d Decimal) String() string {
	s := new(big.Int).Abs(d.Units).String()
	if len(s) < 7 {
		s = strings.Repeat("0", 7-len(s)) + s
	}
	i := len(s) - 6
	s = strings.TrimRight(s[:i]+"."+s[i:], "0")
	if strings.HasSuffix(s, ".") {
		s += "0"
	}
	if d.Units.Sign() < 0 {
		s = "-" + s
	}
	return s
}

func quote(s string) string {
	// encoding/json always escapes the JavaScript line separators. ai-lang
	// preserves them, so split before encoding to keep literal "\\u2028" intact.
	for _, sep := range []string{"\u2028", "\u2029"} {
		if strings.Contains(s, sep) {
			parts := strings.Split(s, sep)
			for i, part := range parts {
				q := quote(part)
				parts[i] = q[1 : len(q)-1]
			}
			return `"` + strings.Join(parts, sep) + `"`
		}
	}
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(s); err != nil {
		panic(err)
	}
	return strings.TrimSuffix(b.String(), "\n")
}

// Use declaration order for records and sorted keys for dictionaries.
func wire(v V) string {
	switch x := v.(type) {
	case nil:
		return "null"
	case string:
		return quote(x)
	case bool:
		return strconv.FormatBool(x)
	case int64:
		return strconv.FormatInt(x, 10)
	case *big.Int:
		return quote(x.String())
	case Decimal:
		return quote(x.String())
	case Tag:
		return "{" + quote(x.Name) + ":" + wire(x.Value) + "}"
	case Object:
		parts := make([]string, len(x.Keys))
		for i, k := range x.Keys {
			parts[i] = quote(k) + ":" + wire(x.Fields[k])
		}
		return "{" + strings.Join(parts, ",") + "}"
	case List:
		parts := make([]string, len(x))
		for i, item := range x {
			parts[i] = wire(item)
		}
		return "[" + strings.Join(parts, ",") + "]"
	}
	panic("invalid value")
}

func raw(s string) V {
	if !utf8.ValidString(s) || !pairedSurrogates(s) {
		panic("invalid UTF-8")
	}
	dec := json.NewDecoder(strings.NewReader(s))
	dec.UseNumber()
	var val V
	if dec.Decode(&val) != nil || dec.Decode(new(V)) != io.EOF {
		panic("expected one JSON value")
	}
	return val
}

// Go's JSON decoder silently replaces unpaired UTF-16 escapes with U+FFFD.
// Validate the escapes before the decoder loses that distinction.
func pairedSurrogates(s string) bool {
	for i := 0; i < len(s); i++ {
		if s[i] != '\\' {
			continue
		}
		i++
		if i >= len(s) || s[i] != 'u' || i+4 >= len(s) {
			continue
		}
		unit, err := strconv.ParseUint(s[i+1:i+5], 16, 16)
		i += 4
		if err != nil || unit < 0xd800 || unit > 0xdfff {
			continue
		}
		if unit >= 0xdc00 || i+6 >= len(s) || s[i+1:i+3] != `\u` {
			return false
		}
		low, err := strconv.ParseUint(s[i+3:i+7], 16, 16)
		if err != nil || low < 0xdc00 || low > 0xdfff {
			return false
		}
		i += 6
	}
	return true
}

func sortedKeys(m Map) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	return keys
}

func decode(t, v V) V {
	if name, ok := t.(string); ok {
		switch name {
		case "S":
			return v.(string)
		case "B":
			return v.(bool)
		case "D":
			return decimal(v.(string))
		case "I":
			if n, ok := v.(json.Number); ok {
				if n == "-0" {
					return int64(0)
				}
				return integer(n.String())
			}
			return integer(v.(string))
		}
		if fields, ok := records[name]; ok {
			src := v.(Map)
			if len(src) != len(fields.(List)) {
				panic("wrong number of record fields")
			}
			result := Object{Fields: Map{}}
			for _, field := range fields.(List) {
				pair := field.(List)
				k := pair[0].(string)
				result.Keys = append(result.Keys, k)
				result.Fields[k] = decode(pair[1], src[k])
			}
			return result
		}
		return variant(unions[name].(Map), v)
	}
	ty := t.(List)
	switch ty[0] {
	case "?":
		return variant(Map{"none": nil, "some": ty[1]}, v)
	case "!":
		return variant(Map{"ok": ty[1], "err": ty[2]}, v)
	case "dict":
		m := Map{}
		for k, item := range v.(Map) {
			m[k] = decode(ty[1], item)
		}
		return Object{sortedKeys(m), m}
	case "list", "set":
		values := List{}
		for _, item := range v.(List) {
			values = append(values, decode(ty[1], item))
		}
		if ty[0] == "set" {
			return unique(values)
		}
		return values
	}
	panic("invalid type")
}

func variant(members Map, v V) Tag {
	m := v.(Map)
	if len(m) == 1 {
		for k, x := range m {
			if t, ok := members[k]; ok {
				if t != nil {
					return Tag{k, decode(t, x)}
				}
				if x == nil {
					return Tag{k, nil}
				}
			}
		}
	}
	panic("invalid variant")
}

func parse(t V, text string) (result V) {
	defer func() {
		if recover() != nil {
			result = Tag{"none", nil}
		}
	}()
	return Tag{"some", decode(t, raw(text))}
}

func compare(a, b V) int {
	switch x := a.(type) {
	case string:
		return strings.Compare(x, b.(string))
	case Decimal:
		return x.Units.Cmp(b.(Decimal).Units)
	case int64:
		if y, ok := b.(int64); ok {
			if x < y {
				return -1
			}
			if x > y {
				return 1
			}
			return 0
		}
	}
	return wide(a).Cmp(wide(b))
}

func equal(a, b V) bool {
	switch x := a.(type) {
	case bool, string, int64:
		return x == b
	case Decimal, *big.Int:
		return compare(a, b) == 0
	default:
		return wire(a) == wire(b)
	}
}

// Shared by the boxed runtime and generated integer loops. Never expose a
// wrapped result: false requests evaluation with arbitrary precision.
func add64(i, j int64) (int64, bool) {
	r := i + j
	return r, (r^i)&(r^j) >= 0
}

func sub64(i, j int64) (int64, bool) {
	r := i - j
	return r, (i^j)&(i^r) >= 0
}

func mul64(i, j int64) (int64, bool) {
	r := i * j
	return r, i == 0 || (i != -1 && r/i == j) || (i == -1 && j != -1<<63)
}

func binary(op string, a, b V) V {
	switch op {
	case "==":
		return equal(a, b)
	case "!=":
		return !equal(a, b)
	case "<":
		return compare(a, b) < 0
	case ">":
		return compare(a, b) > 0
	case "<=":
		return compare(a, b) <= 0
	case ">=":
		return compare(a, b) >= 0
	case "++":
		if x, ok := a.(string); ok {
			return x + b.(string)
		}
		return append(append(List{}, a.(List)...), b.(List)...)
	}
	var x, y *big.Int
	d, isDecimal := a.(Decimal)
	if isDecimal {
		x, y = d.Units, b.(Decimal).Units
	} else {
		// Fast path for machine integers. On overflow, promote before returning.
		if i, ok := a.(int64); ok {
			if j, ok := b.(int64); ok {
				var r int64
				switch op {
				case "+":
					r, ok = add64(i, j)
				case "-":
					r, ok = sub64(i, j)
				case "*":
					r, ok = mul64(i, j)
				default:
					ok = false
				}
				if ok {
					return r
				}
			}
		}
		x, y = wide(a), wide(b)
	}
	r := new(big.Int)
	switch op {
	case "+":
		r.Add(x, y)
	case "-":
		r.Sub(x, y)
	case "*":
		r.Mul(x, y)
		if isDecimal {
			r.Quo(r, scale)
		}
	case "div", "mod":
		if y.Sign() == 0 {
			return Tag{"none", nil}
		}
		if isDecimal {
			return Tag{"some", Decimal{r.Quo(r.Mul(x, scale), y)}}
		}
		if op == "div" {
			r.Quo(x, y)
		} else {
			r.Rem(x, y)
		}
		return Tag{"some", compact(r)}
	default:
		panic("unknown arithmetic operation")
	}
	if isDecimal {
		return Decimal{r}
	}
	return compact(r)
}

func negate(x V) V {
	if d, ok := x.(Decimal); ok {
		return Decimal{new(big.Int).Neg(d.Units)}
	}
	return compact(new(big.Int).Neg(wide(x)))
}

func unique(xs List) List {
	out := append(List{}, xs...)
	sort.Slice(out, func(i, j int) bool { return compare(out[i], out[j]) < 0 })
	n := 0
	for _, x := range out {
		if n == 0 || compare(x, out[n-1]) != 0 {
			out[n] = x
			n++
		}
	}
	return out[:n]
}

func order(pairs []Ranked) List {
	sort.SliceStable(pairs, func(i, j int) bool { return compare(pairs[i].Key, pairs[j].Key) < 0 })
	result := make(List, len(pairs))
	for i, p := range pairs {
		result[i] = p.Item
	}
	return result
}

func object(original Object, fields List, record bool) Object {
	m := Map{}
	for k, x := range original.Fields {
		m[k] = x
	}
	keys := original.Keys
	for i := 0; i < len(fields); i += 2 {
		k := fields[i].(string)
		if _, ok := m[k]; record && !ok {
			keys = append(keys, k)
		}
		m[k] = fields[i+1]
	}
	if !record {
		keys = sortedKeys(m)
	}
	return Object{keys, m}
}

func clamp(v V, n int) int {
	if compare(v, int64(0)) < 0 {
		return 0
	}
	if compare(v, int64(n)) >= 0 {
		return n
	}
	return int(v.(int64))
}

func builtin(name string, a ...V) V {
	if name == "set" {
		return unique(a)
	}
	x := a[0]
	switch name {
	case "decimal":
		return Decimal{new(big.Int).Mul(wide(x), scale)}
	case "json":
		return wire(x)
	case "str":
		return fmt.Sprint(x)
	case "members":
		return x
	case "div", "mod":
		return binary(name, x, a[1])
	case "range":
		xs := make(List, 0, clamp(x, 1<<20))
		for i := int64(0); compare(i, x) < 0; i++ {
			xs = append(xs, i)
		}
		return xs
	case "join":
		ss := make([]string, len(x.(List)))
		for i, v := range x.(List) {
			ss[i] = v.(string)
		}
		return strings.Join(ss, a[1].(string))
	case "len":
		switch v := x.(type) {
		case Object:
			return int64(len(v.Keys))
		case string:
			return int64(utf8.RuneCountInString(v))
		default:
			return int64(len(x.(List)))
		}
	case "keys", "vals":
		m := x.(Object)
		result := List{}
		for _, k := range m.Keys {
			if name == "keys" {
				result = append(result, k)
			} else {
				result = append(result, m.Fields[k])
			}
		}
		return result
	case "lookup":
		if v, ok := x.(Object).Fields[a[1].(string)]; ok {
			return Tag{"some", v}
		}
		return Tag{"none", nil}
	case "put":
		return object(x.(Object), a[1:], false)
	case "omit":
		m := object(x.(Object), nil, false)
		delete(m.Fields, a[1].(string))
		return Object{sortedKeys(m.Fields), m.Fields}
	case "has":
		if m, ok := x.(Object); ok {
			_, found := m.Fields[a[1].(string)]
			return found
		}
		for _, v := range x.(List) {
			if equal(v, a[1]) {
				return true
			}
		}
		return false
	case "incl":
		return unique(append(append(List{}, x.(List)...), a[1]))
	case "excl":
		result := List{}
		for _, v := range x.(List) {
			if !equal(v, a[1]) {
				result = append(result, v)
			}
		}
		return result
	case "reverse":
		xs := x.(List)
		result := make(List, len(xs))
		for i, v := range xs {
			result[len(xs)-1-i] = v
		}
		return result
	case "slice":
		if s, ok := x.(string); ok {
			chars := []rune(s)
			i := clamp(a[1], len(chars))
			return string(chars[i : i+clamp(a[2], len(chars)-i)])
		}
		xs := x.(List)
		i := clamp(a[1], len(xs))
		return xs[i : i+clamp(a[2], len(xs)-i)]
	case "at", "removeAt", "replace":
		xs := x.(List)
		i := clamp(a[1], len(xs))
		if i == len(xs) || compare(a[1], int64(0)) < 0 {
			return Tag{"none", nil}
		}
		if name == "at" {
			return Tag{"some", xs[i]}
		}
		return Tag{"some", append(append(append(List{}, xs[:i]...), a[2:]...), xs[i+1:]...)}
	}
	panic("unknown builtin " + name)
}

func arguments(key string, data V) List {
	return decodeArgs(key, data, signatures[key].(List)[0].(List))
}

func decodeArgs(key string, data V, types List) List {
	values, ok := data.(List)
	if !ok || len(values) != len(types) {
		panic("invalid argument array for " + key)
	}
	out := make(List, len(types))
	for i, t := range types {
		out[i] = decode(t, values[i])
	}
	return out
}

type Host struct {
	steps List
	live  func(string, List) V
}

type Tail struct {
	fn   func(*Host, List) V
	args List
}

func finish(h *Host, value V) V {
	for {
		tail, ok := value.(Tail)
		if !ok {
			return value
		}
		value = tail.fn(h, tail.args)
	}
}

func (h *Host) port(key string, args List) V {
	if h.live != nil {
		return h.live(key, args)
	}
	if len(h.steps) == 0 {
		panic("unexpected port " + key)
	}
	step := h.steps[0].(List)
	if len(step) != 3 || step[0] != key || !equal(args, arguments(key, step[1])) {
		panic("unexpected port " + key)
	}
	h.steps = h.steps[1:]
	return decode(signatures[key].(List)[1], step[2])
}

func invoke(key string, args List, steps V) V {
	h := Host{steps: steps.(List)}
	result := finish(&h, functions[key](&h, args))
	if len(h.steps) > 0 {
		panic("unused replay step")
	}
	return result
}

var hostMain func()

func main() {
	defer func() {
		if err := recover(); err != nil {
			fmt.Fprintln(os.Stderr, "ai-lang native runtime:", err)
			os.Exit(1)
		}
	}()
	if hostMain != nil {
		hostMain()
		return
	}
	runCLI(os.Args[1:])
}

func runCLI(rest []string) {
	if entry == "" {
		for _, row := range tests {
			checkCase(row.(List))
		}
		fmt.Println(len(tests), "tests passed")
		return
	}
	args, steps := "[]", "[]"
	if len(rest) > 0 && rest[0] != "--replay" {
		args = rest[0]
		rest = rest[1:]
	}
	if len(rest) == 2 && rest[0] == "--replay" {
		steps = rest[1]
	} else if len(rest) > 0 {
		panic("usage: app [args] [--replay steps]")
	}
	fmt.Println(wire(invoke(entry, arguments(entry, raw(args)), raw(steps))))
}

func checkCase(test List) {
	key := test[0].(string)
	defer func() {
		if err := recover(); err != nil {
			panic(fmt.Sprintf("%s:%v: %v", key, test[4], err))
		}
	}()
	sig := test[5].(List)
	actual := invoke(key, decodeArgs(key, test[1], sig[0].(List)), test[3])
	expected := decode(sig[1], test[2])
	if !equal(actual, expected) {
		panic("expected " + wire(expected) + ", got " + wire(actual))
	}
}
