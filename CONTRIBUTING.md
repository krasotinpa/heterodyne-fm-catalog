# Contributing

Write PRs, commits and documents in English. Station and Region names stay in the local language.
The owner reviews and merges every PR by hand. CI must pass first.

## Region file rules

1. Put each city in `regions/<areaId>/<regionId>.json` with `schema: 1`. Moscow and Yaroslavl live at `regions/moskva/moskva.json` and `regions/yaroslavskaya/yaroslavl.json`. The legacy build selects these two city IDs.
2. `region.id` equals the file name. Use lowercase latin letters, digits and hyphens.
3. A Station `id` starts with the Region `id` and a hyphen, for example `moskva-radio-7`.
4. Never reuse or rename an `id`. The app keeps user data under it. To remove a Station, delete its entry.
5. `band` is `FM`. `frequencyKhz` is an integer from 87500 to 108000 in steps of 100.
6. Every Region has a `source` with `text` and `url`.
7. Set `revision` to the date of your change. CI rejects a changed file with an unchanged `revision`.
8. Use LF line endings, UTF-8 and one final newline.

## Updating territories and localities

Register each VCFM numeric area code once in `sources/vcfm-areas.tsv`. Assign a permanent ASCII area ID using lowercase letters, digits and hyphens. Review both the IDs and the transliterations of source labels for collisions. Keep the assigned ID when the source label changes. Coordinate a new area ID with the Android Russian dictionary before release.

Preserve the original spelling of city and station names, including е and ё. A path-only move preserves the city bytes and revision. Keep the city ID when correcting its area or name. The importer matches the existing source key and can recognize a changed key by a unique overlap of source transmitter IDs. If it reports an ambiguous change, reconcile the source URLs on the existing city IDs against VCFM before rerunning the import.

## Before you open a PR

1. Run the checks from [README.md](README.md#check-your-changes).
2. Confirm in the PR that your source allows this use under CC BY 4.0.
3. Do not add personal data of any person to the files or to the PR.

## Release (owner only)

1. Pick the date of the release. It must not be earlier than the previous release.
2. Tag a commit on `main` as `vYYYY-MM-DD`. For a second release on the same day use `vYYYY-MM-DD-2`.
3. Push the tag. CI recomputes all SHA-256 values and publishes the full pointer and ZIP, the legacy set, the area ZIPs and their guide. The workflow passes the exact tag to the build.

Build into an empty directory and check the pointer and archive together. To rehearse a second same-day release, add `--tag vYYYY-MM-DD-2` to the build command.

```sh
python3 scripts/catalog.py build dist YYYY-MM-DD
python3 scripts/catalog.py verify dist/catalog-full.json
```

Never edit hashes by hand.
