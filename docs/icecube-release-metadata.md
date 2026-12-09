# IceCube track release metadata

Use `search_particle_observations(release="dr2")` for IceTracks-DR2 (2008–2022), or `release="point_source_2008_2018"` for the earlier all-sky point-source sample. The IceCube Collaboration publishes both named deposits in Harvard Dataverse under CC0 1.0. Cite the deposit for the version actually used. These releases overlap; the earlier point-source release specifically warns against combining its events with other releases.

| Release | Published deposit | IC40 entry in the events directory |
|---|---|---|
| IceTracks-DR2 | [10.7910/DVN/MMIIZA](https://doi.org/10.7910/DVN/MMIIZA) | 13597946 |
| 2008–2018 point-source sample | [10.7910/DVN/VKL316](https://doi.org/10.7910/DVN/VKL316) | 10218360 |

Dataverse has separate entries for the same IC40 filename in the events
and uptime directories. The tool selects the named events entry and returns
its official landing page. The provider MD5 describes the deposited tabular
representation, not the original bytes. For the exact tested version, file
ID and original size, the metadata optionally includes a SHA-256 from the
verified original snapshot. `original_verified` remains false on requests:
the metadata tool itself does not download, hash or return the file.

The opt-in `python tests/live_icecube_originals.py` check followed the public
Dataverse original-file route within the allowlisted host in memory. It
verified two distinct original `IC40_exp.csv` files, each with 36,900 event
rows. Despite the suffix, these originals are whitespace-delimited tables.
DR2 includes three additional identifiers; the science fields include MJD,
a reconstructed energy proxy, angular uncertainty and sky coordinates.
They are not true neutrino energies or evidence identifying individual
astrophysical sources. Comparing the seven numeric science fields found
36,506 exactly shared distinct row tuples. This demonstrates overlap,
not a cross-version event-ID match or a reason to pool the samples.

| Deposit | Original bytes | SHA-256 |
|---|---:|---|
| DR2 v3.1 | 4,834,042 | `41524be76468a445266c295494d2fcc48319b0c7d75cf3ef959d49f25e716cf0` |
| 2008–2018 v2.0 | 3,763,900 | `23d633925cb22cccb9530376b1de51ccd3fa2696fc49c1955bc8a9dafef035a0` |

No original bytes, event rows or temporary download URLs from these files
are bundled or exposed by the metadata route. The separately documented
`search_icecube_track_candidates` route queries the HEASARC 2008–2018 mirror;
it does not query DR2 files. These are historical reconstructed candidates,
not raw detector data or a live feed.
