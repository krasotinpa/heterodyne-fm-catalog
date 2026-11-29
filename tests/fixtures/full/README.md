# Shared Android catalog fixtures

The canonical inputs live here. Copy the entire directory to the Android test resources or download it from the PR artifact. Both projects verify the same pointer and ZIP bytes. The frozen examples use the city data from catalog commit `ae95d37b2cfbbcf3ddb9eb73788b906f9b554685` and revision `2026-11-29`. The example tag identifies test data. The owner publishes production tags.

| Directory | Expected result |
|---|---|
| `control/` | Accept. Stored ZIP, 11,455 bytes, SHA-256 `1b63102dd323657dd8a32310b1b83014595217b283b0ad8ac13f9e8bd466ef14`. Moscow and Yaroslavl occur once each, with 75 station entries in total. |
| `places/` | Accept. Саратовская contains Пугачев (1 station) and Пугачёв (6). Красногвардейское occurs in both Адыгея and Ставропольский. Two distinct IDs represent an unidentified locality in Дагестан and Красноярский. |
| `invalid/bad-city-hash/` | Reject the city digest even though the outer ZIP digest matches. |
| `invalid/duplicate-city/` | Reject the repeated city ID. |
| `invalid/missing-file/` | Reject the missing referenced city file. |
| `invalid/unknown-area/` | Reject the directory entry referencing an undeclared area. |

To verify a copy, run `sha256sum -c SHA256SUMS` from this directory and compare the checksum manifest with the same file at the pinned catalog commit. Android can use the valid `places/` bytes with a dictionary missing one area to exercise its “update the app” outcome.

For the compatibility matrix, an old release supplies only the schema-1 endpoint. A new client encountering that release retains its active snapshot. For a tag ending in `-2`, the pointer pins the download to that tag while the revision still compares equal to the original date. Reset uses the bundled archive bytes. A truncated ZIP or a byte changed under the original pointer fails verification before installation. These client outcomes are specified in the [Android decision](https://github.com/krasotinpa/heterodyne-fm/issues/368#issuecomment-7260477048).

Data attribution: Heterodyne FM catalog contributors, CC BY 4.0. The city JSONs include their source links.
