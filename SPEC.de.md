# ai-lang 0.3 · Sprachspezifikation

[English](SPEC.md)

**Status:** Entwurf. Die normative Syntax steht in [ai.lark](ai.lark), die
Bedeutung steht hier. [CORE.txt](CORE.txt) ist die Kurzreferenz für Modelle.

## 1. Entwurfsziel

Die Arbeitseinheit ist eine **benannte Funktion**. Ein Modell soll ihren Rumpf
neu erzeugen oder ändern können, ohne zunächst alle Aufrufer und aufgerufenen
Funktionen zu lesen. Daher gilt:

1. Signaturen sind vollständig. Die Typprüfung eines Rumpfs benötigt keine
   anderen Rümpfe. Globale Auflösung hängt allein an Namen.
2. Im Rumpf entfallen rekonstruierbare Informationen, insbesondere lokale
   Typangaben, explizite Rückgaben am Blockende und Schleifenverwaltung.
3. Ein Ausschnitt mit ausgelassenen Rümpfen ist selbst parsebar. Er enthält
   die beobachtbaren Beispiele der ausgewählten Funktionen.

Das Ziel ist wenig zu erzeugender und erneut zu ladender Text bei korrekten
Änderungen. Kurze, stabile Fachnamen erhalten Hinweise auf die Bedeutung.
Ein einzelnes Sonderzeichen ist je nach Tokenizer teurer als ein ganzes Wort.
Die Syntax verwendet deshalb ASCII und vertraute Operatoren.

## 2. Quelltext und Namen

Ein Projekt ist eine endliche Menge von UTF-8-Dateien mit der Endung `.ai`.
Jede enthält ein Modul `@name;` gefolgt von null oder mehr Deklarationen.
Modulnamen sind projektweit eindeutig. Der Dateipfad hat keine Semantik.
Die Grammatik verwendet Lark mit `lexer="basic"` und Startregel `program`.
`stub` ist in Quelldateien verboten und nur in Kontexten (§ 8) erlaubt.

Leerzeichen, Tab, CR, LF und Kommentare ab `//` bis zum Zeilenende trennen
Tokens, außerhalb von Strings. Groß-/Kleinschreibung ist signifikant. Namen
beginnen mit einem ASCII-Buchstaben; danach sind ASCII-Buchstaben, Ziffern
und `_` erlaubt. Typen und Varianten beginnen groß, alle anderen Namen klein.
`true false case fold map keep sort dict parse Dict Set` sind Schlüsselwörter. Die Namen der Grundtypen,
Standardfunktionen und eingebauten Konstruktoren sind auf Modulebene reserviert.

Alle Deklarationen sind öffentlich. Eine Referenz ist lokal oder vollständig
qualifiziert, z. B. `bill::Line`, `bill::Invalid` oder `bill::total`.
Es gibt keine Suchpfade, impliziten Importe oder Überladungen. Pro Modul darf
jeder globale Name nur einmal vorkommen, einschließlich Varianten. Die
Deklarationsreihenfolge ist frei; direkte und gegenseitige Rekursion sind erlaubt.
Felder gehören zum jeweiligen Record. `server` ist als Modulname reserviert.
Eine qualifizierte Referenz `server::…` lädt [stdlib/server.ai](stdlib/server.ai).

## 3. Werte und Typen

Werte sind unveränderlich. Typgleichheit ist exakt. Es gibt keine impliziten
Konvertierungen, Subtypen, `null` oder beobachtbare Objektidentität.

