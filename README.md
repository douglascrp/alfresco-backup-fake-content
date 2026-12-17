# alfresco-backup-fake-content

Produces a **valid but lightweight** Alfresco backup: a full PostgreSQL dump plus a `contentstore`
in which files of configured mimetypes (PDF, Office, images, audio, video, ...) are replaced by a
minimal, valid dummy of the same type. All other files are copied as-is. The goal is restoring a
production backup on a smaller test server to validate business logic and customizations.

## Requirements
Python 3, PyYAML, `pg_dump` and `psql` on the PATH (and read access to the database).

## Usage
```bash
cp config.example.yaml config.yaml   # adjust database/paths/rules
export PGPASSWORD=...
python3 alfresco_backup.py all -c config.yaml            # dump + contentstore
python3 alfresco_backup.py copy-content --dry-run        # report savings only
python3 alfresco_backup.py copy-content --workers 8 --link
```
Output: `backup/alfresco.dump` (restore with `pg_restore`), `backup/contentstore/`, `backup/manifest.csv`.

## Configuration
`rules` maps a mimetype (exact or glob, e.g. `image/*`) to a dummy file. Exact beats glob; among
globs the most specific wins. Mimetypes without a rule and orphan files (no database record) are
copied (`orphans: skip` ignores the latter). Dummies are regenerated with `python3 gen_dummies.py`
(ffmpeg is only needed for jpg/tif/mp3/mp4/ogg/webm; LibreOffice only for .doc/.xls/.ppt).

## Protected files
Files of type text (`text/*`, including txt), XML (`application/xml`, any `*+xml`), JavaScript and JSON are
**never** replaced, regardless of the rules (hard-coded in `PROTECTED_MIMETYPES`, not configurable):
Alfresco stores configuration and customizations there (Data Dictionary, models, scripts, user
profiles, site settings). A rule overlapping them only prints a warning and has no effect.

## Caveats
- Restore the dump and contentstore on the same Alfresco version and **reindex** (Solr/ES) on the target.
- `content_size` in the database differs from the real size of the dummies (expected).
- Run the dump and the copy close in time; files removed during the copy produce a warning, not an error.
- The database access path (`pg_dump`/`psql`) has not been tested end to end.

## Tests
`python3 -m unittest discover -s tests`
