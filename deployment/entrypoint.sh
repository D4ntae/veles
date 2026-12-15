#!/bin/sh
set -eu

# Profiles, database files and compiler intermediates may contain secrets.
umask 077
workspace="${VELES_BUILD_WORKSPACE:-/work/veles}"
mkdir -p "$workspace"
cp -R /opt/veles/. "$workspace/"

# /work is intentionally mounted noexec, but LLVM must map executable segments
# from its pass plugins. Keep those immutable plugins on the executable image
# filesystem and expose them in the disposable workspace through a symlink.
rm -rf "$workspace/llvm-passes"
ln -s /opt/veles/llvm-passes "$workspace/llvm-passes"

chmod -R u+rwX "$workspace"
cd "$workspace"
exec "$@"
