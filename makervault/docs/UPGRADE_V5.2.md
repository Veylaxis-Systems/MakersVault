# Upgrade to MakersVault v5.2

This guide covers production Compose installations moving to database schema 19.
Check [GitHub Releases](https://github.com/Veylaxis-Systems/MakersVault/releases)
for the matching images and workstation bridge before starting. Read
[Backup and Recovery](BACKUP_AND_RECOVERY.md) first. To roll back, restore
the matched database and storage snapshot you make before upgrading.

## Before the maintenance window

- Confirm the installation uses `docker-compose.deploy.yml` (the historical
  `docker-deploy.yml` remains a tested compatibility alias).
- Record the exact Compose project name and currently deployed API/web image tags.
- Preserve existing data-volume names and bind mounts. Changing the Compose
  project name can create a new empty set of named volumes instead of upgrading
  the current vault.
- Confirm enough free disk space for the live database/storage plus a complete
  local backup and an off-host copy.
- Update the repository or copy the v5.2 scripts without starting new images.
- Read the v5.2 release notes and known limitations.
- Have the previous API/web tags available locally or in the registry.
- Upgrade the workstation bridge with the matched API/web release. New preset
  import requires explicit workstation/browser approvals; it never imports
  automatically during server migration. Saved presets remain usable for planning
  while the bridge is offline.

## 1. Validate configuration

From `makervault/`, validate without creating containers:

```bash
docker compose \
  --project-name makersvault \
  --env-file .env \
  -f docker-compose.deploy.yml \
  config -q
```

The existing `.env` must provide a unique administrator password of at least 12
characters and a distinct random signing secret of at least 32 bytes. Keep the
current file; do not run `setup-env.sh` over an existing installation. See
[Secure Deployment](SECURE_DEPLOYMENT.md) for the complete security contract.

Set `PUBLIC_URL`, `CORS_ORIGINS` and `TRUSTED_HOSTS` for the final HTTPS deployment
and verify that the TLS proxy forwards all paths to the web service. Production
login requires HTTPS even over a LAN or VPN. An existing database account is not
reset by changing `.env` credentials; follow any temporary/legacy password-change
prompt after signing in.

The preview policy default is now `2`. If the existing `.env` overrides it, use:

```dotenv
PREVIEW_POLICY_VERSION=2
```

This reconsiders old failed preview states once, including files affected by the
3MF parser changes, while preserving successful cached thumbnails. It does not
raise the upload or preview resource limits. Update both the API and web images.
In Automatic mode, existing STEP/STP and fabrication files previously skipped
because of their format can generate card previews as you browse. No re-upload
or library rescan is needed.

The same policy version also works for previously paused model cards. With
both updated images, Automatic mode queues eligible cards after smaller ones.
The second pass uses the detail limits. To keep large conversions manual,
pass `PREVIEW_DEFERRED_MODELS=false` to the API container. Older Compose
manifests may need the variable added to the API service environment.

Existing accounts remain password-only after migration. If passkey MFA will be
used, configure its stable final HTTPS origin before enrollment:

```dotenv
WEBAUTHN_RP_ID=vault.example.com
WEBAUTHN_ORIGIN=https://vault.example.com
WEBAUTHN_RP_NAME=MakersVault
```

Do not enable a required policy during the upgrade itself. First return the vault
to service, let targeted accounts enroll, verify recovery access, and then stage
the policy in **Settings → Accounts & Access**.

## 2. Create the rollback point

Create a stopped matched backup while the old images are still selected:

```bash
./scripts/backup.sh \
  --project-name makersvault \
  --output backups/pre-v5.2.tar.gz \
  --release <current-version> \
  --source-revision <current-tag-digest-or-revision>

./scripts/verify-backup.sh backups/pre-v5.2.tar.gz
```

Copy the verified archive off the Docker host. Do not continue if verification
fails or if the manifest reports missing managed/related files or prepared
pointers that you have not investigated.

## 3. Select the v5.2 artifacts

After publication, set both versioned image tags in `.env`.

```dotenv
API_IMAGE=shotgunwilly555/makersvault-api:v5.2.0
WEB_IMAGE=shotgunwilly555/makersvault-web:v5.2.0
```

Pull and start the matched pair:

```bash
docker compose \
  --project-name makersvault \
  --env-file .env \
  -f docker-compose.deploy.yml \
  pull

docker compose \
  --project-name makersvault \
  --env-file .env \
  -f docker-compose.deploy.yml \
  up -d
```

API startup applies each missing schema migration once. Unknown future migrations,
recorded-name mismatches, and failed migrations stop startup rather than guessing.

## 4. Verify before returning service

```bash
docker compose \
  --project-name makersvault \
  --env-file .env \
  -f docker-compose.deploy.yml \
  ps

docker compose \
  --project-name makersvault \
  --env-file .env \
  -f docker-compose.deploy.yml \
  logs --tail 100 api web
```

Then sign in and verify:

- nested folders and model counts;
- renamed models, creator/collection/tags/notes;
- representative STL, STEP, 3MF, image, and document downloads;
- supporting-document lists and prepared-print summary/handoff;
- a STEP detail preview and a representative multipart 3MF, plus clear fallback
  guidance for files that exceed preview budgets;
- Project folder browsing and membership-only **Remove from Project**;
- mounted-import state and one available no-copy source;
- the v5.2 bridge from each workstation that uses local handoff;
- an existing printer preset and plate recipe, if used; review any exported
  unsliced plate in the intended slicer before printing;
- password login for every required account; if passkeys are configured, enroll two
  for an Administrator where practical, test a fresh password-plus-passkey login,
  and only then select a required policy.

Changing `AUTH_SECRET` intentionally invalidates old browser sessions. Sign in
again; do not interpret that as lost vault data.

Create a second verified backup after acceptance and label it as post-upgrade.

## Roll back

Stop user activity. Keep the failed/new installation intact until its logs are
captured. Restore only the pre-upgrade matched archive:

```bash
./scripts/restore.sh \
  --project-name makersvault \
  --archive backups/pre-v5.2.tar.gz \
  --replace \
  --leave-stopped
```

Set `API_IMAGE` and `WEB_IMAGE` back to the recorded previous tags, validate the
Compose configuration, and start the stack. Do not start an older image against a
database that the v5.2 image has migrated; the snapshot restore is the downgrade.

## What the upgrade does not restore

External index-in-place bytes, browser cookie values, import-site cookies, and
workstation bridge configuration are not server-backup content. Schema-17 raw
backup includes keyed server-side session records but not the browser's cookie
value. It also contains public passkey credential state, but never private keys or
device-unlock material. Raw restore revokes sessions and consumes pending passkey
ceremonies; registered credentials remain bound to the configured RP. Remount
external libraries at the same paths and reinstall the matching v5.2 bridge where
needed. See [Backup and Recovery](BACKUP_AND_RECOVERY.md) for details.
