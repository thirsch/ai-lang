# ai-lang 0.3 · Language specification

**Draft**, implemented by the 0.4 development tools. [Grammar](ai.lark) defines syntax;
this document defines semantics. See [CORE.txt](CORE.txt) for a compact
reference and [SPEC.de.md](SPEC.de.md) for German.

## 1. Design

The unit of work is a **named function**. Its signature is complete enough
to check a body using other functions' declarations. Local types, the final
return of a block and iteration mechanics can be inferred. A partial program
with omitted bodies is itself parseable as a context and includes observable
examples of selected functions.

## 2. Source and names

A project is a finite collection of UTF-8 `.ai` files. Each starts with
`@name;` and contains zero or more declarations. Module names are unique in
the project. Paths have no semantic meaning. The Lark grammar uses the basic
lexer and the `program` start rule. Function stubs are allowed only in
contexts (§8).

Outside strings, space, tab, CR, LF and `//` comments to end of line separate
tokens. Names are case-sensitive, start with an ASCII letter and continue
with ASCII letters, digits or `_`. Types and variants start uppercase; other
names start lowercase. Keywords: `true false case fold map keep sort dict
parse Dict Set`. Primitive types, built-in functions and constructors reserve
their names at module scope.

All declarations are public. References are local or fully qualified, e.g.
`bill::Line`, `bill::Invalid`, `bill::total`. There are no search paths,
implicit imports or overloads. A global name occurs at most once per module,
including variant tags. Declaration order is free. Direct and mutual recursion
are permitted. Fields belong to their record. The reserved module `server`
loads [stdlib/server.ai](stdlib/server.ai) on a `server::` reference.

## 3. Values and types

Values are immutable. Types match exactly. There are no implicit conversions,
subtypes, `null` values or observable object identities.

| Type | Values |
|---|---|
| `I` | Arbitrary-precision integers, decimal literals without leading zeros |
| `D` | Fixed-point millionths with an unbounded integer part, e.g. `0.6` |
| `B` | `true`, `false` |
| `S` | Sequences of Unicode scalar values without normalization |
| `[T]` | Finite ordered homogeneous lists, e.g. `[1,2]` |
| `Dict[T]` | Maps from `S` to `T`, e.g. `dict("E":3,"H":2)` |
| `Set[T]` | Sets of one type `I`, `D` or `S`, e.g. `set("HA","EU")` |
| `T?` | `some(x)` with `x:T`, or `none()` |
| `T!E` | `ok(x)` with `x:T`, or `err(e)` with `e:E` |

Double-quoted strings accept `\"`, `\\`, `\n`, `\r` and `\t`. Raw U+0000
through U+001F are forbidden. A type suffix `?` or `!E` adds a single layer
to a primitive, named type or collection. `[I?]!E` is valid. Use named records
to introduce additional layers.

```ai
@shape;
Point{x:I,y:I};
Shape=Origin|Dot(Point)|Group([Shape]);
```

Records and variant types are nominal, identified by `module::Type`.
`Point{x:3,y:4}` supplies each field exactly once in declaration order.
Field names are unique within a record. `p.x` reads a field. A variant has
zero or one payload (`Origin`, `Dot(p)`). A record can group multiple
payload values. Types may be recursive; constructed values are finite.

`p.{x:p.y,y:p.x}` constructs a record of the same type. Evaluate the receiver,
then each new value once from left to right. Expressions see the original
`p`. Preserve field order. Unknown, duplicate or mistyped fields are errors.

### Generic records

```ai
@pairs;
Pair[Left,Right]{first:Left,second:Right};
Score=Pair[S,I];
points(s:Score):I=s.second;
#points(Score{first:"Ada",second:2})=2;
```

`Pair` is a record template. Its nonempty list of uppercase parameters is
local to the field types. Parameters must be distinct and cannot collide
with built-ins or declarations in their module. Use them unqualified.
`Score=Pair[S,I];` declares a concrete nominal record with the fields
`first:S,second:I`. The template may be qualified, as in `pairs::Pair[S,I]`.
Substitute exactly one type argument per parameter, recursively within
collection, option and result types. Check the resulting field types,
including the element restriction on sets. Every argument must be a valid
type even if its parameter is unused.

Two specializations with different names are distinct types even when
their arguments agree. Use the specialization name in signatures, literals,
updates and `parse`. A template by itself is not a value type. Inline
application in a type position is outside this draft. Context extraction includes both the specialization
and its template. No template parameters are emitted in JSON.

