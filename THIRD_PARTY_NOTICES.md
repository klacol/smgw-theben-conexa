# Third-Party Notices

## TRuDI / VDE-AR-E-2418-6 schema files

The XSD files in `tests/schemas/vde2418/` are copies from the public TRuDI
repository at commit `f5f0781479f3e46aa14da8749f7f5a0e0287184a`
(`src/TRuDI.Models/Schemata/`). They were retrieved on 2026-12-18. The Python
modules in `smgw_theben_conexa/vde2418/` were generated from those XSD files
with xsdata 26.12. Each copied or generated file has a provenance header.

The TRuDI source repository contains two license files:

- [`MIT-Lizenz.txt`](https://bitbucket.org/dzgtrudi/trudi-public/src/master/MIT-Lizenz.txt):
  MIT License, Copyright (c) 2017 DZG Metering GmbH. A verbatim copy is bundled
  as `smgw_theben_conexa/vde2418/LICENSE.TRuDI-MIT.txt`.
- [`Apache License.txt`](https://bitbucket.org/dzgtrudi/trudi-public/src/master/Apache%20License.txt):
  Apache License 2.0. A verbatim copy is bundled as
  `smgw_theben_conexa/vde2418/LICENSE.TRuDI-Apache-2.0.txt`.

The original schema headers remain unchanged below the provenance comments.
`espi_derived.xsd` carries an additional original Apache License 2.0 notice
(Copyright (c) 2011–2016 EnergyOS.Org, NAESB notice). `AR_2418-6.xsd` contains
a NAESB copyright notice. `atom.xsd` identifies Atom 1.0 at atomenabled.org and
`xml.xsd` is the W3C XML namespace schema; neither original header includes a
separate license notice.

## Additional notice from the installed TRuDI application

The installed TRuDI application contains an additional German license notice
with Copyright (c) Arbeitskreis Bundesdisplay. It was found in the installed
`TRuDI.Backend.dll`/`TRuDI.Backend.exe`. This notice is kept **in addition**
to the two TRuDI repository licenses; it does not replace the MIT/Apache-2.0
headers of the copied XSD files.

The notice is bundled verbatim as
`smgw_theben_conexa/vde2418/LICENSE.TRuDI-Application.txt`:

> Lizenz
> Copyright (c) Arbeitskreis Bundesdisplay
>
> Hiermit wird unentgeltlich jeder Person, die eine Kopie der Software und der zugehörigen Dokumentationen (die "Software") erhält, die Erlaubnis erteilt, sie uneingeschränkt zu nutzen, inklusive und ohne Ausnahme mit dem Recht, sie zu verwenden, zu kopieren, zu verändern, zusammenzufügen, zu veröffentlichen, zu verbreiten, zu unterlizenzieren und/oder zu verkaufen, und Personen, denen diese Software überlassen wird, diese Rechte zu verschaffen, unter den folgenden Bedingungen:
>
> Der obige Urheberrechtsvermerk und dieser Erlaubnisvermerk sind in allen Kopien oder Teilkopien der Software beizulegen.
>
> DIE SOFTWARE WIRD OHNE JEDE AUSDRÜCKLICHE ODER IMPLIZIERTE GARANTIE BEREITGESTELLT, EINSCHLIEẞLICH DER GARANTIE ZUR BENUTZUNG FÜR DEN VORGESEHENEN ODER EINEM BESTIMMTEN ZWECK SOWIE JEGLICHER RECHTSVERLETZUNG, JEDOCH NICHT DARAUF BESCHRÄNKT. IN KEINEM FALL SIND DIE AUTOREN ODER COPYRIGHTINHABER FÜR JEGLICHEN SCHADEN ODER SONSTIGE ANSPRÜCHE HAFTBAR ZU MACHEN, OB INFOLGE DER ERFÜLLUNG EINES VERTRAGES, EINES DELIKTES ODER ANDERS IM ZUSAMMENHANG MIT DER SOFTWARE ODER SONSTIGER VERWENDUNG DER SOFTWARE ENTSTANDEN.

### Snapshot record

- Recorded: 2026-12-18
- Source: installed TRuDI 1.7.1 on Windows, product version
  `1.7.1+9a6571325e37789c9080b8177d76a3c2ea2be473`
- The wording was found in the installed `TRuDI.Backend.dll` and
  `TRuDI.Backend.exe`. The binary stores the notice in an HTML page; the
  archived file is the normalized plain-text version supplied by the user.
- File: `smgw_theben_conexa/vde2418/LICENSE.TRuDI-Application.txt`
- Size: 1181 bytes; UTF-8 without BOM; LF line endings; final newline
- SHA-256 of the archived file:
  `99302b716e1009a7c63016a56ca882f7a4205a0825de53ea6633fbe4b6a70718`
- SHA-256 of the source `TRuDI.Backend.dll`:
  `09fc3603ea0e3e55e2501e494a936d748fa2b82c89be72caba13ca6c89c17b11`
- SHA-256 of the source `TRuDI.Backend.exe`:
  `ec158fb399372d727ad199e041338569aea40abd5f4ef7a5632e079db15ac5b1`

This dated copy is retained so that a later change to the notice displayed by
TRuDI can be compared with the wording above.
