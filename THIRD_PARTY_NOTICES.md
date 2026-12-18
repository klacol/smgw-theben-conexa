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
