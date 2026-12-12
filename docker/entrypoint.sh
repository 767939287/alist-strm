#!/bin/sh
# Entrypoint: fix bind-mount ownership when started as root, verify the target
# user can actually write, otherwise fall back to root. Also gives a readable
# error instead of a Python traceback for read-only mounts.
set -eu

PUID="${PUID:-1000}"
PGID="${PGID:-1000}"

write_test() {
    # $1 = uid:gid, $2 = marker
    gosu "$1" sh -c "touch /config/.write-test.$2 && rm -f /config/.write-test.$2" 2>/dev/null
}

if [ "$(id -u)" != "0" ]; then
    if ! touch /config/.write-test 2>/dev/null; then
        echo "ERROR: /config 不可写，且容器不是以 root 启动，无法自动修复权限。" >&2
        echo "       请去掉 --user/ compose 的 user:，或把 /config 的属主改为 uid $(id -u)。" >&2
        exit 1
    fi
    rm -f /config/.write-test
    exec "$@"
fi

mkdir -p /config /strm /logs

if [ "$PUID" != "0" ]; then
    chown -R "${PUID}:${PGID}" /config /strm /logs 2>/dev/null || true
    if [ -n "${AS_CHOWN_DIRS:-}" ]; then
        # Extra output dirs, e.g. absolute task outputs outside /strm.
        printf '%s' "$AS_CHOWN_DIRS" | tr ':,' '  ' | while read -r extra; do
            [ -n "$extra" ] && [ -d "$extra" ] && chown -R "${PUID}:${PGID}" "$extra" 2>/dev/null || true
        done
    fi
fi

if write_test "${PUID}:${PGID}" user; then
    exec gosu "${PUID}:${PGID}" "$@"
fi

# chown may silently fail on CIFS/NFS/userns mounts; try running as root.
if write_test "0:0" root; then
    echo "warning: uid ${PUID} 无法写入 /config（挂载可能不支持 chown），已回退为 root 运行。" >&2
    echo "         如需固定非 root，请在宿主机 chown -R ${PUID}:${PGID} 数据目录。" >&2
    exec "$@"
fi

echo "ERROR: /config 不可写（挂载可能是只读的，或 root 也被 squash）。" >&2
echo "       请检查 -v 挂载参数、文件系统权限，或改用可写目录。" >&2
exit 1
