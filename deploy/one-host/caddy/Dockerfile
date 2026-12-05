# The reverse proxy with request limits (docs/edge-rate-limits.md).
#
# The limits come from mholt/caddy-ratelimit, which is NOT part of Caddy itself, so both versions
# are pinned: Caddy by its release, the module by one full commit whose source was reviewed
# (2026-12-04; Apache-2.0). Before moving either one, read what changed, rebuild, scan the image and
# run the rehearsal. The two version numbers below and the image name in ../docker-compose.yml move
# together.
FROM caddy:2.11.6-builder-alpine AS build
RUN xcaddy build v2.11.6 \
    --with github.com/mholt/caddy-ratelimit@5625512f24f6f59d6f64fb3aafe5eecff0b286db

FROM caddy:2.11.6-alpine
COPY --from=build /usr/bin/caddy /usr/bin/caddy