### Generic variants

```ai
@reading;
Choice[Left,Right]=First(Left)|Second(Right);
Reading=Choice[I,S](Amount,Reason);
Flag=Choice[B,S](Enabled,Disabled);
value(r:Reading):I=case(r){Amount(n):n,Reason(s):0};
#value(Amount(42))=42;
```

Variant templates use the same type-parameter and substitution rules as
record templates. The template's labels are distinct and local to the
template. A specialization supplies one fresh constructor name per label,
in order, including labels without payloads. These names belong to the
specializing module. They are used for construction, pattern matching and
typed JSON. `Amount(42)` above is encoded as `{"reading::Amount":42}`.

## 4. Functions and type checking

`f(x:T,y:U):V=expr;` declares two positional parameters. Calls must match
arity and types. Functions are not values. A body must have its declared
result type, including explicit `ok(x)` for a successful `T!E` result.

Parameters, local bindings, patterns and iteration variables cannot shadow
visible locals. Variables have lexical scope. `f(...)` always refers to a
global function, a port or a built-in construct.

Solve the type equations of a signature and its body together. Each local
binding has one monomorphic type. Context determines missing types in `[]`,
`none()`, `err(e)` and other underspecified expressions. Given `total(xs:[Line])`,
`total([])` determines the element type; `len([])` alone does not. Inconsistent
or unresolved types are static errors. Field access requires a known receiver
type. Matching field names alone cannot identify a record.

### Generic functions

```ai
@lists;
first[T](xs:[T]):T?=at(xs,0);
#first([2,4])=some(2);
#first(["a","b"])=some("a");
head[T](xs:[T],other:T):T=case(first(xs)){some(v):v,none:other};
#head([],false)=false;
```

Type parameters follow the function name and obey the naming rules above.
Check the body with each parameter representing a distinct, arbitrary type.
For example `x==x` is valid for `x:T`, while `x+x` requires a known numeric
type. At every call, including recursive calls and examples, substitute
fresh inference variables throughout the signature. Unify them with the
arguments and expected result. Every variable must be determined.
Declared effects are exact and independent of the substitutions.

Ports, external entry points, `parse` targets and `json` inputs require
concrete types. A generic function may call a concrete port. To expose
`first` to a host, declare a concrete wrapper such as
`firstNumber(xs:[I]):I?=first(xs);`. Inline examples can target a generic
function directly because the checker supplies their concrete signatures.

## 5. Evaluation

Evaluation is strict, left to right, each evaluated operand exactly once,
except for short-circuiting, branch selection and early returns. The core
has no mutable store. Recursion may diverge. Resource exhaustion and host
failures abort execution.

### Blocks

```ai
@math;
abs(n:I):I={n<0=>-n;n};
distance(x:I,y:I):I={d=x-y;abs(d)};
```

A block contains zero or more steps and a final expression without a semicolon.
`x=e;` binds the value from the next step to the end of the block. `b=>e;`
requires `b:B`. If true, the block immediately yields `e`; otherwise skip `e`.
Evaluate the final expression only if no guard succeeds. All branches and
the final expression have the same type. `{false=>1;2}+3` yields `5`.

### Operators

In descending precedence. Postfix and repeatable infix operators associate
left; prefix operators associate right. Parentheses override precedence.

| Operators | Meaning |
|---|---|
| `.field` `.{…}` `?` | Field access, record update, failure propagation |
| `!` `-` (prefix) | Boolean negation, numeric negation |
| `*` | Multiplication |
| `+` `-` `++` | Addition, subtraction, concatenation of two `S` or two `[T]` |
| `==` `!=` `<` `<=` `>` `>=` | Equality for like types, ordering for `I` and `D`; comparisons cannot chain |
| `&&` | Evaluate right operand only if left is true; operands are `B` |
| `\|\|` | Evaluate right operand only if left is false; operands are `B` |

Equality is structural. Compare tags and payloads for variants, length and
ordered elements for lists, exact scalar sequences for text, and contents
independent of insertion order for sets and dictionaries.

Numeric operands must both be `I` or both be `D`. `decimal(i)` converts `I`
to `D` exactly. Decimal literals have a point and one to six fractional digits.
Addition and subtraction are exact. Decimal multiplication and `div` truncate
toward zero after six places. `div(1.0,3.0)` yields `some(0.333333)`;
`div(1.0,0.0)` yields `none()`. `str(d)` removes trailing zeros, keeps at
least one fractional digit and canonicalizes negative zero to `0.0`.
`mod` is defined only for integers.

