#!/usr/bin/env bash
# Compare ordinary, unprivileged builds in a disposable directory.
set -euo pipefail
source_repo=${1:?Pass a local NetHogs clone containing v0.8.8}
revision=632a78846eb3cc3259dc45c59a47fa9c293a2831
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

git -C "$source_repo" archive "$revision" src | tar -x -C "$work"
cd "$work/src"
build() {
    make -f MakeApp.mk -j2 CFLAGS=-O2 CXXFLAGS='-O2 -std=c++14' VERSION=0.8.8 nethogs
    cp nethogs "../$1"
    g++ -O2 -std=c++14 -I. -DVERSION='"0.8.8"' "$here/check_traffic.cpp" \
        packet.o connection.o process.o decpcap.o cui.o inode2prog.o conninode.o devices.o \
        -lpcap -lm -lncurses -o "../traffic-$1"
    g++ -O2 -std=c++14 -I. -DVERSION='"0.8.8"' "$here/check_refresh.cpp" \
        packet.o connection.o process.o decpcap.o cui.o inode2prog.o conninode.o devices.o \
        -lpcap -lm -lncurses -o "../refresh-$1"
}
build before
patch -p2 < "$here/trace.patch"
build trace
patch -p2 < "$here/totals.patch"
# The upstream Makefile does not track every header dependency.
make -f MakeApp.mk clean
build after
cd "$work"

unshare -Urn python3 "$here/compare_refresh.py" ./refresh-before ./refresh-after
unshare -Urnpf --mount-proc python3 "$here/check_datagrams.py" replay ./traffic-trace ./traffic-after
python3 "$here/check_datagrams.py" loopback ./trace ./after
python3 "$here/check_capture.py" ./before ./after