| Schreibweise | Werte |
|---|---|
| `I` | Ganzzahlen beliebiger Präzision, dezimale Literale ohne führende Nullen |
| `D` | Festkommazahlen in Millionsteln mit beliebig großem ganzzahligen Anteil, z. B. `0.6` |
| `B` | `true`, `false` |
| `S` | Folgen von Unicode-Skalarwerten, ohne Normalisierung |
| `[T]` | endliche, geordnete, homogene Listen, z. B. `[1,2]` |
| `Dict[T]` | Zuordnung von `S` zu `T`, z. B. `dict("E":3,"H":2)` |
| `Set[T]` | Menge von Werten eines Typs `I`, `D` oder `S`, z. B. `set("HA","EU")` |
| `T?` | `some(x)` mit `x:T` oder `none()` |
| `T!E` | `ok(x)` mit `x:T` oder `err(e)` mit `e:E` |

Strings sind doppelt quotiert. Erlaubte Escapes sind `\"`, `\\`, `\n`, `\r`
und `\t`. Rohe Zeichen U+0000 bis U+001F sind verboten. `?` und `!` in Typen
bilden jeweils eine Schicht über Grundtypen, benannten Typen oder Sammlungen.
`[I?]!E` ist zulässig. Für weitere Schichten dient ein benannter Record.

```ai
@shape;
Point{x:I,y:I};
Shape=Origin|Dot(Point)|Group([Shape]);
```

Records und Variantentypen sind nominal: Ihre Identität ist `Modul::Typ`.
Feldnamen innerhalb eines Records sind eindeutig. `Point{x:3,y:4}` setzt
jedes Feld genau einmal in Deklarationsreihenfolge. `p.x` liest ein Feld
eines Records. Eine Variante hat null oder einen Nutzwert, etwa `Origin` oder
`Dot(p)`. Mehrere Werte lassen sich in einem Record bündeln. Rekursive
Typdeklarationen sind zulässig; konstruierte Werte sind immer endlich.

`p.{x:p.y,y:p.x}` ergibt einen neuen Record desselben Typs. Der Empfänger
und danach alle neuen Feldwerte werden von links nach rechts einmal ausgewertet.
Die Ausdrücke sehen den bisherigen Wert von `p`. Die Feldreihenfolge bleibt
erhalten. Unbekannte, doppelte und falsch typisierte Felder sind Fehler.

### Generische Records

```ai
@pairs;
Pair[Left,Right]{first:Left,second:Right};
Score=Pair[S,I];
points(s:Score):I=s.second;
#points(Score{first:"Ada",second:2})=2;
```

`Pair` ist eine Vorlage. Die großgeschriebenen Typparameter gelten nur für
die Feldtypen, sind eindeutig und dürfen weder reservierte Namen noch
Deklarationen des Moduls verdecken. Sie werden ohne Modulpräfix verwendet.
`Score=Pair[S,I];` erzeugt einen eigenen Record mit `first:S,second:I`.
Auch `pairs::Pair[S,I]` ist als Vorlage zulässig. Pro Parameter ist genau
ein gültiger Typ erforderlich. Die Ersetzung gilt rekursiv in Sammlungen,
Optionen und Ergebnissen. Die Regeln für `Set` gelten nach der Ersetzung.

Zwei verschieden benannte Spezialisierungen sind verschiedene Typen.
Für Signaturen, Literale und `parse` wird der konkrete Name verwendet.
`ctx` nimmt Vorlage und Spezialisierung auf. Direkte Typanwendungen in
Signaturen gehören nicht zu diesem Entwurf.

### Generische Varianten

```ai
@reading;
Choice[Left,Right]=First(Left)|Second(Right);
Reading=Choice[I,S](Amount,Reason);
Flag=Choice[B,S](Enabled,Disabled);
value(r:Reading):I=case(r){Amount(n):n,Reason(s):0};
#value(Amount(42))=42;
```

Es gelten die gleichen Regeln für Typparameter und Ersetzung wie bei
Records. Die Namen der Varianten einer Vorlage sind eindeutig und lokal.
Die Spezialisierung vergibt in derselben Reihenfolge neue Konstruktoren,
auch für Varianten ohne Nutzwert. Sie gehören zum spezialisierenden Modul.
Für Konstruktion, Muster und JSON gelten diese neuen Namen:
`Amount(42)` wird als `{"reading::Amount":42}` übertragen.