### Propagation and matching

`e?` unwraps `some(x)` or `ok(x)`. On `none()` or `err(v)` it returns that
failure from the **enclosing function**, even inside a block, argument or
`fold`. The function must return `U?` or `U!E` respectively with the same error
type `E`. `U` may differ from the unwrapped type. Earlier effects remain.

```ai
@summary;
first(xs:[I]):I=case(at(xs,0)){some(n):n,none:0};
twice(xs:[I]):I?=some(2*at(xs,0)?);
#first([])=0;
#twice([])=none();
```

`case(e){...}` evaluates `e` once. Cover every tag exactly once. A payload
tag binds its payload within its arm. Nullary tags, including `none`, appear
without parentheses in a pattern. Evaluate only the matching arm. All arms
have one result type. There is no implicit default.

### Lists and built-ins

Evaluate `xs:[T]` once and process elements in input order. The names after
the final commas before `:` are bound only in `e`. The following forms are
syntax, with no implicit parallelism. Their bodies belong to the enclosing function.

| Form | Meaning |
|---|---|
| `map(xs,x:e)` | One `e:U` per `x:T`, producing `[U]` |
| `keep(xs,x:e)` | Retain each `x:T` where `e:B` is true, producing `[T]` |
| `fold(xs,z,a,x:e)` | Evaluate `z:U` once after `xs`; start `a` at `z`, replace it by `e:U` per `x:T`, return the final `a` |
| `sort(xs,x:e)` | Evaluate the `I`, `D` or `S` key once per element in input order, then stable-sort ascending |

On empty lists, `map`, `keep` and `sort` return empty lists; `fold` returns `z`.

| Built-in | Result |
|---|---|
| `len(xs)` / `len(s)` | `I`, number of elements or Unicode scalar values |
| `at(xs,i)` | Zero-based `T?`; `none()` for `i<0` or `i>=len(xs)` |
| `replace(xs,i,v)` / `removeAt(xs,i)` | `[T]?`, copy with one replacement or removal; invalid indices as for `at` |
| `slice(xs,i,n)` | Same list or text type, starting at `max(i,0)` with at most `max(n,0)` elements or scalar values |
| `reverse(xs)` | List in reverse order |
| `div(a,b)` / `mod(a,b)` for `I` | `I?`; `none()` for zero divisor, else quotient `q` toward zero or remainder `a-q*b` |
| `range(n)` | `[I]`, all `i` with `0<=i<n` ascending |
| `str(i)` | Decimal `S` without leading zeros, minus sign only for negative values |
| `join(ss,sep)` | Join `[S]` with `sep:S` between elements; empty input gives `""` |

Indices and lengths are `I`. Text keys sort lexicographically by Unicode scalar
value. Equal keys retain input order.

### Dictionaries and sets

`dict(k:v,…)` evaluates entries from left to right; the last value for a key
wins. `set(x,…)` removes duplicates. Context must determine missing types for
`dict()` and `set()`. Each update returns a new value. `keys`, `vals` and
`members` use ascending key or element order.

| Expression | Result |
|---|---|
| `lookup(d,k)` | `T?`, `none()` for missing key |
| `put(d,k,v)` / `omit(d,k)` | `Dict[T]`, set an entry or remove it if present |
| `keys(d)` / `vals(d)` | `[S]` or `[T]` in corresponding order |
| `incl(s,x)` / `excl(s,x)` | `Set[T]`, add or remove a member |
| `members(s)` | `[T]`, unique elements |
| `len(c)` / `has(c,x)` | Size or membership for lists, sets or dictionaries (by key) |

### JSON

`json(x)` produces compact JSON. `parse(T,s)` accepts a primitive, named
type or collection as `T`. It returns `some(v)` of type `T?`, or `none()`
on invalid JSON or a shape mismatch. Records require exactly the declared fields.

`S` and `B` use strings and booleans. Encode `I` as a number within signed
int64 and a decimal string otherwise. Always encode `D` as a `str(d)` string.
Sets and lists use arrays; dictionaries use objects even when empty. Emit
record fields in declaration order, dictionary keys and set members in sorted
order. A variant is an object with exactly one qualified tag as key and the
payload or `null` as value. Built-in tags are `some`, `none`, `ok`, `err`.

