# Eine Funktion mit einem KI-Agenten ändern

[English](ai-workflow.md)

Die Aufgabe: `store::quote` soll bei einer leeren ID einen Fehler zurückgeben,
ohne den Speicher abzufragen. Gib dem Modell einmal `CORE.txt` und danach nur
den benötigten Ausschnitt. Die folgenden Befehle funktionieren im Quellcode
und im entpackten Beispielprojekt ab 0.6.0.

```sh
./ai ctx examples store::quote --budget 350 --json
./ai impact examples store::quote
./ai edit examples store::quote <<'JSON'
{"body":"{id==\"\"=>err(bill::Missing(\"\"));bill::total(load(id)?)}","examples":["#quote(\"\")=err(bill::Missing(\"\"));"]}
JSON
```

`ctx` liefert den Projektstand als `revision` und 332 UTF-8-Bytes Quellcode.
`impact` findet zwei Tests von `quote` und zwei von `show`. `edit` ergänzt den
neuen Test im Speicher. Er gibt keine externen Aufrufe vor. Würde der Code
doch `load` aufrufen, bräche der Test ab. Die Antwort enthält `passed: 5`
und `written: false`. Die Signatur, die deklarierten Effekte und die
bisherigen Tests bleiben erhalten.

Zum Speichern ergänze im JSON-Objekt die ursprüngliche `revision` und starte
`./ai edit examples store::quote --write`. Bei einem veralteten Stand musst du den
Kontext neu einlesen. Nur eine lokale Quelldatei wird atomar ersetzt. Vermeide
gleichzeitige Schreibzugriffe durch andere Programme. Für kleine Änderungen
kannst du anstelle von `body` ein Objekt `replace` mit den Feldern `old` und
`new` übergeben. Die alte Tokenfolge muss genau einmal im Funktionskörper
vorkommen. Leerzeichen dürfen abweichen.

## Mehrere Anfragen

Starte `./ai agent examples` und sende pro Zeile ein JSON-Objekt:

```jsonl
{"id":1,"op":"ctx","targets":["store::quote"],"budget":600,"expand":true}
{"id":2,"op":"explain","targets":["store::quote"]}
{"id":3,"op":"impact","targets":["store::load"]}
{"id":4,"op":"test","targets":["store::quote"]}
{"id":5,"op":"lint"}
```

Der Prozess verwendet geprüfte Funktionen und Bytecode erneut und erkennt
Änderungen an den Dateien. Antworten enthalten `ok`, die optionale `id`
und bei Fehlern `diagnostics`. Ein Vorschlag mit `"op":"edit"` arbeitet
auf dem gespeicherten Stand. Zum Schreiben müssen der Prozess mit `--write`
gestartet und im Auftrag `"write":true` sowie die passende `revision`
angegeben werden. Pro Test gilt standardmäßig ein Limit von einer Million
VM-Anweisungen. Verarbeite nur vertrauenswürdige Projekte.

Das Budget umfasst den Quellcode im Feld `context`. `utf8` zählt offline
Bytes. Mit `tiktoken==0.14.0` und `--encoding o200k_base` zählt die
Quellcode-CLI exakt die Tokens dieser Kodierung. Beim ersten Aufruf kann
das Vokabular heruntergeladen werden. Wenn der Pflichtteil zu groß ist,
meldet `required` den Mindestbedarf. `--expand` nutzt freien Platz für
weitere vollständige Funktionen einschließlich ihrer Tests.

## Antwortformate ab 0.7.0

```sh
./ai ctx examples store::quote --format toon
./ai impact examples store::quote --format auto
./ai lint . --format auto
./ai test examples --affected store::quote --format toon
./ai agent examples --format auto <<'JSON'
{"id":1,"op":"lint"}
{"id":2,"op":"test"}
JSON
```

Ohne `--format` bleiben die bisherigen Ausgaben erhalten. `--json` gilt
weiterhin. `--format json` liefert kompaktes UTF-8-JSON, `toon` liefert
[TOON 4.4](https://github.com/toon-format/spec/blob/v4.4.0/SPEC.md).
`auto` misst jede vollständige Antwort samt Schema, Maskierung und
abschließendem Zeilenumbruch. Bei Gleichstand gilt die Reihenfolge
kompaktes JSON, gruppiertes JSON, TOON.

Standardmäßig zählt `auto` **UTF-8-Bytes**. Für **Tokens** nutze den
optionalen Tokenizer und `--format auto --encoding o200k_base`. Fehlt er,
meldet die CLI einen Fehler. Bei `ai ctx` gilt die Wahl auch für das
Quellcodebudget. Bei `ai agent` steuert die CLI-Option die Antwort und
das Feld `encoding` einer `ctx`-Anfrage separat das Quellcodebudget.

So liest du Antworten und Diagnosen ein:

1. Einzelne TOON-Dokumente beginnen mit `ok:`, JSON-Objekte mit `{`.
   `ai agent` liest und schreibt immer ein JSON-Objekt pro Zeile. Bei
   `{"toon":"..."}` enthält der dekodierte String das ganze TOON-Dokument
   mit Komma als Trennzeichen und zwei Leerzeichen pro Ebene.
2. Enthält das JSON-Objekt `ok`, ist es bereits die vollständige Antwort.
3. Bei `{"grouped":{...},"data":{...}}` beschreibt jeder Eintrag in
   `grouped` eine Liste in `data` durch `[Konstanten,Spalten]`. Ergänze
   pro Zeile die Konstanten um die Spaltennamen und Werte in Reihenfolge.
   Aus `[{"kind":"gap"},["symbol","line"]]` und `["app::run",3]` wird
   `{"kind":"gap","symbol":"app::run","line":3}`. Die Reihenfolge der
   Zeilen bleibt erhalten.

`agent_format.decode` liest in Python alle drei Formen samt optionaler
`id`. Achte bei anderen Clients auf die Genauigkeit großer Ganzzahlen.
`toon.loads` erwartet die kanonische Ausgabe der CLI. Für Anwendungsdaten
bietet `ai add std:toon` die Funktionen `toon::encode` und `toon::decode`
für `[S]` sowie `toon::encodeInts` und `toon::decodeInts` für `[I]`.
Sie verarbeiten ein Dokument ohne abschließenden Zeilenumbruch.

## Änderungen prüfen

```sh
./ai snapshot examples > before.json
./ai impact examples --since before.json
./ai test examples --since before.json --json
./ai test examples --affected store::quote --vm --json
./ai fix examples
```

Erzeuge den Snapshot vor der Änderung. Die Auswahl berücksichtigt Typen,
Varianten, Aufrufe, Ports und Beispiele. Bei Löschungen läuft die gesamte
Testsuite. `lint` meldet Funktionen ohne direkte Beispiele. `fix` schlägt
ein fehlendes Satzzeichen vor, wenn genau eine Ergänzung die Typprüfung
und sämtliche Tests besteht. Erst `--write` speichert die Korrektur.
