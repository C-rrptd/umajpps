# meta (already decrypted: Desktop\hach\meta_decrypted.sqlite, 192 MB, read with REA)

It is the asset catalog, not game logic. Nothing in it needs decrypting further; the server already serves assets from it.

table a (one row per asset): i id | n asset name/path (e.g. //root, //story) | d dependency text | g group | l length bytes | c crc | h hash = file name under Persistent\dat\<h[0:2]>\<h> | m manifest name (manifest, manifest2, manifest3) | k kind | s state | p priority | e extra
tables r, c, i: small lookup tables (r 3 columns, c 2, i 2); indexes a0..a5, idx_a_n on a.