```ai
@ranking;
Card{id:S,cost:D};
cheapest(xs:[Card]):Card?=at(sort(xs,c:c.cost),0);
discount(c:Card):Card=c.{cost:c.cost*0.9};
#discount(Card{id:"HA",cost:1.5})=Card{id:"HA",cost:1.35};
```

## 6. External effects

`$load(id:S):[Line]!Fault;` declares a **port**. Its signature has no `~`
list. The host supplies a type-correct implementation for each reachable port.
Expected failures belong in the result type.

`~load,log` declares the exact set of reachable ports, without duplicates.
Omitting `~` means the empty set. Define `P(f)` as the ports called directly
by `f` union the sets `P(g)` for all calls from `f` to `g`. Use the least
fixed point over the syntactic call graph, including all branches. Order in
the signature is irrelevant. Local checking uses declared callee sets. Project
checking requires equality to the fixed point: circular declarations cannot
justify an unused port.

Only ports interact with the outside world. Time, randomness, networking and
files have no privileged status. There is no implicit entry point. The host
calls a qualified function with typed arguments.

The [server module](stdlib/server.ai) defines HTTP handlers taking one
`server::Request` and returning `server::Response` or `server::WebResponse`.
`server::header` expects a lowercase name. `server::reply` accepts a status
and complete JSON text. `server::problem` produces `{"error":"…"}`.
For `WebResponse`, `server::html` sets `html:true` for HTML and `server::data`
sets `html:false` for JSON. Both take status and finished UTF-8 text. Escape
external data for its HTML context before insertion.

| Host port | Meaning |
|---|---|
| `server::now()` | Unix time in milliseconds |
| `server::random(limit)` | Uniform `I?` in `[0,limit)`; `none()` for limits outside `1..2^63-1` |
| `server::load(key)` | `server::Entry?` with version and text data |
| `server::save(key,expected,data)` | Atomically write and increment the version only at `expected`; `0` creates. Conflicts return `false` without changing storage. |

Versions are positive signed 64-bit integers. Atomicity covers one write
to one key. Multiple calls do not share a transaction. Host errors such as
an unreadable database abort the invocation.

## 7. Executable examples

`#f(args)=value;` tests a function in the same module. Arguments and expected
values are closed data: literals, negative numbers, lists, sets, dictionaries,
records, variants, options and results constructed from closed data. The
signature determines their types.

```ai
@counter;
$read(key:S):I?;
next(key:S):I?~read=some(read(key)?+1);
#next("a")=some(8)~[read("a")=some(7)];
#next("b")=none()~[read("b")=none()];
```

The optional `~` list is an ordered trace of port calls with closed inputs
and replies. It defaults to `[]`. Each test has its own trace. Calls must
match the next entry's port and arguments exactly; consume that entry and
return its recorded reply without external access. A test passes only if it
terminates normally, returns the expected value and consumes the exact trace.

## 8. Context format

`ctx` takes a nonempty selection of qualified functions and produces a view
using the `context` start rule in `ai.lark`.

1. Include selected functions in full with all their `#` cases.
2. Resolve global references. Include records, variant types with all tags
   and ports in full. A tag implies its enclosing type. For other functions
   include the signature followed by `;`.
3. Repeat to closure. Include each entry once and preserve selected bodies.
   Omitted bodies and their examples introduce no further dependencies.
4. Sort modules by ASCII name. Preserve declaration order within each.
   Write each header and declaration on one LF-terminated line. Remove comments
   and whitespace between tokens, preserving string literals.

`f(x:T):U;` means **body omitted**. A context supports local reasoning assuming
the signatures. Expand the selection to inspect behavior. Running examples
requires the actual implementations.

## 9. Implementation edge cases

| Fragment in a suitable module | Expected |
|---|---|
| `f():I={x=2;{true=>x;0}+3};` | `5`, local exit from inner block |
| `f():I?=some(fold([2,0,1],8,a,x:div(a,x)?));` | `none()`, propagation on the second element |
| `f():I?=mod(-7,3);` | `some(-1)` |
| `f():B=false&&f();` | `false`, no runtime recursion |
| `f(x:I):I={x=1;x};` | static error: shadowing |
| `f(xs:[I]):I=at(xs,0)?;` | static error: `I` cannot propagate `none()` |
| `f(x:I?):I=case(x){some(n):n};` | static error: missing `none` |
| `$p():I;f():I=p();` | static error: missing `~p` |
| `$p():I;f():I~p=0;` | static error: `p` is unreachable |
