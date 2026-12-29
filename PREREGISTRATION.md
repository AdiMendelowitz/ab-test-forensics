# Pre-registration

Each v1 row fingerprints a design specification frozen at its gate, before any operating-characteristic rate of that case was read. The specification is published byte-identical when its case is released, so anyone can recompute both hashes and compare them with the row. Case 03 is the exception. Its published specification is v2, dated after the results. Review labels and counts, approval times, and references to private files and tools were removed or put in plain words, and the method, thresholds and predictions are those of v1. The v1 row stays as registered, but the v1 file is not published, so only the v2 hashes can be recomputed.

Case 04 has a v2, dated before any of its rates was read. It fixes the settings v1 left open and lists its departures from v1. The v1 file is published beside it when the case is released.

| Case | Gate | Specification | Frozen on | SHA-256 | MD5 |
|---|---|---|---|---|---|
| 03 | G3 | Case 03 design specification v1 | 2026-11-17 | `096abebfebcae013dec8429e4271f3893f0a8f39473cf454738f70ba010b8e6c` | `84a2909301dc512437711ab698e900ed` |
| 03 | After the results | [Case 03 design specification v2](case_studies/03_when_time_becomes_the_unit/design_specification_v2.md) | 2026-12-28 | `787d56ba3c6e4f96690d0fdb06801c78b9ab5044c36435a3a4fbb20517fd1e28` | `ab5d6a4144cefc5861f68b9974c6018a` |
| 04 | G4 | Case 04 design specification v1 | 2026-12-23 | `ef15f258f6a95301784ceb6da81be4ecc782dd28a2ac2c15328a0a1717dc6c3b` | `cf0ac869a49f76fb8a19b0a45ed6ae0b` |
| 04 | Before any rate | [Case 04 design specification v2](case_studies/04_effect_that_changed_every_day/design_specification_v2.md) | 2026-12-29 | `e53f3d62435d6f37cc6ded03596fd419b0dd6d001d5e36dafb328afed183b1b8` | `15de796ca1126baee9c5731a89aff35c` |

Rules: no operating-characteristic rate of a case is read before its v1 row is committed here; a row is never edited; a revision of a specification is a dated v2 with a row of its own.
