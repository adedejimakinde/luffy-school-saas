# Restoring Classnode from backup

The one page to open when you need last night's backup back, or want to prove you
could get it back. Written for the audit part 3 (`docs/audit/2026-12-part3-offline-limits-backups.md`,
check 7). The longer runbooks it draws on are `docs/demo-server.md` section 7 and
`docs/first-day.md` part 7; where this page and those disagree, those name the files
and this page was written from them on 7 December 2026.

**Rules for every step here**

- The production database is never written to. A drill restores into a **separate
  Postgres server** (the `restore-db` service, on a throwaway Docker volume), never
  into the live cluster, never into a second database inside it.
- Check the disk first (step 1). **Stop if the restore would take the server past
  70% full.** A full disk stops the live database archiving WAL, which stops backups.
- Run drills after school hours (after 17:00 Lagos). A restore reads hard from B2 and
  writes hard to disk.
- Write down the date, the duration and the result (step 6). A drill nobody recorded
  did not happen.

## What the nightly backup contains

| what | how | when | kept | where |
| --- | --- | --- | --- | --- |
| **The whole database cluster**: `public` (logins, schools, memberships) and every school's schema | WAL-G base backup (`deploy/postgres/backup.sh`) plus continuous WAL archiving (`archive_timeout=60`), encrypted with `WALG_LIBSODIUM_KEY` | base backup 00:30 UTC nightly; WAL every minute | 7 nightly, 4 weekly, 12 monthly (`deploy/postgres/retention.py`) | B2, `s3://<bucket>/classnode/` |
| **Uploaded and processed files** (photos, crests, logos, signatures, PDFs, video, question pictures) under `/srv/classnode/media/<schema>/` | restic (`deploy/media-backup.sh backup`), encrypted with `MEDIA_RESTIC_PASSWORD` | 01:45 UTC nightly | 14 daily, 8 weekly, 12 monthly | B2, `.../classnode/media` |
| Not backed up | uploads still being processed (`.incoming`), half-written files, a class's printed report cards (`*-class-cards.pdf`); Redis (queued jobs only); Caddy's certificates (re-issued on start); `/etc/classnode/*.env` (keep these in the password manager) | | | |

The database backup is **physical** (the whole cluster), so it can only be restored as
a whole Postgres server. There is no per-school dump. That is why the drill compares
row counts per school after a whole-cluster restore.

Two keys turn the backups from noise into data: `WALG_LIBSODIUM_KEY` and
`MEDIA_RESTIC_PASSWORD`. Both must be in the password manager, not only on the server.

## 1. Before anything: is there room?

On the server, as root, from `/opt/classnode/deploy`:

```bash
cd /opt/classnode/deploy && export CLASSNODE_TAG=$(cat deployed-sha)
df -h / /srv/classnode
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT pg_size_pretty(sum(pg_database_size(datname))) FROM pg_database"'
du -sh /srv/classnode/postgres/pg_wal
```

The restore lands in the Docker volume `classnode_restore-data`, which lives on the
**root disk** (`/var/lib/docker`), not on `/srv/classnode`. It needs about the
database's size plus the WAL replayed since the last base backup. Work it out:

```bash
python3 - <<'EOF'
import shutil, subprocess
root = shutil.disk_usage("/")
db_bytes = int(subprocess.check_output(
    ["docker", "compose", "exec", "-T", "db", "sh", "-c",
     'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT sum(pg_database_size(datname)) FROM pg_database"'],
    text=True).strip())
need = int(db_bytes * 1.5)  # the data plus room for replayed WAL
after = (root.used + need) / root.total * 100
print(f"root disk now {root.used/root.total*100:.1f}% used; after the restore about {after:.1f}%")
print("STOP: over 70%" if after > 70 else "OK to restore")
EOF
```

If it says STOP, do not restore on this server. Free space first (old Docker images:
`docker image prune -a` after checking what is running), or restore on a second server.

## 2. Count every school on the live database (read-only)

`verify_restore --print-counts` only reads. One line of JSON per school:

```bash
mkdir -p /root/restore-drill && cd /opt/classnode/deploy
SLUGS=$(docker compose run --rm --no-deps web python manage.py shell -c \
  "from schools.models import School; print(' '.join(School.objects.exclude(schema_name='public').order_by('slug').values_list('slug', flat=True)))" | tail -n 1)
echo "$SLUGS" > /root/restore-drill/slugs.txt
for s in $SLUGS; do
  docker compose run --rm --no-deps web python manage.py verify_restore --print-counts --school "$s" \
    | tail -n 1 > "/root/restore-drill/live-$s.json"
done
ls -l /root/restore-drill
```

