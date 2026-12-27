#!/usr/bin/env bash
# Explicit publication of an approved, clean commit to the operator's configured SSH target.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${DEPLOY_SSH_HOST:?Set a verified SSH alias}"
: "${DEPLOY_ROOT:?Set the verified absolute remote project root}"
commit=$(git rev-parse --verify HEAD)
check_source() {
    [[ $# == 1 && "$1" == "$commit" && "$(git rev-parse HEAD)" == "$commit" && -z "$(git status --porcelain)" ]] || {
        echo 'Require a clean checkout and the approved full HEAD commit as sole argument' >&2
        exit 1
    }
}
check_source "$@"
id="${commit:0:12}-$(date -u +%Y%m%dT%H%M%SZ)"
echo "Commit: $commit; version: $(<VERSION); release: $id"
bash deploy/build.sh "$id"
check_source "$@"
bash deploy/deploy-ssh.sh "dist/$id/release.zip"
