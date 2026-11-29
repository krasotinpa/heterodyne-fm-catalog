# Heterodyne FM catalog

FM station names and frequencies, organized by locality and area. This repository maintains the data, their sources and the tools to refresh, validate and publish them.

Heterodyne FM owns the data-format requirements and the application logic for selecting and downloading regions. The legacy set follows [ADR 0009](https://github.com/krasotinpa/heterodyne-fm/blob/main/docs/adr/0009-catalog-repository.md). The full snapshot follows the [Android release format decision](https://github.com/krasotinpa/heterodyne-fm/issues/368#issuecomment-7260477048).

## Terms

| Term | Meaning |
|---|---|
| Catalog | The list of radio stations of one Region. |
| Region | A geographic area with its own Catalog, for example Moscow. |
| Station | A radio station with a name and an FM frequency. |
| Revision | The version date of a Region file or Catalog set. |
| Catalog set | A group of Region files with its own index. |

## Layout

```text
regions/<areaId>/<regionId>.json   one city catalog (schema 1)
sources/vcfm-areas.tsv             permanent area IDs by VCFM code
scripts/update_vcfm.py     refresh the city files from Victor City
scripts/catalog.py         validate and build the release sets
tests/                     unit tests and fixtures; the app copies the fixtures
```

`index.json` is not stored here. A release builds it from the Region files.

## Release assets

### Full snapshot for Android

`catalog-full.json` is the small, schema-2 pointer. Its `revision` is a date. Its `tag`, `file`, byte `size` and lowercase `sha256` identify the ZIP. Resolve the archive at `releases/download/<tag>/<file>` in this repository. A second tag such as `v2026-11-29-2` has its own `catalog-full-2026-11-29.zip` at that tag. Android compares revisions by date. The APK and a manual update use the same archive bytes.

The ZIP contains `directory.json` and every city file once at its source path. The directory has `schema: 2`, `revision`, a list of distinct `areas` (ASCII IDs) and a `regions` array. Each entry includes its permanent `id`, original locality `name`, `areaId`, exact `file`, city `revision` and SHA-256 of the original city bytes. The build sorts areas and city IDs to make the output reproducible. Android owns area label translations and city selection. The full list of area IDs and VCFM source names is in the [area registry](sources/vcfm-areas.tsv).

The verifier checks the pointer (4 KiB), ZIP (8 MiB), directory (2 MiB) and total expanded content (16 MiB). It validates at most 256 areas and 8,192 city files, exact membership, IDs, revisions, SHA-256 and each city against schema 1. It supports Stored and Deflate entries.

### Existing release assets

The schema-1 set contains Moscow and Yaroslavl. The release builds `index.json`, the two flat city files and `catalog-<revision>.zip` from the same sources as the full ZIP. The [published legacy index](https://github.com/krasotinpa/heterodyne-fm-catalog/releases/latest/download/index.json) keeps its existing address.

The release also groups city catalogs in ZIPs by area. The guide `areas.md` lists the first and last city in each archive. An area with more than 100 cities has numbered ZIPs. The full ZIP includes every city from every part.

### Test handoff

PR checks publish the **android-catalog-snapshot** Actions artifact. It includes the complete test pointer and ZIP in `dist/`, the area registry and [shared input fixtures](tests/fixtures/full/README.md). Verify the downloaded files before using them in Android.

```sh
python3 scripts/catalog.py verify dist/catalog-full.json
```

## Update from Victor City

Run the following commands from the repository root with Python 3. The updater reads every page of the [radio directory](https://vcfm.ru/radio/radio.php), validates and builds the candidate sets and updates the changed city files. It uses only the Python standard library.

```sh
python3 scripts/update_vcfm.py
python3 scripts/catalog.py validate --base origin/main
python3 -m unittest discover -s tests
python3 scripts/catalog.py build dist "$(date +%F)"
```

Changed and new catalogs receive today's date. Use `--revision YYYY-MM-DD` to set the update date explicitly. An identical listing preserves the files and revisions. Submit the data changes in a pull request.

## Check your changes

```sh
python3 scripts/catalog.py validate            # rules
python3 scripts/catalog.py validate --base origin/main   # also checks that revision changed
python3 -m unittest discover -s tests          # tests
```

Limits: a Region file is at most 64 KiB and has at most 500 Stations. A name has at most 80 characters.
A schema-1 set has at most 100 Regions. Its `index.json` is at most 32 KiB and its ZIP at most 8 MiB.
The app applies the same rules and rejects the whole set on any violation.

See [CONTRIBUTING.md](CONTRIBUTING.md) to add or change data, and [PROVENANCE.md](PROVENANCE.md) for the data sources.

## License

The data is licensed under [CC BY 4.0](LICENSE). Attribute "Heterodyne FM catalog contributors" and keep each Region's `source`.
The scripts in `scripts/` and `tests/` are licensed under [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt).
