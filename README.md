# dji-avata360-mcp

[Technical notes](docs/INTERNALS.md) · [Upstream project by Fuzawa](https://github.com/Fuzawa-dev/dji-avata360-mcp)

Use Codex or another MCP client to edit DJI Avata 360 footage with DJI Studio on Windows.

The agent looks at the footage, plans the camera moves and builds the timeline. DJI Studio does the stitching, stabilization, color and export, so you can open the project and keep editing it yourself.

> Unofficial and not affiliated with DJI. It reads and writes DJI Studio project files, a format DJI does not document, so **a DJI Studio update may break it**.

## What it does

Ask your agent something like:

> Look at the footage in `D:\footage\coast` and cut a 30-second vertical video about the lighthouse and the rocks. Show me a preview, then export it with DJI Studio and apply the D-Log M LUT.

The agent will:

1. Unwrap each clip into a panorama with an angle grid, to find where the subjects are
2. Plan the shots and render a draft for you to check
3. Create a DJI Studio project with the clips, camera keyframes and D-Log M LUT
4. Export it by driving DJI Studio in the background, without taking over your mouse or keyboard

### Smart Tracking in DJI Studio

For native subject tracking, use a fresh project with one Free View OSV clip.

1. Call `dji_new_project`, then `dji_write_timeline`. Use at most one initial framing keyframe. Put the subject in view at the start.
2. Open it with `dji_open_project` as the only editor tab. Call `dji_smart_track` with the project ID alone to get the actual player image.
3. Call it again with the same ID and `box`, for example `[0.43, 0.425, 0.592, 0.54]`. These are left, top, right and bottom in the returned image, from 0 to 1. This edits the project. Studio may replace the framing keyframe.
4. Check `keyframe_groups` in `dji_read_project`. Verify the source range, sample count and framing in the export. A saved group does not guarantee a good track. If the result is unconfirmed, check Studio before retrying.

Use the regular video export for this reframed view. A panoramic export preserves the full sphere and ignores the camera path.

### Following a fixed subject with OpenCV

When you fly past something that **stays put**, such as a lighthouse, a rock or a house, the agent only has to point it out once. `track_subject` follows it through the footage, checks the result against the flight data, and works out where it is for the whole shot, so the camera stays on it. Stretches where it was hidden or lost are reported, with a sheet to check by eye. Just ask the agent to keep the subject in frame.

This tracker uses OpenCV and flight telemetry. It does not activate DJI Studio's native tracker or reliably follow moving people or cars. If the drone was hovering or the footage has no GPS data, the camera only glides between the marked positions.

### Shot styles

When following a subject, pick how to frame it; angles and field of view come from the flight path:

| Style | What it does |
|---|---|
| `center` | Subject stays dead centre (default) |
| `flyby` | Subject off to one side on the approach, leaving room ahead; the view widens at the closest pass, then looks back |
| `reveal` | Starts looking down at the ground or water ahead, then turns up onto the subject |
| `orbit` | Subject held slightly off centre while circling it |

Add `bank` to lean the horizon into turns like an FPV drone. Horizontal and vertical frames have their own turning limits, and you get a warning when a shot turns faster than is comfortable.

### Finding moments

`find_moments` reads the flight data and finds stretches worth cutting: close passes of a subject, orbits, hard turns, dives, climbs, low fast runs and hovers. Each comes with in/out points, numbers and a suggested way to frame it, plus a top-down map of the flight. Tell it where the subject is to find the passes and orbits around it.

### Camera transitions

Between two clips, add a transition made only of camera movement. DJI Studio still makes a hard cut, but it reads as one move:

- `whip`: a fast pan across the cut
- `planet`: dive into a tiny planet, and out of one in the next clip
- `roll`: roll over to upside down, and on round to level in the next clip

## Requirements

- Windows with DJI Studio installed. The connector recognizes English, Spanish and Simplified Chinese controls.
- Windows OCR for the interface language. Set DJI360_OCR to es-ES or zh-Hans-CN to override the English preference. Windows profile languages are the fallback.
- [uv](https://docs.astral.sh/uv/getting-started/installation/), [Git](https://git-scm.com/downloads/win) and [ffmpeg](https://www.gyan.dev/ffmpeg/builds/), all available on the command line
- At least one DJI Studio project that contains a clip, because new projects are copied from it. Keep a closed template named StudioSeed with a short, non-private clip. Close other tabs before exporting.

## Connect Codex

Run these commands in PowerShell with the Codex CLI installed. Keep the checkout in a trusted, permanent location.

```powershell
git clone https://github.com/Jevimartinez/dji-studio-360-mcp.git
Set-Location dji-studio-360-mcp
uv sync --locked
$server = (Resolve-Path .venv\Scripts\dji-avata360-mcp.exe).Path
codex mcp add dji360 -- "$server"
codex mcp get dji360
```

Start a new Codex session and ask it to call `dji_doctor` and `dji_list_projects`. Check the detected version and project list before writing. To disconnect, run `codex mcp remove dji360`. Other stdio clients can launch the same executable directly.

The server runs locally with your account's permissions. Only connect trusted clients. File paths, project metadata, previews and screenshots returned to the client can enter its conversation. Keep private recordings outside the folders you ask it to scan.

## Tools

| Tool | Purpose |
|---|---|
| `dji_doctor` | Check Studio, OCR, template availability, FFmpeg and FFprobe |
| `dji_music_beats` | Find musical accents and estimate a regular tempo in local audio |
| `dji_finish_edit` | Apply progressive speed ramps to a Studio export, with separate music or explicit silence |
| `dji_check_motion` | Flag abrupt motion and uneven scaling in up to 120 seconds of a reframed MP4/MOV. Pass known cuts in seconds. Check the returned times visually, since parallax can trigger warnings and blank areas can prevent measurement. |
| `dji_verify_export` | Check duration, frame rate, pixel aspect and spherical metadata on disk |
| `list_footage` | List the OSV files in a folder |
| `panorama_sheet` | Panoramas with an angle grid, for finding subjects |
| `preview_views` | Preview the picture at given angles |
| `preview_path` | Preview a camera move or a shot that follows a subject |
| `find_moments` | Find moments worth cutting from the flight data |
| `dji_smart_track` | Preview the Studio player or track a selected box with native Smart Tracking |
| `track_subject` | Point out a subject once and find it through the rest of the footage |
| `render_draft` | Render a quick draft with ffmpeg |
| `dji_list_projects` | List DJI Studio projects |
| `dji_read_project` | Read a project's timeline and keyframes |
| `dji_new_project` | Create a project |
| `dji_write_timeline` | Write the timeline: clips, keyframes, subject following, shot styles, transitions, LUT, aspect ratio |
| `dji_open_project` / `dji_close_project` | Open or close a project |
| `dji_export` | Export a normal or 360° video |
| `dji_export_status` | Check export progress |
| `dji_screenshot` | Capture the DJI Studio window |

## Speed ramps and audio

Export a reframed SDR video with Studio first. Call `dji_finish_edit` with that file, a new local MP4 output and, for example, `speeds=[{"t":0,"rate":1},{"t":3,"rate":2},{"t":6,"rate":1}]`. Times refer to the unmodified export. The six seconds become 4.5 seconds. The curve eases in and out at each point. Before and after the points the nearest rate holds.

Choose `music` (absolute WAV, MP3, FLAC or M4A path) and optional `music_start` in seconds, or explicitly set `silent=true`. The new file replaces the soundtrack and leaves the original export intact. Music must cover the result. `dji_music_beats` reports attacks relative to the selected music start. Expect subdivisions or missing beats on complex music.

Studio 1.2.46 ignored the speed field in a panoramic draft during testing. The connector keeps stitching and tracking in Studio and retimes its export locally with FFmpeg. Use constant-rate, even-sized material up to 4K and one hour. This adds an H.264 encode. Frames are sampled or repeated, so use a high frame rate for slow motion.

## Adding flat footage

The timeline accepts absolute local MP4 and MOV paths for straight cuts alongside OSV clips. Camera keyframes, subject following, the Avata LUT and motion transitions require OSV sources. The quick draft renderer accepts OSV only. For a mixed timeline, use DJI Studio to export.

## Good to know

- **Keep the mouse pointer off the DJI Studio window while the agent works**, or background clicks may fail. The window can be covered or minimized.
- `dji_write_timeline` **replaces the project's main video track**. Use dry_run=true to see the number of clips that would be replaced. A populated track also requires replace_existing=true. The old draft is first backed up to `%LOCALAPPDATA%\dji-avata360-mcp\backups`.
- Transitions are camera moves; the cut itself is still a hard cut. Add music, titles and DJI Studio's own transition effects in DJI Studio.
- Heights in found moments are relative to the takeoff point, not to the ground or water below.
- Previews and drafts use DJI Studio's own D-Log M LUT, so their color is close to the final video. Their stitching is approximate.
- DJI Studio remembers the export settings the agent picks and uses them as the new defaults.

### Restoring a backup

Close the project in DJI Studio, then replace the whole folder `%LOCALAPPDATA%\DJI Studio\project\<project id>\nova\draft.proj` with the `draft.proj` folder from the backup.

## Compatibility

This fork was exercised with DJI Studio 1.2.46.36626 in Spanish at 100% scaling. A synthetic flat video was duplicated, renamed and exported at 3840×2160, 60 fps. A second export through MCP verified two cuts totalling 90 frames. Synthetic dual-stream footage with simulated telemetry exercised previews, tracking, keyframes and a vertical draft. With real Avata 360 footage, native Smart Tracking saved 226 samples over 7.5 seconds. Studio exported the tracked view at 3840×2160 and the equirectangular panorama at 3840×1920 with spherical metadata. Both exports contained 450 frames at 60 fps. The English interface still needs live verification.

Upstream reported tests on one computer running Windows 10, DJI Studio 1.0.0.30440 and 1.2.46.36626, a 4K screen at 250% scaling, and D-Log M footage from an Avata 360. Horizontal, vertical and 360° panorama exports were tested, at several resolutions and frame rates. Not tested yet:

- Other screen scaling, window sizes and Windows versions
- So many projects that the home page has to scroll
- Footage in the normal color mode (not D-Log M)

Changes to the code can be checked with the automated tests, which need neither footage nor DJI Studio:

```powershell
uv run pytest
```

With the environment variable `DJI360_TEST_OSV` set to an .OSV file, a few more checks read real footage.

When reporting problems, include the Studio version, interface language and a redacted error message.

## Technical details

See [the security review](SECURITY.md) for the trust model and remaining limitations.

See [docs/INTERNALS.md](docs/INTERNALS.md) for the draft format, the projection and how the window is controlled.

## License

[MIT](LICENSE). DJI, Avata and DJI Studio are trademarks of their respective owners.
