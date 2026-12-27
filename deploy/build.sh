#!/usr/bin/env bash
# Offline with an already populated .venv. Never contacts a deployment target.
set -euo pipefail
cd "$(dirname "$0")/.."
id=${1-dev-$(date -u +%Y%m%dT%H%M%SZ)}
[[ $# -le 1 && "$id" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$ ]] || {
    echo 'Usage: bash deploy/build.sh [RELEASE_ID]' >&2
    exit 1
}
[[ ! -e "dist/$id" ]] || { echo "Release directory already exists: dist/$id" >&2; exit 1; }
export PATH="$PWD/.venv/bin:$PATH"
[[ -x .venv/bin/python ]] || python3 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
php -r '
if (PHP_MAJOR_VERSION !== 8 || PHP_MINOR_VERSION !== 5 || PHP_INT_SIZE !== 8 ||
    !(extension_loaded("pdo_sqlite") || extension_loaded("sqlite3"))) {
    fwrite(STDERR, "Build requires 64-bit PHP 8.5 with SQLite\n");
    exit(1);
}'
for script in deploy/*.sh; do bash -n "$script"; done
for script in deploy/*.php deploy/health/*.php jit/*.php jit/public/*.php website/*.php stdlib/http.php runtime.php; do
    php -l "$script" >/dev/null
done
.venv/bin/python -m unittest discover -s tests -q
./ai test .
php jit/cli.php test website build/website-tests
.venv/bin/python -m tools.pack_jit --release "$id" "dist/$id/release.zip"
