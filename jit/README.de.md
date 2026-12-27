# ai-lang 0.3.0 auf PHP und ALL-INKL

[English](README.md)

Der Webstub übersetzt `.ai` bei Bedarf in reguläre PHP-Funktionen. Parser,
Typprüfung, Effektprüfung, Codeerzeugung und Cacheverwaltung laufen in PHP.
Auf dem Webserver sind weder Python noch Composer, Shell-Befehle, Cronjobs
oder ein dauerhaft laufender Prozess nötig.

## Kartentisch einzeln per SFTP installieren

Für verwaltete SSH-Releases gilt im Projekt `docs/deployment/all-inkl.md`.
Sie enthalten die Projektseite mit eigenem Healthcheck und benötigen keine Datenbank.
Die folgenden Pfade und direkten Dateiupdates gelten für das einzelne SFTP-Paket.

1. Das Paket `build/ai-lang-all-inkl.zip` entpacken. Es lässt sich im
   Projektverzeichnis mit `python3 -m tools.pack_jit` neu erzeugen. Das Skript
   packt eine feste Liste von Dateien, keine lokalen Spielstände oder Caches.
2. Den Inhalt per SFTP in ein **eigenes Verzeichnis** übertragen, inklusive
   `.htaccess`-Dateien. Für die Demo eine separate Testdomain verwenden.
3. Im KAS die Domain **ausschließlich auf `public/`** zeigen lassen. PHP 8.1+
   (64 Bit), Apache mit `mod_rewrite`, für den Kartentisch PDO SQLite oder
   SQLite3. PHP braucht Leserechte auf `src/` und `ai-lang/` sowie Schreibrechte
   auf `var/`. Keine weltweiten Schreibrechte erteilen.
4. `GET /table` aufrufen. Der erste Aufruf erzeugt `var/cache/` und
   `var/table.sqlite`. Die Antwort beginnt mit `{"version":0,...}`.

```text
public/            index.php und URL-Rewrite, einziges Webverzeichnis
src/               table.ai und weitere eigene .ai-Dateien
ai-lang/jit/       PHP-Transpiler, Cache und optionale CLI
ai-lang/stdlib/    server.ai und HTTP-Adapter
ai-lang/runtime.php
var/               SQLite-Datei und generierte PHP-Dateien, privat
```

Für einen lokalen Test das Paket in ein leeres Verzeichnis entpacken und
darin `php -S 127.0.0.1:8080 -t public public/index.php` starten. Ein Zug:

```sh
curl http://127.0.0.1:8080/table
curl -H 'Content-Type: application/json' -d '{"version":0,"card":"HA"}' \
  http://127.0.0.1:8080/play
```

Die Demo hat keine Anmeldung oder Sitzplatzprüfung. Eine öffentliche Testdomain
mit Zugangsschutz versehen. Nur vertrauenswürdige Entwickler dürfen Quellen
hochladen. Der Stub enthält keinen öffentlichen Upload-Endpunkt.

## Eigene Anwendung und Updates

`public/index.php` wählt den Einstiegspunkt `table::handle`. Er muss genau
einen `server::Request` annehmen und `server::Response` zurückgeben. Die
zulässigen Ports sind `server::load`, `server::save`, `server::now` und
`server::random`. Für eigene Einstiegspunkte den Namen im Stub anpassen.

Für eine einzelne Änderung die neue Datei zunächst mit einer temporären
Endung wie `.part` übertragen, dann auf `.ai` umbenennen. Bei mehreren
Dateien **zuerst `src/.uploading` anlegen**, alle Änderungen einschließlich
Löschungen übertragen, dann die Markierungsdatei entfernen. Solange sie
existiert, bleibt die aktive Version im Einsatz. Das verhindert, dass ein
an sich gültiger Zwischenstand eines mehrteiligen Uploads veröffentlicht wird.

