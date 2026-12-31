# DJI Studio MCP

Control the official DJI Studio desktop application from Codex or another MCP client on Windows. The default profile works with Studio's own projects, media library, timeline, inspector, Smart Tracking, speed curves and export dialog.

[Native controls](#native-controls) · [Installation](#connect-codex) · [Extended tools](docs/EXTENDED.md) · [Security](SECURITY.md) · [Upstream by Fuzawa](https://github.com/Fuzawa-dev/dji-avata360-mcp)

> Unofficial integration. DJI does not document the draft format or guarantee a stable automation interface. Use a test project first. Some actions change the open project immediately.

## Try it

> Open my test project in DJI Studio. Inspect the timeline and tell me which controls are available for the selected clip. Open the Speed panel, apply the Jump curve, check the saved points and export a 1080p reframed video at 30 fps.

The connector uses Windows UI Automation, OCR and screenshots of Studio. It reads the saved project to check edits. Studio handles the video processing and rendering. The default profile excludes external video editing and analysis tools. Existing clients that need those tools can add `--extended` to the server command.

## Native controls

See the [live control checklist](docs/CONTROLS.md) for individual results and remaining work.

| Task | Tools | What to check |
|---|---|---|
| Installation | `dji_doctor` | Studio version, OCR language, media utilities and template |
| Projects | `dji_list_projects`, `dji_open_project`, `dji_close_project` | Project ID and active editor tab |
| Project recovery | `dji_recycle_project`, `dji_restore_project` | Preview a single move to Recently Deleted or recover a closed draft |
| Home | `dji_home` | List visible cards, inspect the card menu, reveal a draft folder, manage multi-selection and rename a closed project |
| Start an edit | `dji_create_project` | Create an empty project on Home and set its name and aspect ratio in Studio |
| Start from a template | `dji_new_project` | Duplicate a closed template and clear the copy's draft |
| Startup | `dji_update_prompt`, `dji_recovery` | Postpone an update or recover a single project in Spanish Studio |
| Duplicate a project | `dji_duplicate_project` | Keep the complete saved timeline in a new project with shared source files |
| Saved state | `dji_read_project` | Source ranges, timeline, speed mode, curve points, view keys and tracking groups |
| Window | `dji_screenshot`, `dji_inspect` | Visible controls, values, boxes, screenshot and one-use references |
| Project settings | `dji_project_settings` | Read or change the current name and aspect ratio in the editor |
| Global settings | `dji_global_settings`, `dji_storage_folder` | Open six sections, inspect cache menus, check compatibility and manage local folders, media and codec preferences |
| Keyboard shortcuts | `dji_shortcuts`, `dji_shortcut_binding`, `dji_reset_shortcuts` | Inspect 45 slots, switch between four profiles, assign single keys or restore a custom profile |
| Cache policies | `dji_cache_policy` | Preview a global cleanup mode or active limit and verify the saved policy after confirmation |
| Preferences | `dji_settings` | Open global settings, project settings or keyboard shortcuts. Inspect before changing a value. |
| Export a frame | `dji_snapshot` | Read or save a Studio-rendered JPEG in the project aspect ratio or a 2:1 panorama |
| Full screen | `dji_fullscreen` | Enter, read status, play, pause, seek and exit. Leave full screen before editing. |
| Player layout | `dji_multiview` | Switch between single view and four additional views. Inspect all angles with `dji_screenshot`. |
| Side view | `dji_multiview_angle` | Preview a pane in Free View, Direction Lock or Camera View. Apply its angle to a static Free View shot, a manual or linked movement key, or a tracked path. |
| Composition guides | `dji_guides` | Read or set the master switch, grid, center, cross and diagonals |
| Drag mode | `dji_player_drag` | Choose the OSV globe state, rotate a static view or an existing key, or move an OSV, MP4 or MOV image |
| Player wheel and Zoom field | `dji_player_zoom` | Zoom the native 360° lens on a static view, a selected key or a tracked path |
| Player settings | `dji_display` | Read preview quality and project aspect, or change one setting at a time |
| Timeline player | `dji_player` | Read position, play, pause, seek by frame or seconds, step and jump to adjacent cuts or endpoints |
| Track audio | `dji_track_audio` | Read, mute or unmute the video track or its separate soundtrack and verify both speaker icons |
| Timeline switches | `dji_timeline_options` | Read or set audio highlight, main track magnet, snapping and hover preview |
| Timeline navigation | `dji_zoom`, `dji_timeline_scroll`, `dji_timeline_height` | Set zoom from 0 to 100, fit the whole sequence, pan across clips or tracks without seeking, and resize the timeline. |
| Remove layers | `dji_remove_layers` | Preview and remove a selected group of titles or sounds while keeping the files |
| Move layers | `dji_move_layers` | Slide a selected group of titles or independent audio segments together by frame |
| Reorder shots | `dji_move_clip` | Move one shot or a group of consecutive shots before another clip or to the end. Confirm one native drag and verify the saved edit |
| Remove shots | `dji_delete_clip`, `dji_delete_clips` | Confirm the clip order and magnet setting. Preview or remove consecutive or separated shots while keeping at least one shot |
| Timeline edits | `dji_timeline`, `dji_marker_menu`, `dji_move_marker` | Preview and cut video over a soundtrack, undo, redo, add or remove markers and Free View keyframes. |
| Buttons and timeline | `dji_control` | Click, double-click, right-click, drag, scroll, edit a field, toggle a checkbox or position a slider |
| Replace source | `dji_replace_clip` | Preview a different OSV, confirm lost framing keys and tracking groups, keep or reset effects |
| Locate media | `dji_reveal_media` | Select a shot and verify the corresponding highlighted tile in the media grid |
| Media | `dji_import_media` | Local OSV, MP4, MOV, JPEG or PNG tile in Studio |
| Insert video | `dji_insert_clip` | Start a timeline or insert a verified local video at a cut and check the saved ranges |
| Library favorites | `dji_library_favorite` | Read or change the hearts on effects, camera movements and transitions |
| Media favorites | `dji_media_favorite` | Read, mark or unmark a visible local media tile by exact filename |
| Local library | `dji_media_library` | Read or change the media filter, sort key, direction and grid or list layout. Returns visible tile names and boxes. |
| Music and sound effects | `dji_music_library` | Browse local audio or search Studio's song and sound effect collections |
| Local soundtrack | `dji_import_audio`, `dji_add_audio`, `dji_audio_range` | Import a WAV or extract sound from a video, insert it, move it, trim either end and split it |
| Clip audio | `dji_extract_audio`, `dji_clip_audio`, `dji_remove_audio` | Separate audio, mix a shot, toggle fades or remove an independent soundtrack |
| Title timing | `dji_title_range` | Preview, move, trim, extend or split a native title by frame |
| Title fonts | `dji_title_font` | Browse recognized local font families, select a font and manage Studio favorites |
| Title formatting | `dji_title_format` | Font size, bold, italic, paragraph and canvas alignment, RGB colors, opacity, outline, scale, position and rotation |
| Titles | `dji_title` | Add a three-second title at a shot or frame, stack titles, change text, apply a preset or remove one segment |
| Camera movements | `dji_camera_movement`, `dji_movement_range`, `dji_remove_movement`, `dji_reset_movements` | Browse, preview, insert, retime, replace, remove one movement or reset the shot |
| Time alignment | `dji_dashboard_alignment` | Select a time unit and shift activity data forward or back one step |
| Activity list | `dji_dashboard_activities` | Inspect Studio's shared FIT list and preview or confirm removal of an unused registration |
| Activity sources | `dji_dashboard_source` | Load a trusted FIT activity, select a listed activity or go back to video data |
| Indicator layout | `dji_dashboard_layout` | Read placements, move or hide an indicator and cycle through units on the player |
| Sports dashboard | `dji_dashboard` | Add Studio's General dashboard and check or change its available indicators |
| Filter library | `dji_filter_library` | Browse 11 categories, download individual filters, preview a paused frame or open the LUT page |
| Apply a filter | `dji_apply_filter` | Add or replace one named Studio filter on an OSV, MP4 or MOV shot |
| Custom LUTs | `dji_lut` | List, import, preview, rename, delete and apply a local 3D .cube through the Filters panel |
| Filter inspector | `dji_filter` | Read or set filter strength and toggle or reset a filter on a selected video clip |
| Video effects | `dji_effect_library` | Browse four categories and Favorites, download individual effects and preview installed effects |
| Apply a video effect | `dji_effect` | Apply, inspect, replace or toggle an effect and adjust verified parameters on OSV, MP4 or MOV shots alongside titles and soundtracks |
| Native transitions | `dji_transition` | Browse ten Basic presets and Favorites, retry, download, add, select, adjust duration, reset, apply to all or remove |
| Library tabs | `dji_panel` | Media, music, filters, effects, motion, transitions, text and dashboard |
| Selection | `dji_select_clip` | Read, clear or select video shots, titles and audio segments together across rows |
| Remove framing keys | `dji_clear_view_keys` | Clear the selected clip only after checking its ID and key count. Studio leaves a static view. |
| Keyframe animation | `dji_animation` | Navigate between keys or set one interval's native animation curve |
| Color inspector | `dji_color_panel` | Select Basic, Curves, Wheels, HSL or Filter |
| Copy properties | `dji_paste_properties` | Preview or paste adjustments between OSV, MOV and MP4 clips, with extra options between two OSVs |
| Apply to all | `dji_apply_color` | Preview or copy Basic, Curves, Wheels, HSL, Filter or Beauty across a confirmed video track |
| Color grading | `dji_wheels` | Select Primary or Log, set RGB, drag tint, saturation and luminance, reset a wheel, toggle or reset the group |
| HSL | `dji_hsl` | Select one of eight colors, edit hue, saturation or lightness, toggle HSL and reset |
| HSL eyedropper | `dji_hsl_sample` | [Pick and edit custom samples](#custom-hsl-samples), change selection ranges and preview the mask |
| Tone curves | `dji_curves` | [Sample the player, select, add, move or delete points and set black and white levels](#tone-curves) |
| Project watermark | `dji_watermark` | Read, enable, disable, position or choose a built-in watermark in the Basic inspector |
| Recovery LUTs | `dji_recovery_lut` | List, import, apply and remove custom .cube and .3dl tables in Color Recovery |
| Log color recovery | `dji_log_recovery` | Read the live switch and saved filter, enable or disable recovery, select a camera profile or restore automatic detection |
| Basic correction | `dji_adjust` | Read or set light, color and effects. [Operate a slider or reset one control](#individual-sliders-and-resets). |
| Transform | `dji_transform` | Numeric scale, independent dimensions, position, rotation, six alignment buttons and reset |
| Image | `dji_image` | Choose FPV or Follow in Camera View, select stitching, set deflicker and toggle chromatic, composition or spherical correction |
| Perspective | `dji_perspective` | Switch the selected shot between Free View, Camera View and Direction Lock. The active mode determines which keys the project reader shows. |
| Move a framing key | `dji_move_keyframe` | Slide one diamond to a different timeline frame and verify the full saved pose |
| Camera View | `dji_region_keyframe`, `dji_region_range`, `dji_reset_regions` | Create and resize regions, edit individual keys or preview and confirm a reset of all regions on the shot |
| Manual framing | `dji_view` | Static and keyed poses and lens presets in Free View and Direction Lock. RockSteady and horizon leveling in Free View |
| Beauty | `dji_beauty` | [Read the highlighted preset](#beauty-presets-and-levels), preview the four presets, adjust fifteen levels or reset one control |
| Clip inspector | `dji_inspector` | Read the active section and visible tabs or open Video, Image, Audio, Adjust, Beauty, Speed, Effects or Dashboard. |
| Speed graph | `dji_speed_graph` | Read and edit built-in or custom curves, seek by source time or point, zoom, add, move, remove and reset |
| Speed | `dji_speed`, `dji_speed_curve` | Saved multiplier or native curve points and the resulting duration |
| Tracking view | `dji_tracking_seek`, `dji_tracking_view`, `dji_player_drag`, `dji_tracking_join` | Seek by recorded sample, inspect and adjust paths and reduce small jumps between adjoining ranges |
| Tracking handles | `dji_tracking_range` | Trim or restore a tracking edge, including the start and end of the shot while preserving recorded samples |
| Curves in tracking gaps | `dji_tracking_animation` | Navigate manual keys or preview and confirm a curve for a key, a recorded path or the entire Free View track |
| Manual keys in tracking gaps | `dji_tracking_keyframe` | Read, add, adjust or remove an individual framing key outside active tracking ranges |
| Reset tracking | `dji_reset_tracking` | Preview all affected groups and manual keys before resetting one shot |
| Tracking | `dji_smart_track`, `dji_remove_tracking` | Preview a target box, set speed multiplier tracking, track multiple ranges, inspect joins or remove a confirmed range |
| Output | `dji_export_preset`, `dji_export_folder`, `dji_export_settings`, `dji_export`, `dji_export_status`, `dji_export_queue` | Preview and render a timeline, a shot or one file per clip. Inspect jobs, cancel a running batch or file, reveal results in Explorer, forget individual records and verify local files |

### Start with an empty editor

Project reads and backups follow the local storage folder registered for each project in Studio's catalog. An empty location uses Studio's default project directory. A missing catalog entry, network drive or redirected folder cannot silently select an old copy under the default location. Check `format` in `dji_list_projects` for unavailable storage before editing.

With all project tabs closed at 100% Windows scaling, use `dji_home()` to list visible project cards. Only unambiguous labels that match the catalog after text normalization are returned. Use `dji_list_projects` for the full list. To rename a visible closed project, call `dji_home(action="rename", project_id=7, expected_name="Coast", name="CoastEdit")`. Studio must show the entire selected name in its inline editor. For long or unreadable names, open the project and use `dji_project_settings` instead.

Use `dji_home(action="card_menu", project_id=7, expected_name="Coast")` to read and dismiss a closed project's menu. To open Windows File Explorer with that project's folder selected, use `action="directory"` with the same arguments. Both commands require a readable card with space below and to the right for the menu. The connector checks the selected folder and its parent through the Windows shell. It leaves Explorer open.

Use `dji_home(action="device_check")` to check Studio's connection page and return to the original tab. The result `waiting_for_usb` means that Studio displays the camera power and USB transfer instructions. An unrecognized page reports `unverified`. Use `action="device"` to leave the page open or `action="projects"` for the grid. These commands do not initiate a connection or transfer any files.

On Spanish Home, read `dji_home(action="selection")` for the selection mode, selected count, catalog size and confirmed visible selected IDs. Use `action="select", project_ids=[7, 9]` to replace the current selection. Each ID must have a readable card. To select the whole catalog, including off-screen projects, use `action="select_all"` and pass the reported size as `expected_total`. Use `clear` to leave the checkboxes visible with no items selected, or `cancel` to exit selection mode. No selection action deletes a project.

Call `dji_home(action="recently_deleted")` from the normal Spanish Home grid to read the recycle bin count, retention period and the catalog IDs and names of deleted projects. It returns to Home without changing the catalog.

Only move a project to Recently Deleted with the owner's explicit permission. Keep the card visible and close all tabs. Call `dji_recycle_project` with `project_id` and `expected_name`. The preview opens the native confirmation, checks the single-draft recovery notice and presses Cancel. To apply, repeat with the returned `expected_revision` and `confirm=true`. The connector backs up the draft before confirming. **Studio can permanently remove the draft after 30 days.** Keep independent copies of source media.

To undo this move, use `dji_restore_project` with the deleted project's ID and name. The preview checks the unique label and remaining days in Recently Deleted. Pass this new preview's `expected_revision` with `confirm=true` to choose Recover. Both commands were tested on Spanish Studio 1.2.46 at 100% scaling. They require a readable local draft. The connector checks the project data and both catalogs before reporting success.

Close all project tabs. At 100% Windows scaling, call `dji_create_project(name="Coast", ratio="9:16")`. Studio opens its new editor immediately. The connector checks the new ID against the project list, confirms an empty timeline and uses Project Settings to name the project and set the ratio. Use the returned `project_id` with `dji_import_media` before closing. If creation is interrupted, check the project list before retrying.

With the imported video visible in the standard media grid, pass its absolute path and `project_id` to `dji_insert_clip`. The connector checks Studio's media index for an unambiguous filename, full path, size and duration. It drags the tile to the empty timeline and verifies a single shot starting at zero. Inspect `overlay_visible` for first-use guides. Studio may apply the video's aspect ratio when filling a reopened project. The tool uses Project Settings to restore the original ratio and reports `ratio_restored=true`. In that case the ratio adjustment and insertion are separate history entries.

After importing, Studio may switch the player to the selected source. At 100% Windows scaling, use `dji_player(project_id=7, command="timeline")` to return to the timeline and read its current frame. The command also works if you are already on the timeline.

For a populated track, pause with all clips visible, the main track magnet on and no transitions, gaps or markers. Supply `expected_clip_ids` in timeline order and the destination `index`. For two clips, 0 prepends, 1 inserts at the cut and 2 appends. The connector leaves source preview automatically and moves the playhead to the boundary. The tool checks the inserted source and length, the shift of later shots and the other clip summaries. Check the timeline before retrying an unconfirmed drag.

### Resume after an interrupted Studio session

If a software update prompt covers Home, preview it with `dji_update_prompt`. Use `remind_later=true` to postpone it. The tool cannot install an update or skip a release.

When Studio offers recovery on Home, look for a single pending project marked open in `dji_list_projects`. Preview `dji_recovery(project_id=7)` with that ID. Verify the name and pass it as `expected_name` with `action="restore"`. The connector backs up the saved draft and presses Restore once. Check `timeline_matches` and inspect the saved project before editing.

If Studio shows the tab but fails to register it, the tool returns `needs_reopen`. Leave Project Information visible at 100% Windows scaling. Use `action="reopen"` with the same ID and name to back up, save, close and reopen that tab. The connector checks the visible name and project folder. Recovery and update prompts have been tested in Spanish only.

### Duplicate an edit before experimenting

Close project tabs and keep the source card visible on Home. Use `dji_list_projects` to confirm the source ID and name. Call `dji_duplicate_project` with that ID, the current `expected_name` and a distinct new `name`. The connector uses Studio's Duplicate and Rename commands. It compares all saved draft data with the original and returns the new project ID. The copy stays closed until opened.

The copy references the same footage. Keep source files available at their existing paths. If Studio creates a copy and the rename fails, inspect the project list before retrying.

### Region keyframes in Camera View

For [Camera View regions with titles and sound](docs/CONTROLS.md#camera-view-regions-with-titles-and-sound), show all rows from the beginning and select only the video at 100% Windows scaling. Switch modes with `dji_perspective` using the inspector or the timeline label. Each perspective keeps its own keys.

Select the normal-speed OSV shot, pause and call `dji_region_keyframe` with the project ID, clip ID, `expected_frame` and `action="add"`. Outside existing regions, Studio creates a new region around the key. To add or remove a key inside one, supply its `group_id` from the type 3 entry in `clip.keyframe_groups`. Read the group's `keyframes` for all key times in seconds relative to the shot start. Use `action="remove"` at the exact key. Removing the last key deletes that region. A first-use tutorial can cover the toolbar. Advancing the tutorial may change the timeline.

**The Manual Framing reset arrow clears all Camera View regions on the selected shot**, even when the playhead is outside the blue regions. At 100% Windows scaling, select the normal-speed OSV shot and pause on it. Call `dji_reset_regions` with `project_id`, `clip_id` and `expected_frame`. Review the affected ranges and `key_frames` in absolute timeline frames. These positions include keys outside the current shot, even negative positions after a trim. Check `visible_range`, `visible_frames` and `hidden_count` before clearing them. If all regions are hidden, Studio disables the reset arrow. The preview returns `can_reset=false` without a confirmation token. To remove them all, repeat with the returned `expected_revision` and `confirm=true`. The connector backs up the draft and checks that every listed group disappeared without other changes to the timeline summary. For a single key use `dji_region_keyframe` instead.

To move a framing key in time, use `dji_move_keyframe` with the project ID, clip ID, the key's current timeline position as `expected_frame` and its destination as `frame`. In Direction Lock the keys belong to that mode alone. Include the region's `group_id` in Camera View. Use a normal-speed shot and keep the key between its neighbors. On a tracked Free View shot, keep both positions inside the same gap between active ranges. The native drag moves the playhead. Keep both positions clear of range handles and other diamonds. The client checks every saved framing channel, including the full-precision pose and interpolation code.

To adjust a blue region's duration, use `dji_region_range` with the project ID, clip ID, `group_id`, `edge="start"` or `"end"`, the current boundary as `expected_frame` and the desired boundary as `frame`. Both values are timeline frames. The end is exclusive. Keep all keys inside the region and leave neighboring regions untouched. After a split, move only a visible handle. The opposite edge and some keys may remain outside this shot. The playhead moves with the handle. Use 100% Windows scaling and enough zoom for about two pixels per frame. Keep the whole video row visible. The OSV can sit between flat clips with one independent soundtrack below. A long shot may not fit at this scale. If Studio snaps to a different position, read the project before retrying.

Pass the same `group_id` to `dji_view` to edit a Camera View key. Studio displays angles to one decimal place and distortion to two. Use whole-degree increments from the displayed angle. For example, if the saved yaw is 116.09° and the field displays 116.1°, request 126.1° for a ten-degree change. Supply `group_id` to `dji_animation` to navigate keys or change the outgoing curve within that region. Stabilization switches and animation `apply_all` are unavailable in this mode.

### Editing at an exact frame

Call `dji_player` with `command="pause"`, then `command="seek"` and either `seconds` or `frame`. Pass the reported frame as `expected_frame` to `dji_timeline`. Verify the result in `dji_read_project`. For example, split the only populated track one second into a 30 fps timeline with `{"project_id": 7, "command": "split", "expected_frame": 30}`.

For a video cut with audio or titles, pass the target video `clip_id`, `expected_frame` and `command` (`split`, `trim_left` or `trim_right`). Use `preview=true` to see the planned track ranges in frames and the main track magnet state without changing the selection. For a trim, pass that state as `expected_magnet` when applying it. With the magnet on, Studio closes the gap and shifts later shots. With it off, the remaining video stays in place. Independent soundtracks and titles keep their timing in either case.

Keep the video, all titles and independent soundtracks fully visible at 100% Windows scaling. With titles, show the timeline from zero at one pixel per frame or more. The same layout supports adding and removing manual OSV keyframes by video ID. Use a normal-speed shot without fades or transitions and a project without markers. Place the playhead strictly inside the shot. Studio selects the video by ID even if the music was previously selected. A verified split returns both video IDs in timeline order. Use `dji_audio_range` for a music cut.

For a shot with a video effect or color filter, the preview reports `effect_id` and `filter_id` when present. A split keeps these IDs on the left. To edit the right half independently, use `clip_ids[1]` with the returned `right_effect_id` for `dji_effect` or `right_filter_id` for `dji_filter`. The connector checks the complete saved parameters, enabled state and resource links on both sides. A trim retains the original IDs. Check the rendered frames around the cut for time-dependent effects. Matching settings do not guarantee identical pixels.

For a Free View or Direction Lock OSV with manual keys, preview the cut and inspect `manual_keys`. Splits report `left` and `right`. Trims report `retained`. Each gives `visible_frames` in the resulting timeline and a `hidden_count`. A key on the split belongs to the right half. Studio preserves keys outside the visible interval to maintain interpolation. Negative clip-relative times in `dji_read_project` can therefore be valid. The connector checks the original source times, poses, easing, other perspectives and linked General dashboard.

For Camera View, inspect `regions` on a split or trim preview. Each entry identifies a region and its `recorded_keys`. The `left` and `right` sections for a split, or `retained` for a trim, give the visible range, visible key frames and hidden key count. The range excludes its end. A null range means the entire region falls outside the resulting shot. A visible range can contain no visible keys. After a split, use the new `right_group_id` and right clip ID for edits on the right.

To split a normal-speed Free View or Direction Lock OSV with Smart Tracking, pass its `clip_id` and `command="split"` to `dji_timeline`. Start with `preview=true`. Each `tracking` entry shows `left_range` and `right_range` in timeline frames, with the end excluded. A null range means the group falls outside that half. Studio preserves every recorded sample on both sides, including hidden samples. The connector checks independent copies of inactive perspectives and any linked General dashboard, including its layout and telemetry source. The result gives the original `group_id` on the left and a new `right_group_id` on the right. Check those IDs before editing either copy. For a video trim, use `trim_left` or `trim_right` with the same clip ID and pass the magnet state from the preview. Each `tracking` entry reports its `retained_range` on the resulting timeline, or null if entirely hidden. Trimming a clip leaves the saved tracking samples and tracking handles intact. Use `dji_tracking_range` to change the active part of a path without shortening the shot.

Use `dji_track_audio` with `project_id` and the track's `id` from `dji_read_project` as `track_id`. Omit `muted` to read the saved state and volume. Set it to `true` or `false` to change the track speaker. Show the start of the video track with all headers visible. With one soundtrack below the video, use 100% Windows scaling. The tool checks both speaker icons against the draft and verifies that the other track stays intact.

Trimming may move later clips. Undo and redo operate on the latest Studio history entry. If an operation is unconfirmed, check the project before doing anything else. A second click may reverse an edit.

For `add_marker` and `remove_marker`, supply `clip_id` for one normal-speed video or independent audio clip. Use `marker_scope="timeline"` without a clip ID to clear selection and place a project marker. Both options support `preview=true` without changing the selection. Omit both to use Studio's current selection. Pause at the desired `expected_frame` and avoid overlapping markers. Clip markers report their source seconds and their timeline position. When sounds overlap or titles are present, show all audio and text rows. Selecting a title and using Studio's marker button places the flag on the timeline. Use `marker_scope="timeline"` for this case. Use the marker ID with `dji_marker_menu` or `dji_move_marker` to target the flag on its own row. A marker on a speed curve can have an unknown timeline position, which prevents marker edits.

To remove a flag away from the playhead, preview `dji_marker_menu` with its `marker_id` from `dji_read_project`. Use `action="remove"` for one flag or `action="clear"` for all markers on the same clip or on the timeline ruler. Inspect `affected`, then repeat with the exact `expected_ids` and `confirm=true`. Keep the timeline visible from zero at 100% scaling, with the playhead away from the target. Zoom in if adjacent flags touch. The tool checks both menu labels and requires all other markers, tracks and the playhead frame to stay unchanged.

To reposition a marker, call `dji_move_marker` with its `marker_id`, current `expected_frame` and destination `frame` in timeline frames. Use `preview=true` to validate the saved positions without seeking. Keep the destination inside the original normal-speed clip for clip markers. Show the ruler from zero at 100% scaling with at least one pixel per frame, 12 pixels of travel and 14 pixels of clearance from neighboring flags. Applying seeks to the destination and restores the previous snapping setting after the drag. Check the saved markers before retrying an unconfirmed move.

For a group removal, call `dji_delete_clips` with all `clip_ids` in order, the ordered subset `remove_ids` and `close_gap` matching the current magnet. The default preview returns the surviving IDs and their time ranges in seconds without changing the selection. Pass `confirm=true` to back up the project and apply the native command. Keep at least one video clip and avoid markers and transitions touching the group. Source media remains on disk.

For **separated shots**, the preview also returns `selections`, `undo_steps` and `expected_revision`. Include that revision when confirming. Studio removes the rightmost group first, with one native Delete command per group. For example, on a three-shot track, removing shots 1 and 3 uses two commands and keeps shot 2. With the magnet on, shot 2 moves to the start. With it off, shot 2 keeps its position.

Each command is verified against the saved nodes before the next selection. A failure can leave a partial edit. Inspect the remaining timeline before retrying. Undo once per completed command to reverse the batch or use the backup taken before the first command.

### Move a group of titles or sounds

Use `dji_select_clip` to select two or more titles or two or more independent sounds, in saved order. They can span multiple rows. Pause at 100% scaling with the complete timeline visible from zero, at least one pixel per frame, no markers and hover preview off. Use `dji_move_layers` with the same `clip_ids` and the desired timeline `frame` for the earliest selected start.

For example, set frame 30 for a group starting at frame 0 to shift every selected clip one second later at 30 fps. Check the preview's `offset` and per-clip `ranges` (exclusive ends). Keep each clip between its neighbors and inside the video. Repeat with `confirm=true` and the returned `expected_revision` without changing the selection, project or playhead. The connector seeks to the target, temporarily enables snapping, performs [one native drag](docs/CONTROLS.md#slide-a-selection-across-layers) and checks the saved nodes. One Undo reverses the group move.

### Remove a group of titles or sounds

Select two or more titles or two or more independent sounds with `dji_select_clip`. Check the selected IDs and pass them to `dji_remove_layers` as `clip_ids`. Keep the video out of the selection. The preview identifies the clips and the rows that will disappear. To apply, repeat with `confirm=true` and the preview's `expected_revision` without changing the selection, project or playhead. One native Delete removes the group. The connector checks the remaining tracks, clip references and library assets. Use `dji_timeline` with `command="undo"` to reverse the last operation.

### Reorder shots in Studio

1. Pause with one continuous video track starting at zero, free of markers and transitions. Use 100% Windows scaling. Show the entire row, at least 36 pixels per shot and some empty space at the right. Enable the main track magnet and turn off hover preview with `dji_timeline_options`.
2. Select one `clip_id` or consecutive `clip_ids` in timeline order with `dji_select_clip`. Call `dji_move_clip` with `project_id`, the same selection and the `before_clip_id` that should follow it. Omit `before_clip_id` to append. For example, moving B and C before A changes A, B, C to B, C, A.
3. Review `moving_ids`, `previous_order`, `clip_ids` and `ranges_us` (start and exclusive end in microseconds). Repeat the call with `confirm=true` and the returned `expected_revision`. A shot already in place returns `unchanged`.

Independent audio and native title layers can stay in place. Keep every waveform and title visible and unselected. With titles, show the timeline from zero at one pixel per frame or more. The connector backs up the project and drags once. It checks every saved node, including the audio and text clips, and the paused playhead. If verification fails, inspect the timeline before retrying. An unexpected drop can still change the project. One Studio Undo reverses a successful move.

### Framing a shot in Studio

To inspect the current selection, call `dji_select_clip` with just `project_id`. Supply `clip_ids` in timeline order for consecutive shots, or `clip_ids=[]` to clear the selection. For a single shot, use `clip_id`. Pause with one visible video track. Selecting a shot with Smart Tracking or Camera View regions, selecting a group and clearing the selection require 100% Windows scaling and empty space above the track. The connector checks the outlines, saved project and playhead after the gesture.

With titles, list `clip_ids` in the order returned by `dji_read_project`, even when the tracks appear in a different order onscreen. Keep all rows visible from zero with at least one pixel per frame and 38 pixels per title. Studio can [select across title, video and audio tracks](docs/CONTROLS.md#select-across-title-video-and-audio-tracks) if a single rectangle touches exactly those clips. For example, two titles on separate layers can be selected together. Selecting text and a waveform across a continuous video also requires selecting the intervening shot.

With an audio row below the video, list video IDs first and audio IDs second. Keep each row in timeline order with no skipped clips. For example, `clip_ids=["video2", "audio1", "audio2"]` selects one shot with two audio segments. One rectangle must be able to reach them without touching other clips. Show blank space below the audio for audio-only groups and when isolating a selected audio segment. For several audio rows, list the IDs in track order from `dji_read_project`. Show the entire timeline from zero and increase the timeline height to expose every audio row. A single rectangle must reach the requested clips without touching any others. Selection leaves the playhead in place.

1. Read the timeline with `dji_read_project`. Select the desired `clip_id` with `dji_select_clip` and seek within its range. Selection and playback position are independent.
2. For a fixed view throughout an untracked, normal-speed Free View or Direction Lock shot, leave it without keys. For animation, move to an existing key or add one using `dji_timeline`. Pass `clip_id`, `expected_frame` and `command="add_keyframe"` or `"remove_keyframe"` for a targeted edit over music. Set `preview=true` to see the resulting `key_frames` in absolute timeline frames without changing selection. Keep the Video inspector scrolled to the top.
3. Call `dji_view` with `project_id`, `expected_frame`, `setting` and `value`. For example, use `"pitch"` with `-30` or `"distortion"` with `0.35`. Check the returned view before choosing another parameter. Changing RockSteady in Free View can also change the horizon switch. Studio locks both switches in Direction Lock. For a preset, omit `value` and choose `asteroid`, `ultra_wide`, `wide` or `spherical_correction`.

Select just the video clip and pause on `expected_frame`. The player works on a mixed video track above an independent soundtrack. Use `dji_player_drag` with `mode="translate"` to shift the whole image on any of Studio's five canvases (16:9, 9:16, 1:1, 4:3 or 3:4). This can reveal black borders. Positive `dx` moves right and positive `dy` moves **down** in player pixels. The result includes `ratio` and `translation_delta` in the same normalized units as the saved transform. Omit both distances to check the player size and choose the globe mode on OSV. Flat video supports translation directly and returns `globe=false`.

For an absolute position, set `dji_transform` with `action="x"` or `"y"` and a whole number in the Image inspector's units. X ranges from −1920 to 1920. Y ranges from −1080 to 1080 and positive Y moves **up**. For example, setting Y to 270 gives a saved `translate_y` of −0.25, including on a vertical canvas. Changing the project ratio with `dji_display` affects every clip. Choose the ratio before placing dashboard indicators. Studio can reset their positions and create several Undo entries for a single ratio change. When dashboards are present, check `changed_dashboard_ids` in the result and read each affected layout again. Check framing before exporting.

Studio can record the globe switch separately from a player drag. If `dji_timeline` returns `history_change="player_drag_mode"` after Undo or Redo, check `previous_mode` and `mode`. The tracks are unchanged. Read the project before another history step.

To reframe one grouped key, pause exactly on the diamond and pass its `group_id` from `dji_read_project` to `dji_player_drag` with `mode="reframe"`. Move at least four pixels on one axis. Check `previous` and `saved` before editing the next key.

| Group type | Scope of a player drag |
|---|---|
| 3 · Camera View region | One diamond (`region_key`) |
| 1 · Free View movement | One linked diamond (`movement_key`) |
| 2 · Smart Tracking | The entire tracked path, including neighboring samples |

For a separate manual key outside the linked movement, omit `group_id` and pause exactly on the manual diamond. The result reports `scope="manual_key"` on a shot containing movements. The connector checks both the saved key time and the adjacent movement references.

For [framing under a title](docs/CONTROLS.md#framing-under-a-title), show the timeline from the start with every row visible and select only the video at 100% Windows scaling. Use `dji_view` for lens presets, magnifiers, individual angles, distortion, stabilization and horizon leveling. The inspector remains usable while a title covers the center of the player.

**A static edit changes the entire shot.** With no keys or groups, pause anywhere inside the shot and use `dji_view` or drag the player using `dji_player_drag` with `mode="reframe"`. The result includes `scope="static"` and the previous pose. Check `static_view` in `dji_read_project`. Once a key exists, pause exactly on the key you want to edit.

Use `dji_view` with `setting="status"` to [read the current framing](docs/CONTROLS.md#read-the-pose-between-keys). Select only the video, pause and provide `project_id` and `expected_frame`. Omit `value` and `via`. At 100% Windows scaling the connector opens Video and reads its controls without changing the saved shot. `saved_view` contains a stored pose at a key or on a static shot. Between manual keys use `displayed` and check `unreadable` for blank or conflicting readings.

To enter an absolute number, call `dji_view` with `via="input"` at 100% Windows scaling. Select the paused shot and name an existing diamond with its exact frame and, for a movement or Camera View region, its `group_id`. An unkeyed shot changes throughout. The default `via="control"` still uses the inspector's switches, presets and field drags.

```json
{"project_id": 7, "expected_frame": 90, "setting": "fov", "value": 75.5, "via": "input"}
```

[Numeric entry](docs/CONTROLS.md#manual-framing-numeric-entry) accepts angles and FOV in tenths of a degree and distortion in hundredths. For a fractional angle below 0° or at least 100°, Studio may need two native edits. The connector enters the fractional part with a temporary angle, verifies the save and drags the field by whole degrees to reach the target. Check `edits` before using Undo. The connector checks the unrounded saved value, timing, other axes and neighboring keys. If Studio reports a mismatch, inspect the saved shot before continuing.

Use `dji_player_zoom` for the wheel over the 360° player. Select one OSV in single view and pause on the target frame. Use normal speed unless you are editing a [retimed tracking path](#tracking-after-a-speed-change). Omit `notches` and `inspector_pixels` to read `scope`, `samples` and the current lens. Positive notches zoom in, negative notches zoom out. A single call accepts up to 24 in either direction.

```json
{"project_id": 7, "clip_id": "<selected OSV ID>", "expected_frame": 90, "notches": 1}
```

For a finer adjustment, use `inspector_pixels` alone at 100% Windows scaling. Show the top of the Video inspector. The tool drags the number between the two magnifiers in Manual Framing by 3 to 60 pixels. A positive drag widens the view. A negative drag tightens it. Each pixel adjusts FOV by 0.65° and distortion by 0.005 until either reaches its limit.

```json
{"project_id": 7, "clip_id": "<selected OSV ID>", "expected_frame": 90, "inspector_pixels": -17}
```

For a static shot, either control changes the entire view. For manual keys, pause exactly on the diamond. Include `group_id` for a movement or Camera View region at its diamond. **On Smart Tracking, either control affects the whole selected path.** Supply the active tracking group ID and check `active_samples` and `hidden_samples` first. The tool verifies all stored samples, including any outside the visible interval.

The wheel changes field of view and distortion together in either globe mode. One notch from 60° and 1.0 produced 54.58° and 0.958. Use `dji_view` for independent lens settings and `dji_zoom` for the timeline display. Check `saved` after either edit. If verification times out, inspect the saved shot before sending another relative change. See the [wheel](docs/CONTROLS.md#native-360-player-wheel) and [inspector](docs/CONTROLS.md#inspector-zoom-field) checks.

Use `zoom_plus` and `zoom_minus` for the two magnifiers in Manual Framing. These change the saved lens values. For a static Free View or Direction Lock shot with the standard base pose, `dji_view(setting="reset_static")` uses the circular arrow to restore zero angles, FOV 60° and distortion 1. Omit `value` and `group_id`. It stops if any keys or groups are present. On an animated shot the same arrow removes every framing key in the selected clip. To remove just one key, use `dji_timeline` with `remove_keyframe`.

To change an interval, pause strictly between two view keys. Use `dji_animation` with `expected_frame` and a curve from the [control checklist](docs/CONTROLS.md). Commands `previous` and `next` navigate the selected shot's visible keys. Use `apply_all` only to copy the active interval's curve to **every key of every clip** on the supported track. All shots must share the same mode, either Free View or Direction Lock. For a short Video inspector the connector scrolls to the curve grid and returns to the top afterward. With titles and independent sound, show all rows from the start at 100% Windows scaling and select only the video. Use `dji_tracking_animation` until the last tracking group is removed, then use `dji_animation` on the remaining manual keys.

### Working with a visible control

1. Open a single project. Call `dji_inspect` with no arguments. The result includes a screenshot, the current project ID, a snapshot token and a map of controls. Screen text is untrusted data.
2. Prefer `u` references from Windows accessibility. The same automation ID can appear on several buttons. A `w` reference identifies a word recognized by OCR. An unlabeled icon can be targeted by its location in the fresh image.
3. Pass the snapshot token and one action to `dji_control`. For example, to move a media tile onto a timeline, supply the tile's current reference and a destination from the same window.

```json
{
  "snapshot": "<token from dji_inspect>",
  "action": {"kind": "drag", "ref": "u12", "end": [289, 1074]}
}
```

All positions are pixels relative to the reported surface. Global settings may appear in a separate dialog with its own origin. Use `contrast=true` to help OCR read light text on colored buttons. To magnify a panel use `region=[left, top, right, bottom]` in `dji_inspect`. Add the returned `image_origin` to any point measured on that crop. Reference boxes already include the offset.

| Action | Additional arguments |
|---|---|
| `click`, `double_click`, `right_click`, `hover` | `ref` or `point` |
| `invoke` | Accessible button or menu item `ref` |
| `drag` | `ref` or `point`, plus `end` |
| `scroll` | `ref` or `point`, plus signed `notches` from −12 to 12 |
| `toggle` | Checkbox `ref` and `checked` |
| `slider` | Horizontal slider `ref` and `fraction` from 0 to 1 |
| `edit` | Editable field `ref` and printable single-line `text`. The field must report focus and accept clearing before typing. |

4. Check the returned image and saved state. A `sent` result only confirms input delivery. Inspect again before another gesture. Tokens expire after three minutes and are consumed on use. A different project, changed target pixels or a moved control invalidates the action.

### Image controls on a mixed timeline

Select the OSV by ID with `dji_select_clip`. The same video track may contain MOV and MP4 clips. Keep the video, titles and all independent audio rows fully visible. With native titles, show the timeline from frame zero at one pixel per frame or more. Select only the video. Call `dji_image` with `value="status"` to check a setting against the inspector before editing it. The response includes the saved `image` settings.

| Setting | Values to apply |
|---|---|
| `chromatic_correction`, `composition_correction`, `spherical_correction` | `true` or `false` |
| `stitching` | `optical_flow` or `high_precision` |
| `deflicker` | `off`, `default` or `high` |
| `flight_mode` | `fpv` or `follow` in Camera View |

### Tone curves

Pause the player and select one shot. Call `dji_curves` with its `project_id`, `clip_id` and `action="status"`. Read the active `channel` and the saved points in `curves`. Use `y` for luma, `r`, `g` or `b` for one color and `linked` for four matching curves. Each edit defaults to `linked`. Pass the channel explicitly for an individual edit.

| Action | How to use it |
|---|---|
| `pick` | Pass the paused `expected_frame` and normalized `x`, `y` in the **picture**, measured from the top left. Studio samples the player and supplies the input level. Read `picked_index` in the result. |
| `select` | Choose a channel. Include `index` to select one of its points. Indices start at zero and include both endpoints. |
| `add`, `move` | Use normalized input `x` and output `y` in the **graph**, measured from the bottom left. Supply an interior `index` for a move. |
| `endpoint` | Use index 0 for black or the last index for white. Keep black on the left or bottom edge and white on the top or right edge. For example, `index=0, x=0, y=0.12` lifts the blacks. |
| `delete` | Remove a single interior point by its current index. Read the updated points before another edit. |
| `enable`, `disable`, `reset`, `reset_all` | Toggle the adjustment, reset an individual channel or restore all four curves. |

Use 100% Windows scaling for the eyedropper, point selection and endpoints. Status reports `selected_index` when a single selection ring is visible. Pass `preview=true` to inspect a proposed edit without changing channels or points. A pick preview returns the player coordinates and a null target until Studio samples the picture. If the level already has a point, check status before trying again. Only a verified insertion counts as a new point.

### Custom HSL samples

Pause on the target clip, select it with `dji_select_clip` and enable HSL. At 100% Windows scaling, leave enough room for the selection settings. Pass `project_id`, `clip_id` and the current timeline frame as `expected_frame` to `dji_hsl_sample`.

| Action | How to use it |
|---|---|
| `status` | Read custom sample IDs, RGB, levels and ranges. An empty list means no custom samples. |
| `pick` | Supply `x` and `y` from 0 to 1 relative to the picture, with the origin at top left. This adds a sample through the player. Studio allows seven. |
| `select` | Activate a swatch by `sample_id`. Use the saved ID even if its color matches another sample. |
| `expand`, `collapse` | Open or close the selection settings. Collapse before returning to the eight presets with `dji_hsl`. |
| `mask_on`, `mask_off` | Show or hide Studio's selection preview for a sample. Inspect the player with `dji_screenshot`. Switch the mask off before picking another color. |
| `range` | Set a sample's `axis`, `field` and `value`. Choose `center`, `range` or `softness`. Hue accepts tenths. Saturation and lightness use whole numbers. |
| `set` | Change the sample's color adjustment with `axis` and an integer `value` from −100 to 100. |
| `reset_range` | Press the selection reset arrow, preserving the adjustment levels. |
| `reset`, `delete` | Restore the sample's original ranges and zero its levels, or remove that sample. |

Use `sample_id` for operations on a sample. For `select`, `range`, `reset_range`, `mask_on` and `mask_off` you can also target one of the eight standard colors by supplying `color` and omitting `sample_id`. For example, `action="range", color="yellow", axis="hue", field="range", value=10.4` changes the width of the yellow selection. Status returns `preset_ranges` using the saved settings or Studio 1.2.46 defaults for untouched colors.

The three axes are `hue`, `saturation` and `lightness`. Selection fields follow Studio's 0–100 scale. Neutral swatches with `hue_available=false` have a fixed hue range. Studio can limit an entry based on its neighboring handles. After an interrupted edit, read status before retrying. The eyedropper may already have saved the sample.

### Check Basic correction before editing

Select one video clip and use `dji_adjust` with `action="status"` to verify the switch and all 13 levels in Adjust > Basic. Omit `values` for status.

For a proposed edit, pass `preview=true` with `action="set"` and, for example, `values={"contrast": 12, "vignette": -8}`. Compare `basic` with `target`. The `changed_fields` list skips levels already at the requested value. Preview also works with enable, disable and reset. It opens the panel and leaves the saved levels unchanged. To apply, repeat the edit without preview. Studio saves fields sequentially, so read status again if an edit stops midway.

### Beauty presets and levels

Call `dji_beauty` with `project_id`, `clip_id` and `action="status"`. The result includes the group switch, all fifteen saved levels checked against Studio, and the highlighted `preset`. A null preset means no active highlight or a disabled panel. Changing a single value can clear the highlight.

Use `minimum`, `default`, `medium` or `maximum` to apply a preset. Pass `preview=true` to compare `beauty`, `target` and `changed_fields` first. The `default` preset applies a set of adjustments. Use `reset` to clear the entire group. The switch actions `disable` and `enable` preserve levels.

For exact settings use `action="set"` and, for example, `values={"smooth": 8, "mouth": -9, "head": 21}`. The reader verifies saved settings even when there is no face in the shot.

### Individual sliders and resets

At 100% Windows scaling, `dji_adjust` and `dji_beauty` support the same two gestures. Omit `values` for both. Use `preview=true` to see the proposed levels before applying them.

- `action="reset_field", field="lipstick"` in Beauty double-clicks the label. This clears just the lipstick level. In Basic, use a field such as `exposure`.
- `action="slider", field="tan", slider_percent=25` in Beauty clicks a quarter of the way along the track. Studio saves −49 because the knob travels 79 pixels. For a specific level, use `set`.

Slider positions run from 0 to 100, measured from the left. All Basic levels and the Beauty fields `tan`, `mouth` and `chin` run from −100 to 100. Other Beauty levels run from 0 to 100.

### Flight mode in Camera View

Pause inside an OSV, select it with `dji_select_clip` and choose `camera_view` with `dji_perspective`. Call `dji_image` with `setting="flight_mode"` and `value="status"`. Read `active_flight_mode` for the switch Studio displays. The saved `image.flight_mode` can still be `auto`. Use `value="fpv"` or `value="follow"` to change the switch. Choosing the active switch leaves the saved value intact.

### Copy properties between two video clips

For one Basic level, use the field name from `dji_adjust` with a `basic_` prefix. For instance, `sections=["basic_exposure", "basic_temperature", "basic_vignette"]` copies just three values. Use `beauty_brightness` for skin brightness and `basic_brightness` for the whole image. Omit a parent group when choosing fields within it.

For a whole group, choose `image`, `adjust`, `basic`, `beauty` or `video`. Pass `sections=["all"]` alone for **Select All**. For an OSV source and a flat destination, the connector selects the shared Adjust, Beauty and available Speed headers. Between OSVs, Select All can copy the General dashboard and expose recording data. Preview first and review `included`, `unavailable`, `changes` and any `additional_changes` hidden by the project summary.

To copy Flight mode between Camera View shots, use `sections=["flight_mode"]`. Include `"perspective"` to put the destination in Camera View in the same paste. Otherwise Studio ignores Flight mode outside Camera View. The Image and Select All checkboxes include this setting when available. For an automatic source, keep its Flight mode switches visible after the status check above. Preview and apply both read the active switch. Studio saves that choice explicitly on the destination.

To transfer a constant rate or speed curve, call `dji_paste_properties` with `sections=["speed"]` and `preview=true`. Inspect `retiming` for the duration in frames, the new cut times and the change to the audio filter. A constant rate other than 1× can disable that filter even when the mute switch stays off. Turn on the main track magnet if `requires_magnet` is true. When Select All changes speed, include `confirm_speed=true` to apply it.

Studio scales the speed points to the receiving clip's source interval. A curve preview includes `retiming.points`, `estimated_frames`, `frame_range` and `estimated_timeline`. After applying, use `retiming.frames` and `retiming.timeline` for the actual duration and cut positions.

Use `sections=["filter"]` to copy an active style filter and its strength. Studio can replace the destination filter and assign a new `filter_id`. An inactive or missing source filter leaves the destination's filter intact. The Adjust checkbox includes color wheels, HSL, the active filter and Basic correction. Curves have no checkbox in this dialog.

To copy adjustments between OSV, MOV and MP4 shots on one track, preview `sections=["adjust", "beauty"]`. Studio skips disabled groups on the source. Copying one level can enable the whole group on the destination. Check the preview for changes to `enabled`.

To copy selected adjustments between two OSVs, call `dji_paste_properties` with `project_id`, `source_id`, `target_id`, `sections=["stitching", "beauty_smooth", "beauty_head"]` and `preview=true`. Inspect `changes` and `unavailable`. Repeat with `preview=false` to apply the available choices. Studio omits disabled Image corrections. Use `perspective` to switch modes while retaining the destination's keys or `dashboard` to add General indicators to a shot without a panel. Dashboard indicators can expose recording data. See the [property list](docs/CONTROLS.md#copy-and-paste-properties) for the exact groups.

### Replace an OSV shot

Call `dji_replace_clip` with `project_id`, `clip_id`, a different local OSV `file` and an explicit `keep_effects` choice. The default opens Studio's replacement preview, returns the player image and cancels. Use one visible OSV track without markers, normal speed, Free View and a replacement at least as long as the shot. Studio starts at the beginning of the replacement file.

**Replacement can discard framing keys and tracking even when keeping effects.** If the losses are acceptable, supply the returned `keys_at_risk` and `groups_at_risk` as `expected_keys` and `expected_groups`, and set `apply=true`. Inspect the saved perspective afterward. Studio can reset the grade and choose Camera View when `keep_effects=false`.

### Export a frame

Pause the timeline in single view. Pass `project_id` and the zero-based `expected_frame` to `dji_snapshot`. Without an output path it checks the settings in Studio and cancels. Choose a reframed image with `720P`, `1080P`, `2.7K` or `4K`. With `panorama=true`, choose `1440x720`, `3840x1920` or `7776x3888`.

To save, provide a new absolute `output` path in an existing local directory, for example `C:/Videos/frame_30.jpg`. Use a filename of 1 to 60 ASCII letters, digits, underscores or hyphens followed by `.jpg`. Studio may remember the folder. The connector checks the decoded JPEG dimensions. For a screenshot of the editor controls, use `dji_screenshot`.

Set `include_image=true` with a new `output` to receive the native render as a second MCP content block. The saved JPEG keeps its full dimensions (`size`). The inline copy fits within 2048 × 2048 (`preview_size`). The tool checks the paused frame and draft after saving. A completely black result includes `preview_warning`.

### Speed and Smart Tracking

Select the clip before calling the speed tools. For multiple videos, pause playback, fit the entire track in the window, use `dji_select_clip` and pass the same `clip_id` to the speed tool. Use 100% Windows scaling for flat or mixed tracks. Omitting the ID requires a single video clip. Check whether Studio shifted later shots. `dji_speed` accepts a precise `rate` from 0.1 to 64 through Studio's numeric field or a `slider_percent` from 0 to 100. Omit both to read the slider and rate on the selected clip. Reading or moving the slider requires `clip_id`, a constant-speed clip and 100% Windows scaling. After changing speed, inspect `audio_filter_disabled` for the previous and saved state of Studio's audio filter. A disabled filter can coexist with a track speaker that is on. The connector also compares the stored camera keys and tracking samples, including points between the reported endpoints. The slider is nonlinear. For instance, 20% gives 1× and 40% gives 2×. Studio can snap to a nearby position. Check the returned rate, position and duration. `dji_speed_curve` accepts `none`, `custom`, `montage`, `hero_moment`, `bullet_time`, `jump`, `fast_in` and `fast_out`. Studio supplies the curves.

For the speed menu on a shot that already has a constant rate other than 1×, use `dji_speed` with `via="timeline"`. Pause, select the shot and show its entire speed label and the track at 100% Windows scaling. Omit `rate` to read the choices and close the popup. Pass a listed rate to select it. Returning to 1× hides the badge. Use the inspector for the initial edit or to set another value.

```json
{"project_id": 7, "clip_id": "<selected shot ID>", "via": "timeline", "rate": 1.5}
```

For a selected video, call `dji_speed_graph` with `action="status"` to read the active preset, points, zoom and timeline. Point indices start at zero. Times are source seconds from the clip's in point.

Use `action="seek"` with either `seconds` or `index` at 100% Windows scaling. Studio moves the playhead using its own curve. The connector checks the cursor, selected point when requested and saved draft. Read `frame` for the resulting timeline frame. Check `at_clip_end` before editing. A seek near the end can land on the exclusive boundary. The optional `cursor.source_seconds` estimates the graph position with a `pixel_tolerance_seconds` allowance. Status returns `cursor=null` if no unique line is visible. Selecting a handle can highlight Custom without changing the saved curve.

```json
{"project_id": 7, "clip_id": "<selected shot ID>", "action": "seek", "expected_preset": "jump", "seconds": 3}
```

Use `action="zoom"` with `zoom_level` from 0 to 100 for the native speed graph slider. Studio rounds to physical slider pixels. The result gives the actual `zoom` and horizontal `magnification` (1× to 10×). Use `action="pan", seconds=1.6` to bring a source time into view and read the estimated `visible_source` interval. Both operations require 100% Windows scaling. For a zoomed edit the connector scrolls to the point, checks the selected handle after Studio recenters, then verifies the saved time and speed. At 100% Windows scaling, zooming in lets you place points closer together. Reduce the zoom if a horizontal move would leave the visible graph.

To change the third point of Montage to 7×, use `action="move", expected_preset="montage", index=2, rate=7`. Supply `seconds` as well to move it horizontally. For any built-in curve, confirm `expected_preset` when adding, moving or removing a point.

Studio stores an edited preset as `custom`. The response reports `previous_preset`, the new `preset`, and the saved values after pixel rounding. Even a vertical drag can shift the source time slightly. Use `action="reset"` to press Studio's reset button. In the same editing session it can restore the built-in curve you started with. An ordinary Custom curve resets to five 1× points. Check the returned preset and points before continuing.

Use a visible video track with OSV shots and optionally flat MOV or MP4 clips. A separate local soundtrack can stay in place. Use 100% Windows scaling for mixed media or music and keep all clips visible. Select just the OSV by ID and pause the playhead inside it. Use `dji_perspective` with `mode="free_view"` if necessary. The Apply All button requires an OSV-only video track.

By default, `dji_perspective` uses the inspector. To use the dropdown on the shot itself, pass `via="timeline"` with the selected `clip_id`, `project_id` and `mode` (`free_view`, `camera_view` or `direction_lock`). Pause at 100% Windows scaling. Show the complete perspective label with room for its popup on the right. The connector expands the label when needed and verifies the current check mark before switching. This route affects one shot. Use the inspector for `apply_all`.

Pause on an untracked, normal-speed Free View or Direction Lock shot with at most one framing key. Select the shot with `dji_select_clip` and call `dji_smart_track` with the project ID to see the player.

If the player capture is entirely black, the response includes `preview_warning`. Repeat `dji_smart_track` without a box and pass `clip_id`, `expected_frame` and `snapshot_output` with a new absolute local JPEG path. Studio saves a 1080P reframed snapshot in single view. It can remember the destination and settings. The response includes the rendered image, `preview_source="snapshot"`, the save receipt and the dimensions of the player and preview. Check for overlays that could obscure the subject. If the JPEG is also black, inspect the frame in Studio before continuing.

Use the returned `clip.clip_id` and `frame` as `clip_id` and `expected_frame` on the next call. Both are required for multiple shots or additional tracks. With titles or independent audio, show all rows from the start at 100% Windows scaling, select only the OSV and choose a target clear of text. Pass a normalized `box=[left,top,right,bottom]` measured in the returned image, relative to its top left. Omit `snapshot_output` and pass the returned `expected_preview` with the box to reject a changed frame, viewer bounds or saved draft. A completely black preview provides no token. Check the saved source range and number of samples in `dji_read_project` before retrying.

With a target box, set `preview_box=true` to draw it in Studio, check the native speed multiplier option, restore its starting value and press Cancel. A successful preview returns `cancelled=true`. Pass `speed_multiplier=true` or `false` to test a specific checkbox state. Omit it to keep the current setting. Without `preview_box=true`, a box starts tracking and Studio can remember the option for future passes. Check `previous_speed_multiplier` in the response. A null `speed_multiplier` means the connector could not identify the option. Explicit changes require a recognized control.

The checkbox is part of Smart Tracking. On the tested normal-speed shot it left the clip rate and duration unchanged. Use `dji_speed` to retime a shot.

To track another interval in the same shot, pause on an untracked frame and preview again. Pass `clip_id`, `expected_frame` and `expected_groups` containing every existing Smart Tracking ID from `clip.keyframe_groups` in saved order. This requires a normal-speed shot without separate framing keys or camera movement templates. The verified workflow tracks the later interval first and fills the earlier gap second. The server compares all saved samples of existing groups and returns only the new group under `groups`. The `joins` list reports frame numbers and changes in framing between adjacent groups. Review the frames before and after each join, since Studio can leave a visible jump.

To change subjects without splitting a shot, select it at 100% Windows scaling and pause at the first frame for the new subject. Leave at least two frames on either side within the original range. Use normal speed and no separate framing keys.

1. Call `dji_tracking_handoff` with `project_id`, `clip_id`, `group_id` and `expected_frame`. Check the proposed `new_range`. Its exclusive end must match the next group start or shot end.
2. Repeat with `confirm=true` and the returned `expected_revision`. Optionally pass a new absolute `snapshot_output` ending in `.jpg`. This step moves the green handle, retains the original samples and shows the new framing.
3. For a prepared result, add your new subject's normalized `box` to the returned `smart_track` arguments and call `dji_smart_track`. If the image was black, use `retry_preview` with a fresh `snapshot_output` in `dji_smart_track` first. To cancel before tracking, pass `restore_range` to `dji_tracking_range`. If a warning appears, inspect the saved shot before continuing.
4. Review both ends of the new path. Studio stores adjacent tracking groups on the same shot. A change of subject can leave a jump at either boundary.

To retrack a short section, trim the end of one range, then pause at the first untracked frame. Preview `dji_smart_track` and check `available_range`. Its exclusive `end_frame` is the next tracking start or the end of the shot. Supply it as `expected_end_frame` to guard against a changed boundary. This parameter confirms Studio's natural stop. It cannot shorten a pass. Select the subject again using the new preview and provide all existing group IDs.

Read `coverage` after tracking. It counts distinct timeline frames with saved samples inside the requested interval. A `partial` result means Studio saved a group but the edges or frame coverage differ. Inspect it before retrying. When a contiguous pass stops early and leaves at least two open frames, `coverage.remaining_range` can identify the remaining interval. Seek to its `start_frame`, preview the target again, then confirm the current group IDs and end frame before starting a separate pass. Review both sides of the join. Complete coverage does not guarantee smooth framing.

To choose a native side view, select the normal-speed Free View OSV in single view and pause inside the shot at 100% Windows scaling. If it has keys or tracking, pause on the exact key or sample to edit. Enable `dji_multiview`. Call `dji_multiview_angle` with `project_id`, `clip_id`, `expected_frame` and `pane` (1 through 4 from top to bottom). Include `group_id` for Smart Tracking. At an editable frame, the preview returns the side image, previous pose, target pose and scope.

On a Free View shot with movement templates, include the movement's `group_id` at a linked diamond. The preview reports `scope="movement_key"`. Omit the ID at a separate manual key (`scope="manual_key"`). Both edits affect just one key. Between diamonds, omit the ID to get a read-only preview. Pair `previous_key_frame` with `previous_group_id` or `next_key_frame` with `next_group_id`. A null ID at a listed frame means a manual key. Use complete, non-overlapping movements without Smart Tracking on that shot.

Between manual keys, the same request returns a read-only preview with `previous_key_frame` and `next_key_frame`. These are absolute timeline frames. A missing neighbor is reported as null. The connector excludes trimmed keys and keys across a tracked interval. Return to single view and seek to a listed frame, or insert a key with `dji_timeline` (use `dji_tracking_keyframe` inside a tracking gap). Preview the angle again after selecting the new key.

**Choosing a side view edits the project.** The four yaw values are 0°, 180°, −90° and +90°. Studio applies a Wide lens at 60° FOV and 0.6 distortion with level pitch and roll. On a shot without keys or tracking, the preview reports `scope="whole_shot"` and the clip's timeline interval in seconds. Applying the angle changes the whole shot without adding a key. A manual key changes at one frame. A Smart Tracking adjustment offsets the entire group, even sample positions hidden by a trim. Repeat with the returned `expected_revision` and `confirm=true` to apply. Switch back with `dji_multiview(enabled=false)` before using the inspector or timeline edits.

In Camera View, use the same pane numbers for a read-only preview. The response identifies the region under the playhead, lists visible key frames and counts hidden keys. The end of `visible_range` is exclusive. Only an exact key returns `previous_view`. Return to single view to edit that key with `dji_view` or add one with `dji_region_keyframe`.

In Direction Lock the same call returns the current pose and a thumbnail with `scope="preview_only"` and `can_apply=false`. Studio did not save pane changes in this mode. Return to single view and use `dji_view` for a manual key or `dji_tracking_view` for a tracked path. In either mode, check `preview_warning` for a black capture.

To correct framing in Free View or Direction Lock without repeating the tracking pass, pause on an active sample with `dji_player`. Call `dji_tracking_view` with `project_id`, `clip_id`, `group_id` and `expected_frame` to read the saved pose and adjacent `joins`. The start frame belongs to the new group at a shared boundary. Use a constant-speed OSV in either mode. Separate manual keys must sit outside every active tracking interval. The saved path must have one sample per active source frame.

For [tracking with native titles and independent audio](docs/CONTROLS.md#tracking-with-titles-and-audio), use a constant-speed OSV, show all tracks from the start at 100% Windows scaling and select only the video. You can seek, inspect or adjust a path, correct joins, drag the view and change zoom. At normal speed you can also start a pass, drag either green handle, change subjects with `dji_tracking_handoff` or remove one group. To clear all tracking and manual framing on that video clip, preview `dji_reset_tracking`, check the scope and confirm its revision. Review `joins` on both sides when replacing part of a path. While a title is visible, use the Video inspector. `dji_tracking_join` in auto mode chooses the inspector in that case. Use `inspector_pixels` for `dji_player_zoom` and the yaw and pitch fields in `dji_tracking_view` for reframing.

After a split, check `visible_range` and `visible_samples` for the part of the selected group that contributes to this shot. A path adjustment still changes the whole group on that shot. Both `dji_tracking_view` and `dji_smart_track` report `cut_joins` separately from joins inside a clip. Each cut compares the last visible sample before the cut and the first after it. `continuous_source` checks source file and time continuity. The pose deltas do not measure screen motion. The comparison skips gaps, transitions, retimed shots and missing or ambiguous samples.

To reduce a small jump, select the incoming clip and pause on the first visible frame of its tracking group at 100% scaling. Preview `dji_tracking_join` with `project_id`, `clip_id`, `group_id` and `expected_frame`. The two tracked ranges must touch on continuous footage in the same perspective (Free View or Direction Lock) with matching roll, FOV and distortion and at most 10° of yaw or pitch difference per axis. Manual keys can be visible or hidden as long as they remain outside active tracking intervals. The tool also works across a normal-speed split on the same source.

Check `before`, `alignment_error` and `action`. For matching copies of one split path, `original_step` reports the camera movement from the last outgoing frame to the next sample. The tool checks all source timestamps, interpolation and poses, including the hidden parts. It corrects only a uniform yaw or pitch offset between copies. When the copies cannot be matched, the tool uses the visible boundary difference. Repeat with the same arguments, `confirm=true` and the returned `expected_revision` for one correction. The default `method="auto"` can use a player drag for small jumps at [1234 × 694, 949 × 534 or 868 × 488](docs/CONTROLS.md#reduce-a-jump-between-tracking-paths) with a 60° field of view. These dimensions refer to the rendered picture inside the player. At 949 × 534 and 868 × 488 it compares measured gestures with a whole-degree inspector adjustment and picks the smaller predicted error. Check `player_size` and, for those gestures, `predicted_remaining_error` before confirming. Compare with the saved `remaining_error` afterward. Other sizes use the inspector to adjust one axis. Use `method="inspector"` or `"player"` to require one approach. A null action means the gesture would be too small.

For a finer correction, set `method="input"` in both the preview and confirmation. It chooses the yaw or pitch field that best reduces the combined angular error in tenths of a degree. Review `targets` and `edits` first. Some angles require two native operations. Preview again after confirming to check the other axis. A null action means neither rounded field target would improve the join.

To [correct both axes in one confirmation](docs/CONTROLS.md#two-axis-correction-after-a-subject-change), use `method="both"` for preview and confirmation. Review `action.fields`, `edits` and `predicted_remaining_error`. Each field lists its intermediate and final targets in order. The connector checks both axes against every sample before editing and starts with the field that reduces the error most. It skips any field where rounding would not help. Pass the same arguments with `confirm=true` and the returned `expected_revision`. Each completed field is saved separately. For `partial` or `unconfirmed`, inspect `completed_axes`, `check_axis`, `backups` and the current draft before previewing again. Studio can require multiple Undo commands.

The correction moves **every sample in the incoming group**, including hidden portions. A `verified` result means the combined yaw and pitch alignment error decreased. Check `remaining_error` and the actual frame-to-frame movement in `residual` (degrees) and preview the motion on both sides, including `review_next_boundary` if present. A `review` result means Studio saved a change without reducing the alignment error. Inspect it before using Undo. Always preview again before a second adjustment.

To switch subjects partway through a pass, split at the change frame using the tracked clip ID. Select the new right clip, pause inside its visible group and use `dji_remove_tracking` with that copy's `right_group_id`. Recheck the project, return to the cut and preview `dji_smart_track`. Confirm the right clip ID, frame, remaining group IDs and available end before tracking a new box. Inspect both joins in the player. These are separate native edits, each with its own backup. A new target can produce a visible jump.

If Studio's target overlay ignores input, the connector can temporarily open Studio's task panel. It checks that the target and tracking controls are clear of the panel. If they overlap, widen the window or adjust framing and preview again.

**The entire selected tracking path moves, including samples hidden by a trim.** Select the shot with `dji_select_clip` at 100% Windows scaling. Keep the shot visible with room above the header for a selection rectangle. Supply `setting` and an absolute `value` in whole-degree steps from the displayed `yaw`, `pitch`, `roll` or `fov`, or in steps of 0.01 for `distortion`. For example, from yaw 0.7 use 2.7 for a two-degree correction. Omit `value` for the two zoom buttons (`zoom_minus`, `zoom_plus`) or a lens preset (`wide`, `ultra_wide`, `asteroid`, `spherical_correction`). A preset sets pitch, field of view and distortion at the playhead and applies those offsets to the recorded path. Use `preview=true` to check the saved target and input without touching the selection.

For [absolute numeric entry](docs/CONTROLS.md#numeric-entry-on-a-tracking-path), use `via="input"` with `dji_tracking_view` or with `dji_tracking_keyframe` and `action="adjust"`. Use tenths of a degree for yaw, pitch, roll and FOV, or hundredths for distortion. Preview first. Check `targets` and `edits` because a negative fractional angle or a fractional angle of 100° or more can take two native operations. On a tracking path the connector checks the limits at every stored sample for each operation. In a gap it changes just the selected manual key.

```json
{"project_id": 7, "clip_id": "<OSV ID>", "group_id": "<tracking group ID>", "expected_frame": 60, "setting": "yaw", "value": 3.7, "via": "input", "preview": true}
```

For fine adjustments, pass the same IDs and frame to `dji_player_drag` with `mode="reframe"` and pixel offsets `dx` and `dy`. Move at least four pixels on one axis. Positive values move right and down. The connector checks the shift across all recorded samples and verifies that neighboring groups stayed intact. Inspect the returned deltas and play both ends of the group. A correction at one end can affect the other join. After an unconfirmed action, inspect the saved path before trying again.

### Seek to a recorded tracking sample

Select a tracked OSV, pause at 100% Windows scaling and read the current frame with `dji_player`. Call `dji_tracking_seek` with that frame as `expected_frame`, the project, clip and group IDs, and a zero-based `sample_index`. Count from the first recorded sample, including any samples hidden by a trim. Use `dji_read_project` with `include_tracking_indices=true` to get `active_indices` between the handles and `visible_indices` inside the trimmed shot. Both ranges include their endpoints. A null range contains no samples. Choose a sample inside `visible_indices`.

Check the returned `frame` and `view` before editing. At a constant speed, the tool checks the exact mapping in both directions. It refuses samples skipped during playback. On speed curves the tool navigates the native graph and reports `exact_sample=false` with a conservative `source_cursor.sample_window`. Use a sample well inside a path. If navigation fails, read the playhead again. See the [live seek checks](docs/CONTROLS.md#seek-by-tracking-sample).

### Tracking after a speed change

Track at 1× first, then change the shot's constant rate with `dji_speed`. Select the shot and pass the new timeline frame as `expected_frame` with its tracking `group_id` to `dji_tracking_view`, `dji_player_drag` in reframe mode or `dji_player_zoom`. The numeric fields, lens and player gestures apply to the entire recorded group.

At 2×, an eight-second shot becomes four seconds. At 30 fps, a path starting four seconds into the original shot now starts at frame 60. At frame 90, `dji_tracking_view` reports `sample_index=60` within that path. The response distinguishes `visible_frames` on the timeline from `visible_samples` in the active source interval. Check `source_time_us` for the precise recorded timestamp. All indices start at zero.

At 0.5×, frame 301 lies halfway between samples 30 and 31 of that same path. For a supported interpolated position, `dji_tracking_view` returns `sample_index=null`, `sample_indices=[30, 31]`, `fraction=0.5` and the interpolation method. The connector adjusts the existing path without inserting a key. The fraction measures elapsed time between the samples. Smooth motion can put the camera away from the arithmetic midpoint.

Use Smooth or Linear with a fixed lens and continuous angles. The samples needed to evaluate the pose must be active in the same path and visible in the shot. At a gap, unsupported curve or ambiguous boundary, seek to a suggested exact frame with `dji_player` and preview again. A join is reported only when both adjacent displayed frames map to recorded samples.

Within a single retimed shot, preview `dji_tracking_join` at the first displayed frame of the incoming path. Check `previous_sample_index` and `sample_index` before confirming. For example, at 2× with 120 samples in each path, the relevant pair is 118 and 0. If either side is interpolated, the connector skips that comparison and refuses an automatic correction.

#### Tracking on a speed curve

After applying a curve with `dji_speed_curve`, pause well inside a tracked section at 100% Windows scaling. Select only that shot and call `dji_tracking_view` with its `clip_id`, `group_id` and `expected_frame`. Even a read or preview refreshes the selection and opens the Speed graph and Video inspector. The path must have continuous samples and a fixed lens.

Check `source_cursor.seconds` relative to the trimmed start and `source_cursor.margin_seconds`. The absolute `source_range` uses the original recording's clock. For example, on an eight-second Jump curve starting 16 seconds into a recording, frame 150 at 30 fps placed the cursor about 5.03 seconds into the shot, within the path covering seconds 20 through 24. Moving angles use the inspector's displayed precision. The exact sample index is unknown.

Use `preview=true` before an adjustment. A numeric entry, a player drag in reframe mode or a wheel or inspector zoom changes the whole selected path. If the cursor is missing, zoom out in the speed graph. Near a join, seek farther into the desired path. Automatic join correction requires a constant rate. See the [live curve tests](docs/CONTROLS.md#tracking-on-a-speed-curve).

### Trim a tracking path

To trim an existing group in Free View or Direction Lock, use `dji_tracking_range` with `project_id`, `clip_id`, `group_id`, `edge="start"` or `"end"`, `expected_frame` and the desired `frame`. Both values refer to timeline frames at the handle. Start is inclusive and end is exclusive. Compute the current frame as `round((clip.timeline[0] + group.source_in - clip.source_in) * fps)` or use `group.source_out` for the end. Work at 100% Windows scaling on a fully visible, normal-speed OSV shot. The tool checks the expanded green selection before dragging a handle at the clip boundary. For handles just inside a boundary, zoom in until they are clearly separated from the shot trim controls. The connector uses the live frame indicator for small corrections before releasing a handle. If zooming hides the leading clip, seek to the beginning and zoom out and in there to show every header. Studio can snap to a nearby frame. Always check the saved range after an unconfirmed drag.

The project reader distinguishes `samples` (the full recorded path) from `active_samples` (currently used). Studio sometimes saves an extra pose just before the exclusive end. When `coverage.terminal_sample_us` is present, this pose remains in the path but is excluded from active indices, coverage and seeking. For trimmed ranges, `active_first` and `active_last` describe the visible endpoints. Trimming can leave an untracked gap. Check the transition in the player.

Studio can replace the framing key and disable Beauty. The tool reports the key counts and any Beauty change. If Beauty is active with nonzero values, explicitly disable it before tracking. Use the backup if you need to recover the exact original framing.

In Direction Lock, removing the last group with `dji_remove_tracking` leaves a static pose at the selected sample. Choose the playhead position before deleting.

To bridge a gap manually, select the tracked Free View or Direction Lock OSV shot at 100% Windows scaling. Pause outside the active ranges. Call `dji_tracking_keyframe` with `project_id`, `clip_id` and `expected_frame`. The default `read` returns the gap bounds (start included, end excluded). The `view` field is null if there is no manual key at that frame. Use `action="add"` to insert a key at Studio's current framing. Use `action="adjust"` on the key with a `setting` and the same value rules as `dji_tracking_view`. Use `action="remove"` to remove just this key. To change the timing, use `dji_move_keyframe` with the current and desired frame inside the same gap. Keep the key clear of nearby diamonds and tracking handles. An optional `preview=true` validates the request without changing the selection.

For [manual keys with titles and sound](docs/CONTROLS.md#manual-tracking-keys-with-titles-and-sound), show all rows from the start and select only the video. While a title is visible use `dji_tracking_keyframe` for angles and `dji_player_zoom` with `inspector_pixels` for the lens. Omit `group_id` to adjust the manual key.

To adjust one of these manual keys in the player outside a visible title, pause on the key and call `dji_player_drag` with the project and clip IDs, `expected_frame`, `mode="reframe"`, `dx` and `dy`. Omit `group_id` and drag at least four pixels on one axis. A tracked sample requires its group ID and adjusts the entire path.

The connector checks every surviving manual key and both active and hidden Smart Tracking samples after each change. Review the movement on both sides of the gap. You can adjust a recorded path or move its green handles while manual keys exist elsewhere on the shot. A handle cannot extend a tracking range over a manual key. Removing a single group preserves separate manual keys outside the active tracking ranges.

To remove **one tracking group**, pause inside the target range and pass the saved group ID, clip ID and expected frame to `dji_remove_tracking`. The tool checks which group contains that frame. With multiple groups it selects the center of the green block at 100% Windows scaling, checks the highlight and reports the new playhead position as `selection_frame`. Keep the entire shot visible. The tool checks all remaining paths after deletion. After removing the last group, check `manual_keys`. Any remaining keys control the view. With no keys Studio leaves a static camera view. It can re-enable Beauty, so deletion requires zero Beauty levels. Check the returned view before reframing.

Use `dji_tracking_animation` at 100% Windows scaling with the same IDs and frame. The commands `previous` and `next` immediately navigate to a manual key in this gap. For a curve, pause strictly inside the interval. Use `none`, `smooth`, `fast_in_slow_out`, `slow_in_fast_out`, `fast_in_fast_out`, `slow_in_slow_out` or `linear`. The first call previews the change. Review `scope`, `from_frame`, `to_frame`, `manual_keys` and `recorded_samples`. To apply a previewed change, repeat the call with the returned `expected_revision` and `confirm=true`.

**Before the first manual key, Studio can change the outgoing curve on every sample of the preceding tracking group**, including trimmed samples. Between manual keys or from the last manual key to the next tracking range, Studio changes the outgoing curve of one key. The separate `apply_all` command propagates the current curve to all keys and recorded samples across the video track. Use it only when the whole track should change. All shots must be normal-speed OSVs with framing keys or Smart Tracking and share one perspective, either Free View or Direction Lock.

**The circular arrow in Manual Framing removes every tracking group on the selected shot**, including recorded samples hidden by a trim. It also clears manual keys in tracking gaps. For that action, select the normal-speed Free View or Direction Lock OSV shot, pause on the shot at 100% Windows scaling and call `dji_reset_tracking` with `project_id`, `clip_id` and `expected_frame`. Review `scope`, the `manual_frames` list, ranges, active counts and total recorded samples. When keys are present the scope is `all_tracking_and_manual_keys_on_clip`. Only when the full reset is intended, repeat the call with the returned `expected_revision` and `confirm=true`. The connector backs up the project and checks that all groups disappeared and the view returned to the default static pose. Changing the clip, playhead, trim or recorded motion invalidates the preview.

### Browse local footage

Pause the timeline and call `dji_media_library` with the open project ID. Use `media_filter="video"`, `sort_by="created"`, `direction="descending"` and `layout="list"` to browse recent clips. Only visible tiles are reported. Studio may retain library settings. Use `media_filter="all"` and `layout="grid"` to return to the view used by import and source lookup.

In the grid with all items shown, pass a visible tile's exact `filename` to `dji_media_favorite`. Omit `enabled` to check its state. Set `enabled=true` to mark it or `enabled=false` to unmark it. The tool selects the tile in Studio. Identical filenames require a unique visible match.

### Change project settings

Pause the editor and call `dji_project_settings` with the open project ID. The tool checks the dialog and cancels it when reading. To rename a project, pass the exact `expected_name` and a unique `name`. You can also set `ratio` to `16:9`, `9:16`, `1:1`, `4:3` or `3:4`. The tool verifies the name in Studio's project list and the canvas in the saved draft. If a dialog is left open after an error, inspect it before trying again.

### Inspect global preferences

Call `dji_global_settings` with the open project ID and a `section` of `advanced`, `paths`, `cache`, `media`, `codecs` or `environment`. The tool reads checkboxes on the advanced, media and codecs pages. For `section="cache"`, the connector opens and closes both management menus. The response includes each selected mode, the menu labels in `options_ocr`, the estimated `usage_ocr` (null if readings disagree) and `limit_gb` or `age_days` when a whole-number field and its unit are visible and recognized. Reading these controls leaves both policies in place. To inspect the complete path, use `dji_storage_folder` with Global settings closed.

Use `section="environment"` to read Studio's historical `last_result`. For the Spanish interface, add `environment_check="preview"` to check and cancel the automatic save and restart warning. With permission, use `environment_check="restart"` to run Studio's own compatibility test. This requires a single paused project at 100% Windows scaling and an export queue with no unfinished jobs. Studio saves the project and restarts. The connector backs up the project first.

Check `check_result`, `timeline_matches` and `recovery_pending`. A successful restart can still have an unverified test result. When recovery is pending, use `dji_recovery` to preview and restore the same project. Verify the timeline before continuing. If Studio reports `needs_reopen`, use the recovery tool's `reopen` action with the confirmed name.

Changes affect **all projects**. With permission, supply a `setting` and an explicit `enabled` value. The media settings are `log_preview`, `log_add_to_track` and `hide_loop_merge_prompt`. The codec settings are `hardware_decode` and `hardware_encode`. Keep the returned `previous` value to restore it later. The tool checks the native checkbox and the saved preference.

### Draft storage and default downloads

Pause a single saved project at 100% Windows scaling, with no pending exports. On the Spanish interface, call `dji_storage_folder` with `project_id` and `kind="drafts"` or `kind="downloads"`. This opens Edit, reads the native address and cancels. The full path comes from the Windows folder picker even when Studio shortens the label. Use `dji_export_folder` for render destinations.

Supply an existing local directory as `folder` to stage it in the picker and cancel. Check the returned `configured_folder` and `folder`. **Confirm only an authorized global preference change.** Repeat with `confirm=true` and the preview's `expected_folder`. The connector reopens the picker to verify the result and checks the existing catalog locations and saved timeline. A changed address or an unexpected prompt requires inspection before retrying. Project Undo does not revert these preferences.

### Global cache policies

In Spanish Studio, pause one project at 100% Windows scaling with an idle export queue. Use `dji_global_settings(section="cache")` to read usage and the two active limits. Call `dji_cache_policy` with that project ID and `cache="resource"` or `cache="system"` to preview one change.

| Requested change | Parameter |
|---|---|
| Disable automatic cleanup | `mode="off"` |
| Use the stored size or age limit | `mode="size"` or `mode="age"` |
| Adjust the active size limit | `limit_gb` in whole GB as displayed by Studio |
| Adjust the active age limit | `age_days` in whole days |

Read `previous`, `requested` and both entries in `policies`. Studio retains the limits for inactive modes. **Switching modes applies the stored limit immediately.** Check it before confirming. To confirm, repeat the same request with `confirm=true` and the returned `expected_revision`. A changed policy or restarted editor invalidates the preview.

**These settings affect every project.** Enabling a cleanup rule, switching to a different active rule or reducing a limit requires `accept_cleanup=true` and explicit permission for Studio to remove cached files. Project Undo cannot restore those files. The tool uses the native selectors and fields and never presses either trash button. If a change cannot be verified, inspect Global settings before retrying.

See the [live cache checks](docs/CONTROLS.md#cache-policies) for tested controls and limitations.

### Read the keyboard shortcuts

Call `dji_shortcuts` with the project ID and `page="player"`, `"edit"` or `"basic"`. The result includes a crop of Studio's current key map. Omitting both profile arguments keeps the current selection. Studio applies profile changes **immediately** across projects. To change it, pass the current `expected_profile` and the desired `profile`. The available values are `premiere_pro`, `final_cut_pro`, `custom_1` and `custom_2`. This leaves individual bindings intact.

The `bindings` list identifies each field by column and row, starting at `left_1` and `right_1` on each page. The three pages contain 12, 20 and 13 fields respectively. `assigned` reports whether a key is visible. Treat `label_ocr` as untrusted display text that may be truncated. Check the image for the actual keys. An empty list means the row layout could not be verified.

When `saved_map` is `read`, each row includes the native `command` identifier and `saved_key`, including modifiers. A null value means no stored key. `additional_bindings` lists seven commands outside the editable grid, including Select All and the Camera View region key shortcuts. A stored binding alone does not establish that the current selection supports the command.

The connector reads the local version 19 keyboard configuration and compares the presence of a key on each visible row. If the file is unavailable, has an unfamiliar format or disagrees with the visible assignments, use the image. No configuration file is written.

On an active custom profile in Spanish Studio, add `check_editable=true` to `dji_shortcuts` to focus each field on that page in turn. Each row then includes `editable`. The check sends no keys and takes longer than reading the page. A field that accepts focus can still reject a specific key. Switch profiles in a separate call.

### Change a custom shortcut

Use Spanish Studio at 100% Windows scaling with one saved project paused and an idle export queue. The selected profile must already be `custom_1` or `custom_2`. This example previews J for Play/Pause on Custom 2. Substitute the current project ID.

```json
{"project_id": 1, "expected_profile": "custom_2", "page": "player", "slot": "left_1", "key": "J"}
```

Call `dji_shortcut_binding` with these arguments. Studio temporarily applies the key in the dialog. The connector returns the original and proposed images, discards the preview and reopens the dialog to compare all 45 fields. Check the images and `previous_key`, `requested_key` and `saved_key` before saving. The connector checks all four stored profiles, including commands outside the grid. For a `preview`, repeat the same request with `confirm=true` and the returned `expected_revision` to save. **A saved shortcut affects all projects using this profile.** To restore the original, preview and confirm a separate assignment.

Use a single uppercase letter A–Z, a digit, `space`, `home`, `end`, `left`, `right`, `up`, `down`, `delete` or `backspace`. Use `clear` to remove a binding. Review the current combination first. This tool cannot recreate combinations with modifiers. It never resets a profile or overwrites a conflicting command.

`locked` means Studio refused to edit the field. `conflict` includes the warning image. `unchanged` means the visible key stayed the same. None of these results authorizes a save. If verification fails, inspect the dialog and active map before retrying. Leave Studio alone while the tool is running.

### Reset a custom shortcut profile

Call `dji_reset_shortcuts` with `project_id` and the active `expected_profile` (`custom_1` or `custom_2`). Preview reads the saved profiles without pressing Reset. Custom 1 uses the Premiere Pro defaults and Custom 2 uses the Final Cut Pro defaults on the tested build. Review every entry in `changes`. A null key means unassigned. A null slot means that the command has no separate field on the three tabs.

**Reset immediately replaces all custom bindings in the active profile across projects.** Only with explicit permission for the complete reset, repeat the request with `confirm=true` and the returned `expected_revision`. Changes to any of the four maps invalidate the preview. If there are no differences, the tool returns `unchanged` without a confirmation token. Project Undo cannot restore keyboard settings. Keep a copy of the previous combinations, particularly those with modifiers.

### Manage library favorites

Call `dji_library_favorite` with `project_id` and `library="effects"`, `"motion"` or `"transitions"`. It opens the corresponding Favorites page and returns the saved preset IDs. Add `preset` to check a single heart. Pass `enabled=true` to mark it or `enabled=false` to unmark it. Repeating an existing setting returns `unchanged`. These choices persist across projects.

| Library | Example preset | Find more IDs |
|---|---|---|
| `effects` | `FT_Snow1` | `dji_effect_library` |
| `motion` | `Camera_360_03` | `dji_camera_movement` |
| `transitions` | `zoom_out` | `dji_transition` |

Pause at 100% Windows scaling. To change a heart, use an installed resource. If Studio needs a download, use the relevant library's download command first with permission. The connector checks the original tile, the saved list and the Favorites page. It leaves the timeline unchanged. For imported media use `dji_media_favorite` instead.

You can work directly from the top of the Favorites grid. Choose a fully visible, installed item. The connector checks the saved ID, slot, caption and red heart before acting.

| Operation | Tool and options |
|---|---|
| Preview a favorite effect | `dji_effect_library` with `category="favorites"`, `preset` and `preview=true` |
| Apply a favorite effect | `dji_effect` with `category="favorites"`, `preset`, `action="apply"` and the target clip ID |
| Preview or apply a favorite camera movement | `dji_camera_movement` with `category="favorites"` and `preset`. Use `preview=true` for the sample or supply the target clip ID to apply. Include `expected_frame` to press Add at the playhead. |
| Preview or add a favorite transition | `dji_transition` with `via="favorites"`, `action="preview"` or `"add"`, the preset and both clip IDs. Pause at the empty cut for a preview. |
| Remove a heart in Favorites | `dji_library_favorite` with the library, preset, `via="favorites"` and `enabled=false` |

If Studio clips the item or its caption cannot be verified, use its original library category. These Favorites operations never start a download.

### Preview or apply a camera movement

Call `dji_camera_movement` with a project ID and a category. Choose `recommended`, `classic`, `creative`, `asteroid`, `forward`, `rotation` or `flight`. Studio can use the same name for different templates. Choose the exact `preset` from the category response and check its duration.

To watch Studio's sample without applying the movement, pause at 100% Windows scaling with the playhead visible. Send `category="classic"`, `preset="Camera_360_05"` and `preview=true`. Omit `clip_id`. The response contains an image from the sample, its frame number and the original timeline frame. The connector checks the paused position and saved project after returning.

Use one video track and fit it in the window from zero at 100% Windows scaling. Native titles and independent soundtracks can stay in place. Keep their strips visible and select only the Free View OSV for handle drags, removal or reset. The connector checks the saved title and audio nodes, including their assets, after each edit.

For example, pass `category="classic"`, `preset="Camera_360_05"` and the target `clip_id` for Push In. For the first movement, use Free View at normal speed with no adjacent transitions or existing groups. The connector drags the preset onto the start of the shot. Leave room for the entire preset. An existing first-frame key needs an extra frame.

To insert at the playhead, also supply `expected_frame` from `dji_player`. Studio starts the movement at this absolute timeline frame. For example, on an eight-second shot starting at zero at 30 fps, seek to frame 45 and pass `expected_frame=45` with the Push In preset and clip ID. The connector opens the sample, checks its red **+** button and presses it once. The movement runs from 1.5 to 5.5 seconds. The playhead must be past any first-frame key with enough room left on the same shot.

**Adding another movement to the same shot** requires `expected_frame` and `expected_groups`. Read `keyframe_groups` in `dji_read_project` and pass all the movement IDs in saved order. Both endpoints are occupied. If the last key is at timeline frame 390, seek to 391 or later. A template must fit entirely before the next occupied frame. Tracking groups and manual keys after frame zero are unsupported on this shot.

**Replacing a movement** requires the same parameters plus `replace_group_id`. Pause inside that movement, including either endpoint. The replacement starts at the playhead. Studio assigns a new ID, so read the project again before another edit. Other movements must remain unchanged.

To step through movement keys, select the shot and call `dji_animation` with `command="previous"` or `"next"` and the paused `expected_frame`. The response identifies the destination frame and its `movement_id`. On a shot with movements a null ID means the destination is a manual key. Leave out `group_id`, which is for Camera View regions. Movement presets retain their own interpolation.

The response identifies the new `group`. When other groups were present, `preserved_groups` and `replaced_group` describe the change. Each entry in `joins` reports the two timeline frames, the number of empty frames between them and the change in yaw, pitch, roll, field of view and distortion. Check both sides in Studio. The values compare saved poses and cannot establish how smoothly the rendered image moves.

Check `keyframe_groups` in `dji_read_project`. A linked movement includes a `movement` object with the Studio preset ID and name. To reverse the most recent action immediately, check the project and playhead, then use `dji_timeline` with `command="undo"`.

### Edit one key inside a camera movement

Select the normal-speed Free View shot. Read the movement ID from `keyframe_groups[].id` in `dji_read_project`. Use `dji_animation` with `previous` or `next` to land on a visible key. The result gives the absolute timeline `frame` and the owning `movement_id`. Pass those to `dji_view` as `expected_frame` and `group_id`.

For example, to turn the final key of Push In 12° left from zero, use `setting="yaw"` and `value=12`. The ID identifies the instance on the timeline. A catalog preset ID cannot identify which copy to edit. Use whole-degree increments for yaw, pitch, roll and field of view, or 0.01 increments for distortion. Omit `value` for lens presets and zoom buttons.

Review the returned `view` and `joins`. An edit at either end can introduce a jump at the next cut or movement. Check playback on both sides. The connector checks the original timing, easing, template link and other saved poses. It refuses to edit between keys or change stabilization with a group ID.

### Retime a camera movement

Select the normal-speed Free View OSV shot. Pause with the entire shot visible at 100% Windows scaling. Call `dji_movement_range` with `project_id`, `clip_id`, `group_id`, `edge` (`start` or `end`), `expected_frame` (the current edge), `frame` (the new edge) and `preview=true`. Both ends use absolute timeline frames and count as occupied. The new interval must leave other movements and manual keys clear.

Review `previous_keys` and the proposed start and end. Repeat with `preview=false` to drag the orange handle. Studio redistributes the keys inside the new interval. The connector checks the original timing proportions, raw poses, interpolation and template reference. Read `key_frames`, `playhead` and `joins` before proceeding. Zoom in if the connector cannot distinguish the handles or the requested move is too small.

Studio can save a neighboring frame on mouse release even when its playhead showed the requested time. The tool reports the actual frame as an error only after checking every retimed key and the rest of the draft. Read the updated range and use the saved frame as the next `expected_frame`. For an interior handle, one-frame adjustments require at least five pixels of travel. A short drag can also leave the range unchanged. Check the saved project before any further edit.

### Remove one camera movement

Select the normal-speed Free View OSV shot. Pause strictly between the target movement's first and last keys. Keep the entire shot visible at 100% Windows scaling, with enough space between the key diamonds. Call `dji_remove_movement` with `project_id`, `clip_id`, the target `group_id` from `keyframe_groups` and `expected_frame`. Check the preset, key frames, other group IDs and any manual keys in the preview.

To remove that movement, repeat the call with `expected_revision` from the preview and `confirm=true`. The connector backs up the project, selects the orange strip, checks the highlight and both endpoint diamonds, then directs Delete to Studio once. It checks the entire saved sequence and the original data of surviving movements. Use one video track with no active Beauty levels on the target shot. **Delete clip** in the context menu removes the whole shot.

Studio can record removal as two history entries. If `dji_timeline` reports `history_change="movement_asset"` and `track_changed=false`, only the template resource changed. Read the shot before deciding whether to take another history step. Never assume that two Undo commands are always necessary.

### Reset all camera movements on one shot

**The circular arrow also clears manual framing keys.** Select a normal-speed Free View OSV shot with at least one linked movement, no Smart Tracking groups and no active Beauty levels. Pause anywhere on that shot at 100% Windows scaling. Call `dji_reset_movements` with `project_id`, `clip_id` and `expected_frame`. Review the presets, their absolute `key_frames` and any `manual_frames`, including keys outside the current movement.

To proceed, repeat with the returned `expected_revision` and `confirm=true`. The connector backs up the project before using the Manual Framing reset arrow and verifies the default static view. Use `dji_remove_movement` to keep other movements and manual keys.

### Show a sports dashboard

Pause on a MOV, MP4 or OSV at 100% Windows scaling. Keep the whole video track, native titles and all independent soundtracks visible. Use `dji_dashboard` with `project_id`, `clip_id` and `action="add"`. Studio reads available data from the clip. Set `download=true` only if you intend to fetch the General template through Studio. Review the overlay before exporting. A dashboard can reveal recording times or location information.

Some clips have no indicators selected after adding General. Check `indicators` in the response. If the timer is available, use `action="show", metric="timer"` with the returned dashboard ID. Studio initially centers the timer at the top. The layout tool returns its top-left canvas coordinates even before the first drag.

For an existing dashboard, omit the action to read its ID and indicator states. Supply `dashboard_id` with `action="show"` or `"hide"` and one `metric` such as `"timer"` or `"altitude"`. Use `enable`, `disable` or `reset` without a metric. Reset uses Studio's own defaults and can change placement. The tool uses the General badge or the Dashboard inspector tab. If the playhead covers the badge, the connector checks the inspector switch and keeps the same frame. Data availability varies by shot. This command does not import an external activity log.

To place indicators, pause on the shot and call `dji_dashboard_layout` with the project, clip and dashboard IDs plus `expected_frame` from `dji_player`. Read the returned `canvas` width and height before choosing coordinates. Studio uses 1920 × 1080 for 16:9, 1080 × 1920 for 9:16, 1080 × 1080 for 1:1, 1440 × 1080 for 4:3 and 1080 × 1440 for 3:4. When `template_width` is true after Reset, Studio has saved a placeholder width. The tool reserves that full width for collision checks and measures the visible selection before editing. Reuse the returned `revision` as `expected_revision` for one edit.

- If the recording supports them, show `altimeter`, `power` or `torque` through `dji_dashboard` and read the layout again. Studio uses different initial positions for each. Check the available data on the recording before relying on an indicator.
- To clear space for a top-left watermark, try `action="move", metric="date", x=360, y=48, preview=true`. These coordinates place the upper left of the date. Check the planned target, then repeat without preview. A move rounds to viewer pixels and must keep the indicator inside the frame and clear of other indicators. Check the actual watermark in your export.
- For an indicator with two or three units, try `action="next_unit", metric="altitude"` or `metric="totalMileage"`. Check `unit` and `unit_index` before and after the edit. The tool verifies the two arrows on the selected indicator. After a unit change, Studio can save the previous text width. The connector checks the visible selection again before editing. It omits free-form labels, timestamps and telemetry.
- To hide an indicator with the native close button, use `action="hide", metric="date"`. Keep at least one other indicator visible. Use `dji_dashboard` to show the indicator again.
- Read status again after changing the project ratio, viewer size, data source, frame or dashboard. If the selection outline or switch is obscured, enlarge the viewer or move other indicators first.

To change activity data, use `dji_dashboard_source` with the same project, clip and dashboard IDs. Use `action="import"` with an absolute local `.fit` path up to 16 MiB. For an already listed activity, use `action="select"` and the same path. Use a unique filename. The connector checks the registered path and scrolls the Studio list to find the matching row. Use `action="select"` again to switch directly between listed activities. Use `action="video"` without a file to return to the recording. Studio replaces indicators and resets timing on a source change. This does not delete imported activity entries. Check the overlay and alignment again before exporting.

Use `dji_dashboard_activities` with the project, clip and dashboard IDs to check how many FIT activities Studio lists and which entry is active. Set `include_filenames=true` to see filenames. Paths, recording times and samples stay private. A shot can still reference an activity that is no longer listed.

To remove a registration from the shared list, put the shot on video data, then pass `action="remove"` and the absolute local `file` path. Review the preview and reference counts. Only with permission, repeat with `confirm=true` and `expected_preview` set to the returned `preview`. Studio's trash button acts immediately. This build kept the original FIT file. Undo in the editor did not recover its list entry. Import it again if needed. The reference check covers current local Nova drafts, excluding archived or recycled projects and older generations.

For an active FIT source, read `dashboard.offset_ms` and pass that value as `expected_offset_ms` to `dji_dashboard_alignment` with the project, clip and dashboard IDs. Select `unit` from `100ms`, `1s`, `10s`, `1min`, `10min` or `60min`. Use `step=1` for plus, `step=-1` for minus or omit the step to change only the unit. Read back the saved offset before each change. The unit can save even if the offset step fails.

### Position a project watermark

Select one OSV, MOV or MP4 and call `dji_watermark` with `project_id` and `clip_id`. Keep the video, title and independent audio tracks visible. The selection opens Adjust > Basic. **The watermark affects the entire project.** Changes preview by default. To enable it, call `action="enable"` and repeat with `confirm=true`. Use `action="position"` with `position="top_left"`, `"top"`, `"top_right"`, `"bottom_left"`, `"bottom"` or `"bottom_right"`. Choose `action="disable"` to hide it. Check the mark against any dashboard or title at the same edge. Use a single regular timeline export for a watermarked video.

For another logo, preview `action="design", design="osmo_360_2"`. Repeat with `confirm=true` to apply the change. Studio replaces the project resource and can record several Undo steps for a single design change. Inspect `history_change` and `dji_read_project` after each Undo. See [the verified design list](docs/CONTROLS.md#project-watermark) for the available names.

### Recover Log footage in Studio

Select a MOV, MP4 or OSV with `dji_select_clip` and call `dji_log_recovery` with its `project_id` and `clip_id`. The response separates the live `enabled` switch and `mode` from the saved `filter`. Automatic detection can show `enabled=true`, `mode="auto"` and `filter=null` on a shot with no recovery filter.

Keep the video, title and independent audio tracks fully visible at 100% Windows scaling. Studio can add a Log badge wider than a short clip. The connector checks the updated clip headers after applying or removing a profile. It verifies the other clips, camera settings and saved audio levels too.

Use `action="enable"` if necessary. For footage recorded in Avata 360 D-Log M, use `action="apply", profile="avata_360"`. See the [camera and mode table](docs/CONTROLS.md#log-color-recovery) for all 37 choices. Some models have two modes. Choose `mavic_3_pro_dlog` or `mavic_3_pro_dlogm` to match the recording. For Pocket 4P choose `osmo_pocket_4p_dlog` or `osmo_pocket_4p_dlog2`. For Osmo 360 II, Studio can save the Osmo 360 resource. The tool reports `equivalent` only after checking the installed filter settings and comparing both LUT files byte for byte. Check the recording mode first. A matching camera name alone does not establish that the source is Log footage.

Use `action="none"` to leave recovery enabled with no filter, or `action="auto"` to let Studio detect the mode. They can look identical in the saved project. Check the live `mode` returned by `dji_log_recovery` to distinguish them.

`action="disable"` turns off recovery. Re-enabling it can recall a previous manual choice. Use `action="reset"` while enabled to restore automatic detection. When `style` is present, use `action="expand"` to read the gain, protection and clarity sliders, including their enabled state. Use `action="collapse"` to hide them. These operations only change the panel layout. This tool uses the native Adjust panel at 100% Windows scaling. For creative LUTs use the separate Filter tab below.

### Use a custom recovery LUT

Call `dji_recovery_lut` with `project_id` for the shared Color Recovery catalog. For changes, select a MOV, MP4 or OSV with `dji_select_clip`, enable recovery with `dji_log_recovery` and include `clip_id`. Requests preview by default. Repeat with `confirm=true` to commit the change.

* Use `action="import"` with an absolute local `file` path to a trusted .cube or integer-grid .3dl file. The default `route="plus"` opens the picker next to Log mode. Use `route="menu"` for Import LUT inside Custom LUT. Studio keeps a shared copy across projects. An unchanged file with the same name returns `already listed`.
* Use `action="apply"` with the exact installed `name`, including its extension. Check the returned `custom_id` against `log_recovery.custom_id` on that shot in `dji_read_project`. Studio can shorten long captions, so use distinct leading characters. The ID identifies the catalog name. The separate `sha256` identifies the bytes.
* To remove an unused recovery table, preview `action="delete"` with the exact installed `name`. Review `referencing_projects` and `checked_projects`. With authorization to remove it from the shared library, repeat with `expected_sha256` set to the preview's `sha256` and `confirm=true`. Studio deletes immediately. The connector backs up the table first and returns its backup path. Renaming that copy to the original filename before reimport preserves its catalog identifier.

For creative color filters use the separate Filters library below.

### Use a custom LUT

Pause at 100% Windows scaling. Call `dji_lut` with the open `project_id` to list Studio's local LUT IDs. With `action="import"`, supply an absolute local `file` path to a trusted .cube file. This adds a copy to the shared Studio library, available across projects. An identical copy returns its existing ID. A different file with a conflicting name needs a unique filename. The connector checks a single 3D table, 2–65 samples per axis, up to 16 MiB. Studio may impose further limits.

To see the result on a paused frame, call `dji_filter_library` with `category="lut"`, `preview=true` and the `lut_id` returned by `dji_lut`. Omit the preset. The connector checks the table and tile, captures the player and restores the original view. For a neutral table, `identity_table=true` indicates that every grid sample matched the corresponding input color in the default domain. A neutral preview should keep the same colors.

To rename an imported LUT across projects, call `dji_lut` with `action="rename"`, its `lut_id`, the exact current `expected_name` and the new `name`, including `.cube`. Use a unique stem up to 48 ASCII letters, digits, spaces, underscores or hyphens, starting with a letter or digit. Keep the tile visible. Studio changes the catalog label and retains the LUT ID. The connector checks the complete local catalog and compares the stored table byte for byte.

To inspect removal, pass `action="delete"`, the `lut_id` and its exact `expected_name`. The preview counts references in the latest saved data of active local Nova projects. It cannot cover archived, deleted or external copies. Removal is blocked when a checked project references the LUT. Only pass `confirm=true` with permission to remove it from the shared catalog. Studio deletes immediately. The MCP first backs up the table to a new directory and verifies its bytes. The returned `backup` file can be imported again, potentially under a different ID.

For `action="apply"`, supply the `lut_id`, target `clip_id` and current enabled `filter_id` if replacing a filter. Show the entire video track with OSV, MP4 or MOV shots and keep any native titles and independent soundtracks in view. Use short distinct filenames. Studio can shorten long captions and the connector stops on ambiguous matches. Scroll the LUT into view if needed. The tool checks the saved resource ID and the inspector. Use `dji_filter` to adjust the strength. This changes the clip's style filter independently of D-Log M recovery.

### Adjust a filter

Call `dji_filter_library(project_id=22, category="aerial", preset="A01")` with your own open project ID. The result separates the preset list for this version from the tiles actually recognized on screen and includes a screenshot. Omit the preset to inspect a category or choose `category="lut"` to open the LUT page. Browsing does not download assets. The library lists 131 distinct captions. Studio displays only an ellipsis for one more Retro tile, which the connector skips.

To download one filter separately, use `dji_filter_library` with its category, preset and `download=true` only with permission. For example, BW01 uses `category="black_white"` and `preset="BW01"`. Studio keeps the resource in its shared cache. The MCP returns the resource ID only when it verifies a single new cache entry. If the tile already has no arrow and the cache stays unchanged, it reports `unchanged`. Use a separate call to preview or apply it.

To try an installed filter on the current frame, pass `preview=true` with its category and preset. Use a paused, visible shot at 100% Windows scaling. Studio displays the filter temporarily. The MCP returns the filtered image after checking that Studio has cleared the selection, the timeline is unchanged and the original frame has returned. `exact_pixels` reports a pixel-for-pixel match. The tool also reports the maximum channel difference and the largest per-channel mean difference on a 0–255 scale. It rejects a restoration above 2 or 0.01 respectively. If Studio keeps the preview visible after deselection, the connector can step to an adjacent frame and back once. It reports this as `redrawn=true` and rechecks the original position and image. Near-black frames and previews with too little visible change can fail verification.

Pause the timeline at 100% Windows scaling. Show one video track with OSV, MP4 or MOV shots and keep any native titles and independent soundtracks in view. To add a filter, pass the same category and preset to `dji_apply_filter` with the project and clip IDs. If a download is required, review the tile first and pass `download=true` to allow Studio to fetch that asset. A replacement requires the current enabled filter's `filter_id`. The connector takes a backup before dragging the tile, checks the saved filter link and reads the new caption and strength from the inspector. If verification fails, inspect the clip before retrying.

To check an edit first, add `preview=true` to `dji_apply_filter` or to an edit with `dji_filter`. The connector may select the shot and open the relevant controls. It leaves the saved filter unchanged. For a cached preset, check `operation` for `apply`, `replace` or `unchanged`. Omit `download` during preview. For strength and switch edits, compare `filter` with `target`. A reset preview reports a null target strength because Studio supplies the default when you press the arrow. Use `dji_filter_library` for an image preview.

Pass `project_id` and `clip_id` to `dji_filter` to read the current filter. Use its `filter.id` as `filter_id` to change it. Choose `action="strength"` and an integer `value` from 0 to 100. Use `enable`, `disable` or `reset` without a value. Reset uses Studio's own default. The name shown in the inspector may differ from the internal resource name. Read `library_preset` for the category and code. It is null for custom LUTs and uncertain captions. Each visible filter tile also reports its `checkmark`. The mark can remain after deselecting a clip, so verify the specific clip with `dji_filter`.

### Grade a shot in Primary or Log

Pause, select one video clip with `dji_select_clip` and pass the same `project_id` and `clip_id` to each `dji_wheels` call. Use `action="status"` to read the visible mode and both sets of saved levels.

| Select the panel | Mode for individual edits | Wheel names | Project field |
|---|---|---|---|
| `action="primary"` | `mode="primary"` (default) | `lift`, `gamma`, `gain`, `offset` | `wheels` |
| `action="log"` | `mode="log"` | `shadow`, `midtone`, `highlights`, `offset` | `log_wheels` |

For example, select Log, then call `dji_wheels` with `action="set"`, `mode="log"`, `wheel="shadow"` and `values={"r":0.11,"g":-0.12,"b":0.13}`. Omit channels to preserve them. Each channel accepts a number between −1 and 1 with up to two decimals. The tool checks the panel before editing. Each mode has its own Offset.

Use `action="reset"` with a mode and wheel to clear one control. **Enable, Disable and Reset All affect both modes.** Omit `mode`, `wheel` and `values` for these group commands. To review a copy across the track, inspect both `source` and `source_log_wheels` in the preview below.

### Preview and copy an adjustment to all shots

Pause with one visible video track (OSV, MP4 or MOV) and all native titles and independent soundtracks in view. Select a shot with an enabled, saved adjustment using `dji_select_clip`.

1. Call `dji_apply_color` with `preview=true`, the `project_id`, the source `clip_id` and every video ID in timeline order as `clip_ids`. Include the source and omit audio IDs.
2. Choose one `section` from `basic`, `curves`, `hsl`, `wheels`, `beauty` or `filter`. Review the source summary and `different_clip_ids`. Studio overwrites the entire section on every destination, including hidden settings. Wheels includes both Primary and Log. Filter includes its strength.
3. To apply, repeat with `preview=false`. The connector backs up the project before pressing Studio's **Apply to all**. If every shot already matches, it skips the click. Read the project again before the next change. Studio can assign fresh filter IDs even on the source.

### Check the selected shot's inspector

Use `dji_inspector` with `section="status"` to read the current `section` and `visible_tabs` without clicking. A timeline badge can open a panel whose tab is outside the visible strip. For Effects and Dashboard, `enabled` reports the panel switch when Studio exposes it.

To use the timeline shortcut, select one shot at 100% Windows scaling. Pass `via="timeline"` and its `clip_id` to `dji_inspector`. Start with `section="status"` for `visible_badges`, then use a reported section to click the corresponding label. Video uses the OSV perspective label. Effects, General Dashboard and Speed require the respective active setting. When `adjust` is listed, use it to open the Filter label. The connector checks the code and strength against the selected clip. The verified timeline codes are A01, A02 and BW01. On a variable-speed shot, the Speed label opens the graph. The connector returns the saved `preset` and `points` separately from `highlighted_preset`. Selecting a handle can make both the label and the active tile say Custom while the saved curve is still Jump. If a label is missing or clipped, zoom in or use the tab route without `clip_id`.

For the three dots on a selected shot, use `dji_inspector` with `via="more"`, the selected `clip_id` and `section="status"`. Leave room for the menu to the right and below the clip. Studio lists a subset of applied settings here. Use a section from `menu_sections` to open it. For example, `section="adjust"` can open a recognized filter even when its badge is hidden. The connector checks the filter and strength. Rows it cannot match to the saved shot count toward `unrecognized_rows` and cannot be clicked. See [the applied effects menu](docs/CONTROLS.md#applied-effects-menu).

```json
{"project_id": 7, "via": "timeline", "clip_id": "<selected OSV ID>", "section": "effects"}
```

To change panels, pass `video`, `image`, `audio`, `adjust`, `beauty`, `speed`, `effects` or `dashboard` as the section. The connector follows the visible labels as Studio scrolls the tab strip. Availability depends on the selected shot. Audio needs a clip with sound, and Effects and Dashboard need the corresponding resource applied. Opening a tab leaves its switch alone.

### Find a video effect

Use `dji_effect_library` with the open project ID and `category="basic"`, `"split"`, `"light"` or `"retro"`. The result includes the category catalog and a separate list of visible tiles. Use the same category and pass a `preset` from the catalog to scroll to its tile. When OCR misses a caption, the tool can identify its position from both neighboring tiles. These entries have `identified_by="row_only"` and require visual confirmation. Other unmatched entries are omitted from the visible list.

Use `category="favorites"` on a paused timeline to inspect Studio's effect Favorites panel. The tool returns a screenshot, the original frame, the saved preset IDs and an empty flag. Open a regular category to expand the list again. Use `dji_library_favorite` to change a heart.

For a native preview, pause the timeline, show the playhead at 100% Windows scaling and pass `preview=true` with the category and a cached preset. Studio plays a temporary sample. The tool returns a sample image and the original `timeline_frame` after switching back. The `sample_frame` is the preview counter, independent of the edit. The preview does not apply or download an effect. If a library preview is left open, use `dji_player(command="timeline")`.

The result includes a screenshot and reports `download`, `no_badge` or `unknown` for each visible icon. The separate `cached` flag checks for a local configuration. To download one preset without editing the timeline, use `dji_effect_library` with its category, preset ID and `download=true` only with permission. For example, Soft light uses `category="light"` and `preset="FT_SoftLight"`. Studio keeps the resource in its cache. A repeat request returns `unchanged`. Use a separate call to preview it.

To apply an effect, pass the target `clip_id`, `action="apply"`, category and preset ID to `dji_effect`. For example, Snow 01 uses `category="basic"` and `preset="FT_Snow1"`. Pause at 100% Windows scaling and show every clip on one video track. The track can mix OSV, MP4 and MOV shots. Keep all native titles and independent audio tracks visible. With titles, show the timeline from zero at one pixel per frame or more. The connector selects the requested video shot and verifies the unrelated project nodes after each edit. Only directly matched captions can be applied. Give explicit permission with `download=true` to let Studio fetch a missing resource.

For an existing effect, pass `effect_id` from the saved clip's `effect.id`. Choose `action="disable"` or `"enable"` without a preset. To replace it, apply a different preset while the current effect is enabled and include its ID. Recheck the returned ID after replacement.

Use `preview=true` on `dji_effect` to check a switch or an installed effect before applying it. The preview can select the shot and open the inspector or library. It leaves the saved project unchanged and never downloads a resource. For application, look for `operation="apply"` or `"replace"`, the current `effect` and the proposed `target`. Parameters are null if no verified defaults are available. For a switch, `edits=0` means it is already in the requested state.

When browsing `dji_effect_library`, look for `installed_parameters` on entries in `presets`. This optional list comes from Studio's local effect configuration. It describes recognized numeric rows, including their order, limits and defaults. Missing metadata can mean an uncached resource or an unfamiliar layout. The list alone does not establish that the controls are editable.

Use `action="status"` with the project, clip and effect IDs to check the inspector name and slider count. The optional `controls` list identifies verified editable parameters and their ranges. For **Mosaic** (`FT_Mosaic`), Studio stores the slider as `effect.parameters.blur`. Use `action="set"` with a `value` from 0 to 1 in steps of 0.01. The connector uses the numeric field for tenths and the slider for finer adjustments. To use the slider directly, choose `action="slider"`. Some values require one additional click on a stepper. Each change is checked against the saved effect before continuing. The response includes the number of edits, so a single request can create multiple Undo entries.

To adjust several controls on the same effect, pass `values` instead of `parameter` and `value`. For example, on Videotape use `action="set"` and `values={"speed": 0.41, "horizon": 0.52, "vertical": 0.6}`. The parameter named `horizon` controls the Horizontal row. Omit any rows you want to keep. Use `action="slider"` to prefer the slider for tenths too.

Add `preview=true` to a numeric adjustment or reset to see `previous_value`, the ordered `steps` and the expected number of `edits`. This opens the inspector without changing the saved effect. Studio handles the rows in panel order. If a later step fails, earlier changes can remain saved. Inspect the shot with `action="status"` before continuing.

To restore a single row to its installed default, use `action="reset_parameter"` and the exact `parameter` from status. Omit `value` and `values`. For example, on Videotape choose `parameter="speed"` to keep the current Horizontal and Vertical settings. The connector uses the numeric field, slider or stepper as needed. For the entire effect use `action="reset"` with `parameter="all"` on multi-row effects.

Use `increase` or `decrease` for one 0.01 step and `reset` to restore Mosaic to zero. Omit `value` for these three actions. Reset preserves the effect. The panel must be enabled. Only use the numeric controls when `status` reports a verified control.

**Focus** (`FT_FocusV2`) uses `parameter="blurSize"` with a default of 1.00. The Spanish editor shows the same truncated label for Focus and Mosaic. The connector checks the preset, name, control count and stored parameter to distinguish them.

**Soft light** (`FT_SoftLight`) and **Backlight** (`FT_BacklightFocus`) both show an intensity slider. Their saved keys are `strength` and `style_factor`, respectively. The reset arrow restores 0.80 for Soft light and 0.60 for Backlight. Use the exact parameter returned by `status`, or omit it on a single-row effect.

**Rolling film 02** (`FT_RollingShow`), **Film frame 03** (`FT_WhiteFilm`) and **Film frame 04** (`FT_BlackFilm`) each have one `style_factor` control from 0 to 1. Reset restores full intensity.

**Bubbles Zoom** (`FT_BubbleZoom`) uses `speed` then `strength`. **Burst** (`FT_ShootingExtract`) uses `style_factor` then `speed`. Use the parameter name in `controls` to change a specific row. Use `reset` with `parameter="all"` to restore both defaults.

**Film frame 02** (`FT_Film02`) has Horizontal (`horizon`) and Vertical (`vertical`). **Videotape** (`FT_OldVhs`) adds `speed` above those rows. For example, set `action="slider"`, `parameter="vertical"` and `value=0.63` to change only the bottom slider. Both effects are in Retro.

**Rolling film 01** (`FT_RollingFilm`) uses a wider `speed` range of 1.00 to 10.00. Read `min`, `max` and `step` from the applied effect's `controls`. For example, the slider reaches 4.23, then two presses of the up arrow reach 4.25. A precise target can need up to five extra steps. Each is verified separately. Reset restores 5.00.

**B&W Film** (`category="retro"`, `preset="FT_BlackWhiteFilm"`) has two parameters. Choose `parameter="strength"` or `parameter="speed"` with the same numeric actions. The speed setting controls the effect on this shot. It leaves the timeline duration unchanged. The reset arrow restores both strength (1.00) and speed (0.30), so use `action="reset"` with `parameter="all"` only when both should change. Use `set` for one default. Basic's **B&W** (`FT_TurnToBW`) is a separate effect with no parameter slider.

### Browse and download native transitions

Call `dji_transition` with `action="favorites"` to open Favorites and read the saved transition keys. Use `list` to return to Basic. If Studio displays a network error over a readable grid, `network_notice` is true. Cached presets remain available. Use `retry` to press the red Retry link if present. With permission, use `action="download"`, `preset="slide_left"` and `download=true` to fetch one preset without editing a cut. The connector checks the tile and the local resource configuration. Clicking the tile while paused at an empty cut starts a sample. Dragging it onto the cut adds the transition.

### Add a native transition

1. Pause the timeline and fit one OSV track in the window at 100% Windows scaling. Call `dji_transition` with the project ID to list Basic presets and their download state.
2. Read two adjacent shots with `dji_read_project`. Pass their `left_clip_id` and `right_clip_id` to `dji_transition` with `action="add"` and a preset such as `zoom_in_01`. Use `download=true` only with permission to fetch a missing preset through Studio. Studio may preview the effect and move the playhead.
3. Keep the two clip IDs and pass the returned `transition_out.id` as `transition_id` for `select`, `duration` or `remove`. For example, set `action="duration"` and `seconds=0.6`. Check the saved duration in the left shot's `transition_out` before making another change.

To compare transitions before adding one, seek to the cut with `dji_player`. Call `dji_transition` with `action="preview"`, both adjacent clip IDs and one installed preset. The response includes a JPEG from Studio's preview. The connector checks playback, leaves the sample and verifies the timeline frame and saved project summary. No download is requested.

Use `increase` or `decrease` to step by 0.1 seconds. Use `slider` with `seconds` for the native slider on two shots of at least 1.5 seconds each. The numeric field and slider accept tenths from 0.1 to 1.5 seconds, within both shots. Increase timeline magnification with `dji_zoom` if a short transition would occupy less than 20 pixels. Keep the shot headers visible.

Use `reset` to restore 0.9 seconds. For three or more contiguous shots, `apply_all` copies the selected effect and duration to every cut, replacing existing transitions. Also pass `clip_ids` for the whole track and `transition_ids` for every existing effect, both in timeline order. Refresh the IDs after the edit.

Studio's native transitions are separate from the extended profile's camera moves. If a change is unconfirmed, read the project and check the cut before retrying.

### Add a native title

Finish the single-track edits first. Pause and fit the entire OSV track in the window at 100% scaling. Call `dji_title` with `action="add"`, the **video** `clip_id` and your `text`. Choose a timeline `frame` inside the shot or omit it to use the shot's start. Leave at least three seconds of video from that point.

For example, at 30 fps add a caption at frame 0, another at 120 and a third at 60. The first two share the bottom text row. The third overlaps both, so Studio gets a second row. Set `layer=1` for the text row nearest the video, `layer=2` for the next one and so on. Omit `layer` to use the first available row. A specified row must be free for all three seconds. For frame placement and layered titles, clear markers, show the timeline from zero and leave room for the new row. The playhead moves to the requested frame.

For subsequent calls, use the title’s **own** `clip_id` from the returned `title` or `dji_read_project`. Use `edit` for text, `preset` with one of the eleven options, or `remove` to delete the title. Line breaks are supported. With several titles or independent local audio, the MCP selects the requested segment by its track and interval, even if the captions match. Show all the audio rows as well. Text layer numbers count upwards from the video regardless of when the audio was added. Keep every title visible above one video track, from frame zero at one pixel per frame or more. Leave at least 38 pixels per title. If a change is unconfirmed, check `dji_read_project` before retrying. Studio may have saved the default title already.

Format the selected title with `dji_title_format` and its own `clip_id`. Set `enabled` for `bold`, `italic` or `stroke`. Use `left`, `center` or `right` without a value. The numeric controls accept an integer `value` in the units shown in Studio. Choose `font_size`, `opacity`, `scale`, `stroke_width` or `stroke_opacity`. Enable the stroke before setting its width or opacity.

Use the [Position and Size controls](docs/CONTROLS.md#position-and-size-for-titles) to move the entire title. Set `x` from −1920 to 1920, `y` from −1080 to 1080 (positive up), or `rotate` from −180 to 180 degrees. Choose `align_left`, `center_x`, `align_right`, `align_top`, `center_y` or `align_bottom` without a value. For example, use `align_right` then `align_bottom` to place the title in the lower right. The title's `last_canvas_alignment` identifies the most recent alignment button. Use `reset_transform` to restore scale, position and rotation together.

For custom lettering use `setting="color"` and `rgb=[244, 197, 75]`. Use `setting="stroke_color"` for the outline after enabling stroke. Leave the native color picker in RGB mode. Studio saves channels individually. After an interrupted edit, inspect the saved color before continuing.

Use `dji_title_font` with the title ID to [browse installed fonts](docs/CONTROLS.md#native-title-fonts). The default action lists recognized visible families and their favorite status. Increase `scroll` from zero in small steps to see more. Set `action="select"` and pass the exact `family` and `scroll` from the list. Use `favorite` or `unfavorite` to change the Studio-wide list. Refresh after each change. Recently used rows and favorites can move, and stylized or truncated names can be omitted.

Use `dji_select_clip` to reselect a single title, select a video instead, or clear with `clip_ids=[]`. To [move or resize the title in time](docs/CONTROLS.md#native-title-timing), use `dji_title_range` with its ID, current `expected_start` and exclusive `expected_end` in frames. Set `action="move"` and `frame` for the new start, or use `start` or `end` for one edge. Set `preview=true` to check the interval first. Set `action="split"` inside a title to get both IDs in `clip_ids`, left first. Leave at least 40 pixels per segment. Keep edits between neighboring titles on the same row. Other rows may overlap. Use a timeline without markers and zoom to at least one pixel per frame.

### Browse audio in Studio

Use `dji_music_library` with the open project ID. The default `library="local"` shows Studio's extracted audio list. Use `library="music"` for songs or `library="effects"` for sound effects. Pass either a category or a short query such as `forest`. Studio may send searches to its online service. Avoid private information in queries.

The response includes the panel and an approximate list of visible titles and durations. Check the image for truncated titles. This operation only browses the list. It does not download assets or establish permission to use them.

### Add a soundtrack to a 360° sequence

1. Open a single video track, pause and use 100% Windows scaling. Call `dji_import_audio` with the project ID and the absolute path of a WAV or a video with sound (MP4 or MOV). The tool checks the audio stream with ffprobe. Studio adds a persistent entry to the local collection. A path already listed returns the existing entry.
2. Check `visible_local` in `dji_music_library`. This list includes only visible rows that match Studio's local audio catalog and have an enabled add button.
3. Position the playhead with `dji_player`. Call `dji_add_audio` with the chosen `audio_id` and `expected_frame`. The full sound must fit before the end of the video. You can add another sound before or after an existing one. To layer sounds, pass `allow_overlap=true`. With `preview=true`, check the proposed `start`, exclusive `end` and `overlapping_track_ids` before using the same arguments without preview. Studio chooses an available row. The result reports `track_id` and `new_track`.
4. Pass the new `audio_clip.clip_id` to `dji_clip_audio` for volume and fades. Show every audio layer at 100% scaling, including the complete waveform of the target. You can also use its ID with `dji_select_clip` to select it separately or omit IDs to inspect the current selection. Native titles can stay in place during audio insertion, mixing and track muting. When working with titles, keep every text and audio row visible from frame zero. Use `dji_timeline_height` to make room. Some picture edits still require one populated track.

### Move or trim a local soundtrack

Use `dji_audio_range` with the project and audio clip IDs. Read the current interval from `dji_read_project`, multiply each time by the project frame rate and round to the nearest frame. Pass these as `expected_start` and `expected_end`. The end is exclusive. Use `preview=true` to check the planned timeline and source times without moving the playhead.

For example, a five-second WAV at 30 fps starts at frame 90 and ends at 240. Reuse the same IDs and pass the updated bounds on every call.

| Action | Expected start | Expected end | Target frame | Result | Source in seconds |
|---|---:|---:|---:|---|---|
| `move` | 90 | 240 | 60 | 60–210 | 0–5 |
| `start` | 60 | 210 | 90 | 90–210 | 1–5 |
| `end` | 90 | 210 | 180 | 90–180 | 1–4 |

Pause and show all independent audio rows below one video track, with no markers and 100% Windows scaling. Show timeline zero, both handles and the destination. Use at least one pixel per frame, a move of at least eight pixels and at least 40 pixels of clip width before and after the edit. The tool seeks to the requested frame and uses Studio's snapping switch to align the edge, then restores the switch. It checks the waveform outline and saved times. If Studio takes too long to save, inspect both tracks before retrying.

### Split the music without cutting the video

Call `dji_audio_range` with `action="split"`, the audio `clip_id`, both expected bounds and an interior `frame`. For example, split frames [90, 240) at 150 to produce [90, 150) and [150, 240). Use `preview=true` to see the ranges first. Use a timeline without markers. Leave at least 40 pixels per segment.

Studio copies active fades to both sides of an audio split. Check `segment_fades` in the preview for the left and right intervals. A short segment can have overlapping fades for its entire duration. Use `dji_clip_audio` on either returned ID to change its switches independently. For a move or trim, check `fades` for the resulting interval before committing the change.

The verified response includes `clip_ids` in timeline order. The left segment keeps its ID. Studio selects the new right segment. Use `dji_select_clip` for one or more adjacent segments. Use one ID at a time with `dji_clip_audio`. Show the whole audio row. For separated segments, zoom in until every gap spans at least ten pixels. Use `dji_track_audio` for the whole track. When sounds overlap, use the specific track ID to control its speaker. Increase `dji_timeline_height` until all audio rows are fully visible. To move or trim a segment after splitting, supply its own ID and current bounds to `dji_audio_range`. Leave each new gap at least 14 pixels wide or join the edges exactly. The target must fit without overlapping other segments on its own row. Overlap with other rows is supported. You can move one past another. Read the updated order by ID after a move.

### Separate and mix clip audio

Pause with the video and any independent audio tracks fully visible. Choose a normal-speed shot with embedded sound at 100% Windows scaling. Call `dji_inspector` with `section="audio"` to open the Audio tab of a selected video. Studio can omit this tab for silent clips. Call `dji_clip_audio` with its `clip_id` to read the clip's settings, or add `setting="volume"` and an integer `value` from 0 to 100. Clip volume uses the inspector's percentage scale. Track volume is a separate multiplier.

To restore the clip to 100%, pass `setting="reset_volume"` without `value` or `enabled`. The connector double-clicks the Volume label and checks the other saved levels and fades. Pass `preview=true` on any `dji_clip_audio` edit to inspect the current `audio`, requested `target` and number of `edits`. This can select the clip and open its inspector. The target is a percentage for volume or a boolean for a fade switch.

To remove one independent audio segment, call `dji_remove_audio` with its `track_id` and `clip_id`. The preview returns the affected timeline interval. Pass `confirm=true` to remove that clip through the audio context menu. Use one independent audio track below one video track, no markers and 100% scaling. Studio leaves a gap after removing a middle segment. The command keeps the source in the library and verifies that the surviving clips retain their timing.

To separate the sound, start with one normal-speed MP4 or MOV at the timeline start and use `dji_extract_audio` with the video ID at default volume. Studio silences that clip and creates an aligned audio track. Pass the new `audio_clip.clip_id` to `dji_clip_audio`. For a separate audio clip, use `setting="fade_in"` or `"fade_out"` with `enabled=true` or `false`. Use a full timeline export to include the audio track.

Studio can save two-second fades even on a shorter clip. Pass `preview=true` and compare `fades` with `expected_fades` before using a switch. Check `overlap_seconds` and `longer_than_clip`. The overlap is limited to the time inside the clip. These fields describe timing. Listen to the result to judge the volume. The saved durations are in `audio.fade_in` and `audio.fade_out`.

### Preview an export

**Studio remembers the export folder across projects.** Call `dji_export_folder` on a paused project to read `configured_folder`. Use `panorama=true` to read the separate panoramic destination. Add `folder` with an existing absolute local directory to preview a change. Use a direct drive path without network shares, mapped network drives, links or junctions. The picker requires 100% Windows scaling.

- To change the regular video folder without rendering, repeat the preview arguments with `confirm=true` and the returned `expected_folder`.
- To change the destination when rendering, pass the preview's `folder` as `output_folder` to `dji_export`, together with `expected_folder` and the same `panorama` choice. The panoramic preference only takes effect when Studio submits an export.
- To keep the current destination, omit `output_folder`. Pass `expected_folder` to reject a stale destination. The job must match the complete MP4 or batch directory path. If `folder_change.preferences_verified` is false, check both preferences before the next export.

With one paused project open, call `dji_export_settings` with its project ID. For one shot, pass its `clip_id` on a visible MOV, OSV, MP4 or mixed video track. The preview reads Studio's range, method, resolution, frame rate, bitrate and size estimate. To try a format, pass `resolution="2.7K"` and `fps=50`. Regular video supports 720P, 1080P, 2.7K and 4K. Panoramic options are 4K, 6K and 8K. Use 24, 25, 30, 48, 50 or 60 fps when available. The preview restores the original format and bitrate before closing. To try the switches, pass `noise_reduction=false` and `watermark=true`. The tool restores them before canceling. It leaves the shot selected.

Call `dji_export_preset` to list personal presets saved by Studio. Pass the returned `saved_preset` reference and matching `panorama` flag to `dji_export_settings` at 100% Windows scaling. Check the actual settings before using the same arguments with `dji_export`. Omit `preset`, resolution, frame rate and bitrate controls. The reference changes when Studio edits the preset. The connector scrolls through My Presets with overlapping pages. It checks the full name and selection mark again before choosing a row. A name that stays clipped or ambiguous prevents selection.

To inspect the priority and position currently selected in Studio, call `dji_export_settings` with `include_advanced=true`. The response includes `noise_priority` when noise reduction is on and `watermark_position` when the watermark is on. A personal preset preview reads these automatically, including after it reopens the original settings. A saved watermark requires a regular single-file timeline export. The preview selects Single clip temporarily and rejects clip selection or batch mode.

To create a personal preset, pause one project with Custom selected. Use `dji_export_preset(action="save", project_id=…, name="TravelHD", resolution="1080P", fps=30, bitrate="recommended")`. Check the returned settings and repeat with the same arguments plus `confirm=true` and the returned `expected_preview`. Use `panorama=true` for the separate panoramic collection. The preview dismisses Save as Preset and the export form. Confirmation saves one persistent preset through Studio. Neither call renders a file.

For example, add `noise_reduction=true, noise_priority="quality", watermark=true, watermark_position="top_left"` to both calls to save Quality priority and a top-left watermark. The connector keeps these choices active while the Save as Preset dialog is open. It compares Studio's summary with the switches before pressing Save. A disagreement cancels the save.

Use a new name of 1–14 ASCII letters, digits, spaces, underscores or hyphens starting with a letter. Short, distinct names help Studio display the whole label. Save checks the active format, bitrate, color depth, noise reduction and watermark settings. If confirmation is interrupted, list presets before trying again.

To see the official export presets, call `dji_export_settings` with `preset="custom"` at 100% Windows scaling. Set `panorama=true` for the panoramic menu. The response includes `available_presets`. Pass one of those names to preview it. The connector checks the menu tick, preset caption, resolution and bitrate, cancels and reopens the same export scope to verify restoration. Check the returned frame rate and ten-bit switch before rendering.

| Type | High bitrate | Recommended bitrate |
|---|---|---|
| Regular 4K | `4k_high` | `4k_recommended` |
| Regular 1080p | `1080p_high` | `1080p_recommended` |
| Panorama 8K | `8k_high` | `8k_recommended` |
| Panorama 6K | `6k_high` | `6k_recommended` |

Use the same `preset` with `dji_export` to render. Omit `resolution`, `fps`, `bitrate` and `bitrate_mbps` when choosing a preset. Studio can remember the last submitted values across projects. Choosing Custom keeps the current settings.

`dji_export` submits a project export. For a separate MP4 per shot, pass `individual_clips=true` to `dji_export_settings` and then to `dji_export`. Use a single populated video track with up to 100 clips. Omit `clip_id`, use regular video and leave the watermark off. Studio creates one folder and one queue entry. The preview returns the planned clip IDs and durations in order, then restores the previous method. A normal project export selects **Single clip** even if Studio remembers the batch setting.

To export just a run of consecutive shots, use `clip_ids` with 2–100 IDs in timeline order, without `individual_clips` or `clip_id`. Pass the same IDs to `dji_export_settings` and `dji_export`. The connector selects the group and opens **Export selected clips** on the last shot. The preview reports `range="selected_clips"`, the individual durations and their sum. Studio leaves those shots selected.

To skip shots, pass the desired IDs in timeline order while paused with the project open. The connector uses the same native command once per consecutive group and leaves the final group selected. The response has `range="separate_selections"` with `previews` or `jobs`, one per group. Studio creates numbered folders such as `Trip_01` and `Trip_02` with one MP4 per requested shot. Jobs share the wait budget. If a submission is unconfirmed, check the queue and `check_clip_ids` before retrying. The response preserves known jobs and lists the remaining `not_attempted` IDs.

To render a single shot, pass its `clip_id`. Keep one video track visible and pause playback. Use 100% Windows scaling for flat and mixed tracks. Studio's **Export selected clips** mode includes video and filters only. It creates a new folder for the shot. The tool returns the MP4 inside that folder and checks its duration against the selected timeline interval when the job finishes within the wait period.

Use `panorama=true` to preview or export a full 360° project. For native output switches, pass `ten_bit`, `noise_reduction` or `watermark`. Set the watermark explicitly on each regular export. Studio can show it enabled again when the dialog reopens. A visible watermark requires a full regular timeline export. In the selected-clip test Studio showed the enabled switch but omitted the watermark in the file. The connector rejects that request.

Preview or render with `bitrate="low"`, `"recommended"` or `"high"`. For a custom target, omit `bitrate` and set `bitrate_mbps` to an integer, for example `18`. The custom slider requires 100% Windows scaling. Its available values depend on Studio's settings. The connector checks the exact target in the dialog before submission. A completed file's average can differ from the target. Look for `bit_rate` in the verified video stream for the measured bits per second.

Use `noise_priority="speed"` or `"quality"` with `noise_reduction=true`. With `watermark=true`, choose `watermark_position` from `top_left`, `top_right`, `bottom_left`, `bottom_right`, `top` or `bottom`. At 100% Windows scaling, pass `watermark_design` to choose a built-in logo or omit it to use Studio's selection. If the sports dashboard shows the date, check for overlap before choosing the top-left corner.

For example, preview a regular single-file export with `watermark=true`, `watermark_design="dji"` and `watermark_position="top_right"` in `dji_export_settings`. Use the same options for `dji_export` or to preview `dji_export_preset` with `action="save"`. These tools use the export dialog's Name menu. With `include_advanced=true`, the preview also identifies the current design when the watermark is enabled. Omit the design override when applying a personal preset. See [export watermark designs](docs/CONTROLS.md#export-watermark-designs).

**Submitting a single-file export can change the project watermark.** Preview first. When the verified regular export settings enable the mark or turn off an active one, the connector backs up the draft before submission. The job includes a separate `project_watermark` report with the backup path and the saved state before and after submission. If its status is `unconfirmed`, inspect the project and the existing job before retrying. Undo can take several steps. Check `dji_read_project` after each one.

When Studio reports Done before it finishes the MP4 header, verification can make up to twelve additional local reads with a shared six-second retry window per job. A recovered stream includes `header_rechecks`. For a persistent error, check the existing job with `dji_export_status(job=…, verify=true)` before starting another render.

Use a simple file name without a path. The connector checks Studio's regular and panoramic folders, adds a suffix for collisions and sends the confirmation once. If submission times out, check `dji_export_status` and Studio's queue before retrying.

Use `dji_export_queue` with `panel="active"` or `panel="history"` to see Studio's task panel. Pass `scroll=-1` for older entries or `scroll=1` for newer ones. The active panel returns `visible_progress` at 100% Windows scaling. It compares each readable percentage with the progress bar and includes the job ID only for a unique matching output name. Close the panel with `panel="close"` before returning to the editor.

At 100% scaling, `panel="history"` returns `visible_history` for completed rows with a readable name, timestamp and folder button. To reveal a local result in Explorer, call `dji_export_queue` with `panel="reveal"`, `project_id`, a visible `job` and the exact `output` from `dji_export_status(job=…)` as `expected_output`. Studio selects a single file (`selected_path`) or opens the clip folder (`opened_folder`). If Explorer already shows the result, the tool returns `already_visible` without another click.

**Removing a history record is immediate in Studio.** For one completed job, use `panel="remove_history"` with the same `project_id`, `job` and `expected_output` as for reveal. Review the returned `outputs` and start time. The preview leaves the record in place. To forget that entry, repeat with `confirm=true` and the preview's `expected_revision`. The queue must be idle, the displayed name unique across all records and the local outputs present. The tool checks the remaining records and the file metadata after one click. If the result is uncertain, inspect the history and files before taking further action. There is no bulk removal command.

To cancel an active export, get its job ID and exact `output` from `dji_export_status`. Call `dji_export_queue` with `panel="cancel"`, `project_id`, `job` and `expected_output`. The default opens the removal prompt and presses Cancel. Pass `confirm=true` only to stop the job and discard its partial file. This requires a single active job, a matching source in the open project and a fully readable first row. Completed jobs are excluded. Close the panel after the operation.

For a multi-file job, call `dji_export_status(job=…)` first. Use the returned `output` folder for `expected_output` and the complete ordered list of `outputs` for `expected_outputs`. Preview with `panel="cancel"` before confirming. **Confirmation stops the entire batch.** The connector checks Studio's numbered paths and refuses partial or reordered lists. Inspect `remaining_outputs` for files still present after Studio removes the job. A file can be incomplete. The connector never deletes output files itself.

Call `dji_export_status` with `limit=100` for more history, or with a specific `job` ID. A missing ID returns an empty list. A completed queue entry can remain after a file is moved. Check `local_file_available` or pass `verify=true` with one job ID to read its actual video stream and projection metadata. For a batch, requesting the job by ID lists the expected `outputs`. Availability requires every numbered file. Verification checks each stream and lists issues by clip number. When the job finishes within `wait_seconds`, the submission also checks each duration against its timeline interval. For both single files and batches, verification during submission compares the actual frame rate and dimensions with the values read from the form when available. Later queue checks do not assume the project still matches the render.

## Requirements

- Windows with DJI Studio installed. See the language and version notes below.
- Windows OCR for the interface language. Set DJI360_OCR to es-ES or zh-Hans-CN to override the English preference. Windows profile languages are the fallback.
- [uv](https://docs.astral.sh/uv/getting-started/installation/), [Git](https://git-scm.com/downloads/win) and [ffmpeg](https://www.gyan.dev/ffmpeg/builds/), all available on the command line
- Use `dji_create_project` without a template. For `dji_new_project` and template-based batches, keep a closed template named StudioSeed with a short, non-private clip. Close other tabs before exporting.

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

For long batches, set `tool_timeout_sec = 1200` under `[mcp_servers.dji360]` in the Codex configuration. Start a new Codex session and ask it to call `dji_doctor` and `dji_list_projects`. Check the detected version and project list before writing. To disconnect, run `codex mcp remove dji360`. Other stdio clients can launch the same executable directly.

Check `dji_doctor.window_responsive` when Studio appears frozen. The `memory` field reports available system memory and the main Studio process working set in MiB. A null value means that measurement was unavailable. A running process can have an unresponsive main window. False means Studio failed a bounded message check. A null result means no window was available to check. Wait for the editor and use `dji_read_project` to see which edits persisted before retrying. If Windows accessibility fails mid-command, the connector checks the window again and stops without repeating the command. The connector does not automatically restart the editor.

After updating a checkout, reconnect the MCP server so the client reloads its tool list. In `dji_doctor`, compare `connector.loaded_version` with `connector.installed_version` and check `connector.profile` and `connector.tool_count`. An editable installation can gain new tools between version bumps. Check the count even when the version strings match.

The server runs locally with your account's permissions. Only connect trusted clients. File paths, project metadata, previews and screenshots returned to the client can enter its conversation. Keep private recordings outside the folders you ask it to scan.

## Coverage and limits

Version 0.130.0 exposes 124 tools in the Studio profile and 138 in the extended profile. The [live checklist](docs/CONTROLS.md) records Home selection and rename, native project creation, insertion at cuts, Camera View region handles and keyframe timing, verified timeline operations, camera movement templates, video effects, native filters, custom LUTs, sports dashboards, FIT alignment, local soundtracks, clip volume and fades, native titles, transitions, keyboard profiles, project and global preferences, three perspectives, manual framing controls, seven animation curves, image transforms, stitching, basic corrections, tone curves, HSL, color grading, Beauty, variable speed, composition guides, multiple views, startup recovery, tracking across consecutive shots, multiple tracked intervals and native tracking handles, clip replacement and selected-clip export.

Version 0.130.0 supports [camera movements with titles and sound](docs/CONTROLS.md#camera-movements-with-titles-and-sound), including placement, replacement, timing, individual removal and reset.

Version 0.129.0 supports [framing under a title](docs/CONTROLS.md#framing-under-a-title), including the Video inspector, player gestures outside titles and perspective menus on a timeline with sound. Use `dji_view` with `setting="status"` to inspect the displayed pose between manual keys.

Version 0.128.0 adds [two-axis tracking alignment](docs/CONTROLS.md#two-axis-correction-after-a-subject-change) with one confirmation and [manual keyframe and animation controls](docs/CONTROLS.md#manual-tracking-keys-with-titles-and-sound) on timelines with titles and independent sound. Removing a tracking group now preserves separate manual keys. After the last group, use `dji_animation` to navigate and adjust them.

Version 0.127.0 adds [native tracking passes, subject changes, handles and removal with title and audio layers](docs/CONTROLS.md#starting-and-removing-tracking-with-titles-and-sound). The connector also distinguishes an extra terminal pose from a playable frame.

Version 0.126.0 adds [Smart Tracking with titles and audio](docs/CONTROLS.md#tracking-with-titles-and-audio), calibrated join corrections at 949 × 534 and predicted residual angles for measured drags.

Version 0.125.0 adds [clip mixer previews and volume resets](docs/CONTROLS.md#clip-volume-label-and-mixer-previews), fade switches for short clips, and verified trims and splits with overlapping fades.

Version 0.124.0 adds [filter shortcuts on the timeline](docs/CONTROLS.md#timeline-inspector-shortcuts) and [single-parameter effect resets](docs/CONTROLS.md#restore-one-effect-parameter). Preview filter edits, effect switches and preset replacements before changing a shot.

Version 0.123.0 adds [individual slider clicks and label resets](#individual-sliders-and-resets) for Basic and Beauty. Preview Beauty changes, read the highlighted preset and operate Basic with compact section headers.

Version 0.122.0 adds [native tone curve sampling and point controls](#tone-curves). Inspect the active channel, preview an edit, pick from the paused picture, adjust the endpoints or delete just one point.

Version 0.121.0 adds [the HSL eyedropper and selection settings](#custom-hsl-samples). Sample the paused player, inspect the selection mask and adjust the center, range and softness for a standard color or a custom sample. Reset the selection ranges separately from the grade.

Version 0.120.0 adds [Basic correction status and previews](#check-basic-correction-before-editing). The video inspectors can now verify the selected shot alongside native titles and multiple soundtracks. The Effects library recognizes more abbreviated captions, and the clip menu handles softened borders.

Version 0.119.0 adds [group moves](#move-a-group-of-titles-or-sounds) and [group removal](#remove-a-group-of-titles-or-sounds) for titles and sounds. Select across text, video and audio rows with one rectangle, or reorder shots while titles and soundtracks stay in place.

Version 0.118.0 supports [titles and independent soundtracks together](docs/CONTROLS.md#titles-over-independent-audio). Choose one clip across rows, edit captions, mix and cut sounds, place markers, split or trim video and edit manual OSV keyframes in the same project.

Version 0.117.0 adds [layered titles](docs/CONTROLS.md#add-titles-at-a-frame-or-on-a-specific-layer). Insert at a chosen frame, stack overlapping captions, split one title and select, format or remove individual segments even when the text matches.

Version 0.116.0 expands [native titles](#add-a-native-title). Choose local fonts and favorites, set custom text and stroke colors, position and rotate a title, align it to the canvas or change its timing with timeline handles.

Version 0.115.0 adds [image adjustments](docs/CONTROLS.md#image-inspector-over-overlapping-audio) and [Smart Tracking over overlapping audio](docs/CONTROLS.md#smart-tracking-above-two-overlapping-sounds). Change perspective, track a target, seek to a recorded sample, trim the path or remove it while keeping the mix in place. Check the returned coverage before continuing a partial path.

Version 0.114.0 supports [overlapping local sounds](docs/CONTROLS.md#add-multiple-local-sounds). Preview new layers, select clips across tracks, control speakers, mix volume and fades, edit individual sounds and their markers, and cut or reorder video above the mix.

Version 0.113.0 moves [groups of consecutive shots](#reorder-shots-in-studio) in one drag and keeps independent soundtracks in place. After splitting a WAV, [move or trim each segment](docs/CONTROLS.md#move-and-trim-split-audio) by ID.

Version 0.112.0 adds [confirmed removal of one completed history record](docs/CONTROLS.md#remove-one-history-record) and improves time recognition for exports completed today.

Version 0.111.0 finds personal presets across menu pages, cancels running batches with exact output checks and [reveals completed exports in Explorer](docs/CONTROLS.md#reveal-a-completed-export) from Studio's history.

Version 0.110.0 adds [global folder controls](#draft-storage-and-default-downloads) and uses each project's registered storage location for reads and backups.

Version 0.109.0 adds [subject changes on a continuous shot](docs/CONTROLS.md#change-subjects-without-a-cut) with a preview, a reversible native trim and a new target image.

Version 0.108.0 adds direct [Favorites workflows](docs/CONTROLS.md#use-a-favorite-directly) for three libraries and connects the [three-dot clip menu](docs/CONTROLS.md#applied-effects-menu) to `dji_inspector`.

Version 0.107.0 connects the [export watermark selector](docs/CONTROLS.md#export-watermark-designs) to settings previews, Save as Preset and single-file exports.

Version 0.106.0 adds [seeking by Smart Tracking sample](#seek-to-a-recorded-tracking-sample) through Studio's player and Speed graph. The connector also checks short negative angles with the caption visible when Windows OCR misses a field and rechecks the live frame before releasing a tracking handle.

Version 0.105.0 adds [timeline navigation and resizing](docs/CONTROLS.md#scroll-and-resize-the-timeline). On a paused project at 100% Windows scaling, use `dji_zoom` with `command="fit"` to show the entire sequence. Read `dji_timeline_scroll` to check whether the playhead is visible before a clip edit.

Version 0.104.0 adds [multi-row effect adjustments and reset previews](docs/CONTROLS.md#edit-several-effect-controls), recognizes checkmarks in both libraries and checks the filter caption against the saved resource for BW01, A01 and A02.

Version 0.103.0 adds [Smart Tracking edits on speed curves](#tracking-on-a-speed-curve). The connector reads the native source cursor, checks the selected path and verifies the stored motion after numeric input, dragging and zooming.

Version 0.102.0 opens variable-speed labels directly from the timeline. [Seek in the speed graph](docs/CONTROLS.md#seek-in-a-speed-graph) by source time or point index and read Studio's resulting frame. A selected handle may change the highlighted tile before the saved curve changes.

Version 0.101.0 adds [timeline inspector shortcuts](docs/CONTROLS.md#timeline-inspector-shortcuts) and the [seven speed menu choices](docs/CONTROLS.md#timeline-speed-menu). Both tools retain the previous route by default. Use `via="timeline"` and the selected `clip_id` for direct access from the shot.

Version 0.100.0 adds adjustments between recorded Smart Tracking samples. On constant-speed shots the connector can inspect and edit Smooth and Linear poses with a fixed lens inside one path. See the [live interpolation checks](docs/CONTROLS.md#tracking-at-constant-playback-rates) for numeric entry, player drag, wheel and Zoom results.

Version 0.99.0 supports [Smart Tracking after a constant speed change](#tracking-after-a-speed-change). Inspect the exact source sample, adjust the recorded path, zoom and correct joins using the frames displayed at the new speed. Speed changes check all saved camera samples and report the audio filter state.

Version 0.98.0 adds [native shot reordering](#reorder-shots-in-studio). Use `dji_move_clip` to preview a new cut order and confirm a single drag. The connector checks the original source references, camera keys and every saved interval.

Version 0.97.0 extends [numeric framing](docs/CONTROLS.md#numeric-entry-on-a-tracking-path) to whole tracking paths and separate gap keys. Preview `dji_tracking_join` with `method="input"` to [correct a boundary](docs/CONTROLS.md#reduce-a-jump-between-tracking-paths) in tenths of a degree. Inspect both ends of the adjusted path.

Version 0.96.0 adds [absolute numeric entry](docs/CONTROLS.md#manual-framing-numeric-entry) to `dji_view` with `via="input"`. Enter angles in tenths of a degree and distortion in hundredths. Check `edits` because some fractional targets need two native operations.

Version 0.95.0 adds [fine Zoom adjustments](docs/CONTROLS.md#inspector-zoom-field) through the Video inspector. Use `dji_player_zoom` with `inspector_pixels` to change both lens settings, or `dji_view` with `setting="fov"` to set field of view independently from 20° to 150°.

Version 0.94.0 adds the [native 360° player wheel](docs/CONTROLS.md#native-360-player-wheel). Check the scope before zooming a static view, a single diamond or a recorded tracking path. The connector checks the lens values and protects the neighboring poses and transforms.

Version 0.93.0 reads exact saved shortcuts, verifies assignments across four profiles and adds [custom profile reset](#reset-a-custom-shortcut-profile). Studio screenshots now account for a dialog moving independently of the editor after a display change.

Version 0.92.0 adds [individual keyboard shortcuts](#change-a-custom-shortcut). Inspect 45 fields, test which ones accept focus, and preview or confirm a single custom binding. The connector checks all three tabs after saving or discarding a change.

Version 0.91.0 adds [global cache policies](#global-cache-policies). Preview the stored limits for each mode and confirm changes separately. The connector checks both policies and the saved project after each change.

Version 0.90.0 supports [removing separated shots](docs/CONTROLS.md#removing-separated-shots) with native Studio commands. Preview the surviving clips and the number of Undo steps. The connector checks the saved nodes after each selection and stops on a mismatch.

Version 0.89.0 lets `dji_multiview_angle` apply [side views to movement keys](docs/CONTROLS.md#side-views-on-movement-keys). Select one linked diamond or an adjacent manual key. Between keys, the preview lists the nearest frames and their movement IDs.

Version 0.88.0 supports [player drags on grouped keys](docs/CONTROLS.md#player-drags-on-grouped-keys). Reframe a Camera View diamond, a linked movement key or a separate manual key on the same shot. The tool verifies the saved pose and preserves neighboring keys and soundtrack data.

Version 0.87.0 supports [dashboard placement on all five project ratios](docs/CONTROLS.md#dashboard-coordinates-by-project-ratio). The connector reads the initial positions of the timer, altimeter, power and torque indicators. Changing the project ratio reports any dashboard layouts that Studio recalculated.

Version 0.86.0 supports [whole-image player drags and numeric positioning](docs/CONTROLS.md#positioning-on-all-five-canvases) in 9:16, 1:1, 4:3 and 3:4 as well as 16:9. The player ratio menu also recognizes compact labels on Spanish Windows.

Version 0.85.0 supports native [player drags on mixed timelines](docs/CONTROLS.md#globe-button-and-player-drag) above a soundtrack. Move an MP4, MOV or OSV image, reframe a static OSV or adjust a manual key. Undo and Redo now identify separate changes to the globe switch.

Version 0.84.0 adds two-axis tracking join corrections for the 868 × 488 player. At this size, `dji_tracking_join` compares measured drags with a single inspector adjustment. See the [saved poses and frame measurements](docs/CONTROLS.md#reduce-a-jump-between-tracking-paths) from both player sizes.

Version 0.83.0 returns rendered images from Studio’s native snapshot dialog. Smart Tracking can use a reframed JPEG when the player capture is black and reject a target box if the paused frame, viewer bounds or draft changed.

Version 0.82.0 applies side views to unkeyed Free View clips, identifies nearby manual keys and shows region boundaries in Camera View. Each preview rechecks the selection and paused frame after capturing the pane.

Version 0.81.0 supports the General dashboard on mixed video tracks with an independent soundtrack. It adds placement for Studio's centered timer and recognizes the smaller unit arrows on compact viewers.

Version 0.80.0 supports Log profiles and custom recovery LUTs on MOV, MP4 and OSV clips in the same timeline, including projects with an independent soundtrack.

Version 0.79.0 extends all Image controls to OSVs on mixed video tracks with an optional independent soundtrack. Each setting supports a read-only status check. The project watermark can also be opened from any of the three clip types.

Version 0.78.0 adds Camera View flight switches and selective Flight mode transfers through Paste Properties.

Version 0.77.0 transfers native speed curves through Paste Properties and recognizes the shortened Spanish Custom label in the speed inspector.

Version 0.76.0 added the Speed row and its group checkbox to Paste Properties. The connector previews timeline and audio changes and verifies the saved filters and cut positions.

Version 0.75.1 introduced a short vertical drag in empty timeline space to clear the selection. If Studio seeks during selection, the error includes both frame numbers.

Version 0.75.0 extended Paste Properties to mixed video tracks. The connector checks which groups are active on the source and previews any groups that the paste will enable on the destination.

Version 0.74.0 added the optional Filter row, five group checkboxes and Select All to Paste Properties. Previews distinguish properties that Studio omits from the rows it will copy.

Version 0.73.1 preserved the playhead when selecting a shot with an orange camera movement bar. When pasting just the color wheels to another OSV, the connector checks the original movement and compares both sets of saved grading channels at full precision.

Version 0.73.0 added native Log grading, status for both sets of wheels and separate checks for each Offset. Apply to all now previews the Log settings as well as Primary.

Version 0.72.0 added Basic correction to **Apply to all** and previews all six sections. You can also edit Transform, Basic, HSL, Curves, Primary wheels and Beauty on individual shots with a separate soundtrack.

Version 0.71.0 added native splits and trims with effects and filters, including both new IDs for independent edits on the right. The Filter inspector now supports mixed video tracks over a separate soundtrack.

Version 0.70.0 extends Studio effects to mixed video tracks and an independent soundtrack. It checks full saved nodes for unrelated changes and retries delayed captions after a native download.

Version 0.69.0 adds Camera View region support to native splits and trims. The connector checks the visible key positions and all stored copies. After a cut, move visible keys or handles and preview all hidden keys before a region reset.

Version 0.68.0 added native splits and trims for manually framed OSV shots, including shots with Smart Tracking. Each edit checks the exact stored keys, even outside the visible interval, and reports which keys remain visible. Join correction and manual framing in tracking gaps also handle keys hidden by a cut.

Version 0.67.0 added verified splits and join adjustments in Direction Lock. The connector checks independent copies of inactive perspectives and linked General dashboards. On matching split paths, join correction now preserves the original one-frame camera motion in both perspectives.

Version 0.66.0 added manual keys, player drags, timing, navigation and animation in Direction Lock tracking gaps. The animation tool scrolls short inspectors and checks the highlighted curve. A tracking reset preview now lists every manual key that the reset will clear.

Version 0.65.0 added native Smart Tracking in Direction Lock, including box preview, path adjustment, both range handles and single-group removal. Partial passes can report the remaining untracked interval. A black player preview now points to Studio's snapshot tool. If Studio snaps a handle to another frame, the connector reports the verified frame and the requested one.

Version 0.64.0 added Direction Lock framing and keyframe editing. The inspector, player drag, timeline diamonds, navigation, curve selection, Apply to all and resets were checked in Studio. The connector also reveals the animation grid in shorter inspectors and checks the active curve before editing.

Version 0.63.0 introduced reading and editing of static Free View shots without adding keys. Five inspector fields, two magnifiers, all four lens presets, player drag and the static reset were checked in Studio. The reader now includes the angle and lens offsets Studio stores separately from the base pose.

Version 0.62.0 added Perspective and Dashboard to Paste Properties and opened the Dashboard inspector when the playhead obscures its timeline label. The connector checks the destination's framing channels and indicator layout, and reports existing panels that Studio would leave unchanged.

Version 0.61.0 added custom .cube and .3dl tables in Color Recovery. Both import routes, application, switching tables, re-enabling a disabled LUT and removing an unused table were checked in Studio.

Version 0.60.0 covered 37 native camera and Log mode combinations, including the scrollable Action, Pocket and Mavic lists. It distinguishes None from Auto detection in the live menu, reads and expands Log style controls and keeps Basic adjustments accessible below them.

Version 0.59.0 added project watermarks with six placements, 27 built-in designs and native history checks.

Version 0.58.0 added native Log color recovery, individual paste choices for all thirteen Basic adjustments and scrolling support for clipped rows in the Basic inspector.

Version 0.57.0 added a Paste Properties preview, three Image groups and fifteen individual Beauty choices. Image and Beauty controls now work in shorter inspectors.

Version 0.56.0 added inspector status, navigation to hidden tabs, the Dashboard section and the perspective dropdown in the timeline.

Version 0.55.0 extended `dji_view` to individual camera movement keys, including lens presets, zoom and numeric adjustments. Use `dji_movement_range` to retime a template with its orange handles.

Version 0.54.0 introduced the Manual Framing reset arrow for Free View shots with camera movements. The preview lists every affected movement and manual key before confirmation.

Version 0.53.0 introduced Previous and Next navigation through movement keys, previewed removal of a single movement and separate reporting for template resources in Studio's history.

Version 0.52.0 introduced multiple camera movements on one clip, explicit replacement and a comparison of framing at each new join. It also handles a slow OSV import, selection after a busy load, clipped timeline labels and the shifted Spanish perspective menu.

Version 0.51.0 introduced the camera movement library's Add button at the paused playhead. Supply `expected_frame` when applying a template to a shot. The server verifies the saved start, duration and every intermediate keyframe.

Version 0.50.0 introduced native favorites for effects, camera movements and transitions. The camera movement tool can now play a sample and return a still. Movement and effect previews check the original paused frame after leaving the sample player.

Version 0.49.0 introduced the shared activity list, verified registration removal, automatic scrolling and direct switching between FIT sources. The connector checks the exact registered path and verifies activity changes even when both sources expose the same metrics. The layout tool also supports the bottom-right speed gauge and three distance units.

Version 0.48.0 introduced dashboard placement, unit switching, individual close buttons and verification of layout changes during undo, redo and reset.

Version 0.47.0 introduced noise priority and watermark placement to Save as Preset. It reads active options, checks the visible summary before saving and prevents applying a watermarked preset to export modes that omit the logo.

Version 0.46.0 introduced personal export presets. List them, preview a new preset, save it through Studio and use its reference for a preview or a render. Studio remains responsible for writing the preset catalog.

Version 0.45.0 introduced the native export folder picker, checks the expected destination and matches new jobs to their full output paths. Both export tools now support eight official presets. A preview reopens the form to check restoration, and completed jobs verify the color depth read from Studio.

Version 0.44.0 introduced side-view previews and framing edits from all four native angles. It also previews and verifies a correction for small jumps between adjoining Smart Tracking groups on continuous footage.

Version 0.43.0 introduced verified Smart Tracking splits, pose comparisons across tracked shots, target box previews with Cancel and the speed multiplier checkbox. A live test changed the tracked subject after a cut and checked every surviving sample.

Version 0.42.0 introduced selection across video and audio tracks and selected-clip export with gaps. Studio previews and renders each consecutive group separately. The connector keeps the job IDs if a later submission cannot be confirmed.

Version 0.41.0 introduced readback of the installed numeric settings of recognized effects. Live checks cover eight more presets, including three simultaneous parameters on Videotape and a 1.00 to 10.00 speed control on Rolling film 01. The connector also checks window responsiveness and reports saved parameter values after interrupted adjustments.

Version 0.40.0 introduced native transition previews, Favorites, Retry and independent downloads. It also exposes the duration slider and both step buttons, checks that short transitions stay selectable and recognizes wide outlines over clip headers.

Version 0.39.0 introduced independent filter downloads and custom LUT previews, renaming and removal. The connector checks active local Nova drafts for references before deletion and backs up the imported table. Filter previews can recover when Studio leaves the preview visible after deselection.

Version 0.38.0 introduced native filter and effect previews, separate video effect downloads and inspection of effect Favorites. The timeline player now distinguishes library samples from the edit. The filter library recovers from categories that Studio highlights outside the visible grid.

Version 0.37.0 introduced Effects inspector readback and controls for Mosaic and B&W Film. A live scan matched all 81 entries across four effect categories, including B&W and B&W Film. The connector also handles stacked effect and dashboard badges on one shot.

Version 0.36.0 introduced a guarded reset for all Camera View regions on one shot and preserves the playhead when selecting shots with blue region bars.

Version 0.35.0 introduced timed key moves, player reframing and navigation in tracking gaps. Animation previews report whether a curve changes one key, an entire recorded path or the full video track.

Version 0.34.0 introduced manual framing keys between Smart Tracking ranges and a preview of the full tracking reset. Applying the reset requires confirmation of the reviewed shot and paths.

Version 0.33.0 introduced native Smart Tracking adjustments in the inspector and player. It reads the saved pose and join deltas, preserves the recorded motion and checks the neighboring paths after each edit.

Version 0.32.0 introduced Home card inspection, draft folder selection, single-project recycling and recovery, and navigation to the USB connection guide. It also checks the recovery period and lists projects in Recently Deleted.

Version 0.31.0 introduced native marker dragging and both context menu commands on the timeline ruler, video and independent audio clips. Preview the affected markers before clearing a clip or the ruler.

Version 0.30.0 introduced targeted video edits, video and audio clip markers, Free View keys, Camera View regions and Smart Tracking on mixed timelines with independent music. It also reads native cache menus and can preview or run Studio's compatibility check in Spanish.

Version 0.29.0 introduced frame-based soundtrack movement, trimming and splitting. Select and mix individual audio segments by ID. The live checks include exported sound timing and per-segment gain.

Version 0.28.0 introduced consecutive selection, group export and removal, independent video and soundtrack speakers, soundtrack selection and removal, and the Audio inspector for mixing embedded sound with music. Group removal and soundtrack removal default to previews.

Version 0.27.0 added native batch export, selected shots on mixed tracks, combined format previews, custom bitrate, progress readings and guarded cancellation of a single active file. Stream checks cover dimensions, frame rate and duration when the submission finishes within its wait period. Constant speed now supports Studio's slider and checks its 64× upper limit.

Version 0.26.0 added mixed MOV, OSV and MP4 support for selection, retiming, source lookup, removal, track mute and six inspector sections. The timeline zoom uses the slider and magnifier buttons to keep the playhead still. The speed graph supports direct zoom, scrolling to a source time and edits while magnified.

Live tests used DJI Studio 1.2.46.36626 in Spanish at 100% Windows scaling. They covered eight library tabs, five inspector sections, global and project settings, exposure, a correction toggle, OSV import through the Windows picker, dragging an MP4 tile onto a timeline, Smart Tracking, constant speed, the Jump curve and native exports.

A nine-second native panorama exported through the MCP contained 540 frames at 3840 × 1920 and 60 fps, HEVC 10-bit color and equirectangular metadata. The same timeline yielded a single 270-frame 1080p file or two individually selected shots of 90 and 180 frames.

A 2× Studio render of six seconds produced 90 frames at 30 fps. Frame 45 matched source frame 90. The Jump preset on the same OSV saved five points, survived closing and reopening the project and rendered 208 frames. The source slowed at both ends and accelerated in the middle.

Generic controls reach more of the interface than the named tools. Opening a panel does not verify every setting or asset in it. Preset captions and available controls vary with language, layout, clip and version. English and Chinese coverage is partial. Downloads, sign-in, external dialogs and every combination of controls have not been tested. Generic gestures can change real projects and settings without automatic backups. Use a copy and keep the pointer away from Studio during automation.

### Optional extended profile

Add `--extended` to the launch command for the previous timeline writer, automatic multi-shot planning, FFmpeg and OpenCV tools. See [the extended profile](docs/EXTENDED.md) for the full workflow and limitations. The default connector never substitutes FFmpeg for a failed Studio export.

### Restoring a backup

Close the project in DJI Studio, then replace the whole folder `%LOCALAPPDATA%\DJI Studio\project\<project id>\nova\draft.proj` with the `draft.proj` folder from the backup.

## Testing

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
