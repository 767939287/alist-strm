#!/bin/sh
# Entrypoint: when started as root (normal docker run), fix bind-mount ownership
# and drop privileges to the app user. If already non-root, just exec.
set -eu

if [ "$(id -u)" = "0" ]; then
    PUID="${PUID:-1000}"
    PGID="${PGID:-1000}"
    mkdir -p /config /strm /logs
    if ! chown -R "${PUID}:${PGID}" /config /strm /logs 2>/dev/null; then
        echo "warning: 无法修改 /config /strm /logs 的属主（可能是不支持 chown 的挂载），将尝试以当前用户运行" >&2
        exec "$@"
    fi
    exec gosu "${PUID}:${PGID}" "$@"
fi

exec "$@"