## 4. Funktionen und Typprüfung

`f(x:T,y:U):V=expr;` deklariert eine Funktion mit zwei Parametern. Argumente
sind positionell, Anzahl und Typen müssen stimmen. Funktionen sind keine Werte.
Der Rumpf muss den deklarierten Ergebnistyp haben. Das gilt auch für `T!E`:
ein Erfolg wird explizit als `ok(x)` konstruiert.

Parameter, lokale Bindungen, Muster- und Iterationsvariablen dürfen keine
bereits sichtbaren lokalen Namen verdecken. Eine Variable ist nur im
lexikalischen Gültigkeitsbereich sichtbar. Ein Aufruf `f(...)` bezeichnet
immer eine globale Funktion, einen Port oder ein eingebautes Konstrukt.

Für jeden Rumpf werden Typgleichungen aus Signatur und Ausdrücken gemeinsam
gelöst. Jede lokale Bindung hat genau einen monomorphen Typ. Für `[]`,
`none()`, `err(e)` und andere unvollständig bestimmte Werte liefert die
Umgebung die fehlenden Typen. Beispiel: `total([])` bestimmt den Elementtyp
aus `total(xs:[Line])`. Bei `len([])` allein bleibt er offen. Ein unlösbarer
oder nicht vollständig bestimmter Typ ist ein statischer Fehler. Die
Feldzugehörigkeit muss aus dem Typ des Empfängers folgen; es wird kein
Record anhand gleichnamiger Felder gesucht.

### Generische Funktionen

```ai
@lists;
first[T](xs:[T]):T?=at(xs,0);
#first([2,4])=some(2);
#first(["a","b"])=some("a");
head[T](xs:[T],other:T):T=case(first(xs)){some(v):v,none:other};
#head([],false)=false;
```

Für Typparameter hinter dem Funktionsnamen gelten die obigen Namensregeln.
Der Rumpf muss für beliebige, voneinander unabhängige Typen gültig sein.
`x==x` ist für `x:T` zulässig, `x+x` setzt einen bekannten Zahlentyp voraus.
Bei jedem Aufruf, auch in Rekursion und Beispielen, bestimmt die Typprüfung
die Typparameter neu aus Argumenten und erwartetem Ergebnis. Offene Typen
sind Fehler. Die exakte Effektmenge bleibt dabei unverändert.

Ports, externe Einstiegspunkte, Zieltypen von `parse` und Eingaben von `json`
erfordern konkrete Typen. Generische Funktionen können konkrete Ports
aufrufen. Als Einstiegspunkt eignet sich etwa `firstNumber(xs:[I]):I?=first(xs);`.
Beispiele dürfen eine generische Funktion direkt testen.

## 5. Auswertung

Auswertung ist strikt, von links nach rechts, jeder ausgewertete Operand genau
einmal. Ausnahmen sind Kurzschluss, Zweigauswahl und vorzeitige Rückgabe.
Es gibt keinen veränderlichen Speicher im Sprachkern. Rekursion kann divergieren.
Ressourcenerschöpfung und Hostfehler sind Abbrüche der Ausführungsumgebung.

### Blöcke

```ai
@math;
abs(n:I):I={n<0=>-n;n};
distance(x:I,y:I):I={d=x-y;abs(d)};
```

Ein Block besteht aus null oder mehr Schritten und einem letzten Ausdruck
ohne Semikolon. `x=e;` bindet das Ergebnis von `e` ab dem nächsten Schritt
bis zum Blockende. `b=>e;` verlangt `b:B`. Bei `true` liefert der **Block**
sofort den Wert von `e`. Bei `false` wird `e` übersprungen. Nur wenn kein
Zweig zutrifft, wird der letzte Ausdruck ausgewertet. Alle Zweigwerte und
der letzte Ausdruck haben denselben Typ. `{false=>1;2}+3` ergibt `5`.

