#!/usr/bin/env bash
# Package the Moodle plugin.
#   scripts/package-moodle.sh zip  [outdir]   -> outdir/paygw_veypay-<release>.zip with top folder "veypay"
#   scripts/package-moodle.sh repo [outdir]   -> outdir/moodle-paygw_veypay/ ready to be its own git repository
set -euo pipefail
mode="${1:-zip}"
out="${2:-dist}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
src="$root/plugins/moodle/paygw_veypay"
release="$(sed -n "s/.*\$plugin->release = '\(.*\)';.*/\1/p" "$src/version.php")"
[ -n "$release" ] || { echo "cannot read release from version.php" >&2; exit 1; }
mkdir -p "$out"
out="$(cd "$out" && pwd)"
case "$mode" in
  zip)
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    mkdir "$tmp/veypay"
    # Moodle expects the plugin folder name (veypay) at the top of the ZIP, without repository files.
    tar -C "$src" --exclude='.github' --exclude='tests/fixtures/.gitkeep' -cf - . | tar -C "$tmp/veypay" -xf -
    (cd "$tmp" && zip -qr "$out/paygw_veypay-$release.zip" veypay)
    echo "$out/paygw_veypay-$release.zip"
    ;;
  repo)
    dest="$out/moodle-paygw_veypay"
    [ ! -e "$dest" ] || { echo "$dest already exists" >&2; exit 1; }
    mkdir -p "$dest"
    tar -C "$src" -cf - . | tar -C "$dest" -xf -
    echo "$dest"
    echo "Next: cd $dest && git init -b main && git add -A && git commit -m 'VEY Pay payment gateway $release'"
    ;;
  *) echo "usage: $0 zip|repo [outdir]" >&2; exit 2 ;;
esac
