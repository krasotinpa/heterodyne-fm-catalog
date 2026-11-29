# Heterodyne FM catalog

Radio station lists for the [Heterodyne FM](https://github.com/krasotinpa/heterodyne-fm) Android app.
The app takes only releases of this repository, never the `main` branch.

## Terms

| Term | Meaning |
|---|---|
| Catalog | The list of radio stations of one Region. |
| Region | A geographic area with its own Catalog, for example Moscow. |
| Station | A radio station with a name and an FM frequency. |
| Revision | A date. A Region file and a Catalog set each have one. The app accepts a set only if its Revision is newer than the current one. |
| Catalog set | A group of Region files with its own index. The app installs one set at a time. |

## Layout

```text
regions/<id>.json          cities in the default online set (schema 1)
regions/<area>/<id>.json   other city catalogs, grouped by the VCFM area name
scripts/update_vcfm.py     refresh the city files from Victor City
scripts/catalog.py         validate and build the release sets
tests/                     unit tests and fixtures; the app copies the fixtures
```

`index.json` is not stored here. A release builds it from the Region files.

## Release assets

The default online set contains Moscow and Yaroslavl. Its release assets are `index.json`, one `<id>.json` per city and `catalog-<revision>.zip`. The app downloads the [latest index](https://github.com/krasotinpa/heterodyne-fm-catalog/releases/latest/download/index.json).

In Heterodyne FM, open **Стоянка → Настройки → Обновить Справочник** to download the online set. The app reads the release index, fetches the city JSON files it lists and installs the set if its revision is newer.

The release also builds offline ZIPs by area. The release guide `areas.md` lists the area and the first and last city in each archive. Areas with over 100 cities have numbered ZIPs in city-name order. Each ZIP has its own `index.json` and a schema-1 file per city. Using these archives in the app requires the ZIP import control tracked in [Heterodyne FM issue #277](https://github.com/krasotinpa/heterodyne-fm/issues/277).

## Update from Victor City

Run the following commands from the repository root with Python 3. The updater reads every page of the [radio directory](https://vcfm.ru/radio/radio.php), validates the candidate sets and updates the changed city files. It uses only the Python standard library.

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
A set has at most 100 Regions. `index.json` is at most 32 KiB and the ZIP at most 8 MiB.
The app applies the same rules and rejects the whole set on any violation.

See [CONTRIBUTING.md](CONTRIBUTING.md) to add or change data, and [PROVENANCE.md](PROVENANCE.md) for the data sources.

## License

The data is licensed under [CC BY 4.0](LICENSE). Attribute "Heterodyne FM catalog contributors" and keep each Region's `source`.
The scripts in `scripts/` and `tests/` are licensed under [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt).
