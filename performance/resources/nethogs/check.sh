#!/usr/bin/env bash
# Compare ordinary, unprivileged builds in a disposable directory.
set -euo pipefail
source_repo=${1:?Pass a local NetHogs clone containing v0.8.8}
output=
collector=
if [[ ${2:-} == --idle ]]; then
    collector=$(realpath -e -- "${3:?Pass a HyprTrack collector directory}")
    test -f "$collector/hyprtrack_network.py"
elif [[ $# -eq 2 ]]; then
    output=$(realpath -ms -- "$2")
    if [[ -e $output || -L $output ]]; then
        echo "Choose a new output path" >&2
        exit 1
    fi
fi
revision=632a78846eb3cc3259dc45c59a47fa9c293a2831
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

git --no-replace-objects -C "$source_repo" archive "$revision" src | tar -x -C "$work"
cd "$work/src"
build() {
    local version=0.8.8
    if [[ $1 == after ]]; then version=0.8.8-hyprtrack.1; fi
    if [[ $1 == idle ]]; then version=0.8.8-hyprtrack.2; fi
    local flags="-O2 -fPIE -fstack-protector-strong -D_FORTIFY_SOURCE=3 -fstack-clash-protection -fcf-protection=full"
    make -f MakeApp.mk -j2 CFLAGS="$flags" CXXFLAGS="$flags -std=c++14" \
        LDFLAGS="-pie -Wl,-z,relro,-z,now" VERSION="$version" nethogs
    cp nethogs "../$1"
    if [[ -n $collector ]]; then return; fi
    g++ -O2 -std=c++14 -I. -DVERSION='"0.8.8"' "$here/check_traffic.cpp" \
        packet.o connection.o process.o decpcap.o cui.o inode2prog.o conninode.o devices.o \
        -lpcap -lm -lncurses -o "../traffic-$1"
    g++ -O2 -std=c++14 -I. -DVERSION='"0.8.8"' "$here/check_refresh.cpp" \
        packet.o connection.o process.o decpcap.o cui.o inode2prog.o conninode.o devices.o \
        -lpcap -lm -lncurses -o "../refresh-$1"
}
# All comparison builds must format local addresses correctly.
patch --fuzz=0 -p2 < "$here/addresses.patch"
if [[ -z $collector ]]; then build before; fi
patch --fuzz=0 -p2 < "$here/trace.patch"
if [[ -z $collector ]]; then build trace; fi
patch --fuzz=0 -p2 < "$here/totals.patch"
patch --fuzz=0 -p2 < "$here/bytes.patch"
# The upstream Makefile does not track every header dependency.
make -f MakeApp.mk clean
build after
if [[ -n $collector ]]; then
    patch --fuzz=0 -p2 < "$here/idle.patch"
    make -f MakeApp.mk clean
    build idle
    g++ -O2 -std=c++14 -I. -DVERSION='"0.8.8"' "$here/check_idle.cpp" \
        packet.o connection.o process.o decpcap.o cui.o inode2prog.o conninode.o devices.o \
        -Wl,--wrap=fopen -lpcap -lm -lncurses -o ../probe
fi
g++ -O2 -std=c++14 -I. -DVERSION='"0.8.8"' "$here/check_bytes.cpp" \
    packet.o connection.o process.o decpcap.o cui.o inode2prog.o conninode.o devices.o \
    -lpcap -lm -lncurses -o ../bytes
cd "$work"

# A small transfer must still be visible after gigabytes of traffic.
unshare -Urn ./bytes | grep '^/opt/fixture/' > observed
printf '/opt/fixture/15/1000\t%d\t%d\n' 17179869307 8589935048 17179869387 8589935208 > expected
cmp expected observed
if [[ -n $collector ]]; then
    # Neither build is exported or installed in this mode.
    export PYTHONDONTWRITEBYTECODE=1
    unshare -Urnpf --mount-proc sh -ec 'ip link set lo up; exec ./probe' > /dev/null
    unshare -Urnpf --mount-proc python3 -B "$here/check_collector.py" "$collector" ./idle
    python3 -B "$here/check_idle.py" "$collector" ./after ./idle
    exit 0
fi
unshare -Urn python3 "$here/compare_refresh.py" ./refresh-before ./refresh-after
unshare -Urnpf --mount-proc python3 "$here/check_datagrams.py" replay ./traffic-trace ./traffic-after
python3 "$here/check_datagrams.py" loopback ./trace ./after
python3 "$here/check_capture.py" ./before ./after

if [[ -n $output ]]; then
    # Export only the tested unprivileged binary. Never overwrite an existing helper.
    (set -C; cat ./after > "$output")
    chmod 700 -- "$output"
    cmp ./after "$output"
    sha256sum -- "$output"
fi