### Operatoren

Absteigend nach Bindungsstärke; Postfix und wiederholbare Infixoperatoren
assoziieren links, Präfixoperatoren rechts. Klammern überschreiben die Ordnung.

| Operatoren | Semantik |
|---|---|
| `.feld` `.{…}` `?` | Feldzugriff, Record-Update, Weitergabe eines Fehlschlags |
| `!` `-` (Präfix) | boolesche Negation, numerische Negation |
| `*` | Multiplikation |
| `+` `-` `++` | Addition/Subtraktion; Verkettung zweier `S` oder zweier `[T]` |
| `==` `!=` `<` `<=` `>` `>=` | Gleichheit/Ungleichheit gleicher Typen; Ordnung für `I` und `D`; nicht verkettbar |
| `&&` | `B`, rechte Seite nur bei `true` links |
| `\|\|` | `B`, rechte Seite nur bei `false` links |

Gleichheit ist strukturell. Bei Varianten zählen Tag und ggf. Nutzwert, bei
Listen Länge und Elemente in Reihenfolge, bei Text die exakte Skalarwertfolge.
Bei Mengen und Dictionaries zählt der Inhalt, unabhängig von der Einfügereihenfolge.

Numerische Operanden müssen einheitlich `I` oder `D` sein. `decimal(i)` wandelt
`I` verlustfrei in `D` um. Ein Dezimalliteral hat einen Punkt und eine bis sechs
Nachkommastellen. Addition und Subtraktion sind exakt. Multiplikation und
`div` schneiden bei `D` nach der sechsten Stelle in Richtung null ab.
`div(1.0,3.0)` ergibt `some(0.333333)`, `div(1.0,0.0)` ergibt `none()`.
`str(d)` entfernt überflüssige Nullen, belässt mindestens eine Nachkommastelle
und normalisiert negatives Null auf `0.0`. `mod` ist nur für `I` definiert.

### Weitergabe und Fallunterscheidung

`e?` entnimmt `some(x)` oder `ok(x)` den Wert `x`. Bei `none()` bzw.
`err(v)` beendet es die **umschließende Funktion**, auch mitten in einem
Block, Argument oder `fold`. Es gibt genau `none()` bzw. `err(v)` zurück.
Der Funktionsergebnistyp muss dafür `U?` bzw. `U!E` mit demselben Fehlertyp
`E` sein. `U` darf vom entnommenen Typ abweichen. Vorherige externe Zugriffe
werden nicht rückgängig gemacht.

```ai
@summary;
first(xs:[I]):I=case(at(xs,0)){some(n):n,none:0};
twice(xs:[I]):I?=some(2*at(xs,0)?);
#first([])=0;
#twice([])=none();
```

`case(e){...}` wertet `e` einmal aus. Die Arme müssen jede Variante des
Typs genau einmal abdecken. Ein Tag mit Nutzwert bindet ihn an einen Namen,
der nur im zugehörigen Arm gilt. Tags ohne Nutzwert stehen im Muster ohne
Klammern, auch `none`. Nur der passende Arm wird ausgewertet. Alle Arme haben
denselben Ergebnistyp. Es gibt keinen impliziten Standardfall.

### Listen und Standardfunktionen

`xs:[T]` wird einmal ausgewertet. Die folgenden Formen sind Teil der Syntax.
Sie verarbeiten die Elemente in Listenreihenfolge. Die Namen rechts der
letzten Kommas vor `:` sind ausschließlich im Körper `e` gebunden.

| Ausdruck | Bedeutung |
|---|---|
| `map(xs,x:e)` | für jedes `x:T` ein `e:U`, Ergebnis `[U]` |
| `keep(xs,x:e)` | alle `x:T` mit `e:B` gleich `true`, Ergebnis `[T]` |
| `fold(xs,z,a,x:e)` | `z:U` einmal nach `xs` auswerten, `a` anfangs `z`, je `x:T` durch `e:U` ersetzen, letztes `a` liefern |
| `sort(xs,x:e)` | Schlüssel `e` vom Typ `I`, `D` oder `S` einmal je Element in Eingabereihenfolge berechnen, stabil aufsteigend sortieren |