Beim Upgrade des PHP-Transpilers die zugehörigen PHP-Dateien gemeinsam
aktualisieren. Falls der Hoster Änderungen an PHP-Dateien verzögert erkennt,
den PHP-OPcache nach Vorgabe des Hosters aktualisieren. Die generierten
Moduldateien erhalten bei verändertem Inhalt jeweils neue Dateinamen.

## Welche Arbeit fällt pro Anfrage an?

| Änderung | Aktion |
|---|---|
| Keine | Dateiinhalte und Werkzeugversion hashen, aktives Manifest lesen, PHP einbinden |
| Nur Implementierung oder Tests | Betroffenes Modul parsen, prüfen und übersetzen |
| Record, Variante, Signatur oder Portliste | Zusätzlich direkte und indirekte Verbraucher neu prüfen und übersetzen |
| Modul gelöscht | Verbraucher erneut prüfen; bei offenen Referenzen bleibt die bisherige Generation aktiv |
| PHP-Version, Transpiler, Laufzeit oder Standardbibliothek | Vollständiger Neuaufbau |

Die schnelle Prüfung liest alle `.ai`-Dateien, auch wenn Dateigröße und
Zeitstempel gleich geblieben sind. Auf einem Treffer werden die PHP-Klassen
für Parsing, Typprüfung und Codegenerierung nicht geladen. Beim Neuaufbau
werden die gespeicherten Schnittstellen und Aufrufkanten unveränderter Module
wiederverwendet. Die Portmengen werden für den gesamten Graphen geprüft.

`flock` serialisiert konkurrierende Builds. Jedes Modul erhält eine Datei
`module-<Name>-<Inhaltshash>.php`. Sie liefert einen Initialisierer, damit
PHP den Kandidaten vor der Freigabe lesen kann, ohne schon Funktionsnamen zu
belegen. Die aktive Anfrage ruft jeden Initialisierer einmal auf, anschließend
direkt den Handler. Tests, Schema und gemeinsame Hilfsfunktionen sind getrennt.
Nur ein vollständig geprüfter Build ersetzt `var/cache/current.json` per
atomarem `rename` auf demselben Dateisystem. Laufende Anfragen können ihre
bisherigen Dateien weiterverwenden.

## Fehler und Betrieb

- Syntax-, Typ- und Effektfehler gehen ins PHP-Fehlerprotokoll. Dasselbe
  fehlerhafte Quellpaket wird bei jeder weiteren Webanfrage am Hash erkannt.
  Nach einer Änderung versucht der Stub den Build erneut.
- Ohne brauchbare vorherige Generation liefert der Stub HTTP 503. Ein
  Laufzeitfehler im Handler liefert HTTP 500. Schreibende Requests werden
  dabei nicht automatisch mit altem Code wiederholt.
- Die `#`-Fälle werden beim Build statisch geprüft. Ihre Ausführung erfolgt
  explizit mit `test`, damit ein HTTP-Aufruf keine beliebige Testsuite startet.
- Der Cache enthält ausführbaren Code. Nur der PHP-Benutzer und der Betreiber
  dürfen darauf schreiben. Pro Anwendung einen eigenen Cache verwenden.
  Alte Dateien bleiben erhalten. Zum Aufräumen in einem Wartungsfenster ohne
  laufende Anfragen nur `var/cache/` neu anlegen. Dabei entfällt die bisherige
  Rückfallversion bis zum ersten erfolgreichen Build. `var/table.sqlite` behalten.

Optionale Kontrolle per SSH aus dem entpackten Verzeichnis, mit separatem
Prüf-Cache. Je nach Hosting ist `php` z. B. durch `php85` zu ersetzen.

```sh
php ai-lang/jit/cli.php build src var/check table::handle
php ai-lang/jit/cli.php test src var/check
```

`build` meldet die tatsächlich neu übersetzten Modulnamen unter `rebuilt`.
Die CLI meldet ungültige Quellen immer als Fehler. Der Webstub erlaubt den
Rückfall auf die letzte erfolgreiche Generation für denselben Einstiegspunkt.
