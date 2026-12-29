# Optional SSH deployment for the project website

## 1. Scope

`deploy/` packages the **website** with the optional PHP runtime. The Python
interpreter, CLI and GitHub downloads work independently of this deployment.
The test workflow never publishes a site. Deploy only an approved clean
commit to a verified target, and keep activation records privately.

## 2. Stack

This hosting profile targets 64-bit PHP 8.5 for web and CLI (`php85`).
The CLI deployer needs `ZipArchive`, `proc_open`, `flock`, symlinks, `rename`
and verified HTTPS streams with `allow_url_fopen`. Apache needs `mod_rewrite`
and `.htaccess`. There is no database, cron job, Composer or Node service.
CLI and web PHP may have different patch versions. Check both on each host.

## 3. Access

Use an SSH alias with `HostName`, `User`, `Port`, `IdentityFile` and
`IdentitiesOnly yes`. Verify the host key independently and store it in
`known_hosts`. The transport enforces batch mode and strict host checking.
Keep credentials and actual paths outside version control.

## 4. Layout

Create a dedicated directory outside every document root. Configure the
domain to serve **only `current/public`**, with HTTPS and HTTP-to-HTTPS
redirection at the host. Verify symlink support before the first deployment.
Never replace a physical `current` directory with files in it.

```text
deploy/       deploy.php, config.json, init-health-auth.php
incoming/     private archives
shared/       health-auth.json, health-client.json, health-cache/
releases/ID/  public/, src/, ai-lang/, var/cache/, health and release metadata
current  -> releases/ID
previous -> releases/PRIOR_ID
```

## 5. Private configuration

On the server, from the project directory:

```sh
pwd -P
php85 -v
php85 -m
umask 077
mkdir -p deploy incoming shared
mkdir -m 755 releases
```

Transfer `deploy/deploy.php`, `deploy/init-health-auth.php` and a private copy
of [config.example.json](../../deploy/config.example.json) as `deploy/config.json`.
Set `root`, the absolute `health_basic_auth_file` path under `shared` and
the exact HTTPS `health_url` ending in `/health.php`. No redirects.

```sh
chmod 600 deploy/config.json
php85 deploy/init-health-auth.php "$(pwd -P)/shared" healthcheck
```

Only the verifier hash and shared health cache are linked into each release.
Never link the client password file. Keep credentials at mode 0600 and caches
at 0700. Web PHP must run with appropriate account permissions.

## 6. Build

From the local repository, `bash deploy/build.sh` installs Python dependencies,
checks syntax, runs tests (including the separate SQLite demo), and packages
an explicit allowlist into `dist/ID/release.zip` plus `release.zip.sha256`.
The manifest uses `VERSION`. The ZIP excludes credentials, runtime data,
server tools and activation metadata. Each release needs a new ID.
The build also tests the allowlisted packages in `tools/catalog.py` and
generates the read-only `/registry/index.json` and SHA-256 named JSON files.
Check the index and a pinned fetch after activation. Preserve the existing
package versions and hashes when extending the catalog. A rollback restores
the previous catalog along with the site.

## 7. Publish

Export `DEPLOY_SSH_HOST` and `DEPLOY_ROOT` with your verified SSH alias and
absolute server directory. Set `APPROVED_COMMIT` to the full approved SHA.

```sh
bash deploy/publish.sh "$APPROVED_COMMIT"
```

For a previously verified build, use `bash deploy/deploy-ssh.sh "dist/$ID/release.zip"`.
Alternatively, upload both files to `incoming/` and run on the server:

```sh
php85 deploy/deploy.php deploy deploy/config.json incoming/release.zip "$(cat incoming/release.zip.sha256)"
```

The deployer locks, checks the digest and ZIP paths, extracts a fresh directory,
links shared state, compiles `site::handle` and checks prerequisites before
switching. It writes UTC activation metadata immediately before the switch.
Record commit, version, release ID, digest, UTC time and check outcome privately.

## 8. Recovery

Before activation, a preparation failure leaves the active release intact.
After a failed HTTP check **the new release remains active**. Inspect the error
and `readlink previous`. To return to a known good ID, from the server directory:

```sh
php85 deploy/deploy.php rollback deploy/config.json "$PRIOR_ID"
```

There is no previous release on first install. Preserve the initial directory
and private configuration separately. This website has no database migrations.
Retain at least five releases plus `current` and `previous`. Remove old uploads
manually, never following symlinks into `shared/`.

## 9. Checks

The authenticated HTTPS endpoint checks PHP 8.5, 64-bit integers, headers,
JSON, hash, PCRE, SPL, readable JIT and site files, and writable caches.
Tokenizer and OPcache are optional. Missing credentials return 401; required
check failures return 503. A shared lock caches successes and failures for
10 seconds. New activations cannot reuse earlier checks. The deployer requires
three distinct successful `check_id` values for the active `release` within
40 attempts at five-second intervals. `version` and `deployed_at` identify the
build and activation. Also check `/`, `/de`, private-path denial and
`POST /run/sum` with `[12,18,12]` returning `42`.

## 10. References

[PHP support](https://www.php.net/supported-versions.php) ·
[ALL-INKL FAQ](https://all-inkl.com/wichtig/faq/) ·
[Release checks](../../tests/test_release.py).
Hosting capabilities depend on the account. No deployment target is bundled.