Auf leeren Listen liefern `map`, `keep` und `sort` leere Listen, `fold` liefert `z`.
Die Körper sind Teil der umschließenden Funktion. Es existiert keine implizite
Parallelität.

| Eingebaut | Ergebnis |
|---|---|
| `len(xs)` / `len(s)` | `I`, Anzahl Elemente bzw. Unicode-Skalarwerte |
| `at(xs,i)` | `T?`, nullbasiert; `none()` für `i<0` oder `i>=len(xs)` |
| `replace(xs,i,v)` / `removeAt(xs,i)` | `[T]?`, Kopie mit ersetztem bzw. entferntem Element; ungültige Indizes wie bei `at` |
| `slice(xs,i,n)` | Liste oder Text desselben Typs ab Index `max(i,0)` mit höchstens `max(n,0)` Elementen bzw. Skalarwerten |
| `reverse(xs)` | Liste in umgekehrter Reihenfolge |
| `div(a,b)` / `mod(a,b)` für `I` | `I?`, für `b==0` jeweils `none()`, sonst Quotient `q` Richtung null bzw. Rest `a-q*b` |
| `range(n)` | `[I]`, alle `i` mit `0<=i<n` aufsteigend |
| `str(i)` | `S`, dezimales `I`, nur negative Werte mit Vorzeichen, keine führenden Nullen |
| `join(ss,sep)` | `S`, verbindet `[S]` mit `sep:S` zwischen Elementen; für `[]` ergibt sich `""` |

Indizes und Längen haben Typ `I`. Textschlüssel werden nach Unicode-Skalarwerten
lexikografisch sortiert. Bei gleichem Schlüssel bleibt die Eingabereihenfolge erhalten.

### Dictionaries und Mengen

`dict(k:v,…)` wertet die Einträge von links nach rechts aus. Bei mehrfachem
Schlüssel gilt der letzte Wert. `set(x,…)` entfernt Duplikate. Bei `dict()` und
`set()` muss der Kontext den fehlenden Typ bestimmen. Alle Änderungen liefern
neue Werte. `keys`, `vals` und `members` liefern Listen in aufsteigender
Schlüssel- bzw. Elementreihenfolge.

| Ausdruck | Ergebnis |
|---|---|
| `lookup(d,k)` | `T?`, `none()` bei fehlendem Schlüssel |
| `put(d,k,v)` / `omit(d,k)` | `Dict[T]`, Eintrag setzen bzw. falls vorhanden entfernen |
| `keys(d)` / `vals(d)` | `[S]` bzw. `[T]` in korrespondierender Reihenfolge |
| `incl(s,x)` / `excl(s,x)` | `Set[T]`, Element hinzufügen bzw. entfernen |
| `members(s)` | `[T]`, eindeutige Elemente |
| `len(c)` / `has(c,x)` | Anzahl bzw. Mitgliedschaft bei Liste, Menge oder Dictionary (dort Schlüssel) |

### JSON

`json(x)` serialisiert einen typisierten Wert als kompakten JSON-Text.
`parse(T,s)` akzeptiert als `T` einen Grundtyp, benannten Typ oder eine
Sammlung. Es liefert `some(v)` vom Typ `T?` oder `none()` bei ungültigem JSON
oder abweichender Datenform. Records verlangen exakt die deklarierten Felder.

`S` und `B` entsprechen JSON-Strings und Booleans. `I` wird innerhalb von
signed int64 als Zahl, sonst als Dezimalstring geschrieben. `D` wird immer
als String im Format `str(d)` geschrieben. Mengen und Listen verwenden Arrays,
Dictionaries Objekte, auch wenn sie leer sind. Bei der Ausgabe folgen
Recordfelder ihrer Deklaration, Dictionary-Schlüssel und Mengen ihrer Sortierung.
Varianten sind Objekte mit genau einem qualifizierten Tag als Schlüssel und
dem Nutzwert oder `null`. Die eingebauten Tags heißen `some`, `none`, `ok`, `err`.

