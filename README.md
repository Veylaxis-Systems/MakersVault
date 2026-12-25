<p align="center">
  <img src="makervault/docs/images/holiday-logo.png" width="540" alt="MakersVault holiday logo" />
</p>

<p align="center">
  <a href="https://buymeacoffee.com/supportw0?new=1">
    <img src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-FFDD00?style=for-the-badge&amp;logo=buymeacoffee&amp;logoColor=black" alt="Buy Me a Coffee" />
  </a>
</p>

[![Status: stable](https://img.shields.io/badge/status-stable-brightgreen)](https://github.com/Veylaxis-Systems/MakersVault/releases)
[![Version 5.2.0](https://img.shields.io/badge/version-5.2.0-blue)](https://github.com/Veylaxis-Systems/MakersVault/releases/tag/v5.2.0)
![Docker Pulls](https://img.shields.io/docker/pulls/shotgunwilly555/makersvault-web)
![License](https://img.shields.io/github/license/Veylaxis-Systems/MakersVault)

# Makers Vault

Makers Vault is a self-hosted library for 3D models, electronics projects and workshop files. Browse models in your browser, keep assembly instructions with each revision and open files in the slicer on your workstation. Run the vault with Docker and access it from your browser.

**MakersVault v5.2.0 · December 25, 2026** — [Release notes and downloads](https://github.com/Veylaxis-Systems/MakersVault/releases/tag/v5.2.0) · [Upgrade guide](makervault/docs/UPGRADE_V5.2.md) · [Known limitations](makervault/docs/KNOWN_LIMITATIONS.md)

## Makers Vault Home Screen

![MakersVault library with the 3D Prints folder expanded and four rendered model cards](makervault/docs/images/v5.1/home-screen.png)

[Getting started](#getting-started) · [File types](#supported-file-types) · [UI walkthrough](#ui-and-feature-walkthrough) · [Make Plate](#make-plate) · [Settings](#settings) · [Operator documentation](#project-and-operator-documentation)

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, three.js and occt-import-js.
- **Backend:** FastAPI, SQLModel and SQLite.
- **Workstation bridge:** Go application with local protocol handlers.
- **Deployment:** Docker and Docker Compose.

## What's new in v5.2

- **Browse large libraries.** Drag folders into other folders and keep scrolling to load more cards. Smaller previews appear first while larger models wait for a second pass.
- **Inspect designs from the grid.** Preview STEP parts, Gerber layers and drill files on their cards. Keep KiCad project archives alongside mechanical parts and assembly notes.
- **Plan a print.** Import printer presets from Bambu Studio, OrcaSlicer or PrusaSlicer, then arrange STL parts with [Make Plate](#make-plate) and open the layout in your slicer.
- **Keep your work together.** Group files in Projects, recover earlier versions and restore deleted items from Trash.

## Getting Started

### Docker Compose

Use a Docker host with Docker Compose, persistent storage, and an HTTPS hostname served by a reverse proxy. HTTPS is required for production sign-in, including access over a LAN or VPN.

**Existing installation?** Follow the [upgrade guide](makervault/docs/UPGRADE_V5.2.md). Preserve your Compose project name, data volumes and `.env`. Verify a [database and storage backup](makervault/docs/BACKUP_AND_RECOVERY.md) before changing images.

For a new installation, clone the v5.2.0 tag.

```bash
git clone --branch v5.2.0 --depth 1 https://github.com/Veylaxis-Systems/MakersVault.git
cd MakersVault/makervault
./scripts/setup-env.sh
```

Configure `.env` and your reverse proxy as described below. Confirm that both images use `v5.2.0` before pulling them.

```bash
docker compose -f docker-compose.deploy.yml config -q
docker compose -f docker-compose.deploy.yml config --images
docker compose -f docker-compose.deploy.yml pull
docker compose -f docker-compose.deploy.yml up -d
```

Keep the API, web and workstation bridge on the same release. If you have `API_IMAGE` or `WEB_IMAGE` overrides in `.env`, update both together. Use versioned tags for upgrades so you can identify the exact images you deployed.

| Compose file | Purpose |
| --- | --- |
| `makervault/docker-compose.deploy.yml` | Production deployment using published images. |
| `makervault/docker-compose.yml` | Local source builds and development; includes development authentication defaults. |
| `makervault/docker-deploy.yml` | Compatibility alias for the production manifest. |

### Setting up the .env file

`setup-env.sh` creates a new `.env` from the canonical example, generates an administrator password and a distinct signing secret, protects the file with mode `600`, and prints the password once. Save it in your password manager. The helper refuses to overwrite an existing `.env` and does not configure TLS.

The initial username defaults to `admin`. These credentials bootstrap the first account; after that, account passwords live in the vault database. Changing `AUTH_PASSWORD` in `.env` does **not** reset an existing account. Use **Settings → Accounts & Access** or the documented [stopped-instance recovery procedure](makervault/docs/SECURE_DEPLOYMENT.md).

For the recommended single-host deployment, set:

```dotenv
PUBLIC_URL=https://makersvault.example.com
CORS_ORIGINS=https://makersvault.example.com
TRUSTED_HOSTS=makersvault.example.com
VITE_API_URL=
```

Keep the generated `AUTH_PASSWORD` and `AUTH_SECRET`. Set `PUID` and `PGID` to the host user/group that should own API-managed files; both default to `1000`. The web service runs separately as UID `101`.

### Reverse Proxy Support

Point your HTTPS reverse proxy at the **web service on port 5173**. Forward all paths unchanged and preserve the browser's Host header. The web service serves the UI and forwards `/api/*` internally to `api:8000`, so a separate public API hostname is not needed.

1. Choose the final hostname and obtain a trusted TLS certificate.
2. Set the matching HTTPS values in `.env`.
3. Route the proxy to the web service using private networking.
4. Start the stack and open its HTTPS URL.

For a proxy running directly on the Docker host, loopback bindings such as `WEB_PORT=127.0.0.1:5173` and `API_PORT=127.0.0.1:8000` keep upstream ports local. A containerized or separate-host proxy needs an appropriate private route instead. Do not expose the upstream ports directly to the public Internet.

The routing contract works with reverse proxies such as Nginx Proxy Manager, Nginx, Caddy, Traefik or HAProxy. See the [reverse-proxy guide](makervault/docs/architecture/REVERSE_PROXY.md) for the topology and [secure deployment guide](makervault/docs/SECURE_DEPLOYMENT.md) for the complete configuration.

### Quick troubleshooting

| Symptom | Check |
| --- | --- |
| Browser reports an SSL/protocol error | DNS, certificate and port 443 must reach the TLS proxy. The web service on 5173 serves upstream HTTP. |
| UI loads but `/api` requests return 404 | Forward `/api` unchanged to the web service; let it route to the API. |
| Login or an action fails with an origin/CORS error | Match `PUBLIC_URL` and `CORS_ORIGINS` to the browser's exact HTTPS origin, including a nonstandard port. |
| Browser tries to reach an old server or private IP | Check `VITE_API_URL` and the browser's Reverse Proxy setting; use the recommended same-origin configuration. |
| Containers refuse to start | Inspect `docker compose -f docker-compose.deploy.yml logs --tail 100 api web` and correct the reported configuration or storage error. |

## Project and Operator Documentation

- [v5.2 release notes](makervault/docs/RELEASE_NOTES_v5.2.0.md) and [changelog](CHANGELOG.md).
- [Upgrade guide](makervault/docs/UPGRADE_V5.2.md).
- [Backup and recovery, including portable vaults](makervault/docs/BACKUP_AND_RECOVERY.md).
- [Secure deployment and account recovery](makervault/docs/SECURE_DEPLOYMENT.md).
- [Configuration reference](makervault/docs/architecture/CONFIGURATION.md).
- [Bridge installation and diagnostics](makervault/slicer-bridge/README.md).
- [Known limitations](makervault/docs/KNOWN_LIMITATIONS.md).

### Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before a large change and use the issue forms for reproducible bugs or focused feature requests. Report vulnerabilities privately using [SECURITY.md](SECURITY.md).

## Features, UI Walkthrough, and Supported File Types

### Supported File Types

File storage, browser preview and slicer compatibility are separate capabilities. A file can remain downloadable even when the browser cannot preview it.

| File type | Browser behavior |
| --- | --- |
| STL, OBJ | Generated card previews and interactive inspection within configured limits. |
| 3MF | Uses embedded thumbnail artwork when available; bounded mesh/assembly previews and interactive inspection. Some complex or unsupported files may not render. |
| STEP, STP | Cached card thumbnails and interactive 3D views on demand. |
| SVG, PNG, JPG/JPEG, WEBP, BMP | Image viewing; supported raster files also receive thumbnails. |
| LightBurn `.lbrn`, `.lbrn2` | Bounded preview and local engraving-application handoff where supported. |
| KiCad project ZIP, `.kicad_pcb`, `.kicad_sch` | Keep a project on one card, preview boards and schematics, and open a trusted archive in KiCad with the bridge. |
| Gerber layers, drill maps and Excellon drills | See the copper, solder mask, paste, silkscreen, board outline or drill pattern on each file’s card. |
| KiCad footprints, symbol libraries, project settings and Gerber jobs | Preview a footprint or sample symbol, or see a summary of the settings or job. |
| PDF, text, office documents and other files | Storage/download or supporting attachments; no general document-preview promise. |
| ZIP | Keep the archive or review selected entries for extraction. Archive limits apply. |

Prepared print data is kept behind the model's summary and slicer action rather than presented as an ordinary supporting document. MakersVault does not require users to upload thumbnail images.

### Feature List

- Nested folders, folder search, breadcrumbs, tags, sorting and incremental library loading.
- Model names unique within a folder, plus creator, collection and notes.
- Single-file, folder and batch uploads with transfer and finalizing progress.
- Link import and deliberate mounted-library scans.
- Cached previews with automatic, on-demand and disabled card-generation modes.
- Supporting documents, prepared-print summaries and immutable version history.
- Visible bulk move, tag and download actions, plus recoverable library Trash.
- Projects that group existing library models without duplicating them.
- Descriptive Machine records, saved printer presets and versioned STL plate layouts.
- Workstation slicer/engraving/CAD handoff through the local bridge.
- Shared-vault roles, optional password-plus-passkey MFA and administrator audit review.
- Configurable managed storage, matched backups and portable `.mvault` exports.

## UI and Feature Walkthrough

### Logging in for the First Time

Open your configured HTTPS address and sign in with the administrator credentials created during setup, or the account supplied by your administrator. There is no shared default production password.

If prompted to replace a temporary or legacy password, choose a new password of at least 15 characters. Spaces and Unicode are supported. Each field has a show/hide control, and the confirmation field reports whether the new entries match.

![Sign-in and password change forms with visibility buttons and a confirmation that the passwords match](makervault/docs/images/v5.1/sign-in.png)

### Landing Page / All Items

Browse the library, open a folder, or switch to a Project from the sidebar. Expand folders to reveal subfolders and use the search and sort controls to narrow the current view. As you scroll toward the last row, MakersVault loads the next group of cards and keeps your selection. If a request fails, choose **Retry**. Keyboard users can also focus **Load more**.

![Drive train folder selected under 3D Prints and Mechanisms, with breadcrumbs, search, tags and sorting](makervault/docs/images/v5.1/library-navigation.png)

## Uploading Files

Use **Upload** for one or several files, **Upload Folder** for a directory, or drag files into the library. Choose the destination folder first. A folder upload preserves its relative hierarchy beneath the destination.

The upload display separates bytes transferred from files saved and the finalizing stage. A completed transfer can still need server-side validation and metadata work. Failed files are reported separately; large batches do not require manual thumbnail uploads. The default per-file upload limit is 512 MiB, distinct from the smaller preview and Make Plate processing limits.

![Upload and Upload folder buttons with examples of transfer, finalization, success and a partially failed upload](makervault/docs/images/v5.1/uploads.png)

### Importing via Link

Use the link-import action for supported MakerWorld, Printables or Thingiverse pages, or an eligible direct download. When the result is a ZIP, choose whether to keep the archive or review and extract selected entries. You can leave out documents or other files you do not need.

Site authentication, download availability and upstream page changes can affect imports. An authenticated site session is optional for supported providers; see [Imports Settings](#imports-settings). Private-network download URLs are not supported.

![Import link field and a ZIP file picker with six entries selected](makervault/docs/images/v5.1/link-import.png)

## Model Rendering, Tagging, and Adding Notes

Library cards use saved images to keep browsing responsive. In **Automatic** mode, STEP and STP cards generate a static view as they approach the screen. Double-click a model preview to rotate and inspect the geometry. The original file remains available for download or local-app handoff if conversion cannot complete.

If a solid part looks striped in an older STL, OBJ or 3MF thumbnail, browse the library as a member or admin with **Automatic** previews enabled. MakersVault refreshes older generated thumbnails as they come into view. In **On demand** mode, select **Refresh preview** on the card. You can keep the original upload.

**Large preview queued** means MakersVault will try that model after smaller cards finish. Keep the grid open while it works. Cards previously paused for file size, triangle count, archive size, entry count or memory can join this second pass automatically. No re-upload is needed.

**Preview limit reached** means the model exceeded the available processing limits. Your original remains available. By default, a deferred card can use up to 64 MiB of input, 500,000 triangles, 256 MiB of estimated memory and 30 seconds. Unsupported, malformed or timed-out files can still require a manual retry or a local CAD application.

![Interactive drive gear preview and a separate card showing the triangle limit and Retry preview action](makervault/docs/images/v5.1/model-details.png)

Edit a model's name, tags, creator, collection and notes on its card. Names are unique within a folder. Renaming a managed model preserves its extension and updates the current stored filename; externally owned index-in-place files cannot be renamed by the vault.

### Tagging Files and Adding to Folders

Create a folder from the sidebar and use its menu to add subfolders. On a model card, choose **Move to folder…**, search or browse the folder picker, and confirm the destination. Uploading while a folder is selected puts new content there.

Drag a folder by its name or icon onto another folder to move it along with all its files and subfolders. Hover over a collapsed folder to expand it, or hold near the top or bottom of the list to scroll. Drop on **All files** to return a folder to the root. You can also choose **… → Move folder…** and search for a destination.

Enter tags in the tag field; a comma completes the current tag. Use the library's tag and search controls to find related items across your organization.

![Folder menu, filtered destination picker and a model card with tags, creator, collection and notes](makervault/docs/images/v5.1/folders-and-metadata.png)

### Batch Organization

Select models with the card checkboxes, then use the **selection toolbar** for bulk move, tag, download or library Trash actions. Review the selected count and operation result; failures are reported per item. Selection applies to explicitly loaded and selected models, not every server-side search match.

Editing or removing a single card is a single-item action. Use the toolbar when you intend to act on the selection.

![Two models selected for a new tag and the result confirming both were updated](makervault/docs/images/v5.1/bulk-actions.png)

### Projects

Create a Project from the sidebar to collect models for an assembly or build. A model can belong to multiple Projects while retaining one library location and shared version history. Add Project notes, creator, source link, license and tags as needed.

Choose **Add existing items**, expand a folder or subfolder, then add its models. **Unfiled models** lists items outside folders; search finds candidates across the library and displays their folder paths. Larger lists load in pages.

**Remove from Project** removes only that membership. The model stays in the library and in other Projects. If the item has relationships inside the Project, a separate confirmation explains their removal. **Move to library Trash**, used from the library, affects the model everywhere it is used.

![Bench gearbox Project with the folder picker expanded and Remove from Project on a member card](makervault/docs/images/v5.1/projects.png)

### Version History

Expand **Version history** to review a model's revisions. Use **Add version** to upload a new primary file. Restoring an older version creates a new current revision, preserving the earlier history. Existing plate recipes retain references to the revisions they were saved with.

![Current and previous versions of the drive gear with Add version, Download and Restore controls](makervault/docs/images/v5.1/version-history.png)

### Trash and Restore

**Move to library Trash** makes a model recoverable from **Trash** while its retained data remains available. Restore it there if it was removed by mistake. Explicit permanent deletion and Empty Trash are administrator actions with confirmation.

Administrators choose automatic retention under **Settings → Trash Retention**:

| Policy | Behavior |
| --- | --- |
| Until space is needed — default | Retain deleted models until a managed write needs space to preserve the storage reserve; reclaim the oldest complete models first. |
| 1 day / 1 week / 1 month | Automatically permanently delete eligible models after the selected retention period. |
| Never | Disable automatic deletion; a write fails safely if the storage reserve cannot be maintained. |

Retention is about disk space, not RAM. MakersVault preserves a free-space reserve rather than waiting for a completely full filesystem, and never deletes external index-in-place source files.

![Two recoverable models and the Trash retention setting set to Until space is needed](makervault/docs/images/v5.1/trash.png)

## Open in Slicer

In **Settings → Open in Slicer**, enable the feature and select the application installed on your workstation. Model-card buttons update to match, such as **Open in Bambu Studio**. The chosen application must support the file being opened.

The catalog includes Bambu Studio, OrcaSlicer, PrusaSlicer, SuperSlicer, UltiMaker Cura and other slicers. Engraving software has a separate setting for LightBurn or EZCAD. General local-tool actions include FreeCAD, Inkscape and KiCad for matching files. A general CAD selector and Fusion adapter are unavailable in v5.2.

![Bambu Studio selected in Settings and the matching Open in Bambu Studio action on a model](makervault/docs/images/v5.1/slicer-settings.png)

## Slicer Bridge

Install the matching MakersVault bridge **on the computer running your slicer**, not just on the Docker server. For example, a vault hosted on a Linux server can hand a file to Bambu Studio on your Windows laptop when that laptop has the bridge installed.

Use the matching release's bridge binary for your OS and processor. Builds target Windows, Linux and macOS on x64/amd64 and ARM64; native application support varies. Follow the [bridge installation guide](makervault/slicer-bridge/README.md). Installation registers the local links used by **Open in…** actions; it does not install a slicer.

On first use, allow the browser to open the bridge, then confirm your vault's exact address on its local confirmation page. If the initial link expires while you confirm, click the model action again. The bridge checks the downloaded file before opening the selected application.

Linux discovery checks configured/native executables first, then known Bambu Studio, OrcaSlicer, PrusaSlicer and KiCad Flatpak installations. Detecting a slicer does not authorize reading its printer profiles. Unsupported install locations can require explicit local configuration. Run `makersvault-slicer list` or `makersvault-slicer doctor` for diagnostics.

![First-use bridge prompt asking whether to trust vault.example.test](makervault/docs/images/v5.1/bridge-pairing.png)

## KiCad Project Archives

1. Choose **Upload folder** or drop a single project folder into the library. Choose **Archive as one project** to keep all selected files together on one card. Check the folder for backups and private files first. **Choose separate files** lets you pick individual items instead.
2. Already have a ZIP from KiCad’s **File → Archive Project**? Upload it and choose **Import as zip**. Include one `.kicad_pro` and a matching board or schematic beside it, such as `flight.kicad_pro` and `flight.kicad_pcb`. Include any project-specific libraries you need.
3. Choose **View drawings** to switch between the PCB and schematic sheets. Use **Front**, **Back** and the zoom controls for a closer look. These previews are layout overviews. Verify design and manufacturing details in KiCad.
4. For a project you trust, choose **Open in KiCad** with the matching bridge installed. Each open creates a fresh local copy. Save your work somewhere permanent and upload an updated ZIP through **Version history** to keep the changes in MakersVault.

MakersVault keeps the original archive available for download. It does not watch your project folder or automatically upload edits.

![Sensor Hub PCB with the KiCad drawing selector, front and back views, and zoom controls](makervault/docs/images/v5.1/kicad-project.png)

### Individual KiCad and fabrication files

Store fabrication files separately to see each layer or drill pattern on its own card. Double-click for a larger view. Small holes and thin lines are enlarged for readability. Use your CAD or CAM tools to verify the full layer stack and dimensions before fabrication.

MakersVault can also draw a `.kicad_mod` footprint or a sample symbol from a `.kicad_sym` library. Files such as `.gbrjob`, `.kicad_pro` and `.kicad_prl` show a summary from that file alone.

![Front copper, drill pattern, Gerber job summary, solder mask, board outline and silkscreen previews](makervault/docs/images/v5.1/fabrication-cards.png)

## Model Bundles

Expand **Supporting files** on a model card and choose **Add files** to keep assembly PDFs, text notes and other documentation with that entry. Supporting documents can be downloaded or removed independently and are included in model ZIP downloads.

When prepared print information is available, the card can show a summary such as:

> Prepared for Bambu Lab P1S · PLA · 0.4 mm · 3h 12m

Only values present in the supplied data are shown. A 3MF can contain geometry, layout/settings or prepared print data; not every 3MF contains all of these. STL and STEP geometry do not themselves provide slicer settings or a prepared toolpath.

Prepared payloads stay behind the summary and slicer handoff rather than appearing as openable supporting documents. MakersVault passes supplied data to the configured slicer; it does not slice a model, connect to a printer or start a print. Review the target printer and settings in your slicer.

![Drive Gear prepared for a Bambu Lab P1S with assembly notes and a parts list attached](makervault/docs/images/v5.1/model-bundle.png)

## Machines and Printer Presets

Create descriptive workshop records under **Settings → Machines** and associate models with them. A Machine record describes equipment; it does not discover or control a physical device.

For an active FDM printer Machine, open **Printer presets** to import layout geometry from **Bambu Studio, OrcaSlicer or PrusaSlicer on Windows or Linux**:

1. Select the slicer and choose **Start preset import**, then **Open bridge for this request**.
2. Compare the vault address, slicer and matching code on the vault and bridge pages; approve the matching request.
3. On the bridge page, explicitly approve reading, choose the source, select presets and review the metadata before sending it.
4. Back in MakersVault, review the received dimensions, bed shape and exclusions. Select the presets and save them to the Machine.

Reading local profiles and sending metadata require separate consent. The import does not copy slicer account credentials or an entire settings directory. Flatpak/custom layouts may require explicit profile-folder selection. Refreshing a preset creates a new snapshot; existing recipes keep the snapshot they used.

Saved presets work while the bridge is offline. On macOS you can plan plates in your browser and open supported files locally. Discovering, importing and refreshing presets requires Windows or Linux.

![Printer preset review with a highlighted bed exclusion and the saved P1S preset](makervault/docs/images/v5.1/printer-presets.png)

## Make Plate

Make Plate organizes selected **STL revisions** into a saved layout and exports an **editable, unsliced 3MF**. Start with a Project containing your STL models and a saved printer preset.

1. Open the Project's **Plates** section and choose **Make Plate**.
2. Name the plate, select a printer preset, and set spacing and bed clearance.
3. Choose **Add STL from Project**, select an exact revision and add the required instances/quantities.
4. Use **Arrange** or adjust placement and rotation, then **Validate layout**. Resolve reported boundary, exclusion, height or overlap problems.
5. Choose **Save recipe version**. Later saves create history rather than overwriting the previous recipe.
6. Choose **Download unsliced 3MF**, or select a slicer under **Open plate with**, choose **Prepare slicer link**, then **Open in…**.

The generated file keeps separate editable objects and source scale. Choose and verify the printer and print settings in the slicer; Make Plate does not select them automatically, generate supports or slice the plate.

Planning is bounded to 100 instances, 32 unique STL revisions, 128 MiB per source, 256 MiB total and four million triangles. These limits apply to plate processing, not the size of your library or upload batches. Export requires closed, outward-facing STL shells. General STEP/3MF input conversion and automatic multi-plate splitting are not included.

![Saved nine-part Make Plate layout with a valid geometry check, instance controls and unsliced 3MF export](makervault/docs/images/v5.1/make-plate.png)

## Settings

Open **Settings** from the sidebar. Available actions depend on your account role. Browser preferences such as theme, slicer choice and preview mode apply to that browser; shared storage, retention and account settings are managed by administrators.

### Accounts & Access

Administrators create accounts and manage access to the shared vault. These roles do not create private per-user libraries:

| Role | Typical access |
| --- | --- |
| Viewer | Browse, download/export and open files in local applications. |
| Member | Viewer access plus recoverable content management and organization. |
| Administrator | Shared settings, accounts, administrative jobs, audit review and permanent deletion. |

Passkey MFA is **optional by default**. After the operator configures a stable HTTPS passkey origin, users can enroll a security key or platform passkey under **Accounts & Access**. Enrollment enables password-plus-passkey sign-in for that account; this is not passwordless login. Administrators can require passkeys for administrators or everyone after the affected accounts enroll. See [secure deployment](makervault/docs/SECURE_DEPLOYMENT.md) for policy and recovery details.

![Optional passkey settings and sample accounts with member, viewer and administrator roles](makervault/docs/images/v5.1/accounts-and-access.png)

### Themes

Choose **System**, **Light**, **Dark**, **Neon Green**, **Neon Purple** or **Neon Blue**. The choice changes the browser's background and accent colors.

![The same four models in the Light and Neon Blue themes](makervault/docs/images/v5.1/themes.png)

### Model Previews

Choose the amount of background card-preview work for this browser:

- **Automatic:** Generate missing previews as cards approach view, one job at a time. Interactive views take priority, followed by smaller queued files and then larger models. Members and admins save successful thumbnails to the server automatically.
- **On demand:** Generate missing previews only when requested.
- **Disabled:** Do not generate card previews; interactive details remain available.

Saved or embedded thumbnails are displayed in every mode. Other browsers can reuse saved thumbnails without parsing the model again. Existing STEP and fabrication files previously skipped because of their format can generate thumbnails without another upload. Preview limits are independent of upload limits. Changing preview mode keeps those limits in place.

![Model Previews settings with Automatic selected and On demand and Disabled available](makervault/docs/images/v5.1/preview-settings.png)

### Storage Structure

Managed files use a configurable path template. The default is `{folder}/{model}/{filename}`. Available tokens are `{folder}`, `{collection}`, `{tags}`, `{creator}`, `{model}`, `{name}`, `{filename}` and `{id}`; `{filename}` must appear in the final path segment.

Use **Reorganize existing managed files now** to apply a changed template to current managed content. Mounted index-in-place files stay at their original paths. Follow the backup guide before reorganizing a large existing library.

![Storage path template, example file path and option to reorganize existing files](makervault/docs/images/v5.1/storage-structure.png)

## Imports Settings

### Local Folders and Mounted Libraries

**Settings → Imports & Folder Scan** offers browser-selected folder imports and server-mounted scans. A browser-selected folder belongs to the workstation; a mounted path must already be visible inside the API container.

Choose the ownership mode deliberately:

- **Managed copy:** Copy eligible files into MakersVault-managed storage, where they can participate in normal management and backups.
- **Index in place:** Leave source bytes on the external mount. MakersVault tracks their location/state but does not rename, overwrite or delete them. Back up those external files separately.

Mounted scans report progress and failures and can be restarted. They are deliberate scans, not continuous filesystem watching. Changing mounts or removing external files can make indexed items unavailable without removing managed content.

![Mounted folder settings and a completed index-in-place scan with three files imported](makervault/docs/images/v5.1/folder-scans.png)

### Optional Import-Site Session Cookies

MakerWorld and Thingiverse have optional session-cookie fields. If an import needs your signed-in site session, sign in to that site, open the browser's developer tools **Network** panel, reload, select a request to that site and copy the **Cookie** request-header value into the matching provider field.

Values entered here persist in this browser's local storage and are sent to your MakersVault API when needed for that provider's import. They are sensitive account credentials, not a guaranteed bypass for site restrictions. Do not include them in screenshots or issue reports; clear an unneeded value with **Edit**, an empty field and **Save**. If the session expires, sign in to the provider again and replace it.

![MakerWorld and Thingiverse settings with both session cookie fields empty](makervault/docs/images/v5.1/import-settings.png)

## Backups and Portable Vaults

Use a verified **matched database-and-managed-storage backup** for disaster recovery and rollback. Raw operator backups include configuration secrets and need protected storage. External index-in-place bytes and workstation bridge configuration are separate backup responsibilities.

Portable **`.mvault`** exports transfer content and its supported history without account credentials or sessions. They are a logical export/clean-import format, not an in-place restore or a replacement for the raw backup. Project and model-history ZIP exports serve narrower sharing needs. Follow [Backup and Recovery](makervault/docs/BACKUP_AND_RECOVERY.md) for the exact operator commands.
