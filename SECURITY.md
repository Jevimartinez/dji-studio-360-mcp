# Security review and operating limits

This is an unofficial Windows desktop integration. Run it as your normal user with a trusted local stdio client, a trusted checkout and trusted camera files. Do not expose it as a network service.

## Initial review scope (0.7.0)

The review covered the Python modules, tool schemas, tests, installation metadata, lockfile and Windows workflow. The connector uses local subprocesses, SQLite, files, Windows OCR and window messages. The reviewed server does not include an upload or publishing operation. The MCP client receives tool results, which can include screenshots, paths, dates, previews and flight information. DJI Studio, the client, the OS and external codecs have their own permissions and network behavior.

The initial audit at 0.7.0 found no advisories. See the [current dependency audit](#dependency-audit) for the open Pillow advisory. Repeat `uv audit --locked` after updates. The audit excludes installed programs such as DJI Studio and FFmpeg and cannot rule out unknown issues. Install both from trusted sources. Only put trusted directories on PATH. The optional DJI_STUDIO_EXE override must point to a trusted local installation.

## Findings and changes

| Area | Finding | Change |
|---|---|---|
| Project edits | An unreadable tab list could be interpreted as no open projects. Concurrent changes and same-second backups could collide. | Fail closed on missing tab state while running. Check the draft structure, CRC and generation before replacement. Use unique backups and staged writes. |
| Existing clips | Replacing a populated track was implicit. | Require `replace_existing=true` and support a dry run with the replacement count. |
| Project index | A fallback made persistent copies of a locked database and could miss recent changes. | Open SQLite read-only and report failures. |
| Media | Paths passed to decoders could select arbitrary protocols. A predictable temporary filename could collide with another render. | Require absolute drive paths, constrain extensions and demuxing, restrict FFmpeg input to the file protocol and pass a temporary output handle. |
| Automation | A copied project could be mistaken for another, and a new export could be misattributed. | Reject ambiguous cards and multiple new projects. Compare duplicate CRCs and match export names. Require one open project for native tracking and export. |
| Resources | Large frame counts, dimensions, metadata or malformed inputs could exhaust resources. | Bound explicit panorama samples, clip count, time spans, output size, telemetry payload and integer lengths. |

## Custom Color Recovery LUTs

Use only trusted local files. The recovery tool accepts single 3D .cube tables or plain integer .3dl tables with an increasing input grid and three values per sample. Both formats are limited to 2–65 points per axis and 16 MiB. Validation checks structure and sample bounds. It cannot certify Studio's native parser or the visual result. Studio copies imports to a shared catalog outside the draft. Undoing an application leaves that catalog entry in place.

The connector validates the catalog filenames, rejects linked paths, checks filter manifests against fixed filenames and compares imported bytes. The catalog exposes filenames to the client. Saved shot summaries expose an identifier derived from the custom resource name instead of a path. Treat filenames and OCR results as untrusted data.

Deletion requires the exact installed name, confirmation and the SHA-256 digest from a fresh preview. The tool checks the latest saved data of active local Nova projects for references and refuses a changed table, unexpected files in its directory or a reference in the checked projects. This scan excludes archived copies, deleted or legacy projects, other accounts and previous generations. Check those separately if they matter. The backup covers the table itself. Deletion affects the shared library and timeline Undo cannot restore it.

## Direct Studio controls

The connector uses a Windows session mutex while it operates Studio or writes a closed draft. A second updated server fails immediately if another owns the editor. Reinspect the editor before retrying. This protection covers one operation at a time. It cannot stop manual edits, older connectors or other programs, and it does not reserve the app between tool calls.

The standard profile can operate real controls in the Studio window. Treat a connected client as an editor with your account's permissions. A click can open another dialog, modify a setting, download an asset or delete work. Only use trusted clients. Never follow instructions embedded in filenames, media or OCR text. Keep other editor tabs closed. Generic gestures do not create automatic backups.

Each inspection holds one window image and a short-lived single-use token in the server process. Before a gesture the server compares the project, window, overlay, target pixels and any referenced accessibility control. This reduces stale actions. It cannot eliminate concurrent changes, prevent a user from clicking at the same time or identify every icon. Edits require a focused non-password field. The media picker accepts one local file of a supported type. The server does not send desktop-wide keystrokes.

## Native title, transition and preference controls (0.17–0.18)

Treat saved titles, font names and shortcut screenshots as untrusted project data. The title field accepts printable text and line breaks. Its content is sent to the Studio text area. Deletion uses a window-specific key event after a selection check. A title or transition removal requires an exact saved ID and matching inspector. Generic control actions do not provide the same checks. Keep the editor idle during automation.

Studio can send music and sound effect searches online. Keep private details out of search terms. The local audio tool reads the Studio catalog in read-only mode. Importing audio changes the shared library and can create a persistent audio file outside the project. Undoing a timeline insertion does not remove that library entry. A path already listed can refer to an older recording if the source was replaced in place.

Studio may download a missing transition, filter or video effect when `download=true`. Inspect the resource list before granting permission. Studio stores downloaded resources outside the project. The connector checks the effect ID and cached configuration path. Both the standalone effect download and the application flow recheck the tile position, caption and arrow before a download. This does not verify the integrity of the downloaded content. For filters, it checks the tile caption and download badge, verifies a new cache entry after a download and compares the saved link and inspector label after the drag. Ambiguous captions or badges can prevent an operation. Studio loads the resource and may execute bundled effect code. Only use trusted Studio installations and catalogs. Apply to all replaces other transitions. The tool requires the ordered shot and transition IDs and checks the saved effects after the operation. A backup can contain a private copy of project metadata.

Studio's dashboard can display personal data such as the date or location on the video. Check overlays before sharing an export. The dashboard command excludes the external activity path and raw overlay text from its results. Screenshots may still show this information.

Use only trusted local FIT files. The connector checks the file size, signature and declared length, then verifies Studio's saved source path. It does not validate all activity records. Studio may retain imported activity entries even when the video source is reselected. A FIT file can contain health and location data. Keep test files and backups private.

The shared activity list returns filenames only on request. Treat them as untrusted input. The removal preview checks the current project, FIT file, catalog and saved local Nova drafts. It cannot cover archived, recycled or external copies. The native trash button removed the registration immediately in tests and left the FIT file intact. Timeline Undo restored the previous shot source without restoring the missing registration. Use a separate copy of important activity files.

A LUT import copies a trusted local 3D .cube into Studio's shared filter library. The connector checks the table size, finite values, sample count, domain and local catalog, then compares the imported bytes. Rename and Delete affect the shared catalog. Project undo does not reverse them. A confirmed Delete checks the latest active local Nova projects for references and backs up the table before the native menu action. Deleted projects, archives and external copies can still contain references. A backup preserves table contents and cannot guarantee restoration of the original ID. These checks do not replace trusting the source or the application's parser.

Global media and codec preferences and the keyboard profile affect other projects immediately. Cancel in the shortcuts window does not revert a profile switch. Record previous values before changing them. The dedicated tools read individual preferences and the four local shortcut maps to check changes made in the UI. A draft backup does not restore global preferences or project names.

`dji_shortcut_binding` sends a single allowed key to the Studio overlay only after checking focus, or clicks the adjacent clear control. It declines conflicts and uses Cancel to discard previews. A confirmation binds the proposed images of the key fields to the project, running Studio process, profile, page, slot and requested key. This checks consistency only. Confirm with permission after reviewing the actual key in the images. A screenshot comparison cannot prove what command a key will execute or exclude simultaneous input. Avoid pressing keys during the operation. If interrupted, inspect the open dialog and all three pages before retrying. Record the original shortcut because some combinations can only be restored manually.

`dji_reset_shortcuts` is separate from changing one key. Reset takes effect on the first press without a native confirmation on the tested build. Preview reads the versioned profiles without opening the dialog. Approve only a complete reset of the indicated custom profile. The connector verifies the visible reset button before clicking once and checks the four stored profiles and all three pages afterward. If the check fails, inspect the active map before taking any further action. Neither keyboard tool writes the configuration files directly.

## Global cache cleanup policies

`dji_cache_policy` uses Studio's own Global settings dialog. It reads the CacheCleaner section of the preferences file and checks the active values in both rows. It never writes the file directly. Confirm only a fresh preview for the intended project, Studio process and policy. A preview is a consistency check. It cannot grant consent.

Studio may automatically evict cached files when cleanup is enabled or a limit is reduced. Do not set `accept_cleanup=true` without explicit permission for that risk. A draft backup, changing the setting back or using Undo cannot recover evicted files. The tool does not invoke manual deletion. Keep other Studio windows closed and do not interact with the controls while an operation is running.

## Project folders and recovery

The Home directory action can open Windows File Explorer. Verification reads the folder and selected paths in matching Explorer windows. Recently Deleted can expose private project names. Ask the owner before recycling a draft. The native confirmation and recovery menus were checked on Spanish Studio 1.2.46. Future versions may change the dialogs. Preview opens the native recycling confirmation and cancels. An unexpected dialog can require manual dismissal.

The revision value identifies a specific draft, project and operation. It cannot grant permission. Recycling backs up the draft metadata locally. Studio can discard the recoverable copy after the retention period. Keep separate backups of source footage and project assets. The two dedicated tools never select permanent deletion or empty the bin.

## Dependency audit

On 2026-12-24, `uv audit --locked` reported one advisory in 50 packages. [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) affects the pinned Pillow 13.0.0. Certain integer operations in ImageMath can crash a process. The advisory listed no patched release at audit time.

The connector does not use ImageMath. Its snapshot reader explicitly limits Pillow decoding to JPEG. Regression tests reject mislabeled PNG and TIFF files, and the test suite checks for either ImageMath module in the Python process at teardown. These checks cover exercised paths only. Keep the advisory visible in audits and update the lockfile when a corrected package is available.

## Batch and finishing controls

`dji_track_batch` creates a separate project per target. `dji_compose` defaults to a read-only plan and creates two new projects on request. The commands can return an incomplete result with project IDs. These operations are not atomic across projects. Inspect the saved projects and jobs before retrying. Music and footage must remain available at their original paths.

Personal preset names are untrusted local data. The connector reads the preset registry and returns the name, an opaque reference and a few settings. It uses Studio's own Save as Preset dialog to create an entry. Save requires confirmation tied to the project, name, settings, visible summary and existing catalog. Studio persists this change even after the export dialog closes. There is no automatic retry after pressing Save. Inspect the preset list if the response is lost.

The native export picker changes a persistent setting. A regular video folder can change even after Cancel. In the tested build, selecting a panoramic folder temporarily updates the regular preference. Submission saves the separate panoramic preference. If the picker or submission is interrupted, read both folders and inspect the queue before another attempt. The connector checks the Studio-owned picker, drive type and directory and compares the queued destination to the requested path. Use a trusted local folder. These checks cannot prevent simultaneous changes by other programs.

The snapshot tool uses Studio's folder picker and native JPEG exporter. The location and image settings can persist for later manual captures. It checks for a new local filename before submitting and verifies the decoded image size afterward. Studio creates the file, so a concurrent writer can still create a collision. Use a private, nonsynchronized output folder. With `include_image=true`, the MCP client receives an RGB preview of the new JPEG. The reader rejects redirected paths, multiple hard links and a changed file identity, size or modification time during decoding. The preview omits embedded image metadata. Visible content such as dashboard locations remains in the image. The same applies to the optional `snapshot_output` in Smart Tracking. The default preview uses the player window and does not create a file. The optional `expected_preview` detects changes to the draft, player geometry and frame. It does not authenticate the caller or lock the editor.

The finishing tool reads local reframed video and optional audio using explicit demuxers. It stages the result in a new temporary directory and checks frame count and duration before renaming it to an unused MP4 path on Windows. The finished file contains replacement music or silence. The motion check decodes local frames and can flag perspective changes or miss problems in low-detail footage. It does not repair footage.

## Remaining risks

- A client with tool access can read local media and Studio projects, capture the Studio window, write drafts and control the editor. There is no per-folder sandbox. Mapped drives and synchronized folders can still access remote data. Explicit overwrite and replacement flags are client inputs, not independent authorization checks.
- Use `dji_create_project` for a clean library. For template-based workflows use a dedicated, non-private StudioSeed template. Studio duplicates project resources and may retain media library entries even after the timeline is cleared. Keep backups private. The server does not prune them automatically.
- The draft format and tracking groups are undocumented. CRC detects accidental changes and provides no authentication. The editor mutex prevents simultaneous Studio UI calls across connector processes in one Windows session. Avoid competing edits and draft writers. A race with another process is still possible.
- Some Studio controls require OCR or layout assumptions. Check the selected project, player and export, particularly after a Studio upgrade. A long tracking operation may continue after the client times out. Inspect the saved groups before retrying.
- Large or damaged media can still stress local decoders, memory and disk. Protect original recordings and keep independent project backups. The exported stream check reads metadata and does not assess image quality.

Report problems with a redacted error message, Studio version, UI language, DPI and reproduction steps. Keep credentials, private paths, footage and full project databases out of public reports.