```ai
@ranking;
Card{id:S,cost:D};
cheapest(xs:[Card]):Card?=at(sort(xs,c:c.cost),0);
discount(c:Card):Card=c.{cost:c.cost*0.9};
#discount(Card{id:"HA",cost:1.5})=Card{id:"HA",cost:1.35};
```

## 6. Externe Zugriffe

Das Standardmodul [server](stdlib/server.ai) definiert die Schnittstelle für
HTTP-Handler `(server::Request):server::Response` oder
`(server::Request):server::WebResponse`. `server::header` erwartet
einen kleingeschriebenen Namen. `server::reply` übernimmt Statuscode und
fertigen JSON-Text. `server::problem` erzeugt `{"error":"…"}`.
Für `WebResponse` bestimmt das Feld `html:B` den Medientyp: `server::html`
liefert HTML (`true`), `server::data` JSON (`false`), jeweils als UTF-8.
Beide übernehmen Status und fertigen Text. HTML-Inhalte aus externen
Eingaben müssen vor dem Einfügen für den jeweiligen Kontext maskiert werden.
Die integrierten Hosts stellen diese Ports bereit:

| Port | Bedeutung |
|---|---|
| `server::now()` | Unixzeit in Millisekunden |
| `server::random(limit)` | gleichverteiltes `I?` von 0 bis ausschließlich `limit`, `none()` außerhalb `1..2^63-1` für das Limit |
| `server::load(key)` | `server::Entry?` mit Version und Textdaten eines Schlüssels |
| `server::save(key,expected,data)` | atomar genau bei Version `expected` speichern und die Version um eins erhöhen; `0` bedeutet Neuanlage. Bei Konflikt `false`, unveränderter Stand. |

Eine Version ist eine positive 64-Bit-Ganzzahl. Die Atomarität gilt pro
Schreibvorgang auf einen Schlüssel. Mehrere Portaufrufe bilden keine gemeinsame
Transaktion. Hostfehler wie eine nicht lesbare Datenbank brechen den Aufruf ab.

`$load(id:S):[Line]!Fault;` ist ein **Port**. Die Laufzeitumgebung stellt
die Implementierung bereit. Seine Signatur enthält keine `~`-Liste. Der Host
muss für jeden erreichbaren Port eine typgerechte Implementierung bereitstellen.
Erwartbare Fehler erscheinen im Ergebnistyp.

`~load,log` in einer Funktionssignatur nennt genau die Menge der erreichbaren
Ports, ohne Duplikate. Fehlendes `~` bedeutet die leere Menge. Für jede
Funktion `f` gilt:

```text
P(f) = direkt in f aufgerufene Ports ∪ ⋃ P(g) für alle Aufrufe f → g
```

Es gilt der kleinste Fixpunkt über den syntaktischen Aufrufgraphen,
einschließlich aller Zweige. Die Reihenfolge in der Signatur ist irrelevant.
Beim Prüfen eines einzelnen Rumpfs werden die deklarierten Mengen der
aufgerufenen Funktionen verwendet. Beim Prüfen des Gesamtprojekts müssen
sie dem Fixpunkt entsprechen. So lässt sich auch bei Rekursion kein
unbenutzter Port durch zirkuläre Deklarationen rechtfertigen.

Nur Ports dürfen mit der Außenwelt interagieren. Zeit, Zufall, Netzwerk und
Dateien haben keine Sonderstellung. Es gibt keine implizite Startfunktion:
Der Host ruft eine qualifizierte Funktion mit typisierten Werten auf.

## 7. Beispiele als prüfbare Verträge

