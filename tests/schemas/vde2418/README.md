# VDE-AR-E-2418-6 schema fixtures: provenance

These four XSD files are copied from the public TRuDI repository and are used
only to validate generated XML in tests.

## Source

- Repository: <https://bitbucket.org/dzgtrudi/trudi-public>
- Path: `src/TRuDI.Models/Schemata/`
- Git commit: `f5f0781479f3e46aa14da8749f7f5a0e0287184a`
- Retrieved: 2026-12-18

Each XSD has a provenance comment at the top. The original header and notice
remain below that comment.

| File | Role | License information found at source |
|---|---|---|
| `AR_2418-6.xsd` | VDE AR 2418-6 / ESPI extension schema | TRuDI repository licenses: MIT (`MIT-Lizenz.txt`, Copyright (c) 2017 DZG Metering GmbH) and Apache License 2.0. The original header additionally contains the NAESB copyright notice. |
| `espi_derived.xsd` | NAESB ESPI-derived schema imported by AR 2418-6 | Original header: Apache License 2.0 (EnergyOS.Org, Copyright (c) 2011–2016) and NAESB notice. TRuDI repository licenses: MIT (DZG Metering GmbH, 2017) and Apache License 2.0. |
| `atom.xsd` | Atom types imported by the ESPI schema | TRuDI repository licenses: MIT (DZG Metering GmbH, 2017) and Apache License 2.0. The original header identifies the Atom 1.0 specification at atomenabled.org and contains no separate license notice. |
| `xml.xsd` | W3C XML namespace schema | TRuDI repository licenses: MIT (DZG Metering GmbH, 2017) and Apache License 2.0. The original header contains no separate license notice; the canonical W3C URI is <http://www.w3.org/2001/03/xml.xsd>. |

The two TRuDI repository license files are linked from
[THIRD_PARTY_NOTICES.md](../../../THIRD_PARTY_NOTICES.md) and bundled verbatim
with the generated package as `LICENSE.TRuDI-MIT.txt` and
`LICENSE.TRuDI-Apache-2.0.txt`.

Additionally, the installed TRuDI application displays a German license notice
with Copyright (c) Arbeitskreis Bundesdisplay (found in the installed
`TRuDI.Backend.dll`). It is bundled separately as
`LICENSE.TRuDI-Application.txt` and recorded in the same notices file. It is an
additional application notice, not the file-level license statement of the
copied XSDs.

## Generated models

`src/smgw_theben_conexa/vde2418/` is generated from `AR_2418-6.xsd` and its imports
with xsdata 26.12:

```bash
uv run --with "xsdata[cli]" xsdata generate AR_2418-6.xsd --package smgw_theben_conexa.vde2418
```

The generated modules contain a provenance comment at the top. xsdata may
replace that comment when the models are regenerated; restore the header after
regeneration and check the imported files against this provenance table.