## 3. Restore last night's backup into the scratch server, and time it

```bash
cd /opt/classnode/deploy && export CLASSNODE_TAG=$(cat deployed-sha)
START=$(date +%s)
docker compose --profile restore up -d restore-db
until [ "$(docker compose exec -T restore-db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc 'SELECT NOT pg_is_in_recovery()' 2>/dev/null)" = t ]; do sleep 10; done
echo "restored and promoted after $(( $(date +%s) - START )) seconds"
docker compose exec -T restore-db wal-g backup-list 2>/dev/null | tail -n 3   # which base backup it used
df -h /
```

`restore-db` fetches `LATEST` (last night's base backup) and replays every archived
WAL segment after it, so it ends within about a minute of now. It archives nothing
and listens only on the compose network.

## 4. Compare every school

```bash
FAILED=0
for s in $(cat /root/restore-drill/slugs.txt); do
  if ! docker compose run --rm --no-deps -e POSTGRES_HOST=restore-db web python manage.py verify_restore \
       --expect-counts "$(cat /root/restore-drill/live-$s.json)"; then
    FAILED=1; echo "SCHOOL $s: NOT WHOLE"
  fi
done
echo "total $(( $(date +%s) - START )) seconds; failed=$FAILED"
```

Each run checks every school has its schema and every migration, and that school's
every table holds the live row count, short by at most `max(10, 1%)` rows
(`schools.restore_check.tolerance`, for writes made after the last archived WAL).

For the uploaded files, the weekly `media-backup check` already restores ten random
files and compares them byte for byte. By hand:

```bash
docker compose --profile backup run --rm --no-deps media-backup check
```

## 5. Drop the scratch server, whatever happened

```bash
docker compose --profile restore rm -sfv restore-db
docker volume rm classnode_restore-data
df -h /
```

Never `docker compose down -v`: it would delete Caddy's certificate volume too.

## 6. Record it

Add a line to the table below (by pull request): date, who, which backup, how long
steps 3 and 4 took, how many schools were compared, and pass or fail.

| date | who | base backup | restore (s) | compare (s) | schools | result |
| --- | --- | --- | --- | --- | --- | --- |
| *(none yet: no restore time has been recorded in this repository)* | | | | | | |

## A real restore (the live database is lost or wrong)

This one does replace the production database, so it is not a drill. It is
`docs/first-day.md` step 28 ("Drill B"), quoted here so this page is complete. The
site is down while it runs; the old data is moved aside, never deleted.

```bash
cd /opt/classnode/deploy && export CLASSNODE_TAG=$(cat deployed-sha)
START=$(date +%s)
docker compose stop web worker media caddy db
mv /srv/classnode/postgres /srv/classnode/postgres.old
install -d -m 700 -o 999 -g 999 /srv/classnode/postgres
docker compose run --rm --no-deps --entrypoint sh db -c "
  gosu postgres wal-g backup-fetch \"\$PGDATA\" LATEST &&
  gosu postgres touch \"\$PGDATA/recovery.signal\" &&
  echo \"restore_command = 'wal-g wal-fetch %f %p'\" >> \"\$PGDATA/postgresql.auto.conf\" &&
  echo \"recovery_target_action = 'promote'\" >> \"\$PGDATA/postgresql.auto.conf\""
docker compose up -d db
docker compose exec -T db sh -c 'until [ "$(psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT NOT pg_is_in_recovery()")" = t ]; do sleep 5; done'
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ALTER SYSTEM RESET restore_command" -c "ALTER SYSTEM RESET recovery_target_action"'
docker compose run --rm --no-deps web python manage.py verify_restore
docker compose up -d web worker media caddy
echo "The whole restore took $(( $(date +%s) - START )) seconds"
docker compose exec -T db classnode-backup     # a new timeline: take a fresh base backup
```

To a point in time instead of the end of the archive (for example, just before a bad
import at 14:05 Lagos = 13:05 UTC), add one more line inside the `sh -c` before the
`promote` line:

```bash
  echo \"recovery_target_time = '2026-12-07 13:04:00+00'\" >> \"\$PGDATA/postgresql.auto.conf\" &&
```

and remove it with `ALTER SYSTEM RESET recovery_target_time` at the same step as the
other two.

Uploaded files onto a new server:

```bash
install -d -o 10001 -g 10001 /srv/classnode/media
docker compose --profile backup run --rm --no-deps -v /srv/classnode/media:/restore media-backup restore /restore
```

Undo for the database: `docker compose stop web worker media caddy db && rm -rf
/srv/classnode/postgres && mv /srv/classnode/postgres.old /srv/classnode/postgres &&
docker compose up -d db web worker media caddy`.