`#f(args)=wert;` spezifiziert einen Test für eine Funktion desselben Moduls.
Argumente und Sollwert sind geschlossene Daten: Literale, negative Zahlen,
Listen, Mengen, Dictionaries sowie Record-, Varianten-, Options- und Resultatkonstruktoren mit
solchen Daten. Die Funktionssignatur bestimmt ihre Typen.

```ai
@counter;
$read(key:S):I?;
next(key:S):I?~read=some(read(key)?+1);
#next("a")=some(8)~[read("a")=some(7)];
#next("b")=none()~[read("b")=none()];
```

Die optionale Liste nach `~` ist ein geordnetes Protokoll aus Portaufrufen
mit geschlossenen Eingaben und Antworten. Ohne Liste gilt `[]`. Jeder Test
beginnt mit seinem eigenen Protokoll. Ein Aufruf muss zum nächsten Eintrag
in Portidentität und Argumentwerten passen. Dann wird der Eintrag verbraucht
und seine Antwort geliefert. Es erfolgt kein echter externer Zugriff.
Ein Test besteht genau dann, wenn er regulär terminiert, der Ergebniswert
dem Sollwert gleicht und das Protokoll exakt eingehalten und aufgebraucht ist.
Ein abgebrochener Test gilt nie als bestanden.

## 8. Kontextformat

Für eine nichtleere Auswahl qualifizierter Funktionen definiert `ctx` folgenden
Ausschnitt. Er benutzt die Startregel `context` aus `ai.lark`.

1. Übernimm die ausgewählten Funktionen vollständig und alle zugehörigen `#`-Fälle.
2. Löse globale Referenzen darin auf. Übernimm Records, Variantentypen samt
   allen Varianten sowie Ports vollständig. Bei einer referenzierten Variante
   übernimm den zugehörigen Typ. Für andere Funktionen übernimm nur die
   Signatur mit abschließendem `;`.
3. Wiederhole Schritt 2 für die aufgenommenen Teile bis zum Abschluss.
   Jeder Eintrag erscheint einmal. Ein ausgewählter Rumpf bleibt immer erhalten.
   Ausgelassene Rümpfe und ihre Beispiele erzeugen keine weiteren Abhängigkeiten.
4. Sortiere die enthaltenen Module nach ASCII-Namen und erhalte die
   Deklarationsreihenfolge pro Modul. Schreibe Modulheader und Deklarationen
   jeweils in eine Zeile mit abschließendem LF. Entferne Kommentare und
   Leerraum zwischen Tokens. Bewahre Stringliterale unverändert.

`f(x:T):U;` bedeutet **Rumpf ausgelassen**. Ein solcher Ausschnitt ist eine
Arbeitsansicht. Er reicht für die lokale Typprüfung unter Annahme der
Signaturen. Für Verhaltensfragen können weitere Funktionen zur Auswahl
hinzukommen. Zum Ausführen der Beispiele werden die Implementierungen benötigt.

## 9. Grenzfälle für Implementierungen

| Fragment im jeweils passenden Modul | Erwartung |
|---|---|
| `f():I={x=2;{true=>x;0}+3};` | `5`, der innere Block endet lokal |
| `f():I?=some(fold([2,0,1],8,a,x:div(a,x)?));` | `none()`, Abbruch beim zweiten Element |
| `f():I?=mod(-7,3);` | `some(-1)` |
| `f():B=false&&f();` | `false`, keine Rekursion zur Laufzeit |
| `f(x:I):I={x=1;x};` | statischer Fehler: Name verdeckt |
| `f(xs:[I]):I=at(xs,0)?;` | statischer Fehler: `I` kann `none()` nicht weitergeben |
| `f(x:I?):I=case(x){some(n):n};` | statischer Fehler: `none` fehlt |
| `$p():I;f():I=p();` | statischer Fehler: `~p` fehlt |
| `$p():I;f():I~p=0;` | statischer Fehler: `p` ist unerreichbar |
