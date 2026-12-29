# ai-lang

[English](README.md) · [Downloads](https://github.com/thirsch/ai-lang/releases/latest) · [Projektseite](https://ai-lang.thirsch.de/de)

**Neu in 0.7.0:** `./ai lint . --format auto` vergleicht kompaktes JSON,
gruppiertes JSON und TOON für jede Antwort. Die CLI minimiert offline die
UTF-8-Bytes und mit `--encoding o200k_base` und optionalem Tokenizer die
Tokenzahl. Der [Leitfaden](docs/ai-workflow.de.md#antwortformate-ab-070)
erklärt die Formate und zeigt, wie ein Agent sie einliest.

Ein Agent kann eine Funktion mit einem Kontextbudget laden,
Änderungen im Speicher prüfen und gezielt die betroffenen Tests ausführen.
Der [Leitfaden](docs/ai-workflow.de.md) zeigt den Ablauf mit `ai agent`.
`std:toon` verarbeitet Listen aus Texten oder ganzen Zahlen.

Der [Sprachserver](docs/tooling.md) liefert Editoren
Diagnosen, Definitionen und den Kontext einzelner Funktionen. Der Debugger
zeigt Variablen und Aufrufe. Die Pakete `std:lists`, `std:dates` und
`std:math` sind im SDK enthalten. Aus der [öffentlichen Registry](docs/packages.md)
kannst du ein Bestellbeispiel installieren:

```sh
./ai init ../shop
./ai add orders@0.1.0 --registry public --project ../shop
./ai debug ../shop orders::report '[[{"sku":"A","qty":2,"cents":70}]]' -b orders::add
```

Gib `locals` und danach `continue` ein. Die zwei Artikel kosten zusammen
140 Cent. Der [Vergleich](docs/benchmarks.md) prüft die Ergebnisse mit
Python und JavaScript.

Der [Compiler](docs/compiler.md) übersetzt `.ai` in
Bytecode oder native Programme. Das [Offline-SDK](docs/sdk.md) enthält
alle Werkzeuge für Linux (x64 und ARM64), macOS (Intel und Apple Silicon)
oder Windows (x64). Wähle das passende ZIP und prüfe es anhand der
[SHA-256-Prüfsummen](https://github.com/thirsch/ai-lang/releases/latest/download/SHA256SUMS).
Im entpackten SDK oder nach der Einrichtung aus dem Quellcode:

```sh
./ai init ../gruss
./ai test ../gruss --vm
./ai build ../gruss
./ai exec ../gruss/build/app.pyz
```

Das erzeugte Programm läuft auch mit `python3 ../gruss/build/app.pyz`.
Die eigenständige CLI bringt Python mit. Sie kann ein Programm ohne separate
Python-Installation kompilieren und ausführen.

Mit Go ab 1.22 auf dem Build-Rechner liefert `./ai build ../gruss --native`
eine eigenständig ausführbare Datei `../gruss/build/app`. Sie enthält die
Laufzeit und braucht am Ziel weder Go noch Python oder PHP. Weitere Neuerungen
sind [generische Records](samples/generics/pairs.ai), [Funktionen und Varianten](samples/generics/collections.ai),
[Paketregistrys](docs/packages.md),
die Bibliotheken `std:stats` und `std:text` sowie die [VS-Code-Erweiterung](editors/vscode/).

`./ai build-vm` erzeugt eine eigenständige VM für `.pyz`-Programme.
Mit `./ai build demo table::handle --native --http -o build/table` und
`./build/table --db build/table.sqlite` läuft die Demo unter
`http://127.0.0.1:8080/table`. Für SQLite braucht der Build Go ab 1.26 und
beim ersten Mal die festgelegten Module. Das [Offline-SDK](docs/sdk.md)
enthält die Werkzeuge und Abhängigkeiten.

**ai-lang 0.7.0 · Experimentelle Programmiersprache für KI-Agenten.**
Jede Funktion hat eine vollständige Signatur und kann eigene Testfälle tragen.
Ein Modell kann gezielt eine Funktion laden und die Implementierungen ihrer
Abhängigkeiten zunächst auslassen.

Der Referenzinterpreter führt `.ai` direkt mit Python ab 3.10 aus. PHP ist optional.

```sh
git clone https://github.com/thirsch/ai-lang.git
cd ai-lang
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./ai test hello
./ai run hello hello::greet '["World"]'
./ai serve starter/src home::handle --port 8080
```

Öffne http://127.0.0.1:8080/ für deine erste Seite. Die
[deutsche Sprachspezifikation](SPEC.de.md) erklärt die Syntax.

```ai
@store;
$load(id:S):[bill::Line]!bill::Fault;
quote(id:S):I!bill::Fault~load=bill::total(load(id)?);
#quote("b")=err(bill::Missing("b"))~[load("b")=err(bill::Missing("b"))];
```

`quote` erhält Text, liefert eine Ganzzahl oder `bill::Fault` und darf auf
`load` zugreifen. `?` reicht einen Ladefehler sofort weiter. Der `#`-Fall
legt für einen fehlenden Eintrag sowohl den erwarteten Rückgabewert als auch
den exakten externen Aufruf fest.

| Datei | Zweck |
|---|---|
| [CORE.txt](CORE.txt) | kompakte Sprachreferenz für den Modellkontext |
| [SPEC.md](SPEC.md) | normative Semantik, Typregeln und Grenzfälle |
| [ai.lark](ai.lark) | maschinenlesbare Grammatik für Quelltext und Kontext |
| [examples/](examples/) | zusammenhängendes Beispiel: Berechnung, Datenzugriff, Ausgabe |
| [website/](website/) | Projektseite in ai-lang mit drei ausführbaren Beispielen |
| [demo/table.ai](demo/table.ai) | HTTP-Demo mit Kartenzügen und versionsgeprüftem Speichern |
| [stdlib/server.ai](stdlib/server.ai) | Standardmodul für HTTP, SQLite, Zeit und Zufall |
| [tests/fixtures/features.ai](tests/fixtures/features.ai) | ausführbare Beispiele der Sprachmittel aus 0.2 |
| [ai.py](ai.py) | Kommandozeile, Namensauflösung und Kontextauswahl |
| [language.py](language.py) · [checking.py](checking.py) | gemeinsamer Syntaxbaum, Typinferenz und Effektprüfung |
| [interpreter.py](interpreter.py) | Interpreter, Portaufrufe und Testprotokolle |
| [transpiler.py](transpiler.py) · [runtime.php](runtime.php) | PHP-Codeerzeugung, Hilfsfunktionen und optionale CLI |
| [jit/](jit/README.md) | eigenständiger PHP-Transpiler mit Modulcache und ALL-INKL-Webstub |

## Neu in 0.3: `.ai` direkt auf dem Webserver

Der [PHP-Webstub](jit/public/index.php) übersetzt beim ersten HTTP-Aufruf
die Dateien aus einem privaten `src/`-Verzeichnis. Ändert sich ein
Funktionsrumpf, wird nur sein Modul neu übersetzt. Schnittstellenänderungen
lösen eine erneute Prüfung der abhängigen Module aus. Bei einem Syntax- oder
Typfehler bleibt die letzte erfolgreich erstellte Version aktiv.

Der Server braucht PHP ab 8.1 (64 Bit). Der PHP-Transpiler und die
Python-Werkzeuge verwenden denselben Sprachentwurf 0.3.

```sh
php jit/cli.php build examples build/cache
php jit/cli.php build examples build/cache   # "rebuilt": []
php jit/cli.php test examples build/cache
php jit/cli.php run examples build/cache bill::total '[[{"qty":2,"cents":70}]]'
```

**[ALL-INKL: SSH-Deployment, Einrichtung und Rollback](docs/deployment/all-inkl.md)**

`bash deploy/build.sh` prüft das Projekt und erzeugt lokal `dist/<ID>/release.zip`
mit SHA-256-Datei. Der Upload ist ein eigener, expliziter Schritt.
Das SSH-Release enthält die [Projektseite](https://ai-lang.thirsch.de/).
`website/site.ai` verarbeitet HTTP-Anfragen, `page.ai` erzeugt das HTML und
`numbers.ai` berechnet die Beispiele. Nur Zahlenlisten werden übertragen.
Die Seite nimmt keinen ausführbaren Code entgegen und braucht keine Datenbank.

```sh
./ai test website
./ai run website numbers::sum '[[12,18,12]]'
./ai ctx website numbers::sum
.venv/bin/python -m tools.preview
```

Zur lokalen Vorschau das Release in ein leeres Verzeichnis außerhalb des
Projekts entpacken und dort `php -S 127.0.0.1:8080 -t public` starten.
Die Seitenvorschau benötigt keine Health-Zugangsdaten.
Für die [einfache SFTP-Installation und Cache-Dokumentation](jit/README.md)
gibt es weiterhin das separate [Demo-Paket](tools/pack_jit.py).

## Ausführen

Python ab 3.10. Für die erzeugte Datei genügt 64-Bit-PHP ab 8.1 mit
Standardmodulen. Der Transpiler selbst braucht kein installiertes PHP.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./ai check examples
./ai test examples
./ai run examples bill::total '[[{"qty":2,"cents":70}]]'
./ai transpile examples -o app.php
php -r 'require "app.php"; echo json_encode(AiLang\bill\total([["qty"=>2,"cents"=>70]]));'
```

Interpreter und PHP liefern `{"ok":140}`. Die äußere Liste der CLI-Eingabe
enthält die Funktionsargumente. `total` erhält ein einziges Argument, eine
Liste von Rechnungspositionen. Für parameterlose Funktionen entfällt das
Argument `[]`.

`./ai` verwendet die lokale `.venv`, andernfalls `python3`. Alternativ lässt
sich `python ai.py` im aktivierten Python-Environment aufrufen. Als Quelle
dient eine einzelne `.ai`-Datei oder ein Verzeichnis mit allen benötigten
Modulen. Das Werkzeug durchsucht Verzeichnisse rekursiv.

`check`, `test`, `run`, `serve` und `transpile` prüfen zunächst das gesamte Projekt,
einschließlich der Typen der `#`-Fälle und Portprotokolle. `test` führt die
Fälle aus. Fehler liefern einen Exitcode ungleich null. Ohne `-o` schreibt
`transpile` den PHP-Quelltext auf die Standardausgabe.

## Neu in 0.2

| Aufgabe | Ausdruck |
|---|---|
| Nachschlagen und ergänzen | `lookup(dict("HA":11),"HA")`, `put(scores,"EU",2)` |
| Eindeutige Karten | `incl(set("HA","EU"),"HA")` |
| Record unveränderlich aktualisieren | `t.{version:t.version+1,played:t.played++[card]}` |
| Listen und Text | `slice(card,1,2)`, `replace(hand,i,c)`, `removeAt(hand,i)`, `reverse(xs)` |
| Stabil nach berechnetem Schlüssel sortieren | `sort(hand,c:c.cost)` |
| Mit sechs Dezimalstellen rechnen | `0.6+div(decimal(n),16.0)?` |
| Typisiertes JSON | `json(move)`, `parse(Move,req.body)` |

Die genauen Typen, Fehlerfälle und Regeln zur Reihenfolge stehen in der
[Sprachspezifikation](SPEC.md). Bei der Migration von 0.1 die neuen
Schlüsselwörter, Funktionsnamen und das reservierte Modul `server` beachten.

## Einen Kartentisch lokal starten

Die [Demo](demo/table.ai) hat eine Hand, eine Liste gespielter Karten und eine
Versionsnummer. Ein zweiter Zug mit einer bereits verbrauchten Version liefert
HTTP 409. `server::save` prüft die Version im selben SQLite-Schreibvorgang.

```sh
./ai test demo
./ai serve demo table::handle --db table.sqlite --port 8080
```

In einem zweiten Terminal:

```sh
curl http://127.0.0.1:8080/table
curl -H 'Content-Type: application/json' -d '{"version":0,"card":"HA"}' \
  http://127.0.0.1:8080/play
```

Für dieselbe Demo unter PHP den Python-Server stoppen und im Projektverzeichnis
folgende Befehle ausführen. PHP benötigt für `server::load` und `server::save`
zusätzlich **PDO SQLite** oder **SQLite3**. `AI_DB` muss ein absoluter Pfad
außerhalb des öffentlich erreichbaren Verzeichnisses sein.

```sh
mkdir -p build/public
./ai transpile demo --http table::handle -o build/public/index.php
AI_DB="$PWD/table.sqlite" php -S 127.0.0.1:8080 -t build/public build/public/index.php
```

Beide Hosts nutzen dasselbe Datenformat. `GET /table` zeigt daher auch nach
dem Wechsel den zuvor gespielten Zug. Für die lokal eingerichtete PHP-Version
kann `php` durch `.venv/bin/php` ersetzt werden.

Der Handler nimmt `server::Request` entgegen (`method`, Pfad ohne Query,
kleingeschriebene Header, UTF-8-Body bis 1 MiB) und liefert `server::Response`
mit Status und JSON-Text. Für gemischte HTML- und JSON-Routen gibt es
`server::WebResponse` mit `server::html` und `server::data`.
Die vier eingebauten Ports sind `load`, `save`,
`now` und `random` im Modul `server`. `--http` und `--cli` sind alternative
Ausgabeformen. Der Entwicklungsserver bindet an `127.0.0.1`. Die Demo hat
keine Benutzeranmeldung oder Sitzplatzprüfung und ist nur für lokale Tests gedacht.

## PHP als Bibliothek

Die generierte Ausgabe `app.php` enthält direkt aufrufbare Funktionen
und die tatsächlich verwendeten Hilfsfunktionen. `bill::total` wird zu
`AiLang\bill\total`. Die Funktionen erhalten PHP-Typdeklarationen. Die
statische Typprüfung läuft beim Übersetzen. Eine CLI, Testdaten und Tabellen
für die dynamische Namensauflösung entfallen.

```php
<?php
require 'app.php';

$result = AiLang\bill\total([['qty' => 2, 'cents' => 70]]);
echo $result['ok']; // 140

$load = fn(string $id) => $id === 'a'
    ? ['ok' => [['qty' => 2, 'cents' => 70]]]
    : ['err' => ['bill::Missing' => $id]];
echo AiLang\view\show('a', $load); // 140 ct
```

Ports sind zusätzliche `callable`-Parameter nach den regulären Argumenten,
alphabetisch nach qualifiziertem Portnamen sortiert. Reine Funktionen haben
keine Portparameter. Bei PHP-Schlüsselwörtern oder Namenskollisionen ergänzt
der Generator ein Suffix.

Direkte PHP-Aufrufe setzen wohlgeformte Daten voraus. Verwende Listen mit
fortlaufenden Indizes ab null und assoziative Arrays für Records in
Deklarationsreihenfolge sowie für Varianten. Für `I` verwende PHP-`int`
innerhalb des 64-Bit-Bereichs und kanonische Dezimalstrings außerhalb.
Der Standardmodus bewahrt die unbegrenzte Genauigkeit von `I`.

### Optionale Ausgabevarianten

```sh
./ai transpile examples --native-int -o app.native.php
./ai transpile examples --cli -o app.cli.php
php app.cli.php test
php app.cli.php run bill::total '[[{"qty":2,"cents":70}]]'
```

- **`--native-int`** erzeugt direkte PHP-Arithmetik wie in
  `app.native.php`. Voraussetzung: Alle Eingaben, Zwischenwerte
  und Ergebnisse passen in vorzeichenbehaftete 64-Bit-Ganzzahlen. Der
  Transpiler weist zu große Literale zurück. Bei einem Überlauf zur Laufzeit
  kann PHP auf Gleitkommazahlen wechseln oder einen Fehler auslösen.
- **`--cli`** ergänzt JSON-Ein-/Ausgabe, die `#`-Tests und die bisherige
  Schnittstelle `AiLang\run` mit Prüfung der Hostdaten. Die übersetzten
  Funktionen bleiben direkt aufrufbar. Beide Optionen sind kombinierbar.

Die Varianten definieren dieselben Funktionen. Binde pro Prozess nur eine
Variante eines Projekts ein.

## Ein- und Ausgabe

| ai-lang | JSON |
|---|---|
| `I`, `S`, `B` | Ganzzahl, Text, Boolean |
| `D` | Dezimalstring, z. B. `"1.25"` |
| `[T]`, Record | Array, Objekt mit allen Feldern |
| `Dict[T]`, `Set[T]` | Objekt mit Textschlüsseln, sortiertes Array ohne Duplikate |
| Option | `{"some":3}` oder `{"none":null}` |
| Resultat | `{"ok":140}` oder `{"err":{"bill::Empty":null}}` |
| eigene Variante | `{"bill::Missing":"a"}`; ohne Nutzwert steht rechts `null` |

Für ganze Zahlen außerhalb des vorzeichenbehafteten 64-Bit-Bereichs einen
Dezimalstring verwenden. Beide Laufzeiten geben sie als Dezimalstrings aus.
Die Standardausgabe benötigt dafür weder GMP noch BCMath. Direkte PHP-Aufrufe
verwenden für Dictionaries nach Schlüssel sortierte assoziative Arrays, für
Mengen aufsteigend sortierte Listen und für `D` kanonische Dezimalstrings.
`--native-int` betrifft nur `I`.

### Externe Zugriffe

In der CLI ist ein Portaufruf nur mit passendem Protokoll möglich.
`--replay` erhält eine geordnete Liste aus `[Portname, Argumente, Antwort]`.
Unerwartete Aufrufe und unverbrauchte Antworten sind Fehler.

```sh
./ai run examples view::show '["a"]' --replay \
  '[["store::load",["a"],{"ok":[{"qty":2,"cents":70}]}]]'
```

Mit `--cli` können PHP-Hosts die Funktion auch über ihren ai-lang-Namen
aufrufen und Ports nach Namen zuordnen:

```php
<?php
require 'app.cli.php';
echo AiLang\run('view::show', ['a'], [
    'store::load' => fn(string $id) => $id === 'a'
        ? ['ok' => [['qty' => 2, 'cents' => 70]]]
        : ['err' => ['bill::Missing' => $id]],
]); // 140 ct
```

Die Laufzeiten setzen keine Ausführungszeit- oder Speichergrenzen für Programme;
tiefe Rekursion und große Datenmengen unterliegen den Grenzen des Hosts.

## Mit einem Modell arbeiten

```sh
./ai ctx examples store::quote
```

Für eine Änderung an `quote` genügen als Einstieg die Kurzreferenz und die
Ausgabe des letzten Befehls. Sie enthält auch die Definitionen von `Line` und
`Fault` sowie die Signatur `total(xs:[Line]):I!Fault;`. Um die Berechnung
selbst zu untersuchen, kann das Modell den Kontext erweitern:

```sh
./ai ctx examples store::quote bill::total
```

`ctx` schreibt eine Arbeitsansicht auf die Standardausgabe. Änderungen gehören
in die jeweilige `.ai`-Quelldatei. Für die Kontextauswahl reichen korrekte
Syntax und auflösbare globale Referenzen. Dadurch funktioniert sie auch
während einer noch unvollständigen Typänderung.

## Wie viel muss das Modell erneut lesen?

Gemessen mit `o200k_base` an den sechs Funktionen der drei Beispielmodule:

| Eingabe | Tokens |
|---|---:|
| Kurzreferenz, einmalig | 622 |
| Alle Quelldateien | 481 |
| Alle Funktionen im kompakten Kontextformat | 472 |
| Nur `store::quote` samt Typen, Signaturen und Fällen | 129 |
| Einzelne Funktion, je nach Auswahl | 64–141 |

Bei `quote` spart die Auswahl rund **73 %** gegenüber dem vollständigen
kompakten Beispiel. Die Kurzreferenz ist in beiden Zahlen ausgeklammert.
Das misst Kontextgröße an einem kleinen Projekt. Aussagen über Fehlerrate
oder Entwicklungsgeschwindigkeit erfordern weitere Tests mit Modellen.

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m pip install tiktoken==0.14.0  # nur für die Messung
.venv/bin/python -m tools.measure
```

Ist `php` im `PATH` oder unter `.venv/bin/php`, prüfen die Tests zusätzlich die Syntax der erzeugten
PHP-Dateien, die PHP-Schnittstelle und die Ausführung derselben Fälle auf
beiden Laufzeiten.
