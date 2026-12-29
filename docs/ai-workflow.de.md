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
