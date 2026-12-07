# IceCube track release metadata

Use `search_particle_observations(release="dr2")` for IceTracks-DR2 (2008–2022), or `release="point_source_2008_2018"` for the earlier all-sky point-source sample. The IceCube Collaboration publishes both named deposits in Harvard Dataverse under CC0 1.0. Cite the deposit for the version actually used. These releases overlap; the earlier point-source release specifically warns against combining its events with other releases.

| Release | Published deposit | IC40 entry in the events directory |
|---|---|---|
| IceTracks-DR2 | [10.7910/DVN/MMIIZA](https://doi.org/10.7910/DVN/MMIIZA) | 13597946 |
| 2008–2018 point-source sample | [10.7910/DVN/VKL316](https://doi.org/10.7910/DVN/VKL316) | 10218360 |

Dataverse has separate entries for the same IC40 file name in the events and uptime directories. The tool returns the named events entry, the provider's tabular-representation checksum as catalogue metadata, and an official landing page. The checksum is not presented as verification of the original CSV. No file bytes or temporary download URLs are returned. The original endpoint redirected on the verification run; the target was not followed.

Run `python tests/live_icecube_release_metadata.py` for the two exact metadata checks through local stdio. The independently documented `search_icecube_track_candidates` route queries the HEASARC 2008–2018 mirror; it does not query the latest DR2 event files. These are historical reconstructed candidates, not raw detector data, a live feed or proof of a neutrino source.
