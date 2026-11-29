# Provenance

## Victor City

The city catalogs use station names and frequencies from the [Victor City radio directory](https://vcfm.ru/radio/radio.php). Each city file links to its source listing.
The author of the site gave the owner of this project written permission to use the data of the site.
The author replied by e-mail on 2026-10-16. The reply, in the original Russian:

> Добрый день, используйте со ссылкой.

English translation: "Good afternoon, use it with a link."

The permission says "use with a link". It does not mention a license. Each Region file keeps a `source` with a link to the site.
The author is not named here on purpose. The owner keeps the original e-mail locally.

### Import rules

The updater reads the directory in page order and checks the reported range, total and source row IDs for completeness. It uses entries with a blank status (on air) and selectable frequencies from 87.5 to 108.0 MHz at 100 kHz intervals. It uses the local station name when the main station name is empty. Multiple transmitters for the same station on the same frequency in the same city produce one entry.

Cities are grouped by the area and city fields on VCFM. When VCFM uses `unid` for an unknown city, its frequencies are grouped within that area under “Населённый пункт не указан”. Moscow and Yaroslavl also appear in the default online set.

Existing IDs follow a matching station name and frequency, or a unique station name that moves within the city. A replacement broadcaster on the same frequency receives its own ID.

## New data

Every new Region needs a `source` and the contributor's confirmation in the PR that the source allows this use.
