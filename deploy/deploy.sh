#!/usr/bin/env bash
# Deploy one commit: deploy.sh <full 40-character commit SHA>
#
# Runs on the server, from the directory holding compose.yml and
# production.env. The GitHub "deploy" workflow calls it over SSH after checking
# that CI passed on that exact SHA; it can also be run by hand from a shell on
# the server, with the same argument.
#
# Order, and why:
#  0. Log in to ghcr.io from the root-only /root/ghcr-login (private repository).
#  1. Pull the images CI built for this SHA — never a tag like `latest`, which
#     names whatever was pushed last rather than what was tested. A failed pull
#     is tried again, up to 3 attempts in all (waiting 10s, then 30s), because
#     ghcr.io sometimes resets a connection ("connection reset by peer", 2 Nov).
#     If every attempt fails the deploy fails before anything has changed, and
#     the server stays on the old version.
#  2. Migrate with the NEW image while the OLD one is still serving. Additive
#     migrations are safe to run under old code; a migration that is not
#     (dropping or renaming something old code reads) has to ship in two
#     deploys, and docs/deployment.md says how.
#  3. Swap web, worker and caddy.
#  4. Ask /healthz/ inside the container, then through Caddy over HTTPS — the
#     second is the one that proves TLS and the proxy, not just the process.
#  5. Unhealthy: go back to the previous SHA's images. Migrations are NOT
#     undone by that; a migration that broke the old code is a restore from
#     backup (H3), which is why step 2's rule exists.
#  6. Healthy: tell IndexNow which public pages changed (never fatal), then prune Docker images unused for over 7 days (never volumes, and
#     only now that the new containers are answering), and log the space freed.
set -euo pipefail
cd "$(dirname "$0")"

SHA="${1:-}"
if [[ ! "$SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "usage: deploy.sh <full 40-character commit SHA>" >&2
  exit 2
fi

set -a
# shellcheck disable=SC1091
. ./production.env
set +a
PREVIOUS="$(cat deployed-sha 2>/dev/null || true)"
export CLASSNODE_TAG="$SHA"

# The repository, and so its images on ghcr.io, are private: pulling needs a
# login. The token lives only in root's /root/ghcr-login (line 1 the GitHub
# username, line 2 a classic token with read:packages and nothing else), which
# `deploy` may print through one fixed sudo rule (bootstrap.sh, step 10). The
# login goes into a throwaway Docker config that is deleted when this script
# exits, so no copy of the token is left in deploy's home.
DOCKER_CONFIG="$(mktemp -d)"
export DOCKER_CONFIG
trap 'rm -rf "$DOCKER_CONFIG"' EXIT
if ghcr_login="$(sudo -n /usr/bin/cat /root/ghcr-login 2>/dev/null)" && [ -n "$ghcr_login" ]; then
  { IFS= read -r ghcr_user; IFS= read -r ghcr_token; } <<<"$ghcr_login"
  printf '%s' "$ghcr_token" | docker login ghcr.io -u "$ghcr_user" --password-stdin
  unset ghcr_login ghcr_user ghcr_token
else
  echo "No GHCR login (/root/ghcr-login is missing or unreadable): pulling anonymously, which only works for public images. docs/first-day.md, step 12." >&2
fi

# Everything is pulled (plain `pull`: every image the stack uses, redis
# included) before anything is started, migrated or restarted. Each attempt
# retries: 3 in all, waiting 10s, then 30s. If all fail, nothing has changed.
pull_ok=0
for delay in 10 30 0; do
  if docker compose pull; then
    pull_ok=1
    break
  fi
  if [ "$delay" != 0 ]; then
    echo "docker compose pull failed; trying again in ${delay}s" >&2
    sleep "$delay"
  fi
done
if [ "$pull_ok" != 1 ]; then
  echo "Could not pull the images for $SHA after 3 attempts; nothing was changed." >&2
  exit 1
fi
docker compose up -d db redis
docker compose run --rm --no-deps web python manage.py migrate_schemas --noinput
# The uploaded files' directory (FILES_ROOT), given to the app's user. Docker
# makes a missing bind-mount source as root, which the app could not write to;
# this runs as root inside a container, so `deploy` needs no sudo for it.
docker compose run --rm --no-deps --user 0 web \
  sh -c 'mkdir -p /srv/media/.incoming && chown 10001:10001 /srv/media /srv/media/.incoming && chmod 755 /srv/media'
docker compose up -d web worker media caddy

# Through Caddy on `www.`: the bare domain is only a 301 to it now (the public
# site's one address), and `curl -f` does not follow or fail on a 301, so asking the
# bare domain would pass whether or not the app was up.
healthy=0
for _ in $(seq 1 30); do
  if docker compose exec -T web python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz/', timeout=3)" \
     && curl -fsS --max-time 5 "https://www.${PLATFORM_DOMAIN}/healthz/" >/dev/null; then
    healthy=1
    break
  fi
  sleep 2
done

if [ "$healthy" != 1 ]; then
  echo "NOT HEALTHY: $SHA did not answer /healthz/ inside the container and through Caddy" >&2
  if [ -n "$PREVIOUS" ]; then
    echo "Rolling web, worker, media and caddy back to $PREVIOUS. Migrations are not rolled back." >&2
    CLASSNODE_TAG="$PREVIOUS" docker compose up -d web worker media caddy
  fi
  exit 1
fi

echo "$SHA" > deployed-sha
echo "DEPLOYED $SHA"

# Healthy and recorded: tell Bing and the other IndexNow search engines which
# public pages changed (their sitemap date, `website.views.LASTMOD`) since the day
# of the commit that was running before, read from this checkout, so a page merged
# days before a deploy is still sent; today or yesterday when there was none before.
# A search engine that cannot be told waits for its next visit, so this never
# fails a deploy that has already succeeded (`website/indexnow.py`).
SINCE="$(git -C .. log -1 --format=%cs "$PREVIOUS" 2>/dev/null || true)"
if [[ "$SINCE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then INDEXNOW_SINCE=(--since "$SINCE"); else INDEXNOW_SINCE=(--days 1); fi
if ! docker compose exec -T web python manage.py indexnow "${INDEXNOW_SINCE[@]}"; then
  echo "IndexNow was not told (the deploy itself succeeded)." >&2
fi

# Healthy and recorded: now, and only now, drop images nothing has used for
# over 7 days. Never volumes (no `--volumes`, and not `docker system prune`).
# A failure here must not fail a deploy that has already succeeded.
if prune_out="$(docker image prune -af --filter "until=168h" 2>&1)"; then
  echo "Image prune: $(echo "$prune_out" | grep -i 'total reclaimed space' || echo 'Total reclaimed space: 0B')"
else
  echo "Image prune failed (the deploy itself succeeded): $prune_out" >&2
fi
