#!/bin/sh
# Container entrypoint.
#
# Railway bind-mounts the volume over /app/data *as root*, which hides the
# ownership set during the build. Drop privileges only after fixing that, or the
# app user cannot create /app/data/uploads and startup fails with EACCES.
set -e

if [ "$(id -u)" = "0" ]; then
    mkdir -p "$DAFTAR_DATA_DIR/uploads"
    chown -R daftar:daftar "$DAFTAR_DATA_DIR" 2>/dev/null || true
    exec gosu daftar "$@"
fi

exec "$@"
