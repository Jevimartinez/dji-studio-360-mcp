# DJI Studio control coverage

Live checks on Windows, DJI Studio 1.2.46.36626, Spanish UI, 100% display scaling. This is a working inventory. A visible button or a delivered click alone does not count as a verified edit. Use a disposable project and let Studio finish saving between changes.

## Timeline player

Test fixture: two adjacent Free View shots of the same OSV, 3 and 6 seconds at 30 fps. Use one editor tab with the timeline visible. The following commands were run through the stdio MCP server in order.

| dji_player command | Input | Observed result |
|---|---|---|
| status | — | Paused, end frame 270 |
| start | — | Frame 0 |
| next_cut | — | Frame 90 |
| end | — | Frame 270, the exclusive end |
| step | frame −1 | Frame 269 |
| previous_cut | — | Frame 90 |
| seek | seconds 1.8 | Frame 54 |
| step | frame 10 | Frame 64 |
| play | — | Pause bars appeared and position advanced |
| pause | — | Play triangle returned and timeline stopped |
| seek | frame 45 | Frame 45 |

Navigation reads all saved clip edges including audio. Pause before seeking. For very long edits, a slider pixel may span many frames. The server limits fine corrections to 48 steps and reports a mismatch instead of accepting an approximate result. Start, end and cut commands use the native player slider. The adjacent transport icons were separately observed to jump to the beginning and end on this fixture.

### Native 360° player wheel

The connector sends a single wheel event at the center of the Studio player overlay after verifying the selected OSV, visible canvas, frame and overlay ownership. On the tested Windows build one positive notch subtracts 130/24 degrees of field of view and 1/24 of distortion. The wheel clamps the two values independently to 20–150° and 0–1. A direct wheel check reached 145° before the end of the range. Separate tests of the manual FOV field reached both 20° and 150°.

| Native target | Test | Saved result |
|---|---|---|
| Static Free View | One notch at frame zero | 60° to 54.58°, distortion 1 to 0.958 |
| Static Direction Lock | Two negative notches | 60° to 70.83°, distortion remained 1 |
| Manual key | Nine positive notches | 58° to 20°, distortion 0.35 to 0 |
| Manual key at frame 90 | One negative notch before a movement at frame 91 | 58° to 63.42°, adjacent movement unchanged |
| Linked movement | First and last keys in separate runs | 80° to 150° and 67.08° to 61.67° |
| Camera View on a 9:16 canvas | Middle of three diamonds, frame 315 | 73.71° to 79.13°, both neighboring keys intact |
| Two Smart Tracking paths | Two positive notches at frame 30, then one negative at the shared boundary at frame 120 after Undo | The first run changed all 120 samples on the first path. The second changed all 120 samples on the second path. |

The client trimmed the first tracking interval to 90 active samples. A wheel step at frame 60 changed all 120 stored samples, including the 30 outside the handles. The read operation exposes both counts as `active_samples` and `hidden_samples`. A separate test added a manual diamond at frame 100 in that gap. One negative notch changed that diamond to 65.42° without shifting either path.

A test with the globe set to translate still changed the lens. Horizontal and vertical image scales remained at 100%. Studio can persist the visible globe choice with the edit and record it separately in history. Changing FOV can also add a clip-owned `clip.fovChanged` entry. The connector checks the identity of existing metadata, all other entries, raw angles, time, easing, image transforms, other clips and audio. The tests compared saved nodes after Undo.

The first check for a negative wheel event missed a delayed save. A repeat with polling observed a delay of about nine seconds. The MCP waits up to 25 seconds without replaying the input. Wrong frames and group IDs were refused before sending a wheel event.

To repeat a single check at 100% Windows scaling, open a disposable EffectBench, EditBench, MotionBench or NativeCreateBench project. Select one paused OSV, with the playhead on a key, in a tracking interval or on a static view. Use `python tests/live_player_zoom.py --scratch-project ID --notches 1` from the installed connector environment. The test applies a relative change and uses Undo only after verifying the save.

### Return from source preview

Importing another OSV opened the source player. Clicking the inactive playhead on the ruler returned to the 765-frame timeline at the end. With the playhead at the start, the MCP command `dji_player(command="timeline")` returned frame zero after clicking a source tile. A second call returned the same state. The connector checks which Studio render window is visible before allowing timeline navigation.

### Return from an effect preview

Clicking Snow 01 temporarily switched the eight-second player to a three-second sample. Both used the same render window. The disabled timeline playhead remained at frame 60 while the sample played to frame 90. A fresh MCP connection refused a seek in the sample. Calling `dji_player(command="timeline")` clicked the inactive playhead and waited for it to be enabled again. Studio returned to frame 60 with the original 240-frame timeline. Playback, pause and another timeline command then preserved the saved project.

### Player settings

Call `dji_display` on a paused timeline without optional arguments to read both menu selections. Each read opens the menus and checks the selection marks. Supply one of `quality` and `ratio` to change it.

In a compact layout the Windows OCR engine read 16:9 as `10` or `189` at some magnifications. The tool rejects these readings. A tight crop at 2.75× yielded all five labels in order, including `16-9` and `916`. The connector accepted a change to 9:16 only after checking the row spacing, the single check mark and the saved ratio.

The preview quality sequence was HD to SD, UHD and back to HD. The project summary stayed unchanged. Studio's menu describes this as a preview setting. Export resolution is selected separately.

The project ratio sequence was 16:9, 9:16, 1:1, 4:3, 3:4 and back to 16:9. The final change required a fresh connection after a Windows accessibility error. Each confirmed change matched the saved canvas and the checked menu entry. The connector backs up the project before changing its aspect.

### Single view and multiple views

`dji_multiview` reads the layout while paused. At frame zero the live test switched between single view and four additional 244 by 137 previews. Repeating the enabled state left the layout unchanged. The MCP screenshot contained the main image and four distinct viewing angles. The playhead and project summary stayed unchanged.

Studio reuses the same accessibility ID for all five overlays. Switch back to single view before operating controls that rely on the player bounds, including the inspector and drag tools.

### Choose an auxiliary angle

The four side overlays share an accessibility ID. The connector pairs each visible rendering window with the corresponding overlay by process, bounds and order. The preview captures only the requested side image. In Free View, confirming uses one short drag inside that overlay. A simple click sometimes had no effect. Studio took more than two seconds to save some edits.

| Pane from top | Saved yaw | Pitch and roll | FOV | Distortion |
|---|---:|---:|---:|---:|
| 1 | 0° | 0° | 60° | 0.6 |
| 2 | 180° | 0° | 60° | 0.6 |
| 3 | −90° | 0° | 60° | 0.6 |
| 4 | +90° | 0° | 60° | 0.6 |

The stdio client tested every pane at frame 120 of the two-range tracking fixture. Each preview returned one native thumbnail and left the project intact. The verifier checked the requested angle, the uniform shift of the second group's 120 samples and the untouched first group. Returning to single view and using Undo restored all 240 samples each time. Run `python tests/live_tracking.py --edit-scratch-project ID --angles` on the disposable TrackCutBench fixture to repeat the checks.

A separate test added a manual key at frame 60 of an untracked shot and chose pane 3. Studio saved yaw −90° and distortion 0.6 while preserving its time and easing. A second request with a fresh preview returned `unchanged`. Undo restored the previous key, then a second Undo removed the temporary key and restored the starting project.

At frame 90 of an eight-second OSV, pane 3 saved the same −90° yaw and 0.6 distortion in Free View even when Studio returned a black thumbnail. The preview now flags a completely black capture. During layout changes the connector waits for all four panes to appear or disappear at the same paused frame, without sending a second click.

In Direction Lock, pane 3 left the saved pose unchanged on a single manual key, a manual key outside a tracking interval and a tracked sample after a split. The connector returns the saved pose and a read-only preview in this mode. It omits the target and confirmation token. Use the single-view inspector for edits.

### Side view previews between keys

With manual keys on frames 30 and 150, separate native drags on panes 4 and 2 at frame 90 left both keys intact and created no additional key. The MCP preview at frame 90 reported neighbors 30 and 150 and refused confirmation. Two Undo operations after returning to single view removed the test keys and recovered the original shot.

### Side views on a shot without keys

At frame 90 of an eight-second Free View OSV the four side panes were 188 × 106 pixels each. The preview reported `whole_shot` with timeline interval [0, 8). Selecting panes 1 through 4 in order saved the angles in the table above. Studio changed the active view offset and recorded a zero-based `clip.multiAngleIndex` on the shot. It did not create any keys. The connector compared the original view parameters, inactive channels, General dashboard and remaining project nodes at native precision. The returned thumbnails were black in this session. These checks verify saved poses and metadata, not visible image content.

An invalid revision was rejected and reapplying pane 1 with a fresh preview returned `unchanged`. Four Undo operations in single view restored the original nodes in reverse order. On the same shot in Direction Lock an exploratory drag left the saved framing unchanged. The MCP preview omitted its confirmation token and refused to apply the angle.

Run `python tests/live_angles.py --edit-scratch-project ID --panes 4` on a disposable EffectBench project with a single unkeyed eight-second Free View OSV at 30 fps. This live test verified the fourth pane through the stdio client, flagged its black thumbnail and restored the original nodes and playhead. Omit `--panes` to run the four angles in sequence.

### Side views on movement keys

The second Free View shot had a manual diamond at timeline frame 90 and a Push In movement with keys at 91 and 211. The final key's source time preceded the stored end by one microsecond. Both mapped to frame 211.

| Pane | Frame | Scope | Saved yaw |
|---|---|---|---|
| 1 | 91 | First movement key | 0° |
| 2 | 211 | Last movement key | 180° |
| 3 | 91 | First movement key | −90° |
| 4 | 90 | Separate manual key | +90° |

Each stdio request saved level pitch and roll, 60° FOV, 0.6 distortion and the corresponding zero-based pane index. No neighboring pose, timing, easing or movement reference changed. Repeating each selection after a fresh preview returned `unchanged`. Undo in single view restored the complete draft after each test.

At frame 135, the preview identified frames 91 and 211 and the owning movement for both. It refused confirmation. The client also tested a missing movement ID and a revision from a different pane at 91. Both requests left the project intact.

To repeat the gap and pane 3 checks, run `python tests/live_angles.py --edit-scratch-project ID --movement --panes 3`. Use a disposable EditBench project with two OSVs at 30 fps, a cut at three seconds and a six-second second shot matching the keys above. Start paused in single view with no selection. Omit `--panes` to test all four choices.

### Camera View side panes

Native pane 3 drags on the same paused shot left Camera View unchanged both without a region and on a region key. In the MCP, the four side panes support inspection. The tool rechecks the frame, layout, selection and saved state after capture and rejects confirmation.

On a region spanning frames [0, 180) with one key at 90, the MCP reported the region and its single visible frame at both 89 and 90. Only frame 90 returned the saved pose. Frame 180 returned no region. Undo removed the temporary region. A second preview at 90 then returned no region and no pose. Undoing the perspective switch restored the original nodes.

### Full-screen player

`dji_fullscreen` has its own transport in the native overlay. Live checks entered from the paused first frame, rejected an attempt to control the hidden editor, sought to frames 90, 135 and 0, then started playback. Studio reported frame 22 while playing and frame 47 after pausing. Seeking back to 0 and exiting restored the paused timeline. Escape is sent to Studio's window only.

The short full-screen slider may not reach every frame in a long project. Exit and use `dji_player` when needed. The player panel height sometimes changed by a pixel after returning to the editor. Read the current bounds again before targeting the player.

### Native frame capture

`dji_snapshot` opens the image button next to full screen. Use an expected timeline frame in single view. The preview operation cancels after checking the selected type and displayed resolution. With the 16:9 fixture, seven individual preview calls returned these dimensions.

| Still type | Setting | Width × height |
|---|---|---|
| Reframed | 720P | 1280 × 720 |
| Reframed | 1080P | 1920 × 1080 |
| Reframed | 2.7K | 2688 × 1512 |
| Reframed | 4K | 3840 × 2160 |
| Panorama | 1440x720 | 1440 × 720 |
| Panorama | 3840x1920 | 3840 × 1920 |
| Panorama | 7776x3888 | 7776 × 3888 |

Studio also saved all seven sizes as JPEGs via the Windows folder picker. Each file was decoded and its dimensions checked. One initial 1080P confirmation left the dialog open without saving. The server reported the failure. After checking the destination and canceling, a fresh run succeeded. Confirmation is sent once to avoid duplicate exports.

At frame 90, capturing the 868 × 488 player window returned all black. The native snapshot dialog produced a nonblack 1920 × 1080 JPEG at the same paused frame. With `include_image=true` the stdio client received the full-size reframed preview and a 2048 × 1024 copy of a second 3840 × 1920 panorama. The tool checked the files on disk and the unchanged draft. A final settings-only call confirmed 1080P and returned one text block.

### Composition guides

Read `dji_guides` with just a project ID while paused. The master switch controls visibility. A disabled subitem can still have a saved check mark. Enable the master before changing individual guides.

The live check read all four retained check marks while the master was off. With the master enabled, it switched grid, center, cross and diagonals off, then on, then off again individually. Each invocation checked all five marks and compared the saved project summary. The final read showed every switch off.

### Globe button and player drag

Use `dji_player_drag` with the selected clip ID and expected timeline frame. Omit both distances to set the mode and get the displayed frame size. Positive X moves right, positive Y moves down. This is measured in player pixels.

| Mode | Button | Drag of (80, 40) at frame 0 |
|---|---|---|
| translate | Red | On a 1234 by 694 preview, stored translation X 0.129683 and Y 0.115274. This moved the image as a whole, exposing black edges. |
| reframe | White | On the existing Free View key, yaw changed from 59 to 77.29 and pitch from -37 to -25.67. Other framing fields stayed unchanged. |

Translation works with an existing transform on any of the five Studio canvas ratios. To reframe, use a normal-speed OSV in Free View or Direction Lock. With no keys or groups the edit applies to the whole shot. Otherwise pause exactly on the target manual key or follow the Smart Tracking instructions below. Camera response depends on the lens and current view.

The mixed test had a MOV, an OSV and an MP4 on the same row, with a five-second independent WAV starting at frame 165. At 30 fps the OSV began on frame 120. Each test selected only the video clip and paused inside it. The player measured 868 × 488 pixels.

| Native drag | Timeline frame | Pixels right, down | Saved result |
|---|---:|---|---|
| MOV translation | 60 | 137, 31 | X +0.315830, Y +0.127049 |
| Free View without keys | 165 | 36, −18 | Yaw +12.73°, pitch −7.11° |
| Free View first key | 165 | −40, 20 | Yaw −14.32°, pitch +8.01°. The key at frame 210 stayed unchanged. |
| Direction Lock without keys | 165 | −45, 22 | Yaw −15.91°, pitch +8.91° |
| Direction Lock key | 165 | 36, −18 | Yaw +12.72°, pitch −7.11° |
| Free View translation | 165 | −45, 25 | X −0.103740, Y +0.102459 |
| Camera View translation | 165 | 173, 35 | X +0.398822, Y +0.143443 |
| MP4 translation | 1110 | −137, −31 | X −0.315830, Y −0.127049 |

Flat clips have no globe switch. They accept translation directly and reject a reframe request. The logical canvas width in this player is 488 × 16/9, slightly smaller than the rounded window width. Using 868 directly for a long horizontal drag would incorrectly reject the saved position. The connector checks the saved transform against the canvas and compares all other draft nodes, including the soundtrack. For manual framing, it allows changes only to yaw and pitch in the active pose and the requested globe setting.

Studio can save a globe switch before the drag or together with it. On a vertical Camera View shot it saved the switch before the gesture. The connector backs up the OSV project before switching and accepts an early save only when it clicked the toggle, the requested mode matches and every other saved node is unchanged. The switch can have its own history entry. On a mixed timeline with a WAV soundtrack, Undo restored the image translation while retaining the Translate switch. A later Undo changed only the globe. Redo restored Reframe, then separate Undo steps restored Translate and Reframe. In each mode-only step, `dji_timeline` reported `history_change="player_drag_mode"`, `previous_mode`, `mode` and `track_changed=false`. The connector compares all saved nodes by ID and requires the only difference to be `DraftSettings.panorama_gesture_mode`.

### Player drags on grouped keys

The stdio client tested a Camera View OSV between a MOV and an MP4. It added three region keys at timeline frames 165, 195 and 225, then tested the first, middle and last separately. At frame 195 a drag 36 pixels right and 18 up changed yaw from 70.31° to 83.04° and pitch from −33.08° to −40.20°. The check compared the other keys, exact times, interpolation, lens, roll, inactive views and neighboring clips. Missing and incorrect group IDs and frame 196 were rejected before the gesture. Undo restored all saved nodes after each edit.

The same middle key accepted a drag 44 pixels left and 27 down over an independent WAV. The full audio track remained unchanged. To repeat the middle-key test, use `python tests/live_mixed.py --edit-scratch-project ID --region-drag` on a clean Camera View InsertBench fixture. Start with the globe set to Reframe.

On the second OSV of a two-shot test, the Free View movement started at timeline frame 91 and ended at 211. At 91 the first pose changed from yaw 59° and pitch 0° to 67.06° and −5.02°. At 211 the final pose changed to 50.43° and 6.26°. Each edit kept the other endpoint, the manual key at 90 and every movement reference intact. A request at frame 135 was rejected. Undo recovered all saved nodes after each gesture.

On the same shot the manual diamond at 90 and the linked movement at 91 were only one frame apart. A 22 by −16 pixel drag at 90 set yaw to 64.02° and pitch to −41.38°. The exact movement node stayed unchanged. Supplying the movement ID at 90 and omitting it at 91 both failed without edits. Undo restored the complete draft.

### Positioning on all five canvases

The live `tests/live_mixed.py --edit-scratch-project ID --canvases` check uses the disposable InsertBench timeline. It changes the canvas through Studio's player menu, moves the MOV 78 player pixels right and 115 up, compares the saved transform with the gesture, then undoes the move. Every Undo must restore all saved nodes, including a separate soundtrack if present. It also checks absolute X and Y entries on the vertical OSV and restores the original ratio, selection and frame.

| Ratio | Render window | Saved change in X | Saved change in Y |
|---|---:|---:|---:|
| 3:4 | 366 × 488 | +0.426230 | −0.471311 |
| 4:3 | 651 × 488 | +0.239754 | −0.471311 |
| 1:1 | 488 × 488 | +0.319672 | −0.471311 |
| 16:9 | 868 × 488 | +0.179816 | −0.471311 |
| 9:16 | 275 × 488 | +0.568306 | −0.471311 |

The visible render window rounds its edges to whole pixels. Studio uses a logical width of 274.5 pixels at 9:16 in this layout. `dji_player_drag` fits the exact ratio to the available player area and checks both dimensions before translating. Its `translation_delta` is relative to the prior position, with positive Y pointing down.

A separate 9:16 test used the Camera View OSV at frame 165. Moving the entire image 37 player pixels right and 61 up predicted a shift of (+145.574, −240.000) in a 1080 × 1920 native JPEG. Against the restored frame, 992 features tracked in both directions with less than one pixel of round-trip error gave a median shift of (+145.574, −240.000). The image had black borders at the left and bottom. Undo restored the transform, then the globe setting.

The first capture after switching to 9:16 differed slightly from the restored image even though the playhead and saved nodes matched. After seeking forward one frame and back, two more snapshots matched the restored grayscale pixels exactly. For precise comparisons, check a second capture after seeking. This test does not establish a cause for the initial difference.

## Timeline editing

Use the same two-shot fixture at frame 30. Each action goes through the toolbar. Compare the saved clip boundaries in frames and undo each trim before trying another.

| dji_timeline command | Saved result |
|---|---|
| add_keyframe | Selected Free View clip gained a key at +1 second |
| remove_keyframe | Only its original key at time zero remained |
| add_marker | With the clip selected, source second 14 mapped to timeline second 1. Without selection, a separate test stored timeline second 1.5 directly. |
| remove_marker | Removed the corresponding marker in both cases |
| split | Ranges [0,30], [30,90], [90,270] |
| undo | Original [0,90], [90,270] restored after split |
| redo | Split ranges restored |
| trim_right | Ranges [0,30], [30,210] |
| trim_left | Ranges [0,60], [60,240] |

Without a clip ID, cuts and view keys require a single populated video track. A clip marker can be stored in source time even when the displayed position is in project time. Avoid placing overlapping clip and timeline markers. Studio can retain keys outside a trimmed source range. Their reported clip-relative times can be negative.

### Cuts with native effects and style filters

At 30 fps the eight-second OSV had a General dashboard, the A01 filter at 40% and Film frame 03 at 0.60. The preview at frame 120 reported both linked IDs. The split retained those IDs on the left and created two new ones on the right, with both assets shared. Editing the right filter to 60% and the right effect to 0.40 kept the original values on the left. The checks compare raw filter nodes including unrounded strength, layer, enabled state, effect parameters and asset references.

With the main track magnet on, trimming the left edge at frame 90 kept source seconds [19, 24). Trimming the right edge at frame 150 on the original shot kept [16, 21). Both produced 150 timeline frames and retained the entire filter, effect and dashboard nodes. The second trim used automatic targeting without a clip ID.

The GPU window capture was black. Studio exported the same three frames as 1920 × 1080 JPEGs on both timelines. The largest mean absolute difference among the RGB channels was 0.19, 0.18 and 0.53 levels out of 255 at frames 119, 120 and 121. Comparing with the other two frames gave at least 6.98 levels. Each frame matched its own time most closely. This is a timing check on one effect. The images differed, particularly near the edges at frame 121. Inspect time-dependent effects across a cut even when the saved settings match.

### Cutting a manually framed OSV

An eight-second, 30 fps shot had a General dashboard and two Free View keys at frames 60 and 180, with yaw 0° and 9°. Splitting at 120 produced independent copies of both keys in both shots. The second shot reported relative times −2 and +2 seconds. Splitting at 180 put the second key exactly at the start of the right shot. The left shot still stored it at its exclusive end.

With the main track magnet on, trimming the left edge at 91 moved the second key to timeline frame 89. The first key remained stored at −1.033 seconds relative to the new in-point. A separate right trim at 119 left frame 60 visible and kept the later key outside the range. Both source timestamps and easing values matched the original keys. Undo restored the saved draft.

Switching to Direction Lock left the two Free View keys inactive. The test added two Direction Lock keys at 60 and 180 with yaw 0° and −6°. A split at 105 copied both perspectives and the General dashboard independently. A left trim at 60 included the key at the new start, while a right trim at 180 excluded the key at that end. Studio retained both keys in the saved channel after either trim.

### Cuts combining manual keys and Smart Tracking

Studio saved a partial Direction Lock path at [150, 158) and a separate manual key at frame 90. Splitting at 154 kept the manual key visible on the left and hidden on the right. Each side retained the eight original samples, with four visible. The test compared all seven frame-to-frame changes in the saved poses across the split.

The original yaw step was +0.320315°. A right-side edit raised it to +3.365914°. Applying the join preview's −3° inspector adjustment brought it to +0.365914°, leaving 0.045599° of alignment error. Pitch stepped by −0.074360° throughout. Every other step, both manual key copies, the inactive perspectives and the General dashboard remained unchanged. Undo restored the exact draft after each edit.

With the main track magnet on, a left trim at 154 moved the visible tracking samples to [0, 4) and hid the manual key. A separate right trim at 154 kept [150, 154) visible and retained frame 90. Both previews matched the saved ranges. The native samples, manual key, view channels and dashboard data matched the original in both tests.

A further left trim at 160 hid all eight tracking samples and the manual key. The preview reported a null retained range and one hidden key. Adding a key at frame 30 of the shortened timeline preserved every hidden sample and the original key, now at −2.333 seconds. Both Undo steps restored the preceding drafts.

### Cutting video over music

With a five-second WAV at [90, 240), a client selected the audio first and requested a preview of a video split at frame 105. The selection and saved timeline stayed unchanged. Applying the split created two MP4 segments at [0, 105) and [105, 135) and kept the MOV at [135, 255). With the magnet on, trimming the MP4 at 120 shifted the MOV to [120, 240). Without the magnet, a left trim of the MOV at 150 left a 15-frame gap. The saved audio track matched the original in each case.

The 1080p export had 255 frames at 30 fps. At 64 × 36 grayscale, only frames 135–149 had mean brightness below 10 out of 255. The neighboring frames averaged 76 and 95. The decoded 48 kHz mono signal correlated above 0.99999 with the WAV during the gap (4.52–4.98 s) and after it (5.02–7.98 s). The client undid each edit and restored the magnet.

A second project used MOV, OSV and MP4 clips and a local WAV at [224, 374). The connector split the OSV at 300, trimmed its left side at 240 and trimmed its right side at 300 in separate trials with the magnet enabled. The final MP4 moved to [952, 1042) for the left trim and [300, 390) for the right trim. The WAV stayed at [224, 374) throughout. The split preserved the original OSV source end even though its duration extended slightly past the last full frame.

### Video, timeline and music markers

The MCP client previewed and added three markers where an OSV overlapped an independent WAV. The OSV started at 120 and the WAV at 224, at 30 fps. Studio saved frame 270 as source second 5 on the OSV, frame 315 as timeline second 10.5 and frame 350 as source second 4.2 on the WAV. The client removed the video marker, then the audio marker, then the timeline marker. Each edit checked the surviving marker IDs, names, times and owners and compared both tracks. The final project summary matched the original.

To repeat, use the three-shot InsertBench fixture with an independent WAV at [224, 374), no markers and both tracks fully visible. Run `python tests/live_mixed.py --edit-scratch-project ID --markers` on this disposable project.

### Markers on overlapping audio rows

The MCP added one marker to the bottom sound at frame 405 and one to the middle sound at 345. It moved the bottom marker to 444 with the middle marker unchanged. With the playhead at 840, the client opened each flag's context menu and removed it by ID. The saved project summary matched the state before adding the flags. Studio retained an empty Marks node on each affected audio clip. The tool checks the flag positions on the physical row of the owner, so another row's flags do not enter the count.

### Marker context menus

Right-clicking a blue flag on the ruler opened a two-row menu. The lower row cleared all timeline markers. On either picture or audio, the lower row referred to the current clip. The connector matches each flag to the saved order and position on its own row, checks the popup location and reads both captions. Confirmation requires the exact marker IDs from the preview.

With the playhead parked at 900, the client cleared the two OSV markers at 270 and 480. The general markers at 315 and 630 and the WAV marker at 350 survived. The client removed just the WAV marker, then cleared both timeline markers. A fresh read matched the original project and the playhead stayed at 900.

The second pass removed the general flag at 315, then just the second video flag at 480. Clearing the WAV markers at 250 and 350 preserved the first video flag at 270. Removing it restored the baseline. Both menu commands were verified on each of the three rows in Spanish Studio at 100% Windows scaling.

### Dragging a marker

At zoom 33 and 30 fps the client dragged a timeline flag from 450 to 315 and back, the OSV flag from 270 to 390 and back and the WAV flag from 350 to 290 and back. The tool checked the saved marker ID and owner, the new frame, the corresponding change in source time for clip markers, the other flags and both tracks. It used the playhead for snapping and restored the disabled snapping switch. Each return reproduced the original summary.

A second OSV flag at 360 tested crossing a neighbor. Moving the first flag from 270 to 405 reordered the saved list. The flag at 360 kept its ID, time and owner. Moving the original flag back to 270 restored the initial order and all marker values.

### Free View over a soundtrack

The mixed MOV, OSV and MP4 project kept its WAV at [224, 374). A preview planned one key at 240 without changing selection. The client added keys at 240 and 360, set the second yaw to 15 degrees and used the interval at 300 to change the outgoing interpolation from smooth to linear and back. Previous and Next reached 240 and 360. With 1,796 timeline pixels for the 952-frame OSV, the second diamond moved from 360 to 330 and back. Its pose and the other key stayed intact. The verifier compared the full saved key channels after substituting just the requested time. A targeted removal at 360 left only the first pose. Clearing the remaining key restored the starting static view. Switching back to Camera View reproduced the initial project summary.

### Copy and Paste Properties

Use `dji_paste_properties` with two distinct clip IDs on one visible video track and a list of sections. MOV, MP4 and OSV shots share Adjust and Beauty. Image, Perspective and Dashboard require two OSVs. Studio selects the source, copies its properties and opens Paste Properties on the destination. Use `preview=true` to see the changed target fields and their before and after values. The preview reads the saved project without opening the menu. On apply, the connector clears the previous selection and checks every selected subgroup, including the state of offscreen options, before submitting. Studio keeps the destination selected. Each edit is compared against the saved project summary.

| Section | Included fields |
|---|---|
| all | Use alone. Select All in the footer can include the General dashboard. From OSV to flat video, the connector selects the shared Adjust, Beauty and available Speed headers instead |
| image | The available Flight mode, chromatic, stitching and spherical correction rows |
| adjust | Wheels, HSL, active Filter and all three Basic groups |
| basic | Light, Color and Effect together |
| beauty | All four Beauty groups |
| video | The Video column, which contains Select Perspective |
| speed | The Speed row for a constant multiplier other than 1× or a variable-speed curve |
| speed_group | The Speed column header, including the Speed row |
| filter | Active style filter and strength. Check the returned `filter_id` after pasting |
| perspective | Select the same perspective using the destination shot's own poses and keys |
| dashboard | Copy General indicators, positions and units to a shot without a dashboard using that shot's video data |
| flight_mode | Copy FPV or Follow from Camera View. Include Perspective if the destination uses a different view |
| chromatic | Active chromatic correction and active deflicker level |
| stitching | Optical flow or high precision |
| spherical_correction | Enable spherical correction when present on the source |
| wheels | Both Primary and Log grading, including their separate Offset controls |
| hsl | HSL |
| light | Exposure, brightness, contrast, highlights, shadows, whites and blacks |
| color | Temperature, tint, saturation and vibrance |
| effect | Sharpness and vignette |
| basic_exposure, basic_brightness, basic_contrast, basic_highlights, basic_shadows, basic_whites, basic_blacks | Individual Light settings |
| basic_temperature, basic_tint, basic_saturation, basic_vibrance | Individual Color settings |
| basic_sharpness, basic_vignette | Individual Effect settings |
| skin, face, makeup, body | Corresponding Beauty subgroups |
| beauty_smooth, beauty_brightness, beauty_tan | Individual Skin settings |
| beauty_slim_face, beauty_eyes, beauty_eye_bags, beauty_nose, beauty_mouth, beauty_teeth, beauty_chin | Individual Face settings |
| beauty_lipstick, beauty_blush, beauty_eyebrows | Individual Makeup settings |
| beauty_legs, beauty_head | Individual Body settings |

Choose either a parent group or specific entries within that group. For example, `["skin", "beauty_head"]` is valid. Combining `skin` with `beauty_tan` would toggle the same field twice and is rejected before the menu opens.

Group requests report the component rows in `included` and omitted choices in `unavailable`. Check the optional `additional_changes` for differences that a rounded wheel value or an HSL preset summary can hide. The connector checks both wheel modes and the saved HSL selections on copy. Even with a green curve on the source, this Studio version offered no Curves checkbox. The connector checks the destination curve payload when transferring grading controls.

Disabling Wheels, HSL, Basic and Beauty in turn reduced the OSV dialog from 34 checkboxes to 33, 32, 27 and finally seven. Select All then changed only stitching on the receiving shot. In the opposite direction, pasting Adjust and Beauty enabled all four groups. Pasting only Contrast and Smoothing enabled Basic and Beauty and left Wheels and HSL disabled. Check `enabled` in the preview even for an individual field.

A MOV source showed 28 checkboxes across two columns. Select All copied contrast +14, smoothing 11 and red hue +19 to an MP4. Requesting the same three adjustments and Image on a Camera View OSV applied the three levels and listed the Image rows in `unavailable`. In the opposite direction the OSV showed 35 checkboxes, including Flight mode. Selecting only the shared headers with `all` returned all three MOV levels to zero. Each paste preserved the speed filters and framing channels. Repeating each request returned `unchanged`.

On two OSVs, Studio offered 35 checkboxes with the source in Camera View and 34 in Free View or Direction Lock. The connector checks the first Image label and the row count before selecting any boxes. Pasting Flight mode alone to Free View had no effect. The preview lists it in `unavailable`. Pasting it together with Perspective switched the destination to Camera View and applied FPV. Its framing keys and movement groups survived.

The Image header also transferred FPV between Camera View shots. With the destination in Free View, Select All applied both FPV and Camera View. The final project summary matched a paste of just those two rows. Select All also created an empty Basic color filter and replaced an empty HSL filter. Choose individual rows to keep unrelated filter IDs intact.

With both shots in Camera View, copying FPV and Follow separately changed only the destination panorama filter's `base_mode`. With an automatic source showing Follow, Studio wrote explicit Follow to both an automatic destination and an FPV destination. For an automatic source, select the source, pause on it and use `dji_image` with `setting="flight_mode"` and `value="status"`. Keep these switches visible for preview and apply. The connector reads them without changing the selection and reports `active_flight_mode`. After a paste, select the source again before repeating that check.

A 1× MP4 with the constant-speed flag set offered no Speed checkbox. A 1.5× MOV added both a Speed header and a Speed row. Pasting the row shortened a three-second MP4 to 60 frames at 30 fps. Pasting the header onto a Camera View OSV set its duration to 635 frames. The following MP4 moved from 34.400–37.400 to 23.833–26.833 seconds. The retimed OSV then offered 37 checkboxes. The connector scrolled right, checked the Speed labels and pasted that rate onto the MP4. Each repeat returned `unchanged`. Undo restored each saved state.

Select All transferred contrast +14 and a rate of 1.5× together. With the last MP4 set to 0.75×, pasting Speed onto the first MOV extended it from 120 to 160 frames and moved both later shots forward by 40 frames. To repeat the two Speed checkbox checks on the disposable mixed fixture, pause at frame zero with zoom 17 and the main track magnet on. Run `python tests/live_mixed.py --edit-scratch-project ID --paste-speed`. The test checks each Undo against the saved nodes.

Inspect `retiming.timeline`, `retiming.frames` and `retiming.audio_filter_disabled` in the preview. Studio disabled the receiving AudioBasicFilter while leaving its mute switch off. For a speed change with Select All, apply with `confirm_speed=true` after reviewing the preview. To keep the rate unchanged, request the other sections individually. Enable the main track magnet before pasting onto a shot with later clips.

Use contiguous shots without markers or transitions and a destination without keys, movement groups or separated audio. For a speed-only change the connector checks all saved nodes by ID, including source limits, audio filters and track timing. For combined changes it checks the planned summary, track, timing and audio filters together with the requested controls. Use `dji_speed` to return to 1× and `dji_speed_curve` to select a new preset.

#### Transferring a speed curve

Use `sections=["speed"]` or `sections=["speed_group"]`. The connector previews each point relative to the destination's source interval, including the first and last points. It checks every saved timestamp and multiplier along with the preset ID. The preview scales the existing playback duration by the ratio of the two source intervals. The verification window allows one frame plus the interval ratio rounded up in either direction, since the original playback length is already rounded to frames. This is a tolerance used by the connector. Studio can produce durations outside it. Studio computes the actual duration when it applies the curve. The connector checks that duration against `frame_range` and verifies the exact frame alignment and the movement of later cuts. If a paste cannot be verified, inspect the saved clips before retrying.

| Test at 30 fps | Estimated frames | Saved frames |
|---|---:|---:|
| Montage from a four-second MOV to a three-second MP4 | 79 | 78 |
| Montage from the MOV to a Camera View OSV | 834 | 835 |
| Edited Custom from the MOV to the OSV | 786 | 789 |
| Edited Custom from that OSV to the MP4 | 75 | 73 |

The Custom point at 1.796875 source seconds and 2.17× moved to 14.269463 seconds on the OSV and 1.347656 seconds on the MP4. The audio filters stayed intact. The returned `retiming` keeps `estimated_frames` and `estimated_timeline` for comparison with the saved `frames` and `timeline`. Repeating each Custom paste returned `unchanged`. Undo restored the previous nodes after every edit.

Pasting Montage over Jump replaced the preset and all its points. Pasting Montage onto a 1.5× MP4 preserved its inactive multiplier and re-enabled its audio filter. Pasting a 1.5× rate onto an MP4 with Montage kept the previous curve in the project as inactive data and disabled the audio filter. The preview reports the active speed setting and any change to the audio filter. The connector checks the inactive setting in the saved project too.

To repeat the curve test on the mixed fixture above, use `python tests/live_mixed.py --edit-scratch-project ID --paste-curve montage`. The Spanish speed inspector abbreviates Custom to “Personal...”. The connector matches this caption only in the speed grid.

An active A01 filter inserted a row above Basic correction. The same source produced 35 checkboxes while active and 34 after disabling the filter. With a blank destination, the paste created a separate linked filter. With A02 at 80% on the destination, the connector previewed A01 at 39% with a null ID. Studio replaced the filter and assigned a new ID. Repeating the request returned `unchanged`. Pasting Adjust with a disabled source filter preserved A02.

At frame 45 the stdio client tested Basic, Beauty, Image, Adjust, Video and Select All individually on two OSVs, undoing each edit. The preview identified the affected properties, including contrast +11, smoothing 12, high precision stitching, Red hue +17 and Direction Lock. The destination's original camera movement survived on the inactive channel. A combined paste also transferred only Filter, Contrast, Smoothing and Video. Select All worked with and without a General dashboard on the source.

Opening the three Basic groups added seven, four and two checkboxes. The connector locates each disclosure button on its parent row and checks the indentation and spacing of all children after expansion. Two alternating selections transferred seven and six of the thirteen levels between two OSVs, including blacks −13 and vignette −19. The preview matched the saved values, the other levels stayed zero and Undo restored the destination after each test.

The source had nonzero values for all fifteen Beauty fields. Two alternating selections copied eight and seven settings respectively. The preview and saved target matched each time, including mouth −13, legs 22 and head 17 across the two runs. Unselected levels stayed zero. Undo restored the destination after each test.

Studio leaves inactive Image corrections out of the copy buffer. A completely omitted group appears in `unavailable`. Use `dji_image` to turn a correction off or set composition correction. The `effect` section does not apply or remove a video effect.

To repeat the combined check, use a disposable EditBench project at 30 fps with consecutive three-second and six-second Free View OSVs. Give each shot one key at frame zero. The second may include Push In. Start with default grading, no active style filters, no dashboard or markers and both shots visible. Cache A01 and the General dashboard first. Use footage with compatible sports data. The test can display its indicators locally. Run `python tests/live_studio.py --edit-scratch-project ID --paste` with that project's numeric ID. The test sets a green curve, A01, contrast, Red hue, smoothing and both Offset wheels, adds General, previews Select All, verifies the paste and repeats it. Each Undo checks the prior saved nodes. If a check fails, inspect the project before continuing.

Two OSVs produced two different 34-checkbox layouts. One had three Image rows and no Dashboard column. The other had one Image row and a Dashboard column. The connector checks the column and row positions against the source settings before clicking. It includes the hidden Perspective and Dashboard boxes when clearing the selection.

The rightmost columns require a horizontal scroll after any Basic and Beauty choices. Studio moved the columns by 184 pixels without a Dashboard and 368 with one at 100% Windows scaling. The connector checks both the positions and the row labels after scrolling. The fixed Select All box must stay in place.

Selecting Free View from a source with a 12° yaw key at 3 seconds switched the destination from Direction Lock to its own neutral Free View. The source key stayed on the source. The preview shows the destination channel that will become active. The connector checks previously saved poses and key channels including those that become hidden.

With `dashboard`, use an enabled General panel with visible indicators and video data. The connector rejects external FIT sources and time alignment for this operation. A new overlay can expose recording data in exports. Preview includes indicator names, positions, heights and unit choices, excluding activity samples. Studio measures text widths on the destination. Verification checks the new filter ID and parent, selected indicators, coordinates, heights and units and preserves existing panels.

Pasting Basic contrast, Perspective and Dashboard together switched Direction Lock to Free View and added altitude and date on a second OSV. Repeating the request returned `unchanged`. Hiding date on that shot and selecting only Dashboard in Paste Properties twice left date hidden both times. If the destination already has a different General panel, the connector reports `dashboard` in `unavailable` and compares both layouts in `existing_dashboard`. Other requested sections can still apply. Use `dji_dashboard` to show or hide indicators and `dji_dashboard_layout` to reposition them or change units. Showing date through the inspector recovered its original position and units.

A combined paste transferred high deflicker and high-precision stitching. The source had chromatic and spherical corrections off, so both stayed on at the destination. The reverse paste enabled both switches and copied optical flow without clearing high deflicker. Composition correction stayed local to each shot. Repeating each request returned `unchanged`. Undo restored both shots after each edit.

With `light`, `hsl` and `skin` selected, the second clip received exposure 9, contrast 13, green hue -7 and smoothing 8. Saturation, vignette, Gamma, mouth and head stayed unchanged. Repeating the request skipped the paste. A second selection copied saturation 17, vignette -6, Gamma green 0.07, mouth -9 and head 21. The Body checkbox required scrolling inside the Beauty column. A final Makeup-only paste copied lipstick 13 without changing the other sections.

### Replace clip

`dji_replace_clip` opens the Windows picker and the Studio-owned replacement dialog. The default preview returned a 357 × 201 player image and canceled. It reported one framing key at risk and no tracking groups. The saved shots matched the preflight read.

On the second timeline shot the replacement used seconds 0–6 of another OSV and kept the 3–9 second timeline interval. Applying with the original effects retained exposure 12 and Free View, with a new static view. Clearing the checkbox reset exposure to zero and selected Camera View. Both cases removed the old key. Undo restored the previous shots after each test. The tests did not cover replacing a tracked shot, choosing a later source in point or mixed media.

### Show in media album

`dji_reveal_media` selected a timeline shot and returned from the Text tab to the media library. Both shots pointed to the same OSV tile. The connector checks the visible filename and the red selection outline on all four edges. A second visible tile with the same basename makes the result ambiguous. The saved project summary remained unchanged.

### Delete clip

`dji_delete_clip` requires the exact clip order from `dji_read_project` and a `close_gap` value matching the magnet. With the magnet on, removing the first three seconds moved the surviving shot to 0–6 seconds. With the magnet off, the same shot remained at 3–9 seconds. Both trials ended with Undo, an exact comparison of the saved project summary, and an unchanged source file size and modification time. The command refuses the last clip, tracks with markers and ambiguous selections.

On the mixed track the connector located all three source tiles by filename and outline. It opened the menu at the right edge of each icon so the popup left the selection border visible. With the magnet on, it tested these removals independently.

| Removed shot | Remaining video ranges in seconds |
|---|---|
| MP4 | MOV 0–4, OSV 4–35.733 |
| MOV | OSV 0–31.733, MP4 31.733–34.733 |
| OSV | MOV 0–4, MP4 4–7 |

Undo restored the full summary after each removal. All three source sizes and modification times matched.

To repeat on the disposable InsertBench project described below, use `python tests/live_mixed.py --edit-scratch-project ID --clip-menu` with the media grid visible.

### Clip volume label and mixer previews

On a five-second WAV at 49%, double-clicking Volume restored 100% and left the two-second fade-in intact. On a three-second trim with both fades enabled, `dji_clip_audio` previewed 43%, saved it, then previewed and applied `setting="reset_volume"`. At 100% every saved node matched the state from before the volume edits. Preview leaves the draft unchanged and checks the requested clip, frame and inspector. For multiple audio segments the client also checks the selection by ID, even when two clips have identical mixer settings.

#### Short audio segments

On a three-second WAV, Studio saved two seconds for each switch. On a 45-frame clip at 30 fps it still stored two seconds for each. Turning Fade in off and back on through the mixer kept Fade out at two seconds. The preview correctly predicted that both intervals covered the entire 1.5-second clip. This checks stored timing, without measuring the resulting gain curve.

The client moved that clip from frames [0, 45) to [60, 105) and extended it to [60, 150). Both fade values survived each edit. The calculated overlap changed from 1.5 to 1 second.

The client trimmed the left edge to frame 75 and the right edge to 135. The split preview at frame 105 reported two one-second intervals, each with a full second of overlap. The saved shot kept its original video timing. Each audio segment had its own FadeFilter with two independent two-second values. Disabling Fade in on the right segment preserved Fade out there and both fades on the left. The split check requires distinct filter IDs and verifies ownership and both durations in microseconds.

### Track speaker

`dji_read_project` includes the saved `muted` flag and `volume` on each track. `dji_track_audio` takes a track ID and an optional target mute state. The live test unmuted the track, skipped a duplicate request, muted and unmuted it again. The saved volume stayed at 1.0. This verifies the track settings and speaker icon. It does not measure rendered audio. On the mixed MOV, OSV and MP4 track, mute changed only the track flag, a second mute returned unchanged, and unmute restored the original project summary. Volume stayed at 1.0.

A five-second local WAV was inserted at frame 224 on the mixed track. The video sources in this project had no embedded audio. The client muted the soundtrack, repeated the request, muted the video, enabled the soundtrack and then enabled the video. Only the requested flag changed at each step. The two speaker buttons were 76 pixels apart at 100% scaling. The connector checks the two cones and the note icon. It compares the shape of the waves or cross with the saved state independently of the hover highlight.

Two 1080p Studio exports contained 1,162 video frames each. Decoding the muted pair at 48 kHz mono yielded 1,859,584 silent samples. With the soundtrack enabled and video muted, the first and last samples above 0.0005 were at 7.46667 and 12.46638 seconds. The five-second signal had a correlation of 0.999997 with the WAV and an RMS ratio of 0.9996. The windows ending 100 ms before the signal and starting 100 ms after it were silent. This check measured exported audio locally.

A second audio test used an MP4 with sound from 0 to 4.5 seconds, a silent MOV from 4.5 to 8.5 seconds, and a WAV on its own track from 3 to 8 seconds. The client opened the native Audio inspector and set the MP4 to 40% and the WAV to 70%. The 255-frame render was decoded at 48 kHz mono. Fitting the two decoded sources to the mix gave the following gains.

| Interval in seconds | MP4 | WAV |
|---|---:|---:|
| 0.2–2.9 | 0.39966 | 0 |
| 3.1–4.4 | 0.39952 | 0.69812 |
| 4.6–7.9 | 0 | 0.69908 |
| 8.1–8.48 | 0 | 0 |

Two more renders isolated the speakers. Over the same 3.1–4.4 s interval, the video-only export measured 0.39968 for the MP4 and −0.00001 for the WAV. The soundtrack-only export measured 0.00003 for the MP4 and 0.69869 for the WAV. All three files had 255 frames at 30 fps. Both volumes were restored to 100%. The silent MOV had no Audio tab. The connector refused its volume change and the saved project stayed intact.

The `dji_audio_range` client previewed a move, requested the unchanged start and moved a five-second WAV from frames [90, 240) to [60, 210). It dragged the left edge to 90 and the right edge to 180, leaving source seconds 1–4. All three gestures used the native playhead and snapping. Each check compared the complete saved summary, the selected audio outline and the original toolbar switches.

A 1080p export with the video track muted contained 255 frames at 30 fps. In the 48 kHz mono decode the first and last samples above 0.0005 were at 3.00000 and 5.99971 seconds. The signal had a correlation of 0.999996 and an RMS ratio of 0.99952 with seconds 1–4 of the WAV. The windows ending 100 ms before the signal and starting 100 ms after it were silent. The client restored the video speaker, extended both edges and moved the WAV back. The entire saved project summary matched the initial state.

The `dji_remove_audio` preview reported the soundtrack interval of 7.467–12.467 seconds without changing the saved timeline. A confirmation checked the audio-only menu with Copy properties, Paste properties and Delete clip before selecting Delete. The resulting saved summary matched the project before the WAV was inserted. The original WAV and Studio's cached copy retained their sizes and modification times, and the same catalog entry remained available.

### Add multiple local sounds

The client placed a five-second WAV at frame 224 on the mixed video timeline. A second press of the local + button at frame 495 added another clip on the same row. The MCP refused overlapping placements by default. With `allow_overlap=true`, preview at frame 300 identified one occupied row and preview at 324 identified two. Studio created a second and third audio track for those requests. Adding the same sound at frame 30 then reused the first track and placed it before the other two clips.

The connector reads the new clip by ID, checks the cached audio path, timing, volume and fades, and compares all prior clips, track settings and video data. The preview opens the local panel without pressing +. A successful press reports the actual track ID.

### Speakers on overlapping audio tracks

With three audio rows below the video, a 360-pixel timeline clipped the top of the first audio row. Raising it to 500 pixels showed every speaker and note. The MCP checked the header positions and saved mute states before each press. Starting with the bottom audio row and ending with the video, the client muted each track, repeated the request and unmuted it again. Each press changed only that track's mute flag. Repeated requests left the project unchanged. All original nodes matched after each pair of presses.

### Select across audio layers

With five clips from the same local sound on three tracks, the client selected individual clips on each row, two consecutive clips in the first row, all three overlapping sounds, the same three sounds with the OSV above, then only the bottom two sounds. Isolating the last clip and clearing selection also preserved frame zero and the saved nodes.

Studio left four pixels of empty space below the divider and above the next waveform. The tool checks the empty start, the common time scale of all rows, individual speaker and note icons and the final clip outlines. A rectangle crossing an unwanted sound is rejected before the gesture.

### Mix and remove overlapping sounds

On three audio rows the client set volume to 45% on the bottom clip, enabled a two-second fade-in on the middle clip and enabled a two-second fade-out on a clip in the top row. Each step targeted a different instance of the same WAV. The fade overlay darkened the first 54 pixels of the waveform at the old measurement line. The connector samples the violet band between the caption and the fade curve to verify selection. All three Undo steps matched the saved nodes.

Removing the only clip from the middle row removed that track. The lower track retained its ID at a new row index. Removing the middle segment from the first audio row left all three tracks intact. Both removals used the verified native context menu and each Undo restored the complete draft.

During cleanup Studio left the bottom track's context menu open after a press on Delete clip. A second press on the verified row removed that clip alone. To reproduce the missed press, a local test withheld the first mouse event for the remaining overlapping clip. The connector checked the visible outline, menu labels, position, paused frame and saved project again before pressing once more. Both attempts targeted the same pixel and the saved nodes matched the earlier single-track mix. A closed menu or a changed project prevents another press.

### Move and trim split audio

The mixed MOV, OSV and MP4 project had an independent WAV at frames [224, 374), split at 299. At zoom 31 the MCP moved the second half to [419, 494), then in a separate test ahead of the first half to [90, 165). Both moves kept its source interval of 2.5–5 seconds. The client also trimmed the first segment to [224, 269) and the second to [329, 374), keeping source times 0–1.5 and 3.5–5 seconds respectively. Each Undo restored the complete draft.

An overlapping request at frame 285 was rejected in preview. Extending the second segment from frame 329 back to 299 closed the gap and restored the original nodes. Moving the first segment to [94, 169) left the second in place.

At the first trimmed edge the violet waveform stopped five pixels before the estimated cut. The connector checks the white vertical edge of a selected segment against its top and bottom outlines. The measured edge then matched the playhead at the exact same pixel. The tool checks the intended segment before the drag, allows reordered audio clips, verifies every other segment and restores the snapping switch.

To reproduce the four checks, use a disposable InsertBench project with the three-shot track and the five-second local WAV split as above. Pause with both audio segments fully visible at one pixel per frame or more. Run `python tests/live_mixed.py --edit-scratch-project ID --audio-segments`.

### Video edits over layered sound

At timeline zoom 31 and height 500, the MCP moved both adjacent video pairs in turn above five sounds on three tracks. Only the video references and ranges changed. The client also split the OSV at frame 345, trimmed its left edge at 345 and trimmed its right edge at 840 in three separate trials. The main track magnet shifted the following MP4 to frames 847 and 840 after the trims. All audio tracks remained in their original positions and each Undo restored every saved node.

### Image inspector over overlapping audio

At frame 345 the selected OSV lay between a MOV and an MP4 above two WAV clips at frames [224, 374) and [300, 450). The inspector reported Follow with automatic flight mode and optical flow stitching. Disabling chromatic correction changed only the panorama filter flag. A separate contrast edit to +14 created a color adjustment on the OSV. At frame 55 a proportional scale change to 110% modified only the MOV transform. The client verified both audio layers and each Undo restored all saved nodes. Show every audio row and select the target video alone.

### Timing on overlapping audio tracks

With five clips on three audio tracks, the client split the middle track at frame 375, shortened the bottom clip to [360, 474), moved the middle clip to [540, 690) and trimmed the second clip on the top audio track to [224, 340). Each test used a fresh preview and a single Undo. The other tracks stayed intact, even where the target overlapped another sound. The connector matches the active selection across every row to the requested clip ID before a drag and checks the expected row after the save.

### Split and mix adjacent audio segments

The MCP client previewed a split of a local WAV at frame 150 inside [90, 240). The native Split button preserved both video shots and the soundtrack's original ID on the left. Studio selected the new segment on the right. Source times were 0–2 and 2–5 seconds. The client checked both selection outlines with the playhead at the cut and on the left edge. With the same name and volume on both segments, selecting either by ID changed only that segment's volume.

With the video speaker muted, the client exported 255 frames at 1080p and 30 fps. A 48 kHz mono decode gave gains of 0.39932 over 3.1–4.9 seconds and 0.69907 over 5.1–7.9 seconds against the original WAV. Studio's volume settings were 40% and 70%. Correlation exceeded 0.99999 in both intervals.

A second Split at frame 195 produced three segments. The client selected the first, last and middle by ID with the playhead fixed at 195. The two video shots remained intact.

The removal preview matched the middle segment at 5.0–6.5 seconds. After confirming, the first and last segments retained their IDs, source times and timeline positions. Both were selectable across the gap. A third Studio export contained silence throughout 5.1–6.4 seconds. Correlation with the original WAV exceeded 0.99999 at 4.6–4.9 and 6.6–7.9 seconds. The source file size and modification time stayed unchanged.

### Timeline toolbar switches

`dji_timeline_options` returns the four switch states next to the timeline zoom controls. Provide both `setting` and `enabled` to change one. The tool checks all four icons again and compares the saved project summary. Some preferences persist outside the project. A project backup cannot restore global settings.

| Setting | Live check |
|---|---|
| audio_highlight | Off, on, off. Studio's audio highlight preference followed the icon. |
| snapping | Off, on, off. The auto snapping preference followed the icon. |
| hover_preview | Off, on, off. The hover preview preference followed the icon. |
| magnet | A right trim at frame 30 left the second shot at 90 with the magnet off and moved it to 30 with the magnet on. Undo restored the original ranges each time. |

Enable the magnet on a continuous track. Check for gaps first. The live test restored every switch to its starting state.

### Timeline magnification

At 100% Windows scaling the timeline slider has 52 pixels of travel. `dji_zoom` combines a slider click with up to two ten-level magnifier steps, checking the level before each step and after the operation. Studio can route arrow keys to the playhead even when the slider reports keyboard focus. The connector avoids these keys for zoom.

On the mixed MOV, OSV and MP4 track, a native test set all 101 integer levels from 0 through 100 and returned to 17. The playhead stayed at frame 31 throughout and the saved project summary matched after every change. To repeat via MCP, add `--zoom-only` to the InsertBench command below.

### Scroll and resize the timeline

Pause in the timeline player at 100% Windows scaling. Read `dji_timeline_scroll` without a position to see both scrollbars and whether the playhead is on screen. Pass `axis="horizontal"` or `axis="vertical"` and a `position` from 0 to 100. This percentage measures available thumb travel. For example, 50 centers the visible part of the track. Use `dji_player` to seek to a frame. A scrollbar with zero travel already shows its entire range.

The Qt bars reported no useful numeric range. The connector checks the two native controls against the editor window and measures two adjacent lines through each thumb. It verifies the other axis, paused frame and saved draft after dragging. Allow for pixel rounding, especially on short tracks. If the thumb is too small to drag, zoom out first.

Use `dji_zoom` with `command="fit"` to find the largest integer zoom level with zero horizontal travel. The connector uses the native zoom slider and magnifiers. An interrupted search can leave the editor at an intermediate zoom. On the 38.733-second mixed track in a 1920 × 1032 window, level 45 had 995 pixels of travel. Panning to the middle and end hid the playhead at frame zero. Returning left made it visible again. Fit from the right edge found level 31. Level 32 still needed scrolling.

Read `dji_timeline_height` for the supported range in pixels. Set `pixels` to drag the horizontal divider. Height includes the timeline toolbar and bottom margin. The connector checks the split view, player, toolbar, scrollbar and divider line before dragging. It verifies the new height to within one pixel and checks the zoom, frame and project again. The same window allowed 249 to 571 pixels. At 249 pixels, adding a five-second test WAV exposed 18–19 pixels of vertical travel. The client verified the bottom, midpoint and top at frame zero, then undid the WAV insertion and compared all saved nodes.

To repeat the divider, horizontal pan and fit checks, open only the disposable three-shot InsertBench project with no audio track. Pause at frame zero with nothing selected and all shots visible at an integer zoom. Run `python tests/live_mixed.py --edit-scratch-project ID --scroll` with its project ID. The test restores the initial height and zoom on success. A failure can leave the workspace resized or scrolled.

### Repeat the live timeline test

Use an expendable project named `EditBench` with the two-shot fixture above, one key at the start of each shot, no tracking, no markers, normal speed, main track magnet on, both clip headers visible. Open only that project and pause playback. Run `uv run python tests/live_studio.py --edit-scratch-project 123`, replacing 123 with its project ID. The script starts a fresh stdio server and modifies the actual project. It checks the original ranges after undo. A failed run can leave changes behind. Do not interact with Studio while it runs.

## Timeline selection

### Move a shot to a different cut

`dji_move_clip` previews a single native drag. Select one video shot or a group of consecutive shots, pass the same `clip_id` or `clip_ids` and name the next shot outside the selection with `before_clip_id`. Omit the latter to place the selected shot last. The connector checks the saved track references and individual shot ranges in microseconds. The preview revision covers the project, every saved node, the selected IDs, destination, frame, toolbar switches and visible headers. An already satisfied request returns `unchanged` without a drag.

On the mixed track, dropping the MOV directly at the start of the MP4 placed it after the MP4. The connector now aligns the leading edge of the dragged shot with the intended new start, accounting for the width removed from the sequence when moving right. At 100% scaling the blue strip under the thumbnails provides a check on the track extent, the displayed cut positions and the grab point.

Use a continuous video track starting at zero, no markers or transitions, magnet on and hover preview off. Display at least 36 pixels per shot with blank space beyond the last one. Check `clip_ids` and `ranges_us`, then confirm with `expected_revision` and `confirm=true`. A confirmed request backs up the project, rechecks the selection and sends one drag. If the saved order, any node or the player disagrees, inspect the timeline and backup before proceeding.

With the MOV, OSV and MP4 at frame zero, the stdio client tested all six moves to a different position. Both missing and invalid confirmation revisions were rejected. In each case the saved times matched the predicted order and the three durations remained 4,000,000, 31,733,333 and 3,000,000 microseconds. A duplicate request returned `unchanged`. One Undo restored all original nodes. Source sizes and modification times matched after each trial. The client restored frame 165 and the empty selection.

At zoom 27 the client selected the OSV and MP4 together and dragged them before the MOV. Their saved end times were 31,733,333 and 34,733,333 microseconds. The reverse test appended the MOV and OSV together after the MP4. Their new starts were 3,000,000 and 7,000,000 microseconds. Each drag changed only the video track references and the three timeline ranges. Both duplicate requests returned `unchanged`. One Undo per drag restored every original node and the sources retained their sizes and modification times.

At frame 224 an independent WAV occupied frames [224, 374). Moving each adjacent video pair preserved the WAV and its timing. After splitting the WAV at 299 the client moved the last two video shots to the front with the playhead at the audio cut. The connector checks both speakers and rejects selected audio segments before the drag. The two audio segments and all their filters matched the original nodes after the move. One Undo restored the complete draft.

On two OSV shots of three and six seconds, the second included a linked camera movement. Each shot had a manual key. To avoid moving a key or a range handle, the connector dragged from the lower blue strip. Both moving the second shot to the front and appending the first shot resulted in intervals of 0–6 and 6–9 seconds. Only the track references and two clip ranges changed. The playhead stayed at frame 91. Repeating each move returned `unchanged`, and each Undo restored every original node.

To repeat on the disposable InsertBench project described below, pause with no selection and run `python tests/live_mixed.py --edit-scratch-project ID --move`. The test makes real edits and can leave one in place if a check fails.

### Removing separated shots

Studio replaced the selection on the three-shot fixture when the connector sent Ctrl with a marquee, a header click or a body click to Studio's own window. Shift with a marquee also replaced the selection. All four checks kept the playhead at frame 165 and the saved nodes intact. Direct simultaneous selection of the outside clips remains unverified.

`dji_delete_clips` can act on separated groups through successive native context menus. The preview groups the requested IDs and checks the full sequence from the last group to the first, before any interaction. Confirm with its `expected_revision`. The connector compares the saved track ranges at microsecond precision, nested clip data, asset references and all other saved nodes after each command. A changed draft or magnet stops the batch. Each completed group has a separate Undo step.

At frame 165 on the mixed track the preview listed the MP4 first and the MOV second. Missing and invalid revisions were rejected. With the magnet on, the surviving OSV moved to [0, 31.733333) seconds. With the magnet off, it stayed at [4, 35.733333). The first Undo restored the MOV. The second restored the MP4 and the original nodes. On the magnet-off run, Studio temporarily stopped responding after saving the first Undo. The saved nodes matched the intermediate state. After the editor recovered, a fresh client performed only the remaining Undo.

In a later magnet-on test the MCP verified both removals. The player then stopped responding before the first Undo. After checking that only the disposable project was open and backing it up, the test operator closed the frozen editor and restored the pre-test draft with Studio stopped. All 30 saved nodes matched the original. Restarting Studio loses the session's Undo history.

Run `python tests/live_mixed.py --edit-scratch-project ID --separate-removal` on a disposable InsertBench fixture. Use a single 30 fps video track with the MOV, OSV and MP4 above. Pause with no selection and the full track visible. The test uses the current magnet setting, checks both Undo steps and verifies source sizes and modification times.

### Consecutive selections

With `dji_delete_clips`, each preview returned the surviving IDs and ranges while preserving the previous selection and frame. With the magnet on, removing the first two shots moved the MP4 to 0–3 seconds. With it off, the MP4 stayed at 35.733–38.733 seconds. Removing the last two shots kept the MOV at 0–4 seconds. Each confirmed removal created a backup. One native Undo restored the complete saved summary in each case. The three source files retained their original sizes and modification times. Undo left the playhead at frame 90, so the test returned it to 224 separately.

With the mixed MOV, OSV and MP4 track paused at frame 224, `dji_select_clip` selected shots 1–2, isolated shot 2, selected shots 2–3 twice, cleared selection, selected all three and isolated shot 1. Each call was followed by an independent selection read. The seven calls kept the playhead at frame 224 and the saved project unchanged.

With one local WAV below the three video clips, a second test read the selected audio ID, switched to the MOV and back to the WAV, cleared selection and selected the OSV and MP4 together. Calling `dji_clip_audio` for the WAV brought back its audio inspector at 100% volume. An independent selection read returned only that ID. The playhead stayed at frame 224. The check uses both audio borders and refuses ambiguous or split bands.

A click above the track moved the playhead. During a separate test, a horizontal clearing gesture left the first clip selected and moved the playhead from frame 0 to 110. Three repeats did not reproduce that jump. The connector now checks an empty rectangle above the clips and drags 24 pixels up and four across. Clearing the MOV, OSV and MP4 individually with this gesture kept frame 0 and the saved project intact. The connector checks the selection, playback and frame after the gesture. A frame mismatch reports both positions without repeating the gesture. Clicking a member of an existing group could leave the entire group selected, so the connector draws a selection rectangle around that member alone. Studio replaced the selection on simulated Ctrl-click and Shift-click. Neither modifier added a shot, and the clip headers exposed Invoke without AddToSelection. Dragging a selection rectangle around the last shot with Ctrl or Shift also replaced the first selection. A single selection rectangle requires consecutive clips on each row. Export and removal can process separated groups through successive selections.

A two-shot fixture had video at frames [0, 135) and [135, 255), and a WAV at [90, 240). At frame 150 the stdio client selected either shot with the WAV, both shots with the WAV, then the WAV alone. The selected white border hides two violet columns at each end. The tool uses the longest measured interval from the first video header to align the rows.

After splitting the WAV at 150, the client selected both audio segments alone, each shot with its corresponding segment, all four clips and the right audio segment alone. A rectangle cannot reach the first shot and the right audio segment without touching another clip. The tool rejected that pair and left selection empty. Undo restored the original saved summary. Repeat on the disposable SoundBench fixture with `python tests/live_paired_selection.py --edit-scratch-project ID` at 100% scaling. Pause at frame 150 with selection cleared and blank space above and below the tracks.

On a two-shot OSV track, clicking the orange camera movement on the second shot moved the playhead from frame 45 to 119. The connector now uses a marquee when the requested shot contains a keyframe group. Selecting the first, second and first shots again preserved frame 45. Paste Properties then copied blue Offset at +0.25 in Primary and −0.14 in Log onto the second shot. The preview reported both values. After changing only Log to −0.09, the next preview listed only `log_wheels`. The second paste preserved the movement and all nodes outside the destination grading controls. When only `wheels` is requested, the connector checks the original saved channel values at full precision.

On a shot with two adjacent Smart Tracking groups, a direct click inside the first green bar moved the playhead to 30. A marquee over the header selected the shot at 180, 120 and 60 without seeking. The stdio client verified the saved summary and all 240 tracking samples on each pass.

## Perspective selection

The video inspector offers three modes. Pause inside the selected shot before changing modes. With the second shot selected and the playhead in the first, both the inspector and the timeline arrow were inactive. The connector reports the usable frame range for `dji_player`. `dji_perspective` opens the dropdown, checks the three labels in order and verifies both the selected label and the saved mode. `dji_read_project` reads the active keyframe channel.

| Command mode | Saved view type | Keyframe channel |
|---|---|---|
| free_view | 0 or omitted | freedom |
| direction_lock | 1 | dir_lock |
| camera_view | 2 | viewing |

### Direction Lock manual keys

On a normal-speed OSV without groups, `dji_timeline` can add and remove manual diamonds in Direction Lock. The preview and the verified edit both report `key_frames` in timeline frames. At 30 fps, a shot trimmed from source second 16 stored timeline frame 90 at source second 19 in its own Direction Lock channel. A second key at frame 150 moved to 165 with `dji_move_keyframe`, changing its time from 5 to 5.5 seconds. Undo restored the original nodes. Removing the second key left just frame 90, exactly as previewed. The Free View and Camera View channels stayed unchanged.

On the second key, `dji_view` set yaw to 25° and Ultra Wide changed FOV to 78° and distortion to 0.5. A 45 by −24 pixel `dji_player_drag` reframe changed yaw to 40.93° and pitch to −9.8° without changing the lens or the first key. RockSteady and horizon leveling were checked but disabled in this mode.

At frame 120, Previous and Next reached frames 90 and 150. Selecting Linear at frame 120 changed just the first outgoing code from 3 to 1. Apply to all changed the second key to 1. Undo restored the pair of codes to 1 and 3. Slow In Fast Out then changed only the first code to 7. The circular arrow in `dji_clear_view_keys` removed the two keys after checking their count and left a neutral static view. Studio retained the lens-change metadata flag at zero.

Without keys, pitch changed to −17°. Wide restored pitch to zero and set distortion to 0.6. A player drag of 45 by −24 pixels produced yaw 15.85° and pitch −9.77°. The static reset restored zero angles, FOV 60° and distortion 1 and left this channel without any keys.

In the 1706 × 960 window, the curve grid fell below the visible inspector. Scrolling to the bottom removed the RockSteady anchor from accessibility. The connector checks the animation heading above the timeline, verifies a unique highlighted cell against the saved curve and returns the panel to the top. It stops on an unrecognized layout or a mismatch.

### Switching perspectives

The round trip used Direction Lock, Free View and Camera View on the first clip. Applying Camera View to both clips and then applying Free View to both restored each original view key. Pass `apply_all=true` only when the selected shot already has the desired perspective.

Selecting a newly appended second OSV briefly blocked Studio's message loop. On recovery the second clip was already selected at frame 240. The connector now waits for the player, selected shot and unchanged frame without repeating a click or marquee. The Spanish perspective popup placed the three captions six pixels farther left than expected. Checking a wider area between the lens icons and check mark recovered all three, and Studio confirmed Free View on the second clip. The command checks the option order, spacing and original project before selection.

Camera View can follow the recorded flight view even when its keyframe list is empty. The default stored view parameters are not a fixed camera pose.

### Timeline perspective dropdown

Opening the perspective badge from Effects expanded the label by 12 pixels and exposed a small arrow. The tab strip still showed Speed, Effects and Dashboard. The active Video panel was verified through RockSteady and the current mode label. The timeline menu put Free View first, Camera View second and Direction Lock third, with a check mark beside the saved mode. The inspector menu has a different order.

With Mosaic and General applied, the stdio client switched from Free View to Camera View, Direction Lock and back to Free View using the timeline arrow. The playhead stayed at zero. The client verified the saved mode, all existing framing channels, the displayed label and the active Video panel after each change. The original summary and dashboard matched after returning to Free View. The connector refused Apply All through the timeline. A separate inspector test switched from Dashboard to Camera View and back to Free View, accounting for the changed width of the timeline label.

### Perspective menus with titles and sound

At frame 45 on an OSV with a visible title, a separate audio track and two Free View keys, the inspector changed Free View to Direction Lock. The dropdown on the clip changed Direction Lock to Camera View. The white playhead crossed a letter in each Spanish badge. OCR missed “de” in “Bloqueo de dirección” and misread “cámara”. The connector retries on a copy of the captured label only if a single white column spans its full height. The recovered name must match the saved mode. The menu still requires all three names in order and the matching check mark.

After editing and removing a Camera View region, the timeline menu returned the shot to Free View. Both original keys reappeared at 45 and 120 with their exact saved poses. Code checks protect the existing keyframe channels as well as title and audio nodes.

## Free View inspector

With one visible OSV track, `dji_select_clip` selected the second and then the first shot by ID. The visible selection outline moved while the playhead stayed at frame zero. The following controls use `dji_view`.

| Setting | Saved result on the first clip |
|---|---|
| rocksteady | Off disabled the horizon control. On also re-enabled horizon leveling. |
| horizon | Off and on, with RockSteady active |
| asteroid | Pitch −90°, FOV 138°, distortion 1 |
| ultra_wide | Pitch 0°, FOV 78°, distortion 0.5 |
| wide | Pitch 0°, FOV 60°, distortion 0.6 |
| spherical_correction | Pitch 0°, FOV 80°, distortion 0.2 |
| yaw | 7° to 59° |
| pitch | 0° to −37° |
| roll | 0° to 15° and back |
| fov | 78° to 58°. On a separate static shot, 60° to 150° and 60° to 20° with distortion fixed at 1. |
| distortion | 0.50 to 0.35 |
| zoom_plus | FOV 58° to 64.5°, distortion 0.35 to 0.40 |
| zoom_minus | FOV 64.5° to 58°, distortion 0.40 to 0.35 |

When a Free View shot has no keys, Studio saves inspector changes in `view_offset` alongside the original `view_param`. The project reader combines both vectors before converting angles to degrees. At frame 90 the inspector and `static_view` agreed on yaw 13°, pitch −16°, roll 9°, FOV 71° and distortion 0.80. Adding the first diamond at 3 seconds moved these values to the key and cleared the offset. Undo restored the exact static view data.

The stdio client repeated all five field edits on an unkeyed OSV and returned `unchanged` for a repeated value. From yaw 13°, pitch −16°, roll 9°, FOV 71° and distortion 0.80, a 60 by 25 pixel reframe drag changed yaw to 34.54° and pitch to −5.76°. The remaining values stayed fixed. Undo recovered the saved draft. The plus magnifier gave FOV 77.5° and distortion 0.85 and the minus magnifier restored both original values.

The four static lens presets matched the table above. Studio preserved yaw 13° and roll 9° through Ultra Wide, Wide, Spherical Correction and Asteroid without creating any keys.

The circular arrow on an unkeyed Free View shot is `dji_view` with `setting="reset_static"`. From Asteroid with yaw 13° and roll 9°, the arrow restored the neutral pose with all angles at zero, FOV 60° and distortion 1. A repeat returned `unchanged`. Undo restored all five values and the original saved nodes. The connector checks the normal speed, standard base pose, selected shot, playhead and absence of keys and groups before pressing the arrow. A second check added one diamond at frame 90. The static reset refused the keyed shot with no change to the saved draft. The dedicated key removal command then cleared precisely that key. Undo recovered the keyed shot and a second Undo recovered the initial draft.

For a keyed Free View shot the circular arrow in Manual Framing is `dji_clear_view_keys`. It removed both keys of the selected shot, preserved the second shot and left a static view. Undo restored the keys. The tool requires the saved clip ID and expected count, and rejects tracking groups.

### Camera View regions with titles and sound

This check used the same eight-second shot and two Free View keys as the [perspective menu test](#perspective-menus-with-titles-and-sound). At timeline zoom 39, adding a Camera View key at 105 created a blue region from 15 through 194. The MCP inserted another key at 75, with the title still visible. Dragging the left edge from 15 to 36 and the exclusive right edge from 195 to 171 kept both keys at their exact times.

| Control | Saved result |
| --- | --- |
| Pitch and Zoom at 75 | Numeric pitch −22°, then a six-pixel drag left from FOV 73.71° and distortion 0.30 to 69.81° and 0.27 |
| Player drag at 105 | Yaw 191.85° and pitch −26.34°. The first key and both lenses stayed fixed. |
| Linear at 90 | Only the outgoing curve on 75 changed from code 3 to 1. |
| Remove key | Removing 75 kept the region and its key at 105. Removing 105 cleared the region. |
| Clear Free View keys | After switching back to Free View, confirming the clip and two keys cleared them and restored a static 60° view. |

After Undo restored both region keys, `dji_reset_regions` at 90 previewed one region and two keys. Confirming the revision cleared the region. Saved data checks covered inactive perspectives, remaining region references, title formatting, audio and image scale.

### Framing under a title

At 100% Windows scaling the eight-second Free View shot had a title through frame 89 and a separate audio clip through frame 149. Only the video was selected. At frame 45 the MCP operated the Video inspector and checked the saved project after each change. The title, audio, timing and image transform stayed fixed, including 100% scale on both axes.

| Control | Saved result |
| --- | --- |
| Yaw, pitch and roll | Numeric yaw 12.3°, then field drags to 6° pitch and 3° roll |
| FOV and distortion | Numeric entries of 72.5° and 0.88 |
| Manual Framing reset | Zero angles, FOV 60° and distortion 1 |
| Asteroid | Pitch −90°, FOV 138° and distortion 1 |
| Ultra Wide | Pitch 0°, FOV 78° and distortion 0.5 |
| Wide | FOV 60° and distortion 0.6 |
| Spherical Correction | FOV 80° and distortion 0.2 |
| Zoom + and − | FOV 86.5° and distortion 0.25, then back to 80° and 0.2 |
| Horizon leveling and RockSteady | Disabled leveling while RockSteady remained enabled, then disabled RockSteady. Undo restored both switches in reverse order. |

The Spanish tooltip for Spherical Correction covered the magnifiers and the numeric Zoom value. Moving the pointer away left the tooltip on screen. If the number cannot be read, the connector clears and restores video selection once, verifies the same frame and draft, then checks the field again. A repeated Wide → Spherical Correction → Zoom + sequence succeeded with one relative click.

#### Player wheel and drag with titles

At frame 45, a visible title blocked both wheel zoom and player drag before any input. The Zoom field in the inspector still worked. Six pixels left changed FOV from 80° to 76.1° and distortion from 0.2 to 0.17. At frame 110, after the title ended, one wheel notch saved 70.68° and 0.128. A drag of 11 pixels right and nine up changed the static view to yaw 3.25° and pitch −3.24°.

Adding a manual key at 45 kept this view. The inspector set yaw to 17.6° there. After adding another key at 120, a player drag and one outward wheel notch at 120 changed only that key. The first key kept its timing, angles and lens. Both controls reported `scope="manual_key"`.

### Read the pose between keys

Call `dji_view` with `setting="status"` for a normal-speed, untracked OSV in Free View or Direction Lock. In Camera View pass the region ID under the playhead. Keep only the video selected, pause at `expected_frame` and use 100% Windows scaling. Opening Video may change the active inspector tab. The connector checks the complete draft before and after the read.

- `saved_view` is the stored static pose or exact diamond. At other frames it is null.
- `displayed` contains the angles, FOV and distortion read from the same Studio screenshot. Each field needs two matching OCR readings. At a saved pose, readings must also agree with the stored value at the inspector's precision. A missing or ambiguous number is null and listed in `unreadable`.
- `previous_frame` and `next_frame` identify visible neighboring keys. `switches` reports the state and availability of RockSteady and horizon leveling. `title_visible` indicates whether a title covers this time.

On the eight-second Free View test clip, the initial static read showed zero angles, FOV 60° and distortion 1. Both switches were checked and enabled. A Smooth interval between yaw 0° at frame 30 and 14° at frame 90 displayed 6.7°, 7.0° and 7.3° at frames 59, 60 and 61. The other four values stayed fixed. All five reads (including the static view and frame 90) returned an empty `unreadable` list and left the saved shot unchanged.

### Manual Framing numeric entry

The native popup opens with the caret after the current value. The connector checks the popup owner and position, clears the text, confirms the field is empty and enters a bounded number directly in Studio's window. It checks the project, player, selection and field again before pressing Enter.

On this Spanish installation the FOV popup displayed `75.5` but Studio saved 20°. Entering `75,5` saved 75°. The six-character form `75.500` saved 75.5°. The same format saved `06.700` as 6.7° of roll and `00.630` as 0.63 distortion. The connector formats the input and verifies the raw saved axis. The other angles, lens settings, timing, transforms, channels and other clips must stay intact. Studio can mark a shot's FOV as edited.

| Target | Verified result through `dji_view` with `via="input"` |
|---|---|
| Unkeyed Free View | Changed yaw from zero to −157°, then to +165° across a span wider than the space beside the control |
| Separate static tests | FOV 75.5°, pitch 16.5°, roll 6.7° and distortion 0.63. Repeating FOV returned `unchanged` |
| Camera View | Yaw 36.5° at frame 315. Both neighboring keys stayed intact |
| Manual Free View key | Yaw 17.2° at frame zero with pitch −21.76° preserved |
| Linked movement | FOV 71.3° on its first diamond at frame 91. The manual key one frame earlier stayed intact |

Fractional angles below zero and those at or above 100° can exceed the popup's reliable format. Studio saved −1° when the field displayed −127.3°. For those requests the connector uses a temporary value with the requested fractional part, checks that only this axis changed and then drags the field by whole degrees. It checks the selection, player, window and saved draft again before the drag. The result reports `edits` as 0 for an unchanged pose, 1 for a single operation or 2 for both.

| Requested setting | First save | Second save |
|---|---:|---:|
| Yaw | 10.7° | −127.3° |
| FOV | 90.4° | 139.4° |
| Roll | 90.8° | 174.8° |
| Linked movement pitch | 10.3° | −19.7° |
| Direction Lock yaw | 10.8° | −32.2° |

Each first Undo recovered the intermediate pose. A second Undo recovered the original nodes. If a check fails after the first save, inspect the current shot before continuing. The intermediate value may still be active.

For lens presets the server checks the red selection icon between attempts and requires the saved framing values.

### Inspector Zoom field

Use `dji_player_zoom` with `inspector_pixels` to drag the number between the magnifiers. The displayed Zoom angle combines two lens parameters. A rightward pixel adds 0.65° of field of view and 0.005 of distortion, each with its own limit. The leftward gesture subtracts both. One and two pixels did not move the lens. Three pixels did. The tool accepts 3–60 pixels in either direction at 100% scaling and requires the Zoom caption and a visible number.

| Target | Drag in pixels | FOV and distortion saved by Studio |
|---|---:|---|
| Static Free View | −17 | 60° and 1 to 48.95° and 0.915 |
| Static Direction Lock | +20 | 60° and 1 to 73° and 1 |
| Manual key | +3 | 58° and 0.35 to 59.95° and 0.365 |
| Linked movement at frame 91 | −13 | 80° and 0.35 to 71.55° and 0.285 |
| Camera View middle diamond at frame 315 | +16 | 73.71° and 0.300 to 84.11° and 0.380 |
| Smart Tracking at frame 60 | −12 | 60° and 1 to 52.2° and 0.94 on all 120 samples of the first path |

The connector checks the same saved nodes as the [player wheel](#native-360-player-wheel). The second tracking path, neighboring diamonds, timing and both image scale axes stayed intact. Undo restored the drafts. Wrong frame and group ID requests stopped before the gesture.

### Animation between keyframes

With keys at frames 0 and 60, previous moved from 30 to 0 and next moved from 0 to 60. Navigation uses an absolute slider seek if the arrow misses. At frame 30, the following grid buttons changed the outgoing code on the first key. Inspect the saved keyframes after each command.

| Grid position | dji_animation command | Saved ease |
|---|---|---|
| Top 1 | none | 0 |
| Top 2 | smooth | 3 |
| Top 3 | fast_in_slow_out | 8 |
| Top 4 | slow_in_fast_out | 7 |
| Bottom 1 | fast_in_fast_out | 37 |
| Bottom 2 | slow_in_slow_out | 9 |
| Bottom 3 | linear | 1 |

Use Studio to preview the curves. The extended draft preview does not model every native easing function. The separate `apply_all` button copied the active interval's linear curve to all four keys across two shots, including both final keys. Undo restored the previous codes.

## Shared inspector controls on mixed tracks

In InsertBench the client selected each clip by ID on the same MOV, OSV and MP4 track. It tested each of these edits separately on all three clips. After each edit it checked the saved project summary for changes outside the requested section, issued Undo and compared the full summary against the starting project.

| MCP tool | Native edit |
|---|---|
| `dji_transform` | Proportional scale to 82% |
| `dji_adjust` | Contrast to 11 |
| `dji_hsl` | Red hue to 17 |
| `dji_wheels` | Lift red to 0.11 |
| `dji_curves` | Add a green point at normalized input 0.5 and output 0.6 |
| `dji_beauty` | Smoothing to 12 |

These tests check saved settings, including smoothing on synthetic test clips. They do not evaluate face detection. Stitching requires OSV footage. The six edits above also passed on a MOV after an MP4 with a separate WAV track. Each change was checked against the saved nodes outside the selected adjustment, including the independent soundtrack. To repeat, start with default settings on the 16:9 mixed track described below and run `python tests/live_mixed.py --edit-scratch-project ID --inspector`.

## Image inspector

Select a single OSV with `dji_select_clip` and use its ID with `dji_image`. The two stitching switches are mutually exclusive. Use `value="status"` for any setting to compare that control with its saved filter. The command can open and scroll the inspector. It leaves the draft unchanged. A change to a switch checks the saved nodes outside the selected field, including dormant flight settings and precise audio levels. For Deflicker, Studio can create or remove a separate filter on that shot. The tool checks the owner of the filter, the selection and the paused frame before choosing a menu entry.

| Setting | Tested values | Saved evidence |
|---|---|---|
| flight_mode | status, fpv, follow | Active switch and the saved panorama filter mode |
| chromatic_correction | false, true | Color adjustment flag |
| deflicker | default, high, off | Deflicker filter, its high level flag, or no filter |
| stitching | high_precision, optical_flow | Precise stitching flag |
| composition_correction | true, false | Calibration present or absent. The project reader omits calibration details. |
| spherical_correction | false, true | Distortion correction flag |

On an OSV between a MOV and MP4 at frame 165, the client switched off chromatic and spherical correction, enabled composition correction, changed optical flow to high precision and selected high deflicker. The first four edits each changed one field in the panorama filter. High deflicker created a linked filter. Each repeat returned `unchanged`. Undo restored all saved nodes after each change.

With a separate five-second WAV at frames 165–314, the same checks passed inside the overlapping interval. The test covered both default and high deflicker. It compared all saved nodes on each repeat and after each Undo, including the WAV's source interval and audio levels. To repeat, run `python tests/live_mixed.py --edit-scratch-project ID --image` on the disposable InsertBench fixture with a default Camera View OSV. The independent WAV is optional.

For Flight mode, pause on the selected Camera View OSV. The two switches are mutually exclusive. On the test shot, `status` read Follow with `image.flight_mode="auto"`. Choosing Follow again kept the automatic value. Switching to FPV and back to Follow saved 1 and 0 respectively. The connector verified both labels, both switches and every saved node. Repeats left the draft unchanged and Undo restored each previous state.

On a MOV, OSV and MP4 track, the client paused at frame 165 inside the OSV. It read Follow in automatic mode and selected FPV. Only the OSV's panorama filter changed. A second request returned `unchanged` and Undo restored all three shots. With a separate WAV overlapping the OSV at frame 200, the same switch changed only `base_mode` from −1 to 1. The audio and both neighboring clips stayed intact.

In a 1706 × 960 window, the spherical switch initially sat below the visible panel. The connector scrolled Image down, verified all five switches and changed the three correction flags on one OSV. It then scrolled up to Transform, changed proportional scale to 103% and verified that Undo restored both axes to 100%.

The spherical correction switch in Image is separate from the spherical correction lens preset in Video.

### Image transforms

Studio requires a TransformFilter for the numeric fields to affect a clip. New timeline writes include this filter. Old OSV drafts without it are left untouched. In a disposable project, a clip from the library saved 186% scale from a slider gesture. A newly generated clip retained 75% scale, X 120, Y −55 and rotation 30° after closing and reopening Studio's project tab.

| dji_transform action | Test |
|---|---|
| scale | Both dimensions 75% |
| x, y | 120, −55 in Studio's 16:9 panel |
| rotate | 30°, then 0° |
| proportional_off | Independent width and height fields appeared |
| width, height | 65% and 55% |
| left, center_x, right | X offsets −0.35, 0, 0.35 |
| top, center_y, bottom | Y offsets −0.45, 0, 0.45 |
| proportional_on | Returned to one scale field |
| reset | Both dimensions 100%, position and rotation zero, proportional enabled |

Use whole numbers. On 9:16, 1:1, 4:3 and 3:4, setting X to 324 and Y to −216 in the OSV inspector saved +0.16875 and +0.2 respectively. Each edit changed only its own axis. The inspector uses the same reference units across all five ratios. Divide X by 1920 and Y by −1080 to get the normalized position. The inspector's positive Y points up. Player drags measure pixels with positive Y pointing down. Verified alignment requires zero rotation. Re-enabling proportional scaling can preserve different values for each axis.

## Adjust > Basic

On the timeline with a title and two overlapping sounds, `dji_adjust` status verified the switch and all 13 levels. With contrast already at 12, a preview of exposure 7, contrast 12 and vignette −12 reported only exposure and vignette. A reset preview reported only contrast. Both left the entire draft unchanged.

Use `dji_adjust` with `action="set"` and a dictionary of integer values in Studio panel units. Example: `{"exposure": 11, "highlights": -14, "vignette": 23}`. The server compares all 13 live levels with the draft before starting and after saving. Changes are sequential and can partially apply. Inspect before retrying.

| Panel | Fields | First test values, in order |
|---|---|---|
| Light | exposure, brightness, contrast, highlights, shadows, whites, blacks | 11, −12, 13, −14, 15, −16, 17 |
| Color | temperature, tint, saturation, vibrance | −18, 19, −20, 21 |
| Effects | sharpness, vignette | −22, 23 |

The Basic panel can also use compact section headers. At 100% scaling, the gaps from Blacks to Temperature and Vibrance to Sharpness were 60 pixels instead of 75. A client that expected only the larger gaps rejected this panel. The updated connector checked the compact layout, entered exposure 12 and read back 12. It still rejects inconsistent gaps and unrelated sliders.

The individual slider test previewed Vignette, scrolled it above the fixed footer and clicked 25% of the track. Studio saved −51 in panel units. Exposure at 75% saved +51 and Blacks at the right edge saved +100. Studio stores the opposite sign internally for Blacks and Vignette. Double-clicking the Vignette, Exposure and Blacks labels in order cleared just the corresponding value each time.

In a 1706 × 960 window several rows sat below the fixed footer. A single Set request reached all thirteen fields and saved the requested values from exposure 7 through vignette −19, leaving the adjacent shot at zero. After scrolling to the bottom, Qt omitted the Basic correction switch. Selecting Basic again brought it back and all thirteen levels still matched the draft.

When a Log style is expanded, three additional sliders can appear above Basic correction. The connector checks their size and spacing separately, including when scrolling clips one or more of them. With Pocket 4P D-Log 2 expanded on the second OSV, a fresh client set Vignette to −9. The thirteen Basic levels matched the requested result. Native Undo restored the complete draft with the Log profile still active.

Studio stores Blacks and Vignette with the opposite sign. `dji_read_project` reports the UI sign. Disabling basic correction keeps the values. Re-enabling restores their effect. Reset sets all 13 levels to zero.

## Project watermark

`dji_read_project` exposes the project's linked watermark separately from the tracks. `dji_watermark` compares that resource with the live switch and position selector at 100% Windows scaling. Preview leaves the draft unchanged. Confirmed edits wait for the saved position as the menu can refresh before Studio saves.

On the mixed MOV, OSV and MP4 track with an independent WAV, all three clips opened the project watermark controls. The client enabled the built-in DJI design from the OSV, moved it to the upper left from the MOV and disabled it from the MP4. Only the two translation coordinates changed during positioning. Only the disable flag changed when hiding the mark. Repeating each change returned `unchanged`. The client checks the selected video and all saved nodes outside the project watermark and its linked resource.

Changing DJI to `avata_360_2` from the MP4 took three Undo steps to reverse. Studio first removed the new design, then restored the original asset, then linked the DJI watermark to that asset. All video and audio nodes matched the starting project after each step.

On two OSVs, a fresh MCP client enabled the watermark, selected all six positions and disabled it. The draft matched its original contents after returning to the starting position and disabling the mark. The single-file export preview reflected the enabled mark at the top center. No export job was submitted. Studio can split a design change into several native Undo steps, including an intermediate state with no watermark and an unlinked resource. Read the project after each step.

Use `action="design"` while the mark is enabled. The last number selects a variant under the model heading, in UI order. The capital P in `osmo_pocket4P` is part of the installed name.

| Series | Designs |
|---|---|
| DJI | `dji` |
| Avata | `avata_360_1`, `avata_360_2` |
| 360 | `osmo_360_1`, `osmo_360_2`, `osmo_3602_1`, `osmo_3602_2` |
| Nano | `osmo_nano_1`, `osmo_nano_2` |
| Action | `osmo_action3_1`, `osmo_action3_2`, `osmo_action3_3`, `osmo_action4_1`, `osmo_action4_2`, `osmo_action4_3`, `osmo_action5_1`, `osmo_action5_2`, `osmo_action5_3`, `osmo_action6_1`, `osmo_action6_2` |
| Pocket | `osmo_pocket3_1`, `osmo_pocket3_2`, `osmo_pocket3_3`, `osmo_pocket4_1`, `osmo_pocket4_2`, `osmo_pocket4P_1`, `osmo_pocket4P_2` |

The Name menu uses icons. The connector checks the series and matches the icon against its local preview from the running Studio installation. It also checks for extra lettering to distinguish Osmo 360 from Osmo 360 II. No DJI artwork is distributed with this project.

A fresh stdio client previewed and selected `osmo_360_2` from the Avata 360 starting design. The same native selection routine then chose the remaining 26 entries, including the last Action and Pocket rows after scrolling. Each saved project linked the requested asset in both directions. The top-left position, both OSV shots and the dashboard stayed unchanged. This test checks the saved project and controls. It does not render 27 exports.

With the mark at the top left, each design change took four native Undo steps to reverse. Studio first moved the new design to the bottom right, then removed it, restored the detached asset for the prior design and finally reattached that design in its previous position. The first reversal ran through four separate `dji_timeline` calls. The remaining 26 used the same Studio Undo button with a saved-state check after every step. After all 108 steps and one more Undo for the enable switch, the full saved draft matched the original two-shot fixture. Other starting positions can produce a different number of steps.

## Log color recovery

Select a MOV, MP4 or OSV to use `dji_log_recovery` in **Adjust > Basic > Color Recovery**. The project can have an independent soundtrack. Keep the tracks visible at 100% Windows scaling. A new client read the automatic switch, applied Avata 360 D-Log M, disabled recovery, re-enabled it and reset to automatic. Disabling removed the clip's filter link even though the project retained an unused resource. Re-enabling restored the manual profile. Reset removed the link on this test shot, for which automatic detection showed None. Undoing all four edits restored the original draft, including the resource list.

On the mixed track the initial MOV, OSV and MP4 switches were all off. Enabling the MOV showed Auto without a saved filter. Applying Avata 360 D-Log M added a linked filter and a manual-mode flag. The 166-pixel Log badge was wider than the visible MOV. The connector used the newly saved filter to recognize the changed header and verified that repeating the request returned `unchanged`. Disable, enable and reset removed, restored and cleared that profile. Four Undo steps restored the original nodes. The same profile was also applied to the MP4 with a separate five-second WAV on the second track. These fixture tests check the editor controls and data. For an actual grade, match the profile to the source recording.

To repeat the mixed-track test, run `python tests/live_mixed.py --edit-scratch-project ID --recovery osv` on the disposable InsertBench fixture. Choose `mov` or `mp4` to check a flat clip. Start with a clip without an assigned recovery table. The test applies Avata 360 D-Log M for verification, checks a repeat request and native Undo, then checks the original state of the switch separately. Restoring the saved nodes alone can leave the live selector on Auto.

The Log selector also has two separate choices above the camera series. Use `action="none"` for None and `action="auto"` for Auto detection. Both require the switch to be enabled. The connector checks the left category highlight and the corresponding right-hand choice, including the truncated automatic caption. On the second test OSV, None and Auto both left the switch on and the draft unchanged. The live selector distinguished the modes. A second request for None returned `unchanged`.

Starting with Avata 360 D-Log M applied, each choice removed the recovery filter from the shot. One native Undo restored the exact project with the manual profile. A second Undo restored the entire starting draft. Automatic detection can also select a filter on other footage.

The connector identifies the camera series, checks the model headings separately from repeated mode captions, and compares the saved filter's parent, resource reference in both directions, manual selection flag and factor with the expected edit. The legacy `dlogm_lut` field indicates the presence of a recovery filter. Use `log_recovery.profile` on the saved shot for the actual built-in resource. Custom paths are omitted.

| Profile | Native mode | Observed saved resource |
|---|---|---|
| avata_360 | D-Log M | LOG_Avata360_DLogM |
| avata_2 | D-Log M | LOG_Avata2_DLogM |
| avata | D-Cinelike | LOG_Avata_DCinelike |
| osmo_360 | D-Log M | LOG_Osmo360_DLogM |
| osmo_360_ii | D-Log M | LOG_Osmo360_DLogM (equivalent) |
| osmo_nano | D-Log M | LOG_Nano_DLogM |
| air_3s | D-Log M | LOG_Air3S_DLogM |
| air_3 | D-Log M | LOG_Air3_DLogM |
| air_2s | D-Log M | LOG_Air2S_DLogM |
| mini_5_pro | D-Log M | LOG_Mini5Pro_DLogM |
| mini_4_pro | D-Log M | LOG_Mini4Pro_DLogM |
| mini_3_pro | D-Cinelike | LOG_Mini3Pro_DCinelike |
| lito_x1 | D-Log M | LOG_LitoX1_DLogM |
| flip | D-Log M | LOG_Flip_DLogM |
| osmo_action_6 | D-Log M | LOG_AC6_DLogM |
| osmo_action_5_pro | D-Log M | LOG_AC5Pro_DLogM |
| osmo_action_4 | D-Log M | LOG_AC4_DLogM |
| osmo_action_3 | D-Cinelike | LOG_AC3_DCinelike |
| osmo_action_2 | D-Cinelike | LOG_AC2_DCinelike |
| osmo_action | D-Cinelike | LOG_AC_DCinelike |
| osmo_pocket_4p_dlog | D-Log | LOG_Pocket4P_DLog |
| osmo_pocket_4p_dlog2 | D-Log 2 | LOG_Pocket4P_DLog2 |
| osmo_pocket_4 | D-Log | LOG_Pocket4_DLog |
| osmo_pocket_3 | D-Log M | LOG_Pocket3_DLogM |
| osmo_pocket_2 | D-Cinelike | LOG_Pocket2_DCinelike |
| osmo_pocket | D-Cinelike | LOG_Pocket_DCinelike |
| mavic_4_pro_dlog | D-Log | LOG_Mavic4Pro_DLog |
| mavic_4_pro_dlogm | D-Log M | LOG_Mavic4Pro_DLogM |
| mavic_3_pro_dlog | D-Log | LOG_Mavic3Pro_DLog |
| mavic_3_pro_dlogm | D-Log M | LOG_Mavic3Pro_DLogM |
| mavic_3_classic_dlog | D-Log | LOG_Mavic3Classic_DLog |
| mavic_3_classic_dlogm | D-Log M | LOG_Mavic3Classic_DLogM |
| mavic_3_dlog | D-Log | LOG_Mavic3_DLog |
| mavic_3_dlogm | D-Log M | LOG_Mavic3_DLogM |
| mavic_air_2 | D-Cinelike | LOG_Mavic2Air_DCinelike |
| mavic_2_pro | D-Log M | LOG_Mavic2Pro_DLogM |
| mavic_2_zoom | D-Cinelike | LOG_Mavic2Zoom_DCinelike |

The Osmo 360 II row saved the original Osmo 360 identifier. Reopening the menu showed a check beside the first camera. The two installed LUTs on this Studio build were byte-identical (1,042,315 bytes each). This case returns `equivalent` with the requested profile and the actual saved resource. The comparison uses the running Studio version and requires matching filter settings and byte-identical tables. Both local manifests must identify their own profile and point to the expected file. Missing, ambiguous or redirected files fail verification.

A fresh stdio client applied nine additional profiles from Nano, Air, Mini, Lito and Flip. Each call verified the selected mode and the profile linked to the second OSV. After each native Undo, the entire saved project matched the original two-shot fixture. The Lito series accepts the exact OCR spelling DJI LITO XI for DJI LITO X1 only in that series. Verification still requires the X1 identifier on disk.

The long lists require scrolling within the model column separately from the series column. The connector checks all complete headings and modes on the chosen page twice before applying a profile. This includes the middle Mavic page, reached by two single wheel steps from the top. Studio shows separate D-Log and D-Log M rows for four Mavic models, and D-Log and D-Log 2 for Pocket 4P.

A fresh client applied six Action, six Pocket and eleven Mavic choices on the second OSV. Each requested resource appeared in the saved filter. Native Undo restored the full two-shot draft after each choice. These tests check Studio's menu and saved state. Measuring the color accuracy of each profile requires footage shot with the corresponding camera and mode.

For Pocket 4P D-Log 2, the Style row moved Basic correction down by 64 pixels. `dji_log_recovery` reported the Basic style and opened and closed the disclosure without changing the saved project. Expanding it revealed Gain, Protection and Clarity, all disabled at zero on this test OSV. The other style cards (Natural and Claro in Spanish) appeared dimmed. Style changes and edits to those three sliders remain to be verified.

### Custom LUTs in Color Recovery

`dji_recovery_lut` operates the Custom LUT section of the Log menu. The plus button and the Import LUT entry within that section both open the Windows LUT picker. Studio stores an ordered catalog and a separate table per filename. During tests, the recovery catalog was initially empty while the creative filter catalog already contained two entries. Imports did not alter the selected shot.

With the independent WAV in place, an MP4 switched from the built-in profile to a neutral 17-point .cube. Applying the same table to the OSV added a second reference to a single resource. The delete preview counted one referencing project. Disabling recovery on the OSV left the MP4 linked. Re-enabling restored both references. The client checked the table identity, the saved filter links, unrelated metadata and full-precision audio after these edits.

On the MP4, Studio reopened the Log menu after the Windows picker closed. The connector waits for a stable editor, checks any returning menu against its original window, selection and updated catalog, and confirms the table bytes. A second import through the plus button passed all checks. The MOV then accepted the same table while the MP4 retained its built-in camera profile. Undo restored the previous nodes. Only the test table was removed, after checking that no project referenced it.

The native picker accepted a neutral 17-point .cube and a 17-point .3dl with a 10-bit input grid and 12-bit samples. Both files matched their installed copies byte for byte. Fresh stdio import calls via both routes verified the new catalog entries, with a second request returning `already listed`. The client applied a .cube, switched the same OSV to a .3dl and repeated the second selection. Studio recorded two changes. Undo restored the .cube and then the original project with neither filter. The imported tables remained in the catalog. A separate .3dl test disabled recovery and turned it on again. Studio restored the same linked table and Undo recovered each prior state.

The tool verifies the selected shot's manual recovery flag, recovery type, factor and two-way resource link, plus the active Log caption. A digest of the installed name distinguishes two custom filters even when other settings match. Tests check saved state and controls. They do not measure numerical accuracy of the rendered transform.

The ellipsis beside a custom table opens Delete inside the same popup. Studio removes the shared entry without an additional confirmation. On a disposable LUT, preview reported a reference from one of 29 active local Nova projects. After Undo, preview reported zero. The connector backed up the table, checked the saved projects again, confirmed the filename and Delete row, and verified the remaining catalog in order. With the menu open, the OCR center of the test name moved three pixels horizontally and one vertically. The final check accepts that displacement only for the same uniquely identified table with unchanged contents and backup. The Delete button must remain at its original position. The open draft and the backup bytes matched the pre-deletion checks.

## Adjust panels and tone curves

`dji_color_panel` activated Basic, Wheels, HSL, Filter and Curves in sequence. A first-use tip in Studio may need dismissal. Tab activation alone does not test the content.

`dji_curves` accepts normalized input/output pairs in the graph, from bottom left to top right. The default `linked` channel edits matching curves together. The server allows 0.006 of pixel rounding on a positioned point. It checks untouched points exactly and compares existing control handles in the other channels.

| Control | Live check |
|---|---|
| Linked | Added (0.50, 0.64). All channels stored (0.50, 0.63867). |
| Luma | Added two points at inputs 0.25 and 0.75. |
| Green and blue | Added (0.45, 0.52) and (0.40, 0.33) to their separate channels. |
| Red | Moved point 1 to (0.50, 0.42). Other channels stayed unchanged. |
| Reset channel | Removed the interior red point, retaining the other curves. |
| Disable, enable | Preserved the points through both toggles. |
| Reset all | Restored the two endpoints in every channel. |

Read actual points from `dji_curves` with `action="status"` or from `dji_read_project` before using a zero-based index. Use `move` only for interior points, and keep new points separated in the input direction. Studio computes tangents. The server uses existing handles to locate the segment when adding a point.

### Curve eyedropper and individual points

On a paused Free View OSV at 100% Windows scaling, a fresh MCP client previewed a picture sample without arming the eyedropper. Applying `pick` on frame 0 inserted a point at (0.37207, 0.37207) in all four linked channels. Status recognized the selection ring at index 1. Moving the black output to 0.12 and the white input to 0.88 saved 0.11816 and 0.87891. Selecting and deleting the middle point preserved both endpoints.

On the same frame, Red already had a point at (0.55078, 0.66406). The eyedropper added (0.51758, 0.62988) on the existing cubic. The client selected index 2, previewed deletion of index 1 and right-clicked only index 1. The original point and the other channels survived. Moving the black input to 0.09 and the white output to 0.87 saved 0.08984 and 0.87207. Undo restored the complete draft after each sequence.

The Blue sample landed at (0.12988, 0.12988) on the same picture. Moving it to (0.43, 0.47) saved (0.43066, 0.46875). The client lowered the white output, reselected the interior point, deleted it and switched Curves off and on. Both toggles preserved the white level. A channel reset restored the diagonal. After Undo, a separate HSL pick inserted one custom sample through the shared picker. Undo restored the original draft again.

The first click on an inactive icon sometimes had no visible effect. The shared HSL and Curves picker checks the inactive icon again before a second activation attempt. It sends at most one sample click to Studio's player overlay, after checking the paused frame, selection, window ownership, rendered bounds and active icon. The sampled level comes from the saved curve. The connector checks that exactly one new point lies on the previous segment. If the player click does not insert a point, inspect status before trying again.

## Adjust > HSL

### Custom selection and eyedropper

A fresh client called `dji_hsl_sample` on a paused Free View OSV. It read zero samples, armed the eyedropper and clicked inside the rendered picture using Studio's own overlay. The new ID and visible swatch agreed with the saved filter. The client turned the mask on and off without changing the saved draft, set hue center to 42.5 and lightness range to 33, then set the saturation adjustment to +23. Expanding the selection controls moves the adjustment sliders lower in the inspector. The connector checks both layouts and the exact numeric popup before typing.

A second pick produced a near-neutral color with an unavailable hue range. Studio stored a 50% hue range without softness and a 1% saturation range. The first verification did not recognize those defaults. The connector now checks the neutral state and distinguishes a pale fill from the light selection border. The client switched between both samples by ID, restored the first through Reset Selection and removed the second through Delete Selection. Reset affected both the adjustments and the selection ranges. Removing the last sample can leave an empty HSL filter.

### Standard swatches

The test stored a +7 hue adjustment on all eight swatches to read their native range defaults. Blue accepted a hue width of 9.5. The client set Yellow to 10.4, reset its range, switched its mask on and off and confirmed that +7 remained on all eight colors. The saved range metadata changed only for the target color. On a custom sample the client set lightness +14 and saturation softness 20. The selection reset arrow restored the original softness of 15 while leaving lightness at +14. This is separate from Reset Selection on the sample's context menu.

Use `dji_hsl_sample` with `color` for standard ranges and `sample_id` for custom ones. The inspector must have room to show the preview switch. For colors without a saved selection the connector supplies measured Studio 1.2.46 defaults. Only the Spanish layout at 100% Windows scaling was exercised in this test.

Use `dji_hsl` with the selected clip ID. Values are integers from -100 to 100. A selection checks the white ring around the swatch and compares all three live slider levels to the saved preset. Studio can reset a preset on a double click. The connector waits through the Windows double click interval before retrying a selection.

| Swatch | Saved preset | Test hue |
|---|---|---|
| Red | 4 | 12 |
| Orange | 5 | 21 |
| Yellow | 6 | 22 |
| Green | 7 | 23 |
| Cyan | 8 | 24 |
| Blue | 9 | 25 |
| Purple | 10 | 26 |
| Magenta | 11 | 27 |

Red also stored saturation -13 and lightness 14. Reset on Orange left all other samples unchanged. Cyan accepted hue -10, saturation 17 and lightness -11. Disabling HSL and enabling it again preserved those levels. Reset All returned all eight colors to zero. The preset values in `dji_read_project` use the units of the inspector. Custom samples and advanced selection ranges have a separate check.

For a custom swatch, `dji_read_project` reports `hsl.samples` in saved order. Each entry has a native ID, RGB, three adjustment levels and nine selection values. The hue strip starts at magenta. A saved hue center of 0.175 displayed as 42.5 in Studio. The same custom sample showed hue range 12.5, saturation softness 19 and hue adjustment +21. Studio's sampled RGB matched the swatch but differed from the individual pixel in the captured player.

## Adjust > Apply to all

`dji_apply_color` takes the selected source `clip_id`, a `section` and the complete ordered list `clip_ids` including the source. It uses Studio's own button. The list confirms the full scope and cannot be used to select a subset. Show one video track and all native titles and independent soundtracks. Include video IDs only. The operation overwrites that section on every destination, including advanced settings. A backup precedes the click.

With `preview=true`, the tool opens the section and returns a source summary and `different_clip_ids` without clicking Apply to all. It compares saved settings including curve tangents, custom HSL samples and both grading modes. A preview is a snapshot. Check the selection and source again if the project changes before the actual call.

On a two-shot MP4 and MOV track at 30 fps, a separate WAV spanned the cut. The stdio client edited the MOV and set its scale to 82%. It then copied each section independently to the MP4 at frame 180. Each preview identified the MP4, each copy passed the saved project checks and each repeat returned `unchanged`. The scale remained specific to the MOV and the soundtrack stayed intact.

| Section | Saved result |
|---|---|
| `basic` | Contrast +11 via the footer button |
| `hsl` | Red hue +17 |
| `wheels` | Primary Lift red 0.11 and an empty Log filter on the destination |
| `curves` | Green point at input 0.5 and output 0.59765625 |
| `beauty` | Smoothing 12 with the shared native Beauty asset |
| `filter` | Aerial A01 at 80% with two new distinct filter IDs |

The first clip had exposure +11 and the second had 0. Applying HSL copied Red hue +31 without copying exposure. Applying Curves copied a green point (0.48047, 0.66992) and its control handles. A repeated request detected identical curves and skipped the click. Further tests copied Green hue -9 and then restored both HSL and Curves to their original values across the two clips. The server compares the saved section on every shot and checks the rest of the project summary after the notification disappears.

## Adjust > Color wheels

Use `dji_wheels` with the selected video clip ID. Select `action="primary"` before editing the Primary wheels. The tool refuses Primary edits while the Log controls occupy those positions. In `dji_read_project`, `wheels` comes from Studio's PrimaryWheelsFilter and `log_wheels` comes from LogWheelsFilter. Use `action="status"` to check the active panel and both sets of saved levels. The numbers below were entered individually in the inspector. Each row has an independent set of controls.

| Wheel | Red | Green | Blue |
|---|---|---|---|
| Lift | 0.11 | -0.12 | 0.13 |
| Gamma | 0.14 | -0.15 | 0.16 |
| Gain | 0.17 | -0.18 | 0.19 |
| Offset | 0.20 | -0.21 | 0.22 |

Through stdio the mode went from Log to Primary, Log and Primary again. Individual resets cleared Lift, Gamma, Gain and Offset separately. Setting Lift to (0.11, -0.08, 0.09) survived disabling and enabling the group. Apply to all propagated all twelve RGB fields. Reset All cleared the group.

The left arc on Lift stored saturation (`s`) of 0.03 and the right arc stored luminance (`y`) of -0.03. Studio shows these amounts in hundredths. The mode selector is verified from the live menu. A mode change alone did not add a separate Log filter to the test draft.

### Log grading

Select `action="log"`, then include `mode="log"` on individual edits. A change to one Offset preserves the other. The checkbox and Reset All in the header affect both modes. Use `reset` with a wheel name to clear one wheel. D-Log M recovery has separate controls.

At frame 180 the stdio client entered these values in the Log panel on a MOV after an MP4 with an independent WAV. It checked the saved project between individual channels.

| Wheel | Red | Green | Blue |
|---|---|---|---|
| `shadow` | 0.11 | −0.12 | 0.13 |
| `midtone` | 0.14 | −0.15 | 0.16 |
| `highlights` | 0.17 | −0.18 | 0.19 |
| `offset` | 0.20 | −0.21 | 0.22 |

With Primary Offset red at −0.25 and Log Offset red at 0.20, the preview identified the other shot and reported both sets of levels. Apply to all propagated both sets, including the arc changes. Applying a reset grade cleared the other shot. Disabling and enabling the header switch retained the levels. Reset All cleared both modes and kept the switch on. The tool clicks the arrow once and waits for persistence. Repeating the click during a slow save previously toggled the checkbox after the arrow became inactive.

Individual resets cleared Shadow, Midtone, Highlights and Offset in order, preserving all other wheels. The checked sequence passed again after Undo. For an individual arrow that consumes a click without saving, the connector checks the selection, mode and unchanged values before a single retry.

A separate test copied a Log-only grade to the other shot. Studio also created an empty Primary filter there. The connector compares both groups of channels and treats an empty counterpart as the default. Undo returned the draft to its previous state.

### Wheel gestures

For a precise RGB value use `action="set"`. For a gesture, `values` specifies a distance in pixels at 100% scale. Tint starts at the visible dot, which can move away from the center after a numeric edit. If the dot cannot be identified, the tool stops before dragging. Positive X goes right, positive Y goes down. On the arcs, positive `up` goes toward the top of the control. Studio determines the amount. Check the returned values before another gesture.

| Action | Values | Verification |
|---|---|---|
| tint | `{"x": 12, "y": -8}` | Gamma stored RGB (0, -0.01, 0.01), with unchanged S and Y |
| saturation | `{"up": -20}` | Only S changed on Lift, ending at -0.03 |
| luminance | `{"up": -20}` | Only Y changed on Lift, ending at -0.03 |
| saturation | `{"up": -25}` | Gain S -0.03 |
| luminance | `{"up": 28}` | Offset Y 0.04 |
| Log tint | `{"x": 12, "y": -6}` | Shadow RGB changed to (0.06, −0.14, 0.08) from the values above |
| Log saturation | `{"up": 26}` | Only Midtone S changed to 0.03 |
| Log luminance | `{"up": -28}` | Only Highlights Y changed to −0.04 |

On an eight-second OSV with a dashboard, the installed stdio connector set Log Midtone blue to −0.12 and undid the edit. A Primary Gamma tint drag from neutral then stored RGB (0, −0.01, 0.01). Each Undo restored every saved node by ID. Studio can reorder nodes and regenerate the draft signature. The dashboard, export queue and source file size and modification time stayed unchanged.

### Repeat the live color test

Use the disposable EditBench fixture described in the timeline test with default Basic, Curves, HSL and Wheels settings, no custom samples and no first-use tips. Run `uv run python tests/live_studio.py --edit-scratch-project 123 --color` with its actual project ID. The test edits the first shot, previews the two sets of grading wheels, applies three groups across the track, checks the destination and restores the default settings. It compares both saved clip summaries afterward. Interrupting the test may leave partial changes.

## Speed inspector

With one visible video track, supply the selected `clip_id` to `dji_speed` and `dji_speed_curve`. Studio adds a speed badge next to the perspective selector. The connector groups the controls by clip and checks that other shots keep their settings and durations. Trimming and retiming can shift later clips.

| Shot | Constant rate | Saved timeline in seconds |
|---|---|---|
| First | 2 | [0, 1.5], [1.5, 7.5] |
| First | 1 | [0, 3], [3, 9] |
| Second | 0.75 | [0, 3], [3, 11] |
| Second | 1 | [0, 3], [3, 9] |

At 1x Studio can retain the constant-speed mode flag. Check the multiplier and duration when comparing with an untouched source.

The following presets were tested through stdio on the second shot, with six seconds of source footage and a start at timeline second 3. Studio saved the following points and end times. Other material or frame rates may give different results.

| Preset | Rates in source order | Timeline end (s) |
|---|---|---|
| montage | 1, 1.2, 4, 0.5, 1, 1 | 8.233 |
| hero_moment | 1, 1.2, 4, 0.5, 0.5, 4, 1.2, 1 | 7.233 |
| bullet_time | 4, 4, 0.5, 0.5, 4, 4 | 5.933 |
| jump | 0.5, 0.5, 4, 0.5, 0.5 | 9.933 |
| fast_in | 4, 4, 1, 1 | 6.500 |
| fast_out | 1, 1, 4, 4 | 6.533 |
| custom | 1, 1, 1, 1, 1 | 9.000 |
| none | No variable-speed points | 9.000 |

### Timeline speed menu

On the eight-second Free View OSV with Videotape and the General dashboard, the speed label opened the Speed panel without scrolling the inspector strip. A second press on its arrow opened a seven-row menu. `dji_speed` with `via="timeline"` checked the captions and current check mark twice. Reading the menu closed it without changing the saved project.

| Label | Rate | Recorded duration in seconds | Audio filter disabled |
|---|---:|---:|---|
| Slow | 0.1× | 80 | Yes |
| Slow | 0.2× | 40 | Yes |
| Slow | 0.5× | 16 | Yes |
| Normal | 1× | 8 | No |
| Fast | 1.5× | 5.333 | Yes |
| Fast | 2× | 4 | Yes |
| Fast | 10× | 0.8 | Yes |

The starting speed was 0.5× for six choices. For the 0.5× row, the client started at 0.2×. Selecting Normal removed the label. Each Undo restored the previous saved nodes. The effect, dashboard, source interval and framing remained unchanged. The audio column reports Studio's saved filter flag only.

To repeat the menu checks, use an expendable EffectBench project with the single eight-second OSV at 30 fps. Apply Videotape and enable General. Set the rate to 0.5× through the inspector, select the shot and pause on frame zero, with the full labels visible. Run `python tests/live_effects.py --edit-scratch-project ID --badges`. Keep Studio open during the test so it retains Undo history.

### Constant speed slider

Use `dji_speed` with the selected clip ID to read its rate and slider position. Use `slider_percent` to click the nonlinear slider. The connector checks the adjacent multiplier field, actual position, saved source interval, resulting duration and changes to other clips. At 100% Windows scaling the following tests ran on the same mixed track, with Undo after each change.

| Clip | Requested slider % | Actual % | Saved rate | Duration (s) |
|---|---|---|---|---|
| OSV | 0 | 0 | 0.1× | 317.633 |
| OSV | 10 | 11.1111 | 0.6× | 52.933 |
| OSV | 20 | 20 | 1× unchanged | 31.733 |
| OSV | 40 | 40 | 2× | 15.867 |
| OSV | 100 | 100 | 64× | 0.467 |
| MOV | 50 | 50 | 3.5× | 1.133 |
| MP4 | 30 | 30 | 1.5× | 2 |

The numeric field saved 0.15× with a duration of 211.767 seconds. It also accepted 64× but clamped a request of 100× to 64×. The connector now rejects rates above 64 before editing. A fast clip can become too short to select. Increase timeline zoom with `dji_zoom` or use Undo. To repeat the slider tests on the disposable project described below, run `python tests/live_mixed.py --edit-scratch-project ID --slider`.

### Flat and mixed video tracks

At timeline zoom 17, the three-second MP4 occupied 38 pixels. Its source label extended beyond the end of the clip in the accessibility tree. On flat and mixed tracks the connector uses the leading icon area for both the click and the selection outline. It cross-checks the header spacing against saved clip times and rejects clips narrower than 22 pixels on multi-clip tracks. If necessary, increase the zoom and scroll to the first clip. On this fixture all three selections were verified in sequence without moving the playhead from frame zero.

On a track containing a four-second MOV and a three-second MP4 the client retimed the MP4 to 0.75×, then tested the MOV at 2×. The native speed badge appeared before the filename. Selecting either clip still worked. Undo after each test restored the initial summary.

The next test inserted a Camera View OSV between the two flat clips. Each row represents a separate edit from the same baseline. The connector switched selection to another clip and back while the speed badge was present, checked the saved settings and verified the full summary after Undo.

| Selected clip | Rate | MOV range (s) | OSV range (s) | MP4 range (s) |
|---|---:|---|---|---|
| Baseline | 1× | 0–4 | 4–35.733 | 35.733–38.733 |
| OSV | 2× | 0–4 | 4–19.867 | 19.867–22.867 |
| MOV | 2× | 0–2 | 2–33.733 | 33.733–36.733 |
| MP4 | 1.5× | 0–4 | 4–35.733 | 35.733–37.733 |

On the MOV, Montage changed the clip end from 4 to 3.5 seconds. Moving the third point to 7× saved its time as 1.59375 seconds and shortened the clip to 3.233 seconds. Both following clips shifted. Two Undo operations restored the initial timeline, including the OSV source and camera settings.

To repeat, use a disposable InsertBench project containing these three source lengths in order at 30 fps. Use one contiguous track with no markers or transitions, enable the magnet and show all three clip headers at 100% Windows scaling. Run `python tests/live_mixed.py --edit-scratch-project ID` with its project ID.

### Speed graph navigation

On the four-second MOV with Montage selected, the client operated the zoom buttons and the separate graph slider. Each plus step from zero added 1× to horizontal magnification. The slider also produced intermediate values. The native scrollbar spans 248 pixels at 100% Windows scaling. The connector checks its width against the current zoom, drags it to a known end, then positions it for the requested source time.

| Zoom | Magnification | Requested source time | Estimated visible source seconds |
|---|---|---|---|
| 33 | 3.97× | 2.4 | 1.903–2.911 |
| 67 | 7.03× | 3.2 | 2.919–3.488 |
| 100 | 10× | 0 | 0–0.4 |
| 100 | 10× | 1.6 | 1.403–1.803 |
| 100 | 10× | 4 | 3.6–4 |

Each navigation operation preserved the saved project summary. The returned range is a pixel-based estimate. The two endpoints constrain centering near the beginning and end of the source.

### Seek in a speed graph

Use `dji_speed_graph` with `action="seek"` and either a source time in seconds or a zero-based point index. The connector checks Studio's vertical cursor, the selected handle for a point request, the paused frame and the unchanged draft. The graph cursor is a pixel estimate. At higher magnification it also depends on the scrollbar position. Use the actual returned `frame` for timeline operations.

On an eight-second Free View OSV at 30 fps with Jump, the timeline ended at frame 277. Seeking to source seconds 1, 3, 5 and 7 produced frames 60, 131, 150 and 218. Selecting the five points produced the following results at both 1× and 10× graph magnification.

| Point index | Source seconds | Rate | Timeline frame |
|---|---:|---:|---:|
| 0 | 0 | 0.5× | 0 |
| 1 | 1.6 | 0.5× | 96 |
| 2 | 4 | 4× | 141 |
| 3 | 6.4 | 0.5× | 182 |
| 4 | 8 | 0.5× | 277 |

At 10×, requests for 0.01, 3.25, 4, 6.45 and 7.99 seconds produced frames 1, 134, 141, 185 and 277. The last of these landed at the exclusive end. When `at_clip_end` is true, step back before editing the current shot. Selecting a point can highlight Custom while the saved Jump preset stays intact. The status command reads these two states separately.

To repeat the unzoomed checks, open only the disposable EffectBench project with the Jump preset on its single eight-second OSV. Select the shot, set the graph zoom to zero and pause on frame zero. Run `python tests/live_speed_graph.py --edit-scratch-project ID --seek`.

### Editing with graph zoom

On the MOV, the client opened Montage at 10× horizontal magnification. Selecting a point can recenter the graph. The connector waits for the selected red handle, checks the scroll position and then drags. It compares the saved time against the effective source seconds per pixel.

| Operation | Requested | Saved | MOV end |
|---|---|---|---|
| Move | 1.6 s, rate 7× | 1.5999 s, rate 7× | 3.233 s |
| Add | 1.55 s | 1.550151 s, rate 3.83× | 3.5 s |
| Remove | Point 3 at 2.4 s | Five remaining points unchanged | 2.633 s |

The inserted point and the next point were less than 50 ms apart. At slider level 33 (3.97×), a separate horizontal and vertical move took point 3 from 2.4 s at 0.5× to 2.549492 s at 0.75× for a request of 2.55 s. Moving the first and last points independently to 2× kept their source times at 0 and 4 seconds. The MOV ended at 3.2 and 3.3 seconds respectively. After each edit, Reset restored the original Montage points, source ranges and timeline, including the two following clips. To repeat the 10× edits on the disposable InsertBench fixture, run `python tests/live_mixed.py --edit-scratch-project ID --speed-graph`. The test leaves Montage on the MOV.

The same 4× to 7× edit at 10× horizontal magnification on the middle OSV moved the point from 12.706026 to 12.705833 source seconds. The absolute time shift was 0.193 ms. The earlier unzoomed test on the same source interval shifted it by 49.632 ms. These are measurements from two specific edits. Studio shortened the middle shot from 27.833 to 25.9 seconds. Reset restored the full Montage summary.

### Custom speed graph

Choose the custom preset, open `dji_speed_graph` with the selected OSV ID, then call `status`. Controls use zero-based indices and seconds from the source in point. For zoomed edits use 100% Windows scaling. Studio rounds dragged positions to its graph pixels. Inspect the returned values before another edit.

| Command | Observed result |
|---|---|
| status | Five 1x points at 0, 1.5, 3, 4.5 and 6 seconds |
| move | Point 2 to 2.7 seconds at 4x saved 2.695312 seconds at 4x |
| zoom_in, zoom_out | Zoom 0 to 11.1111 and back, points unchanged |
| remove | Removing point 2 left four points |
| add | Adding at 3 seconds restored five points |
| move | Point 1 to 0.5x changed the timeline end from 9 to 10.133 seconds |
| move | Last point to 2x preserved its source time of 6 seconds |
| reset | Restored the five original points and the 9-second timeline end |

The plus and minus share a button. The connector checks the graph cursor and symbol before pressing it. It rejects removal of an endpoint and edits that would cross neighboring points.

### Editing built-in speed graphs

On a vertical OSV with two Camera View regions and four framing keys, the MCP client moved point index 2 to 7× on each built-in curve. Studio switched to Custom on every edit. Reset restored the name, original points and full saved timeline summary each time. The region nodes matched the original data after each move and reset.

| Starting preset | Original timeline end (s) | Edited end (s) | After Reset (s) |
|---|---:|---:|---:|
| montage | 27.833 | 25.900 | 27.833 |
| hero_moment | 22.733 | 20.933 | 22.733 |
| bullet_time | 15.633 | 9.333 | 15.633 |
| jump | 36.733 | 33.133 | 36.733 |
| fast_in | 18.700 | 8.333 | 18.700 |
| fast_out | 18.933 | 17.133 | 18.933 |

For Fast Out, adding a point at 6.35 source seconds saved a fifth point at 6.328197 seconds. Removing interior point 1 and point 2 in separate trials left three points and changed the timeline end to 12.300 and 21.833 seconds respectively. Reset after each operation recovered the original preset and points. Selecting a point can highlight Custom while the saved preset is still Fast Out. Before pressing minus, the client verifies a red handle at the target, the graph cursor and the button symbol.

For Montage the vertical drag changed the point time from 12.706026 to 12.656394 source seconds. Point verification allows graph pixel rounding while requiring the other points to match. The client also zoomed in and out on this preset. These checks cover an uninterrupted editing session. After reopening, inspect the returned preset and points when resetting a Custom curve.

After choosing None the shot returned to 31.733 seconds at 1×. Studio retained constant-speed mode (1) instead of the original untouched flag (0). This was the only change in the timeline summary. All four original framing keys matched at full precision.

Use the same NativeCreateBench fixture as the Camera View region test, with enough space on the timeline for the longest curve. Run `python tests/live_speed_graph.py --edit-scratch-project ID` with that project's ID.

## Beauty inspector

`dji_beauty` operates the selected OSV. It compares all fifteen accessible slider values with the saved filter, including rows clipped by the inspector. The bottom fields can sit under Studio's fixed footer, so the connector scrolls the panel before entering the final values. Settings can be saved on shots where there is no visible face. These checks cover saved settings and do not assess detection or the visual result.

| Group | Fields in inspector order | Test levels |
|---|---|---|
| Skin | smooth, brightness, tan | 11, 12, -13 |
| Face | slim_face, eyes, eye_bags, nose, mouth, teeth, chin | 14, 15, 16, 17, -18, 19, -20 |
| Makeup | lipstick, blush, eyebrows | 21, 22, 23 |
| Body | legs, head | 24, 25 |

In a 1706 × 960 window, the slider list extended beyond the visible panel. The maximum preset and a single request setting mouth to −13, legs to 22 and head to 17 matched the saved values. The connector distinguished the timeline zoom slider from those rows and checked the visible positions after scrolling.

The 100% scale test used a fresh MCP client on a paused Free View OSV. Status found no highlighted preset. Previewing Maximum listed the twelve levels it would change. Applying Maximum highlighted its tile and stored the expected fifteen levels. A preview of `reset_field` for `lipstick` listed only that level. Double-clicking the text label below the fold cleared lipstick and the tile highlight while preserving the other levels. Double-clicking the track itself can change the level instead.

The `slider` action clicked Head at 75%, Tan at 25% and Smoothing at the far left. Studio stored 75, −49 and 0, respectively. The signed Tan slider uses the same 79-pixel travel as the unsigned controls. The connector checks the label and slider in the visible area above the fixed footer before sending the gesture. Disabling the group, reading its status, enabling it and resetting all levels succeeded.

The four buttons `minimum`, `default`, `medium` and `maximum` stored smoothing levels 10, 20, 40 and 55 respectively. Each test compared all fifteen levels. The maximum preset survived a disable/enable cycle. After Reset, a single Set request changed smooth to 8, mouth to -9 and head to 21, including the field under the footer. The `beauty` section in `dji_apply_color` copied those three settings to the second clip.

## Camera View region keys

On a vertical 30 fps OSV shot, the Spanish first-use tutorial added a type 3 region at frame 90. The toolbar diamond removed it. A fresh client added a region at frame 300, added another key at 330 and inserted a third at 315. Studio kept the region at seconds 7–13. A separate key at frame 30 created a region clipped to seconds 0–4. The connector distinguishes the region symbol, plus and minus at 100% scaling. It compares all other raw group nodes and retained keys after a change. Removing a key from a pair preserved the first key. Removing the final key of each region restored the original shot summary.

In the same region the client used `dji_view` at frame 315 to change yaw, pitch, roll, FOV and distortion, test both zoom buttons and select Wide, Spherical Correction, Ultra Wide and Asteroid. Undo restored the complete shot summary after each test. The initial yaw was 116.09°. A ten-pixel drag saved 126.1°, matching the field's one-decimal display. The tool now checks the requested increment against that display. Zoom also changed distortion.

The previous and next arrows navigated from frame 315 to 300 and back. At frame 307 all seven animation choices saved the expected outgoing code on the key at 300. Returning to Smooth restored the original shot summary. The connector refuses Apply All for regions.

### Splitting and trimming Camera View regions

A 30 fps OSV had a blue region at [30, 210) with keys at 60, 120 and 180. After splitting at 104, the new right shot retained all three keys at relative frames −44, 16 and 76. Adding a key at timeline frame 150 updated only the right region. Undo restored the independent copies and then the original shot.

A separate split at 120 placed frame 60 in the left preview and 120 and 180 in the right preview. With the main track magnet on, trimming the left side at 121 left the region visible at [0, 89), with only frame 59 visible. Trimming the right side at 30 hid the entire region. The saved source timestamps, poses, easing, inactive perspectives and linked General dashboard matched the originals in all three trials.

At zoom 37 on the split at 120, the MCP moved the right key from 180 to 165. After Undo it moved the left key from 60 to 75. Each move checked the visible part of the blue bar, the source time of the moved diamond and the unchanged key channels, including the hidden keys. The connector checks the outer portions of an antialiased selection border separately because a bright thumbnail can lighten its middle. Both Undo operations restored the exact saved draft.

### Selecting a Camera View shot

At zoom 20, a direct click over the blue bar moved the playhead from 315 to 104. The connector now uses a selection rectangle for shots with regions. Clearing and reselecting the same shot at 315, 520 and 30 kept each requested frame, both regions and all four saved keys intact.

### Reset all Camera View regions

At frames 520 (outside both regions), 315 (on a key) and 307 (between keys), the circular arrow cleared both regions on the shot. Each preview listed the same four keys at 30, 300, 315 and 330. After confirmation, neither region remained in the saved project nodes. Undo recovered both original groups, all full-precision values and the original project summary after each test.

To repeat, select the disposable NativeCreateBench shot described below and run `python tests/live_regions.py --edit-scratch-project ID --reset`. The reset test requires the complete shot to be visible. It does not drag the handles.

The split at 120 produced two independent reset targets. On the right, frame 150 was inside the blue bar and the reset preview listed one hidden key. On the left, frame 15 was outside the blue bar and the preview listed two hidden keys. Each confirmed reset removed only the selected region and its three keys. Undo restored the exact saved nodes. After trimming the right shot past the end of the blue bar, Studio dimmed the reset arrow and all three saved keys were outside the shot. The MCP preview reports this case as unavailable.

### Blue region handles

On the eight-second shot split at 120, the right clip's end handle moved from 210 to 195. The left clip's start handle moved from 30 to 45. Each operation preserved the opposite, hidden edge and every saved key. The connector checks the changed edge against both the region node and the channel reference.

On the same vertical Camera View shot, the connector moved both ends of each region independently. At 30 fps and zoom level 37 the full 952-frame shot occupied approximately 1,897 pixels.

| Region | Timeline edge | Observed frames |
|---|---|---|
| Second | Exclusive end | 390 → 360 → 390 |
| Second | Start | 210 → 240 → 210 |
| First | Exclusive end | 120 → 150 → 120 |
| First | Start at the shot boundary | 0 → 15 → 0 |

At lower magnification, a drag missed by one frame. At level 37 two consecutive pixels showed frame 390 during a drag, yet releasing at the first saved frame 389. The client now checks the live frame during the drag, makes bounded horizontal corrections and compares the saved result with the requested frame. All four round trips restored the original group data, including the full-precision values of all four keys.

To repeat, use a disposable project named NativeCreateBench with one normal-speed 31.733-second Camera View shot at 30 fps. Use regions at frames 0–120 and 210–390 with keys at 30 and 300, 315, 330 respectively. Show the full shot with approximately two pixels per frame. Run `python tests/live_regions.py --edit-scratch-project ID` with the test project's ID.

### Drag framing keys in time

On the Camera View fixture, the MCP client moved the middle key from 315 to 320 and back. The two outer keys moved from 300 to 285 and from 330 to 345, then returned to their original frames. The only key in the first region moved from 30 to 45 and back. All four round trips restored the native groups. The repeatable test above includes these moves.

In Free View the same shot had two temporary keys at frames 180 and 270. Studio used white diamonds and a red selected diamond with a pencil. The client moved the first to 210 and back, then the second to 240 and back. Verification allowed only the timestamp to change in the raw keyframe channels. The connector also compared the complete project summary after substituting that timestamp.

### Camera View over a soundtrack

The test used a MOV, a 22-second OSV and an MP4 with an independent WAV at frames [224, 374). At 30 fps and zoom level 39 the OSV occupied about 2.4 pixels per frame. Adding a key at 300 created a blue region at [210, 390). The client moved the diamond to 330 and back, the left handle to 240 and back, and the right handle to 360 and back. Each round trip restored the saved project summary.

At this zoom three neighboring pixels could display frame 210. Releasing at the last one saved 211. The connector rejected that result and now prefers the middle pixel when it finds three matches. A fresh stdio session reproduced all four handle positions exactly.

The client then added a key at 340, changed its pitch from the displayed −26.8° to −20.8° and removed it. Removing the last key at 300 cleared the region. The saved project matched the state before creating the first key, including both flat shots and the soundtrack.

## Smart Tracking in Direction Lock

On an eight-second OSV at 30 fps, the Spanish Video inspector showed Smart Tracking beside the player toolbar at a window size of 1706 × 960. The connector includes this row in the search. With a black player capture, a standard Studio snapshot at frame 150 returned a usable 1920 × 1080 JPEG. A normalized target box from that frame passed preview and Cancel without changing the saved draft.

Starting the pass at 150 produced 90 distinct samples through frame 239, source seconds 21 through 24. Studio created one type 2 group under the Direction Lock keyframe channel. Free View, Camera View and dashboard data stayed intact. The delete button at 175 held the pose of sample 25 as a static view (5.82° yaw, −2.51° pitch). The verifier checks this pose when removing the last Direction Lock group. Undo restored the exact saved draft with its 90 samples.

At frame 175, `dji_tracking_view` changed displayed yaw from 5.8° to 8.8°. All 90 samples shifted uniformly by 2.98326° and the other four channels stayed fixed. Undo restored the path. At timeline zoom 18, the start handle snapped to 179 when asked for 180. The connector rejected the mismatch. Replaying that draft through the updated verifier reported both frames. At zoom 24, trimming the start to 180 left 60 active samples. Restoring it to 150 recovered the original draft. Moving the end to 210 and back to 240 also restored every sample and the original draft.

Repeating the same box produced only 65 samples. Studio had stopped at 215 and the draft stayed there. The result was partial. The verifier identified [215, 240) as the remaining range when replaying the draft. A new snapshot at 215 and an updated box produced the other 25 samples in a second group. The first 65 were unchanged. The join measured +0.44° yaw and +0.02° pitch with no change in roll, FOV or distortion. This measures the saved motion and does not establish visual continuity.

### Manual framing around a Direction Lock path

An eight-second shot had a 72-sample path at [150, 222). The connector reported [222, 240) as the remaining range. In the gap before tracking, the inspector added keys at frames 60 and 105. The first yaw changed from 2.9° to 6.9°. A player drag of 14 pixels right and 8 up on the second key produced 10.0° yaw and −4.4° pitch. At zoom 24, dragging its diamond moved it to frame 115. Removing that key preserved the adjusted first key. Undo recovered the moved key. The 72 samples, inactive perspectives and dashboard stayed intact.

From frame 80, the previous arrow navigated to 60 and the next arrow to 115. Back at 80, Linear changed only the first outgoing key. Apply to all propagated Linear to both keys and all 72 tracking samples. On a short inspector the tool reveals the grid, checks the selected tile, waits for Studio’s notification to close and returns to the top. The saved paths matched the confirmed preview.

Adding another key at 234 left a short gap after the path. At frame 227, Smooth applied to all 72 samples of the preceding path and preserved every manual key. With the playhead at 80, the reset preview listed 60 and 115 before the third key was added. A later preview at 175 listed 60, 115 and 234. Both resets cleared the listed keys and the path, restored the default static view and preserved the other perspectives. Undo recovered the saved samples and keys after each reset.

### Reset tracking and manual keys in Free View

On the same source, a Free View pass saved all 90 samples from frame 150 through 239. Adding a key at 80 changed the reset scope to `all_tracking_and_manual_keys_on_clip`. The preview listed one manual frame and 90 recorded samples. The confirmed reset cleared both and returned to a neutral static view with 60° FOV and distortion 1.

### Split through a Direction Lock path with a General dashboard

On a 30 fps shot with 79 recorded samples at [150, 229), the preview at frame 180 predicted [150, 180) on the left and [180, 229) on the right. After Split the connector found all 79 samples in each half. The right copy had independent IDs for the path, the three perspectives and their keyframe channels, and the dashboard. The left copy retained its IDs. Both copies preserved every recorded value, the inactive views and the complete dashboard settings. A read on the right returned 49 visible samples and 79 recorded samples. The join used frames 179 and 180.

An inspector adjustment introduced +3.01380° yaw on only the right copy. The visible yaw step went from +0.24490° to +3.25870°. On both passes the inspector corrected −3.0°, leaving +0.25870° at the cut. In the repeated test `dji_tracking_join` identified +0.24490° of original motion, measured +0.01380° remaining error and proposed no further correction. The pitch step stayed at −0.15339°. Comparing frames 176 through 183 showed no changes to any other step. These measurements come from the saved poses.

## Smart Tracking on consecutive shots

`dji_smart_track` takes the clip ID and expected timeline frame from its own preview. Use a paused, selected Free View shot. The tool checks both the saved clip under the playhead and the selection outline before starting. On a multi-clip track the tool refuses a missing or stale ID or frame.

| Start frame | Source interval | Native result |
|---|---|---|
| 0 | 13 to 16 seconds | 90 samples. The other shot retained its framing key. |
| 90 | 16 to 22 seconds | 180 samples. The first shot retained its 90-sample group. |

Both runs tracked the same roof on either side of a cut. Each group replaced one framing key. Studio temporarily disabled the empty Beauty filter on the tracked shot. Saving the second track re-enabled the empty filter on the first. The response lists the affected clip IDs in `beauty_changes`. The guard compares the remaining project summary, including the other group's ID, range, sample count and endpoints.

Undoing a tracking pass took two history entries in this test. The first undo left a static view. The second brought back the original key. Read the project between history actions. A saved group proves that tracking ran, but a person or agent should still review framing throughout the range.

A second test started on the Speed tab of a single eight-second OSV shot. The client confirmed the visible clip header, switched to Video and began tracking at frame 120. Studio saved 120 samples on the second half of the shot, source seconds 20 through 24, leaving the first four seconds untracked.

### Smart Tracking on an OSV between flat shots with music

The test used a MOV, OSV and MP4 at 30 fps with a separate five-second WAV. The client changed the OSV from Camera View to Direction Lock and Free View. The visible perspective label and complete saved summary were checked after each change. The two flat clips and the audio track retained their original IDs, timing and settings.

A native Smart Tracking preview at frame 960 identified 112 available frames before the cut to MP4. Selecting a treetop in the player produced 112 distinct samples at [960, 1072), with no missing frames. Coverage measures the recorded sample positions. Review the player separately for framing quality.

At timeline level 35, the OSV occupied 1,453 pixels over 952 frames. A direct initial drag aimed at frame 990 landed at 988. The verifier caught the mismatch. After undoing that edit the client used the live frame indicator to refine the final few pixels before release. It moved the start from 960 to 990 and back, then the end from 1072 to 1042 and back. The two trims each left 82 active samples. After each restoration, all 112 original samples and the full tracking node matched the original.

At frame 1000 a first Delete Smart Tracking click did not change the saved project. The tool reported an unconfirmed action. After checking that the group and selection remained intact, a second call removed just the requested group. Undo restored the complete group and project summary. A client should always read the project and confirm the selected range after an unconfirmed command.

### Starting and removing tracking with titles and sound

The native fixture contained a normal-speed eight-second Free View OSV at 30 fps, a three-second title and five seconds of independent WAV audio. At frame 120 the client previewed a tree in the 949 × 534 player, drew the target box, checked the multiplier and cancelled. It compared the saved draft and playhead before starting a real pass. At frame zero the title was visible. A second target clear of the text produced another 120-frame pass ending at the first group's boundary. Both passes preserved the title, its style and transform, the audio filters and all assets.

The later group held 121 recorded keys. Its last two timestamps were 23,966,667 and 23,999,967 microseconds with an exclusive source end of 24,000,000. The last pose maps to the excluded end frame. The connector keeps this pose in the recorded path and reports `coverage.terminal_sample_us` for it. It requires the previous sample on the last frame, a frame-aligned interval and an extra key within 0.1% of a frame of the end. A missing interior frame still makes coverage partial. Rechecking the actual saved group gave 120 distinct playable frames and no gaps. Seeking to indices 119 and 0 landed at timeline frames 239 and 120.

With the playhead at frame 45 the native Delete Smart Tracking control selected frame 59 inside the first range and removed only that group. The second group retained all 121 keys. Undo restored the complete layered draft. Select the video alone before starting or removing tracking and show the whole timeline from zero.

At the same zoom the client dragged the second group's start from 120 to 150. In a separate trial it dragged the end from 240 to 210. Each saved change left 90 active samples and 121 recorded keys. Undo restored the complete path between trials.

For a subject change the client shortened the first group at frame 60. The returned preview and a fresh preview matched. Studio tracked the solar panels on a roof from 60 through 119, preserving the original 241 keys including the 60 hidden by the trim. The three groups contributed 60, 60 and 120 playable frames. The title, WAV, transform, 60° FOV and distortion of 1 were unchanged. The combined yaw and pitch steps at frames 60 and 120 were 0.267° and 5.166°. Review **both** joins before accepting the new framing. A complete track can still introduce a visible jump.

On the original two paths, separate confirmed numeric entries of 1.4° yaw and 0.5° pitch at frame 120 reduced the combined jump from 1.78558° to 0.04379°. The two preceding steps stayed at 0.03977° and 0.03658°. The two following steps stayed at 0.14426° and 0.05915°. All 121 recorded keys on the incoming path shifted uniformly, including the end pose. The first 120 keys and both scale factors were unchanged. Two Undo operations restored the initial two paths.

At frame 45 the Manual Framing reset preview listed both original groups and 241 recorded samples. Confirming the revision cleared the two groups and returned the OSV to its neutral static view. The reset verification compared the other layers, including their raw filters and assets. Undo restored the complete draft with both paths. A stale title format change invalidates a reset preview before a click.

### Smart Tracking above two overlapping sounds

On the MOV, OSV and MP4 sequence the client selected Direction Lock from the timeline label at frame 345, undid the switch, then selected Free View in the inspector. Both actions modified only the OSV perspective. Two WAV clips overlapped at this frame. At a timeline height of 500 pixels the Smart Tracking button was below the visible Video inspector. When needed the MCP scrolls the inspector, rechecks the selection, player geometry, paused frame and project, and searches again for the exact label.

The native tracker followed a building from frame 345 through 455. The result was partial. Studio saved 111 of the 727 available frames and reported no path from 456 to the next cut at 1072. Both soundtracks and both flat shots matched the original. The last preview showed trees obscuring part of the building. Check the recorded coverage before deciding whether to pick a new target.

The client navigated to recorded samples 0, 55 and 110 at timeline frames 345, 400 and 455. The saved yaw readings were 0.3°, 14.0° and 28.7°. The connector rejected a handle drag at zoom 31 because the shot occupied less than 1.2 pixels per frame. At zoom 33 the start handle moved from 345 to 375 and, in a separate trial, the end moved from 456 to 426. Each edit kept all 111 recorded samples, left 81 active and preserved both audio layers. Each Undo restored the entire saved path.

At frame 400 the Video inspector initially hid Delete Smart Tracking below the fold. With the player area 394 pixels high at 100% Windows scaling the connector scrolled to the bottom, read the label beside the bin and removed the single path. During an earlier trial Studio ignored the first press. One repeat is allowed only with an identical saved draft, label location, selected shot, playhead and verified target. Both removal trials after the fix preserved both soundtracks. Undo restored all 111 samples.

### Two ranges on one OSV shot

On that same shot, the client returned to frame zero, confirmed the existing group ID and tracked the roof a second time. Studio stopped at frame 120, preserving the original group in full. The two ranges held 120 samples each. An attempt to start another pass at frame 122 failed before entering selection mode because that frame was already occupied.

The native preview at frames 117, 119, 120 and 122 showed a visible framing change at the join. The saved yaw changed by -1.95 degrees and pitch by +1.43 degrees between frames 119 and 120. The connector returns the adjacent pose changes with their timeline frame. It does not smooth the native paths.

### Split a tracked Free View shot

The native Split button copied both 120-sample tracking groups to each half of an eight-second OSV. Studio assigned new group and channel IDs on the right. The original source positions and every recorded value, including interpolation, matched on both sides. A group can be entirely outside a shot even though its saved reference still spans 120 samples. The connector checks the original and the duplicate against the saved nodes and reports the visible portions separately.

| Cut at 30 fps | Left shot, visible frames by group | Right shot, visible frames by group |
|---|---|---|
| 60 | [0, 60), none | [60, 120), [120, 240) |
| 61 | [0, 61), none | [61, 120), [120, 240) |
| 120 | [0, 120), none | none, [120, 240) |
| 180 | [0, 120), [120, 180) | none, [180, 240) |

Native previews at 1234 × 694 on frames 58 through 62 differed from the unsplit reference by 0.001 intensity levels on average per RGB component, rounded to three decimals. Median optical flow between consecutive frames measured 0.291, 0.333, 0.320 and 0.333 pixels for both versions. The comparison used 1,000 features with a forward/backward error below one pixel after allowing the viewer to settle. These measurements cover the tested scene and cut.

To repeat the edit checks, duplicate the two-range MotionBench fixture as TrackCutBench. Open only that copy, pause with the full shot visible at 100% scaling and run `python tests/live_tracking.py --edit-scratch-project ID --split`. The test previews each split, checks both paths and uses Undo to restore the starting project.

### Change subject after a cut

At frame 60 the original split showed a yaw change of +0.02313° and a pitch change of −0.00895°. Both sides reported the same boundary. Each contained 60 visible samples of a 120-sample path. The earlier shot omitted the hidden internal join at 120. At frame 90, adding two degrees of displayed yaw on the right changed the cut delta to +2.03711°. The other three groups retained all samples and Undo restored all four groups.

The client then selected the first visible green block on the right at frame 90 and deleted its group. All other paths matched the original samples. Studio offered [60, 120) for another pass. A new box on a treetop produced 60 distinct samples without gaps. The two joins measured +0.73069° yaw and +0.24257° pitch at frame 60 and +2.760° yaw and +1.030° pitch at 120. The full queue and three preserved paths were unchanged. Undo restored the state before tracking the tree.

On the same viewer, median optical flow rose from 0.291 to 5.949 pixels at the first join, then fell to 0.383. At the second it rose from 0.281 to 22.391 pixels, then fell to 2.050. A full tracking sample count does not guarantee a smooth handoff. Inspect both sides before exporting.

On the Spanish build the inactive overlay ignored the tracking rectangle. Its dimmed button included the target icon in the OCR bounds. The connector checks the original point against the new label and opens the task panel if the overlay still ignores input. With the panel and selection prompt both visible, the client verified a clear target rectangle and Start button before tracking. It dismissed the remaining panel without selecting a job.

### Choosing a tracking target from a native JPEG

On a paused eight-second Free View OSV the player capture was entirely black. The client passed a new `snapshot_output` to `dji_smart_track` without a box. The tool opened Studio's single-view snapshot dialog, saved a 1920 × 1080 reframed JPEG and returned its image alongside the 868 × 488 player size. The saved file matched a separate native snapshot at the same frame byte for byte. The connector checks aspect ratio to within one viewer pixel and attaches `expected_preview` only for a nonblack image.

A stale token stopped before target selection. With the current token, the client drew a normalized box, canceled, verified the unchanged project, then started a real pass using that same box and token. Studio saved 150 distinct samples on frames [90, 240) at 30 fps. Native snapshots at frames 90, 165 and 239 showed the subject near the lower left throughout those checks, with some drift. This verifies coverage and three rendered frames. Check composition and motion on each recording. The raw player capture can still be black, including the image returned after Cancel.

Undo at frame 239 restored the exact original draft after the real pass. To repeat the preview and cancellation check, use a disposable EffectBench project with one unkeyed eight-second Free View OSV at 30 fps. In single view, run `python tests/live_tracking.py --edit-scratch-project ID --snapshot-output C:/Videos/target.jpg` using a new local filename. The test verifies both the returned JPEG and the saved file, rejects a stale token and cancels a centered test box. It leaves the snapshot on disk and does not start tracking.

### Speed multiplier tracking and Cancel

After drawing the target, Studio displayed a truncated caption. Accessibility exposed the full Speed Multiplier Tracking name and a checkable state. On the same shot and box at frame 60, the client verified both states, the Start button and the separate Cancel button. A preview toggled the checkbox back before cancellation and left the three existing tracking paths, project summary and queue intact.

A real pass with the option enabled reported a previous value of false. After Undo, a second pass with the option disabled reported a previous value of true. The checkbox persisted across Undo. Studio saved 60 samples in each case. The first enabled pass matched every sample of the original normal-speed pass, including the times and easing. Clip speed remained 1× and the timeline stayed eight seconds long. This result does not establish how the option affects other footage or processing speed.

To repeat the two preview checks, split TrackCutBench at frame 60 and remove only the first copied group on the right, leaving [60, 120) open. Pause on that shot and run `python tests/live_tracking.py --edit-scratch-project ID --preview-box` at 100% scaling in Spanish Studio.

### Tracking at constant playback rates

On an eight-second Free View OSV at 30 fps, two Smart Tracking groups held 120 samples each. Changing speed to 2× and then 0.5× left all 240 recorded samples intact. The audio filter became disabled at 2× and stayed disabled at 0.5×. This checks the saved filter flag only.

| Rate | Second group in timeline frames | Test frame | Index within the group | Source seconds | Yaw after numeric input |
|---|---|---|---|---|---|
| 2× | [60, 120) | 90 | 60 | 22 | 9.3° |
| 0.5× | [240, 480) | 300 | 30 | 21 | 5.6° |

At half speed the inspector displayed 4.0°, 4.1° and 4.2° at frames 300, 301 and 302. At frame 301 Studio uses a Smooth pose halfway in time between samples 30 and 31 of the second group. At frame 239, interpolation would need data beyond the first group. The connector refuses that adjustment. At both rates each successful adjustment changed only the selected group's keys. Undo restored the exact recorded paths.

At 0.25×, numeric yaw edits reached 17.3° at frame 873 and 21.4° at frame 955. A horizontal drag at frame 481, a wheel notch at 875 and a six-pixel inspector Zoom adjustment at 482 also passed the saved-path checks. The wheel produced 54.58333° FOV and 0.95833 distortion. Zoom produced 56.1° and 0.97. Each edit was undone before testing the next.

For Smooth paths, measured yaw shifts matched cubic interpolation with centered tangents and zero slope at the recorded endpoints. For a separate Linear test, the first path was shortened to 90 active samples and its outgoing animation set to Linear. At 0.5×, entering 2° at frame 5 produced a uniform shift consistent with the arithmetic mean of samples 2 and 3. Undo restored the yaw, rate, animation and range in four steps.

The connector requires a fixed lens and continuous angles across the interpolation interval and its required neighbors. It never extrapolates beyond the path or creates a new key. Join corrections still require two exact samples.

At 2× a wheel notch at frame 90 produced a 54.58333° FOV and 0.95833 distortion. A five-pixel horizontal player drag at frame 60 changed only the second path. After Undo and a seek to frame 30, the Zoom scrubber also wrote stale angles into the first path. The verifier rejected that edit. After undoing it, clearing the selection and reselecting the shot refreshed the inspector. The connector now refreshes the selected tracking path before scrubbing Zoom. Repeating the drag, Undo and six-pixel Zoom adjustment produced 56.1° and 0.97 without changing any angles. Each Undo restored the saved project.

At the 2× boundary, timeline frames 59 and 60 displayed sample 118 of the outgoing path and sample 0 of the incoming path. Sample 119 was skipped. At frame 60, `dji_tracking_join` with `method="input"` reduced the absolute yaw discontinuity from 1.92174° to 0.00893° and the absolute pitch discontinuity from 1.41890° to 0.04690°. These are differences between stored poses. The outgoing path stayed unchanged. Invalid preview revisions were rejected for both operations. The two corrections used three Undo steps because the pitch field required an intermediate value.

Use `python tests/live_tracking.py --edit-scratch-project ID --retimed` with the disposable MotionBench fixture to check both rates, one numeric edit per rate including the interpolated pose at frame 301, rejection at the path boundary and restoration. Studio's Undo history is local to the current session.

### Tracking with titles and audio

The native test used an eight-second 30 fps OSV, two adjoining 120-sample paths, a three-second title and five seconds of independent local audio. The text and sound started at zero. The video was the only selected clip. The complete timeline was visible at 100% Windows scaling.

| Tool | Native test and result |
|---|---|
| `dji_tracking_seek` | Moved from frame 119 to sample 0 of the second group at frame 120, then back to sample 45 of the first group with both overlays active. |
| `dji_tracking_view` | Read the second group's initial pose. In the first group, changed FOV from 60° to 61° at frame 45. Studio updated the lens flag and every FOV sample in that group. |
| `dji_tracking_join` | At frame 120, one numeric yaw entry to 2.6° left a yaw error of −0.04272°. From the original state the automatic player correction left −0.00910° yaw and +0.22097° pitch. |
| `dji_player_drag` | Refused to drag over text at frame 45. At frame 120, seven pixels right and four up changed yaw by +1.94642° and pitch by −1.21523°. |
| `dji_player_zoom` | Blocked the wheel during the title at frame 45. A six-pixel inspector drag to the left changed FOV to 56.1° and distortion to 0.97. One wheel notch at frame 120 changed them to 54.58333° and 0.95833. |

The tests compared saved nodes after each adjustment. Undo restored the complete layered draft between tests. A title covering the current frame makes Auto use the inspector and prevents forced player gestures. Use constant-speed shots with titles. Graph navigation and starting a new tracking pass have separate requirements.

### Seek by tracking sample

Use `dji_tracking_seek` on a selected Free View or Direction Lock OSV with playback paused at 100% Windows scaling. Supply the current timeline frame as `expected_frame`. The zero-based `sample_index` addresses the saved keys of `group_id` on `clip_id`. Moving a handle can hide samples while keeping their original indices. With `include_tracking_indices=true`, `dji_read_project` reports `active_indices` inside the handles and `visible_indices` inside both the handles and the shot's source interval. Both pairs include the last index. An empty interval returns null. The default summary stays compact. The connector checks that the requested sample lies between the active handles before navigating.

On a constant rate, the connector calculates the destination from the recorded timestamp and playback rate. It checks which sample Studio would display there before moving the player. A sample skipped by the current speed has no exact timeline frame. On a curve, it uses Studio's Speed graph to navigate, then checks the cursor again after reselecting the shot and reads the Video inspector. The returned `source_cursor.sample_window` includes the end indices and neighboring samples used to check moving angles. The requested timestamp is in `requested_source_time_us`. On curves `sample_index` remains null and `exact_sample` is false.

The following checks used two consecutive 120-sample paths on an eight-second OSV at 30 fps. Sample indices restart in each path.

| Speed | Path | Sample index | Studio timeline frame |
|---|---|---|---|
| 1× | First | 119 | 119 |
| 1× | Second | 0 | 120 |
| 2× | Second | 61 | Refused before moving because playback skips this sample |
| 2× | Second | 60 | 90 |
| 0.5× | Second | 30 | 300 |
| Montage | Second | 0 | Refused before moving because the cursor margin crosses the join |
| Montage | First | 30 | 30 |
| Montage | First | 45 | 43 |
| Montage | Second | 60 | 150 |
| Hero Moment | First | 60 | 44 |
| Bullet Time | Second | 60 | 103 |
| Fast In | First | 60 | 15 |
| Fast Out | Second | 60 | 128 |
| Jump | First | 60 | 113 |
| Custom (flat) | Second | 60 | 180 |

During the initial check at timeline zoom 18, Studio saved a requested start of frame 30 at frame 31. The handle tool reported the discrepancy. The first path's active and visible ranges were then [31, 119]. The client refused sample 30 without moving the playhead, navigated to 31 and checked that Undo restored both ranges to [0, 119].

The live indicator showed frame 30 on two adjacent pixels. After moving one pixel farther and returning to the second of those pixels, it still showed 31. The connector now checks the frame again before releasing the handle. If the indicator is one frame off, it can correct up to three pixels in one direction during the same drag. Repeating at zoom 18 saved frame 30, returned [30, 119], refused sample 29 and reached sample 30. Undo restored all saved nodes.

On Montage the second path's sample 60 put the cursor at 6.00 source seconds with a margin of 0.165583 seconds. The inspector displayed −4.1° pitch and 8.0° yaw. Windows OCR returned empty results on the isolated pitch field. The connector includes the caption for context, accepts only the field's numeric row and requires two agreeing readings consistent with the saved motion.

To repeat the speed table, run `python tests/live_tracking.py --edit-scratch-project ID --seek-all` on the disposable MotionBench described under [Tracking handles](#tracking-handles). Use an unzoomed Speed graph. For a shorter test with the three constant rates and Montage, use `--seek`. The script compares the saved nodes after each seek and undoes each speed change. A failure can leave the speed, selected shot, playhead or inspector changed.

### Tracking on a speed curve

The native Jump preset stretched an eight-second OSV to 277 frames at 30 fps. Studio kept both 120-sample paths. The MCP refreshed the shot selection and read the vertical cursor on the Speed graph, then checked the Video inspector. The cursor measures source seconds from the start of the trimmed clip. The safety margin includes graph pixel rounding, one timeline frame at the fastest saved rate and one millisecond for timestamp rounding.

| Timeline frame | Source cursor in seconds | Live check |
|---|---|---|
| 60 | 1.00 | Dragging Zoom six pixels left on the first path gave 56.1° FOV and 0.97 distortion. |
| 131 | 3.00 | Numeric input changed yaw from 1.2° to 3.4° on the first path. |
| 141 | 4.05 | Refused the requested adjustment because the cursor margin crossed the join. |
| 150 | 5.03 | Refused a wheel command for the first path. One notch on the second gave 54.58° FOV and 0.95833 distortion. Scrubbing yaw changed 4.1° to 6.1°. Direct input reached 6.7°. |
| 218 | 7.00 | A five-pixel horizontal drag changed yaw by 0.9697° on the second path. Numeric pitch entry moved from −6.3° through 10.8° to −4.2°. Two Undo steps restored the intermediate and original paths. |

After Undo, a seek from frame 218 to 150 left the inspector displaying the old angles. The MCP refused to edit. Clearing and reselecting the shot before opening the graph refreshed the values. The client now does this even on read and preview.

One return from Speed stopped on Image before numeric entry. The draft stayed unchanged. The connector checks the tab strip again before clicking and waits for it to settle after a click. A repeat from the original shot verified the refusal at frame 141, zoom at 60, numeric yaw at 150 and restoration of all 240 samples.

For a moving angle, the connector checks the visible value against nearby stored poses at 0.1° display precision. It separately verifies that every stored sample shifted uniformly, with times, other channels and unrelated nodes preserved. Numeric input also checks any intermediate value before the final field drag. A read returns no exact sample index or join comparison. An invisible cursor, uncertain boundary, changing lens or inconsistent inspector reading stops the operation.

Use `python tests/live_tracking.py --edit-scratch-project ID --curve` on a disposable MotionBench with two consecutive four-second tracked paths and a fixed lens. This checks Jump, the join refusal, wheel zoom on one path, numeric yaw on the other and Undo of all changes.

### Numeric entry on a tracking path

On a normal-speed OSV, `dji_tracking_view` with `via="input"` sets the requested field at the playhead. The difference from the original **unrounded** pose applies to all samples of the selected group. Preview returns the original `previous_value`, the ordered `targets` and the number of native `edits`. Every intermediate and final angle must stay within the inspector limits on all recorded samples. The tool checks the timing, interpolation, other coordinates, neighboring paths and manual keys against the saved nodes.

On a shot with two adjacent 120-frame tracking paths, the stdio client ran these tests separately and undid each change.

| Frame | Field | Previous value | Saved value | Affected samples |
|---|---|---:|---:|---|
| 60 | Yaw | −0.178746° | 3.7° | First 120 |
| 60 | Distortion | 1 | 0.63 | First 120 |
| 120 | Pitch | −0.227995° | −1.7° | Second 120 |

The pitch edit used 10.3° before the final field drag. The first Undo restored precisely that intermediate pose. A second Undo restored both original paths. Repeating each request returned `unchanged` with zero edits. A pitch request of 89.9° at frame 60 would have pushed another sample beyond 90°. The connector rejected it before editing, as it did with a stale frame, an unsupported precision and a magnifier request in numeric mode.

Trimming the first interval to 90 active frames left 30 hidden samples. With a separate manual key at frame 100, a 2.5° roll at frame 60 changed all 120 stored samples of the first path, including the 30 hidden ones. The manual key and all 120 samples on the second path stayed identical. In separate checks, `dji_tracking_keyframe` with `action="adjust"` and `via="input"` set yaw to −13.6° and FOV to 73.9° on that manual key without changing either path. Studio's Undo recovered the original nodes after each test.

### Two-axis correction after a subject change

On the eight-second OSV with a native title and a separate soundtrack, tracking the roof from frame 60 through 119 introduced a jump at 120 when Studio returned to the tree. The MCP previewed `dji_tracking_join` with `method="both"` at 120. It listed yaw 4.3°, then a pitch entry of 10.9° and a field drag to −2.1°. One confirmation ran all three operations in the Video inspector. The client checked the complete draft and requested angle between fields.

| Motion at the outgoing boundary | Before | Saved |
|---|---:|---:|
| Yaw | −4.70065° | −0.02087° |
| Pitch | +2.14305° | −0.03672° |
| Combined angular step | 5.16611° | 0.04224° |
| Median feature displacement at 119–120 | 23.022 px | 0.232 px |

The image measurements used six native 949 × 534 player frames per run, 117 through 122, excluding the top-left telemetry area. Lucas–Kanade tracking retained 932 of 1,000 features before correction and 1,000 afterward with a forward/backward error below one pixel. Median displacement at 118–119 was 0.397 px in both runs. At 120–121 it changed from 0.577 to 0.610 px. These numbers describe this scene only.

The active and hidden poses of the incoming path shifted uniformly. The preceding paths, 100% image scales, 60° FOV and distortion of 1 stayed intact. The next preview returned no action. The correction changes the framing of the whole incoming group. Check its far end as well.

### Reduce a jump between tracking paths

The optional `method="input"` compares the predicted yaw and pitch errors after rounding to tenths of a degree. It proposes the single field with the largest reduction in squared error that keeps the whole path in range. This works independently of the calibrated player drag sizes. Check `targets`, `edits` and `expected_revision` before confirming. Preview again after each correction. A request using the inspector's revision or a revision from before the previous edit was refused.

| Numeric correction at frame 120 | Yaw step | Pitch step | Combined angular error |
|---|---:|---:|---:|
| Initial boundary | −1.95552° | +1.43619° | 2.42626° |
| Yaw set to 2.6° | −0.04272° | +1.43619° | 1.43683° |
| Pitch set to −1.7° | −0.04272° | −0.03581° | 0.05574° |

The next preview returned no action. The steps at 118–119 and 120–121 stayed at 0.03796° and 0.26915° respectively. Both image scales remained at 100%. The pitch adjustment used a temporary 10.3° angle. Three Undo commands recovered the original nodes.

The 949 × 534 player capture returned black during a repeat run. Studio's native 1920 × 1080 JPEG snapshots worked. Frame 119 decoded identically in both runs. At 119–120, the median displacement of the same 979 image features fell from 19.319 to 0.462 pixels. At 120–121, the medians on independently detected features were 3.410 and 3.423 pixels. The check used up to 1,000 Shi–Tomasi corners per frame, a quality level of 0.01, minimum spacing of eight pixels and pyramidal Lucas–Kanade flow with a forward and backward consistency error under one pixel. These measurements describe this shot only.

Repeat the numeric checks on the two-range MotionBench fixture with `python tests/live_tracking.py --edit-scratch-project ID --numeric-join`. It requires an adjustable join at frame 120, confirms up to two corrections, compares the saved angles and checks Undo against the original nodes.

With a 1234 × 694 player on the eight-second two-range fixture, the default `dji_tracking_join` preview reported −1.95552° yaw and +1.43619° pitch at frame 120. An outdated confirmation was refused. Confirming the current revision dragged the viewer ten pixels right and six up. Studio saved a uniform offset across the second 120 samples. The residual was +0.04533° yaw and −0.12646° pitch. One Undo restored all 240 samples.

| Median feature displacement in the native viewer (px) | 117–118 | 118–119 | 119–120 | 120–121 | 121–122 |
|---|---:|---:|---:|---:|---:|
| Original | 0.557 | 0.562 | 12.658 | 2.050 | 1.310 |
| One confirmed gesture | 0.557 | 0.562 | 0.551 | 2.031 | 1.314 |

These are separate Lucas–Kanade measurements on one scene. The confirmation checks the saved poses. It cannot guarantee smooth motion or distinguish a deliberate pan. All three calibrated player sizes require 60° FOV, distortion 1, zero roll, incoming pitch within 5° of level and a correction within 3° yaw and 2.5° pitch. The inspector fallback uses one whole-degree adjustment per confirmation.

At 949 × 534 the MCP tested seven gestures, undoing each one and comparing the restored draft. Studio used different horizontal offsets for a seven-pixel drag depending on the vertical travel. Auto compares these measurements with the inspector and reports `predicted_remaining_error` for the chosen drag. The prediction uses the rounded observations below. The confirmed `remaining_error` comes from Studio's saved samples.

| Absolute travel at 949 × 534 (px) | Yaw change (°) | Pitch change (°) |
|---|---:|---:|
| 7, 0 | 1.621 | 0 |
| 0, 5 | 0 | 1.213 |
| 6, 4 | 1.621 | 1.216 |
| 7, 4 | 1.946 | 1.215 |
| 7, 5 | 1.624 | 1.621 |
| 4, 6 | 0.972 | 2.027 |
| 9, 3 | 2.273 | 0.812 |

At frame 120 a confirmed seven-pixel drag right and four up reduced the combined yaw and pitch jump from 2.42626° to 0.22116°. The saved residual was −0.00910° yaw and +0.22097° pitch. The neighboring steps at frames 118, 119, 121 and 122 stayed at 0.04098°, 0.03796°, 0.26915° and 0.14372° respectively. Only the incoming group's 120 poses changed. The next preview proposed no action and one Undo restored the draft.

The 868 × 488 player responds differently to straight and diagonal gestures. On the same fixture, dragging six pixels right on its own shifted yaw by 1.581°. Adding four pixels up shifted yaw by 1.977° and pitch by −1.331°. Auto compares the six measured drag lengths and directions below with the inspector and uses a drag only when its estimated combined error is smaller. It mirrors the signs to oppose the error. A forced player gesture must improve on leaving the path alone.

| Horizontal and vertical travel in pixels (absolute) | Yaw change (°) | Pitch change (°) |
|---|---:|---:|
| 6, 0 | 1.581 | 0 |
| 0, 4 | 0 | 0.885 |
| 6, 4 | 1.977 | 1.331 |
| 8, 4 | 2.771 | 1.334 |
| 4, 6 | 1.186 | 2.220 |
| 7, 2 | 1.980 | 0.886 |

At 868 × 488 the confirmed automatic correction moved six pixels right and four up. The saved residual was +0.02197° yaw and +0.10464° pitch. Another preview returned no action. The first 120 samples were unchanged. The second 120 retained their timing, roll, FOV and distortion.

| Median displacement in 1920 × 1080 Studio snapshots (px) | 118–119 | 119–120 | 120–121 |
|---|---:|---:|---:|
| Original | 0.919 | 19.327 | 3.417 |
| One confirmed gesture | 0.919 | 1.762 | 3.418 |

Each outgoing snapshot matched its pre-edit grayscale pixels exactly. The snapshot measurements track up to 1,000 features per pair and discard forward/backward errors of one pixel or more. Compare values within each table because the image sizes differ.

The live `--join` test also split the shot at frame 120, applied the same automatic drag to the right clip and measured +0.02174° yaw and +0.10476° pitch directly across the saved cut. It checks both axes against the MCP result, then undoes the correction and the split separately. A separate inspector-only check on the intact shot changed yaw and left the +1.43619° pitch jump in place.

The stdio test first used the inspector on the uncut shot. Setting yaw to 2.7° reduced its difference to +0.05728° and left pitch intact. After Undo, a split at frame 120 created two copies of each path. The default drag on the right shot produced the same residual as the unsplit viewer test. All three other group nodes matched. Undo restored the split and a second Undo restored the original single shot. Repeat on the disposable TrackCutBench fixture with `python tests/live_tracking.py --edit-scratch-project ID --join`.

### Adjust a recorded path

On the same two ranges, the client selected the shot without seeking. At frame 120 it changed the second group's displayed yaw from 0.7 to 2.7 and pitch from -0.2 to -1.2. The join changed to +0.06 degrees yaw and +0.46 degrees pitch. Dragging four pixels upward in the player moved pitch by -0.62205 degrees across the second path. The final join was +0.06 degrees yaw and -0.16 degrees pitch. The first 120 samples were unchanged throughout. Three native Undo actions restored both groups and the saved project summary.

| Viewer measurement at 1234 × 694 | Frames 117–118 | 118–119 | 119–120 (join) | 120–121 | 121–122 |
|---|---:|---:|---:|---:|---:|
| Original | 0.55 | 0.55 | 12.71 | 1.91 | 1.22 |
| After yaw and pitch | 0.55 | 0.55 | 3.16 | 1.90 | 1.22 |
| After player drag | 0.55 | 0.55 | 0.69 | 1.91 | 1.21 |

Values are median displacements in pixels of image features between consecutive native previews. Pyramidal Lucas–Kanade flow with a forward/backward error below one pixel retained 868, 891 and 900 features at the join respectively. These measurements apply to this scene and preview size. Reading a path reports the pose change without editing the project.

At frame 60 the stdio client tested roll at 15 degrees, FOV at 72 degrees and distortion at 0.90. Zoom Minus reduced FOV by 6.5 degrees and distortion by 0.05. Zoom Plus increased FOV by 6.5 degrees with distortion already at 1. Undo restored all 240 original samples after each test.

The four Manual Framing lens buttons also worked on a selected Smart Tracking group. Each row describes the pose at frame 60 of a 120-frame group. Studio shifted pitch, FOV and distortion across the path while keeping yaw, roll, sample timing and the second group intact. Undo restored the complete saved groups after each test.

| Tracking lens | Pitch (degrees) | FOV (degrees) | Distortion |
|---|---:|---:|---:|
| `wide` | 0 | 60 | 0.6 |
| `spherical_correction` | 0 | 80 | 0.2 |
| `ultra_wide` | 0 | 78 | 0.5 |
| `asteroid` | −90 | 138 | 1 |

In two trials the first click left the icon gray and the saved samples unchanged. On the second click the icon turned red, sometimes before Studio finished saving. The connector checks the icon and the recorded data between attempts, then requires the requested values in the saved group.

Studio sometimes ignored a two-pixel drag. Short inspector adjustments now engage the control and return to the requested position before release. The player requires at least four pixels of travel on one axis. After Undo, reselecting the shot refreshes the inspector. Each edit checks the exact frame, selection, sample timing, easing and the uniform shift of every recorded sample.

### Tracking handles

Selecting a green range expanded its highlight to the full height of the timeline shot. The client confirmed this selection and the shot's white border before dragging. On a 30 fps shot, the later group's start moved from frame 120 to 150 and back. The earlier group's exclusive end moved from frame 120 to 90 and back. Both groups kept all 120 recorded samples. The active count changed to 90 and returned to 120. The connector checks the exact stored edge and every recorded key in both groups. The first group's start moved from frame 0 to 30 and back. The last group's end moved from 240 to 210 and back. Both outer handles responded five pixels inside the expanded green selection. The video stayed at eight seconds with the same source range. A two-pixel playhead can overlap the last frame. Check for the vertical line above the outline before accepting the partly covered border. Short drags and ambiguous handles just inside a clip boundary are refused.

At zoom level 18, the last interior drag position stopped on frame 239 when extending the second range from 210 to the exclusive end at 240. The connector can now move the captured handle to the verified clip edge when the indicator is one frame short. At 240 the playhead made the selected shot appear one pixel wider. When selection moves the playhead off that edge, the connector measures the new outline again before dragging. Starting at 240, all eight handle moves saved the requested frames and both original groups matched after each round trip.

To repeat all eight drags, use a disposable project named `MotionBench` with one normal-speed eight-second Free View OSV at 30 fps. Track frames 120–239 first, then 0–119. Use a single visible track without markers or separate keys, show the full shot at 50 pixels per second and pause. Open only that project. Run `uv run python tests/live_tracking.py --edit-scratch-project 123` with its ID. The script edits the timeline and compares the complete saved group nodes after each round trip. Check the last backup if a drag fails. Use the same command with `--reframe` to test a two-degree yaw change and a four-pixel player drag on the later group. The test undoes each change and compares all samples before continuing.

### Reframe a trimmed path

The first end handle moved from 120 to 90. The group kept 120 samples with 90 active. At frame 60 the client changed the displayed yaw from -0.2 to 1.8 degrees. Studio shifted all 120 samples by 1.97875 degrees, including the 30 hidden by the trim. The 90-frame boundary and the second group stayed intact. Undo restored the trimmed path exactly. Extending the handle to 120 restored both original group nodes and the saved summary.

### Retrack an interval

Trimming the earlier group to frame 90 left frames 90–119 open before the next group at 120. The client confirmed the playhead and the two existing group IDs. It rejected an expected end of 119 without editing. With 120 confirmed, a new target box on the same roof produced a third group with 30 distinct samples. Both prior group nodes matched their preflight copies, including the inactive samples in the first group. The first join changed yaw by 0.33 degrees. The second changed it by -2.46 degrees. Player frames 89, 90, 119 and 120 showed a visible jump at the second join. Preview a separate correction with `dji_tracking_join` if the change is unintended.

### Change subjects without a cut

On the tested build, selecting a green range offered tracking removal. Right-clicking opened the shot menu. To switch subjects on the same shot, `dji_tracking_handoff` previews a shorter active range. Confirm the revision to drag the green end handle. Studio mirrors the new end time in the owning channel. The tool verifies both timestamps and compares all saved nodes, including inactive samples, before returning a fresh target image. It refuses to open a range if the next pass would continue past the old end. Cancel before tracking by sending `restore_range` to `dji_tracking_range`.

On one eight-second, 30 fps Free View OSV, the first two paths occupied frames 0–119 and 120–239. Dragging the first end to frame 60 and restoring it to 120 recovered the initial draft. A second preparation at 60 returned a native 1920 × 1080 JPEG. The client chose an orange treetop instead of the roof and sent the new box with the returned arguments to `dji_smart_track`. Studio saved 60 distinct frames from 60 through 119. All original 240 samples remained intact, including 60 hidden by the trim. The three active ranges contained 60, 60 and 120 frames on one shot.

The join at frame 60 changed yaw and pitch by −0.01° each. At frame 120 the changes were +3.03° and +0.31°. Check both joins even with full sample coverage. This workflow adds a separate tracking group. Editing the subject inside one stored group remains unverified.

After startup recovery and reopening the project, all three paths matched. At frame 120 a fresh `dji_tracking_join` preview with `method="input"` proposed yaw −2.3°. A second preview after that correction proposed pitch −0.5°. Confirming both through the native inspector reduced the measured yaw and pitch changes to about +0.04° each. The join at 60 stayed unchanged. The two corrections affected the whole third path. Each used an intermediate field value, so four Undo commands were needed to recover the three original paths.

### Manual keys in an untracked interval

At frame 105 in the gap [90, 120), the Manual Framing diamond added a Free View key at 3.5 seconds. The client read the displayed yaw of 0.9 degrees, adjusted it to 2.9 degrees and removed the key. Both 120-sample groups, including the 30 hidden samples, stayed identical to their preflight copies. The original trimmed timeline matched after removal.

At the same key the client changed pitch from −0.6 to 2.4 degrees, roll to 15 degrees, FOV to 72 degrees and distortion to 0.9. Zoom Minus stored FOV 53.5 and distortion 0.95. Zoom Plus stored 66.5 and 1. The four lens presets produced the same pitch, FOV and distortion values as the tracking lens table. Each test included Undo and a comparison of both complete group nodes.

After Undo, Studio could show a minus even though the saved channel no longer contained a key. Reselecting the clip refreshed the indicator. Both plus and minus can appear on either red or white diamonds. The connector checks the vertical stroke and saved key separately. Between the existing keys at frames 100 and 110, Studio showed a red plus at 105. The client inserted and removed a third key there. Both other keys and all 240 recorded tracking samples matched their earlier values.

With manual keys at 100 and 110, the client changed yaw at 100 from the displayed 1.1 degrees to 3.1 degrees. It also corrected the first tracking path at frame 60, undid the correction and moved that group's end from 90 to 60 and back. Both manual keys matched their original full-precision values throughout the path edits. The connector refuses to extend a group over a manual key.

Use the same disposable `ResetBench` copy as the full reset test with `uv run python tests/live_tracking.py --edit-scratch-project 123 --gap`. The test shortens the first group, adds two manual keys, checks the edits above, removes each key and restores the original tracking edge. It compares all 240 recorded samples and the saved project summary.

At timeline zoom 46 the eight-second shot covered 1,866 pixels. The client moved the manual key at 100 to 96 and the key at 110 to 114, then restored both keys. The full Free View channel and both tracking groups matched the original values. Each drag stays inside the same untracked interval and checks the neighboring keys.

Player drags at 100 and 110 moved just the targeted manual key. At 100 a drag of (+60, −20) pixels changed yaw from 1.1° to 14.7° and pitch from −0.8° to −6.4°. At 110 a drag of (−38, +22) changed yaw from 0.8° to −7.7° and pitch from −0.4° to 5.8°. Studio retained both paths and every other key. The connector refused the same operation at 105 without a key. At 60 a drag with the first group ID shifted that entire path uniformly while preserving the manual keys and second path. Undo after each gesture restored the original channels.

### Manual tracking keys with titles and sound

On an eight-second Free View OSV at 30 fps the first tracking group ended at frame 60 and the second started at 120. A title covered frames 0 through 89 and a separate audio clip ran through 149. Only the video was selected.

| Studio control | Verified result |
| --- | --- |
| Manual Framing diamond | Added keys at 75 and 105. Entering 3.7° yaw at 75 worked while the title was visible. Removing 75 kept 105. |
| Previous and Next | The arrows moved from 90 to 75 and then to 105. |
| Linear | At 90, only the outgoing curve on 75 changed from code 3 to 1. |
| Apply to all | The preview listed two manual keys and 241 recorded samples, including retained samples outside playback. Confirmation set all curves to linear. The Spanish button check includes the final letter of “Aplicar a todo”. |
| Timeline diamond | At timeline zoom 39, a drag from 105 to 98 changed only that key's time. Level 18 left too little space for the drag. |
| Zoom | Dragging the inspector six pixels left at 75 changed the field of view from 60° to 56.1° and distortion from 1 to 0.97. |
| Player drag | Moving eight pixels right and five up at 105 saved yaw 2.7° and pitch −1.3° on that key. |

The tests compared saved keyframes and title and audio data after each edit. When a title is visible use inspector controls. Omit `group_id` for manual keys. Supplying a tracking group ID targets the entire path.

#### Remove a path and keep manual keys

On the timeline above, `dji_remove_tracking` removed the first green block at frame 30 (selection frame 29) and the last at 160. The number of groups went from two to one to zero. Both calls returned `manual_keys=2`. Studio kept the two poses, their timing and their different curves, along with the title and sound. The connector checks the unrounded framing data in all perspectives before reporting success. It rejects a manual key overlapping an active tracking range.

#### Animate the remaining keys

After the last group was removed, `dji_animation` copied the linear curve to both keys with Apply to all. After Undo, Smooth at frame 90 changed only the outgoing curve on 75. Previous moved from 90 to 75 and Next moved from 75 to 105. The title and audio stayed in place. These checks used Free View. Automated tests also cover the underlying Direction Lock and Camera View channels on layered timelines.

### Animation in a tracking gap

In the gap [90, 120), the Manual Framing arrows navigated from frame 105 to 100, then 110 and back to 100. Both keys and all 240 recorded tracking samples stayed intact. The response identifies whether the arrow or the absolute player seek reached the destination. A disabled arrow at an end of the sequence cannot be used to step into a tracking path.

| Playhead | Interval | Scope of a Linear edit | Verified change |
|---:|---|---|---|
| 95 | 89 to 100 | Earlier tracking group | All 120 easing codes changed from 3 to 1, including 30 hidden by the trim |
| 105 | 100 to 110 | Manual key at 100 | Only its outgoing easing code changed |
| 115 | 110 to 120 | Manual key at 110 | Only its outgoing easing code changed |
| 105 | Apply to all from the Linear interval | Entire single-shot project | Both manual keys and all 240 tracking samples stored code 1 |

After removing both manual keys, a Linear preview at 105 reported the interval from frame 89 to 120 and all 120 samples of the earlier path. Studio changed all 120 codes to 1. The later path stayed intact. Undo restored the complete pair of paths.

At frame 105 the client tested all seven commands. The first manual key stored 0 for None, 3 for Smooth, 8 for Fast In Slow Out, 7 for Slow In Fast Out, 37 for Fast In Fast Out, 9 for Slow In Slow Out and 1 for Linear. Every other key, pose and tracking sample stayed intact in the individual interval tests.

To repeat the three Linear tests and Apply to all, start with the disposable ResetBench copy described below. Trim the first tracking end to 90 and insert manual keys at 100 and 110. Use Smooth on both keys and both paths. Run `uv run python tests/live_tracking.py --edit-scratch-project 123 --animation` with that copy's ID. The test undoes its changes and compares the complete saved paths, keys and project summary.

The preview is tied to the project, frame, command, summary and full-precision framing channels. The connector compares every framing channel against the expected result and checks the rest of the saved summary. Apply to all also requires the highlighted tile to match the saved curve. The single-shot test does not establish how a different Studio version will handle multiple tracked shots.

### Reset all tracked framing on a shot

The circular arrow in Manual Framing removed both tracking groups in one edit. The stdio client tested it at frames 60 and 180 of a duplicate eight-second shot. Studio removed both group nodes and returned to a static pose with zero yaw, pitch and roll, a 60-degree FOV and distortion 1. Undo restored all 240 recorded samples and the original project summary. The separate Delete Smart Tracking button below the fields targets one group.

After a trim from 120 to 90, the connector refused the old revision. A fresh preview showed 90 and 120 active samples and 240 recorded samples. Reset removed both groups. Undo restored the shorter range with all hidden samples intact. Moving the handle back to 120 restored the original group nodes. A separate reset at frame 105 in the untracked gap removed both groups too. At that frame Studio displayed Smart Tracking below the fields, whereas a tracked frame displayed Delete Smart Tracking. The connector checks the appropriate caption and the circular arrow before applying a reset.

To exercise the circular arrow, duplicate the MotionBench fixture as `ResetBench`, open only the copy at 100% Windows scaling and run `uv run python tests/live_tracking.py --edit-scratch-project 123 --reset` with its ID. This test previews and applies the full reset at frame 120, checks for residual nodes and undoes the edit.

### Delete Smart Tracking

`dji_remove_tracking` checks the selected clip, frame and ID of the sole tracking group. On the second shot the delete button removed the 180-sample group and left a static camera at yaw 59, pitch -37 and FOV 58. Beauty returned to enabled with zero levels. The first shot's full summary, including its 90-sample group, stayed unchanged. The earlier framing key did not reappear with Delete. Undoing the delete and the two tracking history entries restored the original key on the first test shot.

The two-range test removed the second group at frame 171 and the first at frame 60 in separate runs. In each run the client compared the entire surviving group, including intermediate samples, then undid the deletion and verified both ranges. The saved ranges assign the join frame to the later group. Studio's delete button can still remove the preceding group there. During a three-range test at frame 90, the connector detected this mismatch and the tester undid the edit. The original nodes matched after undo. The connector now explicitly selects the center of the requested green block and verifies its highlight and playhead before using Delete. In the repeat test starting at frame 90, Studio selected frame 105, deleted the 30-frame block and preserved both neighboring paths. A frame outside all active ranges cannot be used to delete a group.

### Opening the first project

On a fresh launch, Studio 1.2.46 can omit the open tab list until the first project opens. The connector recognizes the observed home state for navigation. Direct draft writes, including template-based creation, require an explicit tab list while Studio is running. Opening and closing a saved project through `dji_open_project` and `dji_close_project` initialized that list in the live test. The next open restored just the requested project.

### Export settings preview

With one paused project open, `dji_export_settings` reads the native form and cancels it. Pass a clip ID to open **Export selected clips** on a single visible video track. The selected shot remains highlighted. The timeline duration comes from the saved edit and the size estimate comes from Studio.

| Selection | Timeline seconds | Method | Estimated size shown |
|---|---:|---|---|
| Entire timeline | 9 | Single clip | 42.2 M |
| First shot | 3 | Individual clips | 14.1 M |
| Second shot | 6 | Individual clips | 28.1 M |

Studio showed 1080p, 30 fps, recommended bitrate, noise reduction on and watermark off. The preview also changed noise reduction to off and watermark to on, on both the full timeline and the first shot. It restored the original switches and verified them again on reopening. No export job was submitted. These tests cover the switches in the dialog only.

Checking a panoramic video control through accessibility can leave both video types selected or retain 1920 × 1080. The submission guard requires one selected type and explicit 2:1 dimensions for panorama. The finished file still needs spherical metadata verification.

Studio can ignore clicks on the export overlay after opening it in the background. The cancellation fallback sends Tab and Escape only to the verified Studio overlay. Never repeat an unconfirmed export before checking the queue.

### Official export presets

The regular video menu offered Custom and four official entries, with High and Recommended bitrate choices for 4K and 1080p. The panoramic menu had the same pairs for 8K and 6K. The native selector verified each tick and all four rows. Across the eight selections Studio displayed 3840 × 2160, 1920 × 1080, 7680 × 3840 and 6000 × 3000 respectively. This project displayed 60 fps with ten-bit color enabled on all eight presets. The connector reads the current values for each project.

The regular export started at 1080p30, eight-bit color. After choosing an official preset, reselecting Custom kept 60 fps and ten-bit color. Cancel and reopen restored the initial settings. A separate stdio test checked Custom, the 1080p Recommended preset for a selected shot, 4K High for a single file and 8K Recommended for a panorama. The queue stayed unchanged throughout these previews.

Submitting 1080p High through the client produced 480 HEVC frames at 60 fps with 10-bit color. A custom export restored the starting preferences and produced 240 H.264 frames at 30 fps with 8-bit color. Both eight-second files had square pixels and evenly spaced presentation timestamps. The client confirmed each file's pixel format against the switch read from Studio. A separate form ignored both Escape attempts. Its Cancel button dismissed it without submitting a job. The fallback checks that button's label and bounds twice and requires a separate Export button to its right.

To repeat the menu previews, open only a paused disposable eight-second Free View OSV project named EffectBench in Spanish Studio at 100% scaling. Run `python tests/live_export_presets.py --scratch-project ID` with the project ID. The script checks the queue and timeline after every preview.

### Personal export presets

Saving one personal preset added a scroll bar to the regular menu. Studio scrolled to the checked row on open. The connector verified the active personal tick, scrolled back to the official list and switched between Custom, a saved 1080p30 preset and the official 1080p High preset at 60 fps. Two fresh MCP previews with the saved preset, for the timeline and one selected clip, verified the reopened form, unchanged draft and queue. A subsequent individual-clip export with that preset produced eight seconds of H.264, 1920 × 1080, square pixels, 8-bit 4:2:0 and 240 presentation timestamps at 30 fps. The regular and panoramic folders and the original format were verified afterwards. A preset reference covers its entire saved entry. The connector only reads the local registry.

Save as Preset was checked with regular 1080p60 High and panoramic 3840 × 1920 at 60 fps. Cancel dismissed the preview without adding an entry. A confirmed panoramic save through the MCP added exactly one ten-bit entry, leaving the existing regular entry intact. A new export preview selected it by reference and confirmed its name, resolution, frame rate, depth and restoration. The queue, saved project and both destination preferences stayed unchanged. The two video types use separate menus. The original checks covered one personal entry per type. Further tests below cover three regular entries and one panoramic entry. The personal menu scrolled 72 pixels per wheel notch. Its accessibility scrollbar reported zero for both bounds, even while the menu moved. The connector scans in overlapping steps, ignores a clipped row until it comes fully into view and checks the requested name and tick again before selection. A repeated page ends an unsuccessful search.

With three regular entries, a fresh client selected a 1080p30 profile on an intermediate page, then a different 1080p30 profile with a watermark after another scroll. It also chose a ten-bit 3840 × 1920 profile at 60 fps in the panoramic menu. Every preview restored the original settings and left the project, player, destinations, saved profiles and queue intact. Hover and right-click on the tested row did not expose a rename or removal menu. Longer lists and management actions still need live testing.

### Advanced preset settings

The accessibility toggle reported a checked watermark and accepted a position, but Studio's Save as Preset summary showed it as disabled. The resulting entry kept the requested position with the switch off. The connector flagged the mismatch. With a native click on the same switch the summary showed an enabled watermark and the expected device name. The connector now checks the noise reduction, ten-bit and watermark states in the summary before saving. It reads the full placement from the combo box because Studio can truncate the position in the summary.

The next save retained the enabled watermark, its selected device, the top-left position and Quality priority. A preview initially left the watermark enabled after Cancel. Restoring the switches before closing fixed this. Starting with Individual clips, Speed priority and the watermark off, a fresh client selected the new preset as a single file, read Quality and the active top-left watermark and verified restoration on reopening. The method menu once remained visible on a click-through overlay. The connector rechecks activation before changing methods, switches and advanced choices.

Another preview with a bottom-left watermark initially missed the method popup, then an advanced menu. The connector waits for the popup and can click the dropdown arrow once more if the same form is still visible and the menu has not appeared. A new run verified the bottom-left position, the active settings after canceling, the queue, the project, the player and the unchanged catalog.

Run `python tests/live_export_options.py --scratch-project ID --position top_left` on the paused disposable project to preview Quality and a watermark, cancel, reopen and compare the project, player, queue, preset registry and active export settings.

### Export watermark designs

For a single regular file at 100% Windows scaling, pass `watermark=true` and a `watermark_design` from the [project watermark table](#project-watermark). Studio uses the same 27 designs in a separate Name menu in Export. The connector checks the six series labels, the selected row, the installed icon and the white checkmark. After changing a design, it reopens the menu to read the selection. A saved preset supplies its own design. Panoramas, individual files and selected shots do not support this override.

The stdio client previewed `osmo_3602_2` at the bottom left with `dji_export_settings` and `osmo_pocket4P_2` at the top right in a Save as Preset preview. Reopening the dialog verified the original settings. Neither preview added a job or saved a preset. Use `tests/live_export_options.py --scratch-project ID --all-designs` on a disposable EffectBench project with the regular Custom profile to check all entries in groups of nine. The test restores the initial design before closing each form, then reopens the dialog and checks the catalog, queue, draft summary and playhead.

The live sweep verified all 27 checkmarks. At the end of one long sweep the window identity changed during cleanup. A fresh client checked the original disabled switch, design and position, with the project, preset list and job history intact. The test now uses shorter previews to reduce the time a form stays open.

A real export of an eight-second OSV produced a 1920 × 1080 H.264 file at 30 fps with square pixels. Frames 0, 120 and 239 showed the DJI logo at the top right. Submission also changed the project's disabled Avata design into an enabled DJI mark. Five native Undo steps restored the original draft, including the original linked asset. Use the saved state to decide when to stop undoing. The number of steps can vary.

### Change the export folder

In a later restoration check the folder field changed before confirmation. A second check encountered a missed click on Change. The picker now waits for three stable checks of the initial value at 400 ms intervals and checks the requested path twice on the same Studio-owned dialog. A mismatched field triggers Cancel only if the same picker is still present. An ignored Change click can be retried once on the same verified form. Windows can still replace the value after entry. The connector cancelled on that mismatch in a later check. A fresh selection verified the destination. Selection and export confirmation are never repeated automatically. One early return to the original folder saved the right path but the playhead moved to the end of the clip. This is reported separately. After using a trailing directory separator, a new MCP round trip to a path containing spaces and back verified both preferences, the queue, the saved timeline and frame zero.

The native Change button opened Studio's Windows folder picker at 100% scaling. A regular video selection persisted through Cancel. The connector preview left the queue and both preferences intact. A stale `expected_folder` stopped before opening the export form. The full timeline and individual files tests produced eight-second H.264 outputs with 240 frames at 1920 × 1080 and 30 fps. Reusing the base name for a batch produced a suffixed folder and left the first file intact.

On the panorama tab, choosing a directory immediately changed the regular preference. Switching tabs showed different locations. Cancel and reopen kept the new regular folder and the previous panorama folder. Submitting the panorama instead restored the regular preference and saved the selected panorama folder. The client verified the full job path and a 3840 × 1920 HEVC file with 480 frames at 60 fps and equirectangular metadata. The 30 and 60 fps files used square pixels and evenly spaced presentation timestamps.

The selected-clip form stopped accepting input after the Windows folder picker returned. One submission went unconfirmed and no job appeared. The connector now saves the regular preference, closes the dialog and opens a fresh export form for the chosen scope. A new selected-clip test used a directory with spaces and an accented character. It produced one verified 1920 × 1080 file with 240 frames in a single batch folder. The client restored both original destinations and checked the project summary.

### Export one selected clip

In Studio 1.2.46 the export overlay can ignore mouse commands. Opening the native task panel restores input. The connector identifies that panel by its history tab and checks that it sits beside the settings form. This input recovery step never clicks a job, its trash icon or Clear All.

The selected-clip command produced one folder per job, with one H.264 MP4 inside. Studio recorded the folder as the job output. The connector resolves the single fragment, checks the saved shot duration and returns both paths. Tests used two consecutive Free View shots of the same OSV.

| Selection | Source interval | File duration | Decoded stream |
|---|---|---|---|
| First shot | 13–16 s | 3.000 s | 90 frames at 1920 × 1080, 30 fps |
| Second shot | 16–22 s | 6.000 s | 180 frames at 1920 × 1080, 30 fps |

On the mixed track the client previewed all three shots and the full timeline without submitting any jobs. Four local renders produced the following 1080p, 30 fps files. The connector verified duration, projection and pixel format from the video streams.

| Scope | Seconds | Frames |
|---|---|---|
| MOV | 4.000 | 120 |
| OSV | 31.733 | 952 |
| MP4 | 3.000 | 90 |
| Timeline | 38.733 | 1162 |

Studio can briefly show a completion notification before the next export. The connector waits up to six seconds for dialogs to disappear without interacting with them, then checks the project again. If a dialog remains open it stops before submission.

### Output switches and method

After an individual export, Studio can remember the batch method on the whole project. The tool reads the range and selects **Single clip** before rendering a project. A subsequent nine-second render produced one 270-frame file.

| Control | Live result |
|---|---|
| 10-bit color | Enabled on a three-second shot produced HEVC `yuv420p10le`. Disabled produced H.264 `yuv420p`. The file probe checks the requested bit depth. |
| Noise reduction | Enabled and disabled in Studio. The saved dialog state was checked. The effect on noise levels was not measured. |
| Watermark | Studio displayed a DJI Avata 360 mark at the bottom right in the full timeline render. It omitted the mark in the individual clip render despite the active switch. The tool refuses `watermark=true` with a clip ID. |

### Noise reduction priority and watermark placement

Both Speed and Quality priority were selected and read back. The position menu exposed all six choices. Each was applied and verified against the combo box. The two nine-second test renders showed the DJI Avata 360 watermark at bottom right and then at top left. Studio showed Quality before export and returned to Speed when the form reopened. After a regular render with watermark disabled, reopening the dialog also showed the watermark enabled. Set the desired priority and watermark for each render. These checks cover placement, not selection of a different device logo.

### Full panorama

The same nine-second timeline rendered in Studio at 3840 × 1920 and 60 fps. The file probe reported HEVC with 10-bit color, 540 frames and equirectangular spherical metadata. A separate preview confirmed the regular 1080p and panoramic 4K preferences without submitting a job.

### Task panel

`dji_export_queue` opened the active and history tabs, scrolled the history in both directions, returned to the active tab and closed the panel. A second close did nothing. All 20 queue entries were unchanged. Both tabs reported an unselected state through Qt accessibility. The tool identifies the selected tab from the visible text brightness after checking the header controls. A changed image can also reflect a progress update.

At 100% scaling the connector checked the percentage against both rows of the progress bar. It matched a unique filename to a live timeline job at 24%. Local checks on two additional task panel captures confirmed 43% for an individual clip and 53% for the timeline. Rows with ambiguous names have no job ID. An empty list of readable percentages does not establish that the queue is empty.

The Spanish build showed a trash icon during both kinds of export. Hovering over the thumbnail, progress bar and action area exposed no pause or resume buttons. The trash icon opened a removal confirmation. The job finished while the confirmation was visible.

### Regular video resolutions

On the 16:9 mixed track the connector read all four native menu items and applied 2.7K (2688 × 1512), 720P (1280 × 720) and 4K (3840 × 2160), then restored 1080P (1920 × 1080). A narrow 4× OCR pass at 100% Windows scaling preserved 720P and distinguished 2.7K from a misread letter. The check used the form without submitting jobs.

### Frame rate and combined preview

The Studio frame rate menu showed five items at a time. The connector scrolled it and selected 24, 25, 48, 50 and 60 fps, then returned to 30 fps. A fresh MCP connection previewed 2.7K at 50 fps with High bitrate. The estimate changed to 301.5 MB. Reopening showed the initial 1080P, 30 fps and custom 18 Mbps again.

A separate selected-shot export using those 2.7K settings yielded 150 frames in 3.000 seconds at 2688 × 1512. The connector checks form values again before submitting and compares each completed stream with readable dimensions and frame rate when the job finishes within the requested wait.

### Bitrate

At 1080p and 30 fps the custom slider reached 1 and 50 Mbps. Its accessibility bounds were both zero, so the connector reads the current value after each click and stops if the exact target is unreachable. The Spanish form needed a separate OCR pass to read **Alta**.

The MCP preview selected 18 Mbps, High and Low in turn. Studio showed estimated sizes of 87.1, 217.9 and 145.2 MB. Reopening confirmed Recommended at 181.6 MB. Each preview preserved the three-shot timeline and queue. A three-second H.264 shot rendered at the 18 Mbps setting had 90 frames and an average of 21.24 Mbps. With Recommended, the same shot averaged 31.28 Mbps. The file probe reports the stream average in bits per second.

### Multiple individual clips

On the mixed track, `individual_clips=true` switched **Entire timeline** from **Single clip** to **Multiple individual clips**. The preview restored the original method and created no job. The submission created one folder and one job with three files. The active panel identified the batch at 19%. All three 1920 × 1080 MP4s at 30 fps passed stream and duration checks in timeline order.

| Source | Numbered output | Duration in seconds | Frames |
|---|---|---:|---:|
| MOV | 1 | 4 | 120 |
| OSV | 2 | 31.733 | 952 |
| MP4 | 3 | 3 | 90 |

Studio remembered the batch method after submission. Previewing a single file restored that setting on reopening. The saved project stayed unchanged. The connector limits batches to one populated video track and 100 outputs to bound file checks. For a running multi-file job, see [Cancel a running export](#cancel-a-running-export).

### Export selected groups

With two consecutive clips selected, opening the context menu on the first clip covered the next selection outline. The tool uses the last selected shot and verifies the group again before choosing **Export selected clips**. The first pair showed a 167.5 MB estimate. The last pair showed 162.8 MB for 34.733 seconds with the playhead still at frame 224.

Exporting shots 2 and 3 created exactly two 1080p MP4s, with 952 and 90 frames. The encoded video packets matched the corresponding outputs of the complete three-shot batch byte for byte. The saved project stayed unchanged.

A separate stdio run requested shots 1 and 3. Studio previewed 4 and 3 seconds at 1080p30, leaving the queue unchanged. The two native submissions created two folders with one MP4 each. The files contained 120 and 90 frames. The 31.733-second middle shot was excluded and the saved project matched its starting summary. To repeat the preview on InsertBench, use `python tests/live_mixed.py --edit-scratch-project ID --separate-export-preview`.

### Reveal a completed export

At 100% Windows scaling the history tab showed a green tick, a timestamp and separate trash and folder icons for each completed item. The MCP matches the complete title and start time to the second against the latest 100 jobs. It checks the folder outline and rejects ambiguous matches. A second OCR pass on a higher contrast crop recovered faint time digits on two older rows. After scrolling, all three complete rows were identified and the partial fourth row was ignored.

For a single MP4 the native folder button opened Explorer with that file selected. For an individual-clips export Studio opened the output folder with nothing selected. A fresh client verified the exact folder on a scrolled row and returned `already_visible` on repeat requests for the folder and the single file. The 57 original records stayed unchanged. The reveal command never clicks the trash icon or Clear All.

### Remove one history record

A newly completed job displayed Hoy followed by its start time. On one row Windows OCR merged the prefix with the first digit. Reading the clock separately recovered all six digits. The history tool checks the day and time to the second even for jobs created today.

On the Spanish build the history trash icon removed a disposable entry immediately, without a confirmation dialog. The MCP preview checks the completed row, both icons, the unique label across the full queue and the available local files. Confirmation binds the operation to the project, Studio process, queue contents, row position and file metadata. The MCP refuses to proceed if the panel changes during the final checks. It presses the icon at most once and checks the remaining records, file identities, sizes and modification times.

For a new disposable MP4, preview and a deliberately stale confirmation both left the record intact. The correct confirmation removed just that record. All 57 earlier jobs matched the baseline and a byte comparison verified the complete MP4. The same sequence passed for an individual-clips export with one numbered file inside a new folder. The file contents and all earlier records were unchanged. Clear All was left untouched.

### Cancel a running export

A fresh MCP connection matched a disposable 1080p job at 25%, opened the trash prompt and dismissed it with Cancel. The job remained active. A second request with the exact ID, output and `confirm=true` stopped the same export. Studio removed its job row and discarded the partial MP4. The 29 preceding jobs and the saved mixed track were unchanged.

The connector checks the project source, job ID, output, progress row, trash icon, prompt and both labels. The active project must contain the first source recorded by Studio. This check alone does not establish project ownership, so the exact output path is also mandatory. Only one active job can be present. The connector never retries a confirmation. It reports a job that finishes during confirmation separately from a cancelled job.

The batch test used three selected clips on the same timeline, with an expected total of 38.733 seconds. A new job used a dedicated local output folder and Studio's numbered paths. The MCP preview opened the trash prompt and pressed Cancel. A second request with the exact ID, folder, ordered paths and confirmation stopped the batch through the same prompt. Its job row disappeared and the previous 57 records matched the starting queue.

Studio retained the completed first clip. The response listed it in `remaining_outputs`. An independent probe reported four seconds of H.264 at 1920 × 1080 with 120 frames at 30 fps. Neither of the other files remained. File presence alone does not establish that an output has finished. The connector checks only the expected filenames and leaves all cleanup to Studio.

### Finalizing a completed MP4

During the eight-second watermarked export, Studio reported Done while ffprobe still reported a missing movie header. The finalized file had 240 regularly spaced presentation timestamps at 30 fps, 1920 × 1080 square pixels and eight-bit H.264. The top-left watermark overlapped the sports dashboard date on this project. The next export restored Speed priority and the disabled watermark. Both completed files passed a separate job check and the original destinations were restored.

A local replay supplied the first half of that MP4 and appended the remainder after 1.5 seconds. The verifier recovered after three additional reads. Only a missing movie header on a completed Studio job triggers these reads. All clips in a batch share the same limit. There is no second submission.

### Export history by ID

The status tool found all 11 test jobs. The default list returned the latest five. Looking up an older panorama directly and probing its local file confirmed a 3840 × 1920 equirectangular stream. The latest regular video was 1920 × 1080 with no spherical metadata. A missing ID returned an empty list.

### Import progress

An OSV import briefly stalled Studio's message loop after Windows accepted the file. The source appeared once in the grid and Studio's media index confirmed its exact path, size and 25.5255 s duration. The connector now waits up to 45 seconds for the editor and checks the original project and window again. It never submits the picker a second time. Replaying a failed response probe against the populated grid recovered the same tile. Automated tests also cover persistent stalls, duplicate tiles, a different process and unexpected dialog errors.

### Appending after a clipped source label

On an eight-second OSV with a dashboard badge, the disabled filename label extended 16 pixels beyond the last frame. The connector checked the final frame, blue clip band and blank area across the drop position before dragging. Studio appended a 25.5255 s OSV from its grid at second 8, with the last timeline frame boundary at second 33.5 at 30 fps. Undo restored the complete original shot and dashboard. A blocked drop area, an empty track or an earlier playhead fails the fallback check.

### Local media toolbar

`dji_media_library` reads the filter, sorting key and direction from native menu check marks. It checks the layout icon separately so it can also recognize an empty view.

| Control | Tested options |
|---|---|
| Filter | All items, videos, images, favorites |
| Sort | Import time, creation time, modification time, file type, file size, filename |
| Direction | Ascending and descending |
| View | Grid and list |

The test project contained an MP4 and two OSVs. Filtering to images or favorites produced no visible tiles. The video filter showed all three. Sorting by descending filename reversed the order of the two OSVs. The test restored the grid, all items and ascending import time.

### Media favorites

The local grid's context menu includes a file manager action and a removal command. The tool requires the favorite action in the middle row, a unique filename, the tile selection outline and a verified menu layout. It uses Studio's task panel to keep the overlay interactive and checks the favorite state again after a change. The scratch test marked an OSV, repeated the request without toggling it off, then unmarked it.

### Window responsiveness

During an effect edit the Studio process remained running with an unresponsive window. The saved project retained the intermediate slider value. The read-only window probe reported false, and a fresh connection stopped before UI Automation. A responsive window can still become busy after a check. Always read the saved values before retrying a partial change.

### Native transitions

The Basic library displayed ten tiles. Each downloaded through Studio and produced a linked transition of 0.9 seconds at a cut between two OSV shots. The test read back each asset, then removed the effect or undid the edit and compared both shots with the baseline.

| Preset | Saved Studio resource |
|---|---|
| `slide_left` | TR_ShotMoveLeftN |
| `slide_up` | TR_ShotMoveUpN |
| `zoom_out` | TR_ShotZoomOutN |
| `stretch_right` | TR_StretchOffRightN |
| `stretch_left` | TR_StretchOffLeftN |
| `twist_roll_right` | TR_ShotMoveRotationRightN |
| `zoom_in_01` | TR_ShotZoomInN |
| `slide_right_01` | TR_ShotMoveRightN |
| `slide_down_01` | TR_ShotMoveDownN |
| `roll_left_01` | TR_ShotMoveRotationLeftN |

A network error over the Basic grid used to hide all ten cached transitions from the connector. Pressing the red Retry link in the Spanish editor cleared the message. Replaying both captures verified the complete grid and located the link only on the error screen. A fresh stdio session opened empty Favorites twice, returned to Basic each time, checked all ten cache entries and verified that Retry without a notice and Download on an installed preset left the playhead and project unchanged. The standalone missing-preset path was simulated because all ten assets were already installed.

A separate stdio run previewed all ten installed presets at frame 90 between two shots. Each returned an image from the render window and restored frame 90. The saved project summary, including Push In on the second shot, matched the baseline after each sample. Single clicks with just one shot produced a warning about missing consecutive clips. Preview requires two confirmed adjacent shots at an empty cut. These checks cover playback and project preservation. They do not rate the artistic quality of a transition.

Through stdio, `dji_transition` listed all ten cached presets, added Zoom In 01, selected it, changed its duration to 0.6 seconds and removed it. A fresh project read matched the original tracks. The separate Zoom Out experiment verified undo and redo of a duration change. The tool checks the full three-column layout because OCR can lose the arrows in names.

With three consecutive three-second shots, Apply to all copied Slide Right 01 and its duration to the second cut. Repeating the operation with a changed duration replaced the destination ID. The stdio test checked both cuts at 0.6 seconds and reset only the first to 0.9 seconds. Studio's reset icon updated the inspector immediately but the saved duration remained stale until another edit. The connector uses the numeric duration field for a verified reset.

At timeline zoom 20, a 0.1-second transition was too narrow to reselect. At zoom 45 the same cut exposed a selectable tile. The new width check asks for more zoom before shortening below 20 pixels. At that magnification the upper border of a 1.5-second transition crosses the next clip header. The connector checks the sides of the transition against its duration before accepting that outline. With Zoom In 01, the stdio client verified both step arrows at 0.1 and 0.2 seconds, a slider change to 1.5, steps to 1.4 and back to 1.5, a slider change to 0.6 and reset to 0.9. The original project summary matched after removal.

To repeat the single-cut smoke test, cache Zoom In 01, fit the two-shot EditBench fixture in view, then run `python tests/live_studio.py --edit-scratch-project ID --transitions`. The test edits the disposable project and compares the final tracks with the originals.

### Project settings

The dialog showed an editable name, a read-only location and an aspect menu. Cancel discarded a temporary name and a 9:16 selection together. The saved project retained the original name and 16:9 canvas. The confirmation tests cycled through 9:16, 1:1, 4:3, 3:4 and back to 16:9. The stdio client changed the name with the square format and restored it with the original aspect. All shots matched the original tracks.

### Global settings

All six pages were opened and identified by the selected row and the title. Studio showed a separate owned window. The media page truncates the text of both Log switches to the same prefix in Spanish. The connector checks the exact row positions and verifies the saved boolean in the General section of Studio's preferences file. Writes use the Studio UI.

| Section | Live checks |
|---|---|
| Advanced | Read the disabled usage data checkbox and enabled QuickLook checkbox. Both are read-only in this tool. |
| Paths | Opened both native [folder pickers](#global-folder-settings) and checked preview and Cancel. |
| Cache | Opened and closed both cache menus, checked the active rows and read the size limit and usage. No content deleted. |
| Media | Toggled Log recovery for preview, Log recovery on insertion and suppression of the loop recording merge prompt individually. Restored all three. |
| Codecs | Toggled hardware decode and encode separately and restored both. |
| Environment | Verified the Spanish restart warning and Cancel button, ran the native compatibility check and recovered the project. |

The resource and system cache menus each exposed three choices. Studio marked automatic cleanup disabled for resources and size-based cleanup for the system cache. The connector matches each selector to the checkmark and menu text, then closes the menu with its arrow. OCR sometimes confused a 7 with a 1. Usage is an estimate based on agreement between at least two of three reads at different scales.

The environment check preview verified both buttons against the Spanish save-and-restart notice, then canceled and returned to the editor. A separate call backed up the sole paused project and confirmed the restart once with no pending exports. Studio restarted through its own launcher. Home displayed a recovery prompt. The client verified the saved timeline, previewed recovery, pressed Restore and reopened the unregistered tab. The saved project matched its initial state after each step.

A new editor process confirms the restart. The result also requires the detection flags, a recognized result and a change to the recorded date or run time. The date alone stayed the same across two runs on the same day. A repeat through MCP returned `check_result=success`, `recovery_pending=true` and `timeline_matches=true`. Restore and reopen again preserved the timeline. If both values repeat, the connector reports `unverified` even if an earlier successful result is still present.

### Global folder settings

The Paths page has two Edit buttons. On the Spanish interface the upper one controls draft storage and the lower one controls the default download folder. Each opened a Windows picker owned by the Global settings window. The folder field initially contained no text. The address bar identified the current location. For the localized Downloads shortcut, the connector resolves the Windows known folder and checks it against the visible path.

The client previewed both settings with a separate local folder, typed the path in each picker and used Cancel. The existing project locations, selected timeline and both original settings stayed intact. The draft location was tested through preview and cancellation only. Confirming a different draft root has not been tested with live projects.

For downloads, Studio saved the selected test folder. Reopening its picker within the same settings window produced a mismatch on the first attempt. The connector now closes Global settings, opens it again and waits for a stable matching address. A fresh client previewed and confirmed the return to Downloads. The reopened picker and Studio's saved download setting agreed. The temporary folder remained empty. No draft was relocated.

The Studio catalog stored a folder for all 29 entries on this machine. A client checked each location and loaded five test projects. A separate local database fixture had one project ID with two copies of the same draft in different locations. Project listing, loading and backup used the registered location. Invalid and redirected storage prevented access.

### Cache policies

The native Spanish dialog showed separate resource and system selectors, each with Off, By size and By time in that order. On the system row, selecting Off hid the limit. Selecting By time displayed a 30-day field seven pixels to the left of the size field. Each exploratory selection was restored to By size with a 5 GB limit. The inspected cache folders retained their original files during the age-mode check.

The stdio client used `dji_cache_policy` to preview and set the system limit from 5 to 6 GB, then preview and restore 5 GB. The native field and the saved value agreed at 6,442,450,944 and 5,368,709,120 bytes respectively. All other policy entries and the paused project were unchanged. A wider OCR crop let the read-only tool report both 123.9 MB and 7.6 MB.

Use `python tests/live_cache_policy.py --project ID` with one paused project, Spanish OCR, 100% scaling and an idle export queue. It previews both menus and verifies the unchanged policies, project and frame. No cleanup permission is needed to run it.

The numeric age edit, writes on the resource row and confirmed mode changes through the MCP are covered by simulated tests. The live checks did not exercise the trash icons. The connector refuses unknown modes, ambiguous or incomplete CacheCleaner entries, unexpected units and a mismatched menu selection.

### Keyboard shortcuts

The player, edit and basic tabs use different dialog heights. The tool checks the highlighted tab, profile selector and saved preference, then returns the visible key map. It closes the dialog with Cancel. Studio applied each of the four profile choices immediately, including when Cancel was pressed. The test switched back to the original Premiere Pro profile. Switching profiles leaves the individual bindings intact.

A live stdio client read all three pages of each of the four profiles. Presence and absence matched the saved configuration on all 180 fields. Premiere Pro and Custom 1 had no speech recognition or audio separation binding. Final Cut Pro and Custom 2 had no Copy Properties binding. The test switched back to Premiere Pro and compared all four stored maps with their starting values.

The 1.2.46 build stores version 19 keyboard profiles in `media_db/shortcut.ini`. The reader recognizes 52 command names. The UI shows 45 rows and the other seven commands have no separate row. For example, `SelectAll` and `addPanoramaRegionKeyframe` are stored as Ctrl+A and Ctrl+Alt+G on the tested profiles. A key can be absent, and a visible symbol can differ from the stored name. Premiere Pro shows a plus sign where the file specifies the equals key.

The three shortcut pages expose 12 player, 20 edit and 13 basic fields. The connector checks the number and positions of the labels in both columns. The returned screenshot is the reference for the actual key symbols. Some command names are truncated by Studio.

On Custom 2, the stdio client verified that the Play/Pause field already contained Space, staged J and discarded it, previewed clearing Space, and rejected a stale confirmation. M produced a conflict with Add Marker. The client used the left Cancel button and verified the map. The Spanish prompt for discarding a preview has two buttons labeled Cancelar. Only the red right button discards changes. Create Project produced a temporary locked-field message. Clearing an unassigned field returned unchanged.

The client then previewed and saved J for Play/Pause. After reopening, the 44 other fields matched the initial reference. A second preview and save restored Space. All 45 original fields matched and the client switched back to Premiere Pro. The dedicated tool checks the rendered binding. The test did not use J as a playback command.

With `check_editable=true`, the client focused every field in Custom 2 without sending any keys. The command names below are translations of the visible Spanish labels. On this build, clicking a locked row can leave the preceding editable row highlighted. The connector checks the locked message and never sends input to the previous row.

| Page | Accepted focus | Locked slots |
|---|---|---|
| Player | 12 of 12 | None |
| Edit | 20 of 20 | None |
| Basic | 8 of 13 | `left_2` Undo, `left_3` Redo, `right_1` Create Project, `right_2` Import File, `right_5` Exit DJI Studio |

To repeat the focus checks, select a custom profile and run `python tests/live_shortcuts.py --scratch-project ID` with only the disposable EffectBench project open. Add `--preview-key J` to test Play/Pause staging without saving.

Tests using directed Ctrl, Shift and Alt messages with J produced only a bare J on this build. All three proposals were discarded. The assignment tool rejects modifier combinations. It does not send system-wide input or change the keyboard state of other applications.

A display change left the overlay displaced 177 pixels right and 124 down on a 1920 × 1032 editor. The client verified the translated shortcut card and closed it without changing the map. The screenshot now aligns the two native windows using their actual screen positions.

The checks compare the luminance bands of each key image, excluding the focus border and adjacent clear control. Studio can round individual antialiased subpixels differently after reopening the window.

### Reset a keyboard profile

On the Spanish build the left button in the shortcut footer read `Restablec…`. Clicking it immediately restored the active custom profile without an extra confirmation or a press of Save. The tool previews the differences from the corresponding built-in profile without pressing that button. It includes a command even if no editable slot exists for it.

Starting from unmodified Custom 2, the client saved J on Play/Pause and verified that it was the only change among the four profiles. Reset preview listed J → Space. An incorrect revision failed before opening the dialog. After confirmation the client checked the saved profiles, compared all three tabs and reopened the window to verify the result. The original profiles matched. Reset on a profile already at its defaults returned `unchanged`.

On Custom 1 the client previewed clearing Space, saved the empty field and read back a null Play/Pause key. The reset preview showed just the missing key. A stale revision was rejected and a confirmed reset restored Space. Both custom maps matched their original defaults and Premiere Pro was active again.

### Native titles

Dragging the default text tile above a shot created a three-second `TextClip` on a type 3 track. The tests placed it at zero and at the second shot's start, three seconds in. The stdio client edited a two-line title containing an accented character and the degree symbol. The connector uses the selected `textContentArea` field. The reader reports the font asset separately from file paths.

The preset grid was tested left to right. The first row contains `none`, `white_black`, `black_white`, `yellow_black`, `pink` and `blue`. The second contains `green`, `red_white`, `white_blue`, `brown` and `purple`. The tests compared the selected tile and color swatches with the saved foreground and outline. Removal checks the title outline, inspector, clip ID and absence of a video selection before directing Delete to Studio.

### Title formatting

The selected title inspector exposed the following controls on the same OSV fixture.

| Control | Saved result |
|---|---|
| Bold and italic | Independent flags. Studio omits a disabled flag. |
| Left, center, right | An absent alignment field, 1 and 2, respectively. |
| Font size | 90 to 72 and back. |
| Opacity | 80% saved as 0.8. |
| Stroke | Off cleared the outline alpha. On restored the last opacity. |
| Stroke width | 18 in the inspector saved as 36. |
| Stroke opacity | 65% saved as 166/255. |
| Scale | 120% changed both axes together. |

On a 1032-pixel-high editor the visible inspector ended at y=672. Windows accessibility still reported a title scale slider at y=813, over the timeline. The connector checks the visible panel edge before interaction, scrolls the title panel when needed and recovers its position from the stroke checkbox and scale slider. The MCP changed scale from 100% to 120% and back, enabled stroke, changed its width from 32 to 18 and back and disabled it. All saved nodes matched afterwards.

Run `python tests/live_studio.py --edit-scratch-project ID --titles` on the two-shot fixture to repeat a title insertion, multi-line edit, style changes and removal. The tool checks the native slider or button state before acting. A numeric popup must be the expected size and show selected text. The readback compares the entire project summary with only the requested field allowed to change.

### Position and Size for titles

On a single three-second title, the MCP set X to 480, Y to −270 and rotation to 15°. Studio saved 0.25 for each translation and 15 for rotation. Reset restored both translations and rotation to zero. A separate test with X at −300 and Y at 310 confirmed both signs. The connector matches the section heading, rotation label, stroke switch and scale slider before sending input.

The six buttons below Rotation align the title box to the canvas. Studio recorded the horizontal buttons as 0, 1 and 2 and the vertical buttons as 3, 4 and 5 in `clip.lastAlign`. On this title left and right produced offsets of ±0.66295, top and bottom ±0.78750. Text metrics affect these values. Verification checks the saved alignment code and protects all nodes except that metadata and the requested transform fields. A manual X or Y edit cleared the alignment record. Paragraph alignment kept its own setting.

### Title color picker

The native Text panel exposed separate RGB pickers for text and stroke. At 65% stroke opacity the MCP set the outline to RGB (30, 66, 156) and the text to (244, 197, 75). The saved outline alpha remained 166/255 within single-precision rounding. The connector checks the original swatch, picker location and RGB mode, requires three writable fields with matching values, confirms keyboard focus before each entry and verifies the entire saved summary after each channel. Clicking the swatch again reopened the popup, so the client closes it via the Text header.

### Native title fonts

The MCP selected Arial, scrolled to Courier New and restored the System entry (Segoe UI). The picker includes recent families and favorites above the system list. Arial appeared twice. Adding it to favorites, requesting that state again and removing it left the title and draft untouched. One scroll moved the System row from y=633 to y=557 after 0.9 seconds. The client waits for two matching reads, checks each name at two OCR scales against locally installed Windows families and verifies the adjacent heart. Only complete recognized names are offered.

Studio can retain an unreferenced font asset in the project when switching back. The connector checks the original and new asset links, the title and every other node. Undo after selecting System restored the Courier New project. A second Undo recovered the original asset list and exact title formatting. Studio may retain recent font entries even after Undo.

### Add titles at a frame or on a specific layer

In an eight-second OSV project at 30 fps the MCP placed identical captions at frames 0, 120, 60 and 150. The first two went to layer 1. The third overlapped both so the MCP dragged the default Studio tile to a new layer. The fourth explicitly targeted layer 2 and began exactly where the third ended. A request at frame 90 on layer 2 was rejected before moving the playhead. After each insertion the MCP checked the new clip ID, row, default caption and three-second interval before changing its text. A separate first title started at frame 45 inside the shot. Undo recovered the original project after both runs.

### Remove a selection across layers

The MCP selected two captions on separate rows and removed them with one Delete. The lower track retained its other caption. The upper track disappeared. With that caption still in place, the MCP removed two overlapping sounds together. Both empty audio tracks disappeared. The original assets stayed in the project. Each Undo restored the exact saved nodes, including the asset references. In a separate check, deleting both lower captions left the upper track's stored index at 2. Use the actual track IDs and the visible layer order instead of assuming stored indices are contiguous.

### Slide a selection across layers

The MCP moved two overlapping five-second sounds from frames 30 and 0 to frames 60 and 30. A stale preview revision was rejected before the gesture. With those waveforms in place, three selected titles on two tracks moved from starts 30, 150 and 90 to starts 0, 120 and 60. Moving them forward again recovered the same saved project. The tool checks the new clip and track intervals in microseconds, the other nodes, the selected IDs, the target frame and restoration of the timeline switches.

### Reorder video underneath titles

At frame 45, the MCP appended the first two OSV shots together after the third. Durations changed order from 3.0, 2.4, 2.6 seconds to 2.6, 3.0, 2.4 seconds. Selecting the last two together and dropping them before the first restored the original nodes. All three captions on two layers and both sounds retained their timings and settings across the two drags.

### Select across title, video and audio tracks

With the playhead at frame 30, the MCP selected two captions in one row, two different pairs across text rows, all five clips, just the video and sound, an empty selection, the upper caption with video and sound, and only the three titles. The upper caption spanned frames 60–150. A gap at frames 90–120 on the lower text row let the rectangle reach the video and sound without selecting either lower caption. All eight gestures preserved the playhead and the complete saved draft.

The connector checks the empty starting area, playhead, strip outlines, video headers and waveform positions against a common time scale. It requires consecutive entries within each selected row and returns IDs in saved track order. Nonconsecutive clips within one row still cannot be selected by a single rectangle.

### Titles over independent audio

Studio stores new tracks in creation order. The video stayed at index 0, the first soundtrack had index −1 and two captions occupied indices 1 and 2. With the soundtrack in place, the MCP switched between audio, video and text, cleared the selection, changed the first caption and placed a second overlapping caption at frame 45. The saved audio and video clips stayed unchanged. Keep every waveform and title visible from the start of the ruler at 100% scaling. Increase `dji_timeline_height` if necessary.

The reverse insertion order also worked. With one soundtrack and both titles already present, Studio placed a second copy of the sound at frame 45 below the first. The timeline was 490 pixels tall. The MCP switched between the upper title and the two waveforms, muted and unmuted the lower audio track, set its volume to 62% and enabled fade out on the upper sound. Each change matched the intended track or filter in the saved project.

The MCP moved the second sound from frame 45 to 60, shortened it to end at frame 180 and split it at frame 120. After previewing removal it deleted just the new right segment through the native context menu. The other sound retained its fade and both titles stayed intact.

### Video cuts and framing diamonds with titles and audio

With two title tracks and two audio tracks, the MCP added and removed a Free View key at frame 75. It then split the eight-second OSV at frame 90, trimmed the second shot's right edge to frame 195 and trimmed its left edge at frame 120. With the main track magnet on, Studio closed the gap and the video ended at 165. Both captions, both sounds, the lower volume and the upper fade stayed intact. The saved project matched each preview.

### Markers with titles and multiple soundtracks

With the upper text selected at frame 90, Studio's marker button created a project marker. The MCP refuses a title ID as a clip marker owner. It moved the project flag to frame 135 and added a marker to the second independent sound at frame 75. Moving that flag to frame 105 changed its source position by one second. With an additional video marker at frame 30, the MCP previewed and removed the audio marker through its context menu, preserving the video and timeline flags.

### Layered title selection

On a timeline with one video track and two text tracks, `dji_select_clip` distinguished four titles, including adjacent segments with identical captions and another identical caption on the lower row. The MCP read the initial selection, selected each clip individually, switched to the video and cleared the selection. The playhead stayed at frame 105 and the saved project was unchanged. Keep all strips visible from zero at 100% scaling, with at least one pixel per frame and 38 pixels per title. Use the title's own ID from `dji_read_project`.

The MCP edited a caption in the lower row, applied bold and a custom RGB color to separate halves of a split title, changed a lower title's Y position, applied the pink preset to its neighbor and removed only the right half of the split. Each operation was checked against the saved project.

### Split a native title

With two title tracks, the MCP trimmed the second title on the lower track from frame 210 to 195, moved the upper title from frame 60 to 30 and split the lower title at frame 160. Studio preserved the first segment's ID and selected the new right segment. The connector verified the original text, both microsecond ranges, the duplicated style and position filters, the shared font references and all other saved nodes. Preview checks the requested interval. Actual splitting requires at least 40 visible pixels on each side.

### Native title timing

At 30 fps Studio moved a title from frames [0, 90) to [60, 150). At frame 60 the MCP read the selected video, selected the title, cleared selection and selected each clip individually. Every gesture preserved the playhead. The client then dragged the start to 90 and the end to 180, moved the three-second title to [30, 120), extended the left edge to 15 and shortened the right edge to 105.

Each drag verified the teal strip, the selected borders, the ruler and the paused frame. The connector checks both saved microsecond intervals, all other project nodes and the original snapping switch. Removal worked at frame 15 without a corresponding video cut. Studio retained the unused font asset after removing the title. Undo restored the title, including the text, custom colors and timing.

### Clip audio and separation

The test used a 4.5-second flat MP4 with stereo AAC. The available OSV samples had no audio streams. On the video clip the Audio tab offered a volume slider. The MCP client changed it from 100 to 60 and back. Extract audio muted the source clip and created an AudioClip with the same asset path, source range and timeline interval. Studio marked both clips as separated. Undo during the initial experiment restored the original one-track summary.

The extracted clip's inspector added Fade in and Fade out. Both saved a two-second duration. The test set volume to 75 and exported the full project through Studio at 1920 × 1080 and 30 fps. A local comparison of decoded test signals measured RMS amplitude in 250 ms windows. Relative to the source, the first window was 0.018, the central windows were 0.746 and 0.749, and the final window was 0.088. The comparison covered all 216,000 samples at 48 kHz. The connector does not process the exported audio.

### Music panel

The local page displayed imported audio. Studio offered eight song categories and seven sound effect categories. Opening one library shifted the other header. The tool starts from the collapsed local page, checks both headers, then confirms the highlight and caption for the target category. The live test visited every category below.

| Library | Category keys |
|---|---|
| Music | recommended, travel, vlog, romantic, happy, tempo, cute, relaxed |
| Effects | dji, style, nature, voice, animal, transition, variety |

The two search fields returned visible results for a song title and a nature sound. No music or sound effect downloads were requested. OCR can miss durations and confuse similar characters. The tool also returns a screenshot of the list.

The Extract audio picker added a WAV directly and extracted an M4A from a flat MP4. The visible row had to match a unique title in Studio's local SQLite catalog. At frame 90 of a 30 fps sequence with two OSV shots, the + button added the extracted track from 3.0 to 7.5 seconds. A separate MCP test placed a five-second WAV from 3.0 to 8.0, set its volume to 60% and enabled a two-second fade out. Both tests checked the two video clips against the saved pre-insertion summary.

A full 1920 × 1080 export at 30 fps contained 270 video frames. With the WAV at 100% and no fades, a local decode at 48 kHz measured the first sample over 0.0005 at 3.000 s and the last at 7.9997 s. The windows before 2.95 s and after 8.05 s were silent. This separately verifies that the rendered sound follows the saved playhead insertion.

### Camera movements

DJI Studio displayed seven categories with 57 entries and 50 distinct template IDs. Some names occur more than once. The tool reads the installed catalog in order, validates the library heading and the target caption, then drags the preset onto the target shot. The catalog is only used for metadata. Studio creates the actual keyframe group.

The stdio client played the first sample in each category, starting at frames 25, 50, 75, 100, 125, 150 and 175 respectively. Each returned a sample image, a running sample counter and the original paused timeline frame. On the first Forward test, the slider read 115 after leaving a sample at timeline frame 125. The visible playhead was unchanged. The connector now repositions the slider only after verifying the same editor, paused state, playhead and saved project. A repeat returned 125. Snow 01 also returned to frame zero using the shared sample player. The shot and dashboard were unchanged. Use `tests/live_movements.py --edit-scratch-project ID --preview` on MotionBench to check one sample per category.

All 50 distinct templates were applied and undone on the eight-second, 30 fps OSV fixture. The restored track matched the complete original summary each time. The saved template IDs and all 111 individual key times matched the installed catalog. This checks saved edits, not rendering quality. The two Wrapped Asteroid entries resolved to different IDs, Camera_360_53 and Camera_360_39.

| Template duration | Unique presets |
|---|---:|
| 4 s | 33 |
| 5 s | 16 |
| 6 s | 1 |

Forty movements saved two keyframes, nine saved three, and one saved four. The following examples cover all categories.

| Category | Example | Seconds | Saved samples |
|---|---|---:|---:|
| Recommended | 360° Asteroid Unfold | 4 | 2 |
| Classic | Push In | 4 | 2 |
| Creative | Out & In | 5 | 3 |
| Asteroid | Fwd to Asteroid 1 | 6 | 4 |
| Forward | Half-Orbit Move | 4 | 2 |
| Rotation | CW Roll | 4 | 2 |
| Flight | Pan Left 180° | 4 | 2 |

Pressing the red **+** on a selected sample places the movement at the paused playhead. Hovering alone did not reveal the button on Push In. The stdio test paused at frame 45 on an eight-second OSV and verified Push In at 1.5 and 5.5 seconds. The source started at 16 seconds, so the saved group covered source seconds 17.5 to 21.5. Asking for frame 46 while paused at 45 or starting a four-second preset one frame too late left the track unchanged.

The client added and undid eight templates covering all seven categories. Recommended, Classic, Creative, Asteroid, Forward, Rotation and Flight started at frames 25, 45, 30, 15, 32, 30 and 60 respectively. The second Asteroid test started at frame 60. All 20 saved key times matched the catalog plus the requested offset. Undo restored the original summary and dashboard after each edit.

The Flight heading shifted in OCR when the sample was selected. Reading the same image at a second scale confirmed the label without increasing the position tolerance. In & Out from Flight saved three keys at 2, 4.5 and 7 seconds. Fwd to Asteroid 1 filled the remaining six seconds exactly, with keys at 2, 4, 6 and 8 seconds.

A fresh client added a manual framing key at zero, then used Add for Push In at frame 30. The original manual key stayed identical and the movement saved keys at seconds 1 and 5. The first Undo restored the shot with its manual key. The second restored the original shot.

### Multiple movements on one shot

Studio silently replaced a movement when Add was pressed on its final key. On the eight-second test shot, Push In from 0 to 4 seconds disappeared after Pull Out was added at second 4. Undo recovered the original group. A separate test started the replacement inside a movement on the second OSV. Studio assigned a new ID at the requested frame. Both endpoints therefore count as occupied when planning a new movement. The connector requires the saved group IDs in order, plus the specific replacement ID for a deliberate overwrite.

The second OSV started at timeline frame 240. Push In occupied frames 270 to 390. The stdio client rejected missing and stale IDs, a start at 390 and a replacement that would have extended into another movement. Pull Out at 391 kept the complete first group and its source reference. The saved field of view matched across frames 390 and 391. Explicit replacement of Pull Out with Push In kept the first movement but introduced a 40° change. Three Undo operations restored each previous state. These checks cover saved poses. Inspect playback on both sides of each join.

A second stdio run added Push In at 270, Pull Out at 620 and then CCW Orbit at 450. The new interval ended at 600. The client verified both neighboring groups and reported 59 empty frames before the orbit and 19 after it. Replacing the first movement preserved the two later groups.

At frames 270 and 391, the slider could still report the sample end of 120 even though the timeline handle had not moved. The connector rechecks the editor, paused state, handle and saved edit before correcting the slider. Both frames were verified through a separate player read.

Use `python tests/live_movements.py --edit-scratch-project ID --chain` with a disposable project named MotionBench, one Free View OSV at 30 fps lasting at least ten seconds, no keys and the player paused at zero.

### Previous and Next inside movement templates

On the second OSV the stdio client applied Push In at frame 270 and Pull Out at 450. Starting at 330, Previous reached 270. Three Next commands reached 390, 450 and 570. Two Previous commands returned to 450 and 390. Each response identified the correct movement. Both complete group nodes and the saved project summary remained unchanged. Undo restored the shot after each application.

### Edit a camera movement key in Manual Framing

The stdio client applied Push In at frame 30 on an eight-second Free View OSV. It rejected an unknown movement ID at 30, the right ID between keys at 90 and a missing ID at 150. It then tested each control separately. After every change, Undo restored the complete summary, movement nodes and view channels.

| Control | Timeline frame | Saved result |
|---|---:|---|
| Yaw | 30 | 12° |
| Pitch | 150 | −15° |
| Roll | 150 | 10° |
| Field of view | 30 | 72° |
| Distortion | 150 | 0.90 |
| Wide | 30 | 60° field of view, 0.60 distortion |
| Ultra Wide | 150 | 78° field of view, 0.50 distortion |
| Spherical Correction | 30 | 80° field of view, 0.20 distortion |
| Asteroid | 150 | −90° pitch, 138° field of view, 1.00 distortion |
| Zoom minus | 30 | 73.5° field of view, 0.95 distortion |
| Zoom plus | 150 | 46.5° field of view, 1.00 distortion |

The endpoint was stored one microsecond before the displayed time. The connector matches the timeline frame and verifies that the exact source timestamp survives the edit. Numeric drags and zoom clicks run once. Studio can take longer than two seconds to save. The readback compares all saved framing channels, including precision absent from the summary.

A second template, Out & In, had keys at frames 30, 105 and 180. Next moved from the first to the middle key. The stdio client turned that key from 0° to 10° yaw. The saved first and last poses stayed identical. Undo restored all raw channel data.

### Camera movements with titles and sound

A disposable eight-second Free View shot at 30 fps carried a three-second native title and two five-second WAV clips on independent tracks starting at frames 0 and 30. The Windows client used Studio's Motion library, timeline handles and Video inspector at 100% scaling. It checked the saved title, audio filters, linked media and picture transform after each edit.

| Control | Saved result |
|---|---|
| Classic, drag to the shot start | Push In created keys at 0 and 120 with fields of view of 80° and 40°. |
| Next and Previous | Navigation moved from 0 to 120 and back to 0 with the correct movement ID. |
| Video inspector, numeric input | Entering 10° yaw at frame 0 changed one value in the saved project. The other four pose values, the second key and interpolation were unchanged. Repeating the request returned `unchanged` with zero edits. |
| Forward, Add at frame 30 | `Camera_360_49` occupied frames 30–150 while the title and both sounds were present. |
| Orange handles | The left handle moved from 30 to 16. The right edge reached 93. Both original poses and the template reference survived. |
| Add another movement | `Camera_360_16` saved keys at 107, 167 and 227. The join reported 13 free frames and a 90° pitch change. |
| Replace at frame 112 | Classic Push In occupied 112–232 with a new group ID. The first movement kept its original key data. |
| Delete one orange strip | A preview inside the first movement followed by confirmation removed just that group. The second remained at 112–195. |
| Manual Framing reset | Preview and confirmation at frame 137 cleared the remaining group and restored the default static view. Undo restored the exact group. Undoing the earlier deletion took separate steps for its asset and its keys. |
| Single-frame adjustment | After restoring both movements, moving the second end from 195 to 196 at zoom 39 changed only the template timing and its range reference. |

The title shifted the clip outline and compact orange borders by one pixel. A pink line between two templates also crossed one endpoint diamond. The connector checks both orange edges together, the white selection outline and the two diamonds before using Delete.

Studio sometimes rounded a handle to an adjacent frame on release. In one test it saved frame 92 despite showing 93 during the drag. The MCP returned the observed and requested frames in an error. A second attempt at zoom 40 left the range unchanged and also failed verification. Inspect the saved range before deciding whether to adjust it or use Undo. The MCP never repeats the drag automatically.

### Retime a movement with its orange handles

Dragging the middle diamond selected that key without changing the saved time. Dragging the center of the highlighted strip did not move the template. The lower corners of the orange highlight changed its duration. A drag of 25 pixels at the left edge landed one frame early. The connector reads the playhead before releasing the handle to refine the position.

Out & In originally occupied frames 30 to 180 with a middle key at 105. The stdio client previewed and performed each drag independently on a selected eight-second Free View shot at 30 fps. The playhead followed the new edge and Undo restored all framing channels after each test.

| Edge | Requested frame | Saved timeline keys |
|---|---:|---|
| Start | 45 | 45, 112, 180 |
| End | 150 | 30, 90, 150 |
| Start | 15 | 15, 98, 180 |
| End | 210 | 30, 120, 210 |

Studio kept the original template duration in the group and changed its source interval and the reference on the Free View channel. The last sample originally sat one microsecond before the endpoint. After a resize the sample matched the endpoint exactly. The check compares the unrounded timing proportions with a microsecond tolerance for that difference.

A two-shot stdio test placed Push In at frames 270 to 390 and Pull Out at 391 on the second OSV. At 390 the inspector rejected the second ID. Setting yaw to 12° on the first template reported a −12° change into the next movement. Undo recovered both movements. The handle command rejected an extension to 391. Shortening Push In to frame 360 produced 30 empty frames before Pull Out. The client verified the unchanged neighboring movement and source reference, then undid the drag and both applications. The first shot and its dashboard were unchanged.

### Delete a single camera movement

Right-clicking the orange area opened a clip menu with **Delete clip**. Right-clicking an endpoint did not expose a movement menu. A compact movement displayed two thin orange lines. Once selected, the highlight covered the height of the shot and the end diamonds turned white. The removal command verifies the saved interval, the selected shot outline, room between keys and the highlight before sending Delete once to the Studio window. It refuses to delete with a text field focused, a different selection or an expired preview.

On the second OSV the stdio client previewed Push In at frame 330. It reported keys 270 and 390 and the ID of the later Pull Out movement. A stale revision was rejected. Confirming the preview removed only Push In. The entire saved Pull Out node and source reference were unchanged. The earlier shot, its dashboard and the paused frame were preserved. Removing the only movement in a separate test left a static Free View shot.

A second test used Push In twice, with adjacent endpoints at 390 and 391. Deleting the first instance left the second intact, including its source reference. One Undo restored both instances because the template remained in use.

When no other movement used Push In, the first Undo restored only a type 15 asset and its metadata. The second Undo relinked the movement to the shot. Redo removed the link before removing the unused asset. The connector recognizes the separate asset change only if both nodes match, their IDs agree with the draft asset list and every other saved node is unchanged. The stdio test checked the sequence in both directions and verified the restored track after undoing the original applications.

### Reset movements with Manual Framing

On an eight-second Free View OSV, the reset preview listed Push In at frames 30 and 150. A stale revision was rejected before clicking. Studio cleared the group both at frame 90 and at frame zero in separate runs. One Undo restored it in each case.

A third run included a separate manual key at frame zero. The preview reported that key as well as both movement keys. The circular arrow removed all three, leaving the default static pose. Undo restored the mixed shot. Two further Undo steps reversed the original additions and the client checked the original shot and dashboard at frame zero.

On a two-shot timeline, Push In occupied frames 270 to 390 and Pull Out occupied 450 to 570. With the playhead in the gap at 420, the preview listed both movements. The reset restored the original static shot. One Undo recovered both original nodes and source references. The first shot and its dashboard remained intact.

### Saved movement templates

The saved group references a camera template asset. Studio omits a hidden mirror tail when saving rolls and flips. On a separate two-shot sequence with a manual key at zero, Push In started one frame into the second shot. It retained the existing manual key and changed the field of view from 80° to 40° over four seconds.

To repeat on an expendable project named MotionBench, pause at frame zero with one eight-second OSV in Free View at 30 fps. Use default speed and no keys. Run `python tests/live_movements.py --edit-scratch-project ID --category classic --preset Camera_360_05`. Append `--at-frame 45` to test the Add button on Push In. Omit both optional filters for all unique presets. The test stops on an unconfirmed change. Inspect the shot before resuming.

### Effects library

The Effects panel displayed Basic (42 entries), Split (13), Light (14) and Retro (12). The 81 entries referenced 79 distinct effects. Both Movie effects appeared in two categories. The MCP client opened all four sections, read the download icons and scrolled to Bullet screen at the end of Basic. Catalog names and IDs come from Studio's cached metadata. The visible list checks the grid and on-screen captions. It does not return the resource URLs. The initial scan matched 79 of the 81 entries by caption. The remaining two were B&W and B&W Film. A second OCR pass over isolated captions confirmed both complete names. A fresh live scan identified all 81 entries across three Basic pages, one Split page, two Light pages and one Retro page. This checks labels only. The individual effect tests are listed separately. Tiles that still lack an independent match are marked `row_only` and cannot be applied.

Studio downloaded and applied B&W Film and B&W in separate tests on the same OSV. The Effects inspector reported two sliders for B&W Film and none for B&W. The library moved the B&W Film row after download and the original drag was refused. The connector now locates the downloaded tile again and independently verifies its current position before dragging. When the selected Basic heading was above the viewport and a repeated sidebar click had no effect, scrolling back to the heading restored navigation.

With Snow 01 and the General dashboard on the same OSV, Studio displayed three adjacent enabled labels before the disabled source name. The connector matched a single selected shot at frame zero, opened the second badge after the perspective label and verified all 16 dashboard indicators with the effect both enabled and disabled. Re-enabling the effect restored the original summary. Keep the whole dashboard label visible to open it from the timeline.

With the playhead crossing the second shot's General label, Studio obscured part of the text. Starting on Video, the connector opened the Dashboard inspector through the tab strip, checked its switch and read all 16 indicators. The playhead stayed at frame 300 and the saved project was unchanged. Ambiguous badges still stop the command.

The native test downloaded Snow 01 and 2x Horiz through Studio. Dropping an effect on an OSV shot added an EffectFilter linked to a Studio resource. The inspector's Effects switch disabled and re-enabled it without changing its ID. Replacing it assigned a different ID. The connector checks the complete timeline summary and waits for Studio's notification to clear. It refuses to apply a tile inferred only from adjacent labels.

### Library favorites

On the paused OSV, opening Favorites highlighted the sidebar label, hid the categories and displayed the empty message. Reopening Effects restored Basic, Split, Light and Retro. The frame and project summary stayed unchanged. A fresh MCP session inspected Favorites twice, returned to Basic (18 visible tiles), reopened Favorites and selected Split (13 visible tiles). Dragging a cached effect onto Favorites left the list empty. Use `tests/live_effects.py --edit-scratch-project ID --favorites` to test repeat inspection and category navigation through the MCP server. The native heart occupies the upper right corner of the tile. The empty heart was invisible on the tested Snow 01 tile. Clicking that control directly changed the saved collection without starting playback.

The stdio client marked Snow 01, checked that a repeated request was unchanged and added 2x Horiz from Split. The Favorites page and the saved collection agreed on both IDs. Removing 2x Horiz preserved Snow 01. The client also marked and unmarked CCW Orbit in Motion and Zoom Out in Transitions. Opening a regular category after Favorites expanded the library again. All three lists returned to their original empty state. The saved shot, dashboard and playhead were unchanged. Studio's local movement collection used a different file structure from effects and transitions. Only preset identifiers are returned from those files.

### Use a favorite directly

At 100% scaling, the connector checks the Favorites heading, active sidebar, saved collection order, the heart and the tile's own caption. Use a fully visible favorite with the top of the grid in view. Directional transitions need the arrowhead and shaft because Windows OCR read both Slide Left and Slide Up as variations of "Slide". A local check distinguished all six arrow shapes and positions in the Basic grid. With Slide Left and Slide Up in Favorites, the client removed the left arrow first, confirmed the up arrow in its new slot and removed it.

On one paused eight-second OSV, the MCP played the second favorite, Videotape, then dragged it to the shot and verified the saved effect ID and preset. The CCW Orbit sample also returned to frame zero. Separate calls applied the five-second movement by dragging and by pressing the native Add button with `expected_frame=0`. Each saved movement matched the expected keys and resource. Undo restored the original nodes after each edit.

The client split that shot at frame 120, previewed the Zoom Out favorite at that cut and dragged it onto the cut. The saved transition referenced `TR_ShotZoomOutN`. Undo removed the transition and then the split. The client also removed Zoom Out, CCW Orbit, Snow 01 and Videotape using the hearts on the Favorites pages. Removing the first of two effects moved the second into the original slot. The connector checks the remaining IDs in order, since a filled heart can still be visible there. All three lists returned to their original contents.

### Download an effect without applying it

The client identified all 14 Light captions and download arrows. For Soft light it checked the caption, icon and position again before pressing the native arrow. The configuration appeared in Studio's cache, the second download request reported `unchanged` and the subsequent preview reached frame 19 before returning to frame zero. The test project retained its original summary without an EffectFilter.

### Effect samples

With the timeline paused at frames 61, 120 and 0, the client opened Snow 01, 2x Horiz and B&W Film respectively. Each test required the selected tile outline, an inactive playhead and a moving sample counter. On B&W Film the lower edge of the selection had one solid red line. The MCP returned a player image and verified the original timeline frame and project summary after leaving each preview.

To repeat, use the EffectBench shot described below with those three resources already installed. Run `python tests/live_effects.py --edit-scratch-project ID --preview`. It restores the initial player position after the checks.

### Scrolling the inspector tabs

With Mosaic and General on one Free View OSV, opening the rightmost tab hid Video, Image and Adjust. On the Spanish build the dashboard caption was initially clipped to the first three words with only four letters of the last word visible. Selecting it revealed the full label. Opening a panel from a timeline badge could leave its tab completely outside the visible strip. The active Effects or Dashboard switch identifies the panel in that case, even when unchecked. Both switches were observed 13 or 21 pixels to the right of the player. The connector locates effect controls relative to the switch.

The stdio client opened Dashboard, Video, Dashboard, Image, Effects, Adjust, Dashboard, Beauty, Effects, Speed and Video in sequence. These OSV samples had no audio stream. The separate MP4 check covers Audio. A request for Audio on this silent OSV stopped without changing the saved project. Opening General from the timeline showed an active, enabled Dashboard with only Video, Image, Adjust and Beauty in the visible strip. Changing Mosaic to 0.50 and undoing the edit restored the effect data. Disabling Mosaic, returning to Video and reopening Effects kept the switch off. Enabling it again restored the original effect. The saved dashboard and playhead stayed unchanged. Right-clicking the effect badge opened the clip menu. Its Delete clip command affects the entire shot.

After undoing Mosaic, the Spanish Dashboard tab followed Speed directly. The fading right edge left just “Panel de in” readable. A short suffix is accepted only with Speed immediately before the label at the observed spacing. The panel switch still has to appear. A separate stdio run verified Video → Dashboard → Video on the recovered project with no effect applied. The summary, dashboard and paused frame were unchanged.

Run `python tests/live_effects.py --edit-scratch-project ID --tabs` on EffectBench with Mosaic and General applied to its only shot. Select the shot and pause at zero. The test reads the active inspector after each switch and compares the timeline after each call.

#### Recover a clipped strip after Undo

On a paused eight-second Free View OSV at frame zero with General enabled, apply Videotape, inspect its controls and undo the application. Then apply A01. On the Spanish build, moving from Dashboard through Speed toward Adjust sometimes pushed every complete caption off the strip. Only the end of the Dashboard label remained. The filter was already saved.

At 100% scaling, when no tab matches and both Speed mode captions are visible, the connector can clear and restore one video selection once. It checks the original project, frame, selection and editor state throughout, then reads the new tabs. It skips this recovery on grouped shots and multiple selections. Status never attempts recovery. If verification fails after a drag, check the saved clip before repeating the request.

### Timeline inspector shortcuts

On an eight-second Free View OSV at 0.5×, the selected shot showed the perspective, Videotape, General dashboard and speed labels. With the visible tab strip still showing Video, Image, Adjust and Beauty, the client opened Effects, Dashboard, Video and Speed in sequence with `dji_inspector` and `via="timeline"`. Both switches were enabled. The two speed mode captions identified the active panel when its tab was hidden. The saved project matched the starting state after each call and the playhead stayed at frame zero.

Variable-speed labels use the full preset names. On an eight-second OSV, opening the Jump label from Video showed the graph with five saved points, even when Speed was outside the visible tab strip. Selecting its central handle highlighted Custom and changed the label to Custom. The saved project still contained Jump and the same points. Returning to Video and opening Speed via the label reported `preset="jump"` and `highlighted_preset="custom"`. A clipped Bullet Time label at timeline zoom 32 did not provide the full name. Zoom 45 exposed it. The client opened Custom, Montage, Hero Moment, Bullet Time, Jump, Fast In and Fast Out from the timeline. Every graph returned the same points as the saved project and each Undo restored the original nodes.

Disabling Videotape hid its label and moved the dashboard label into its former position. The connector matches the full label to the saved clip and checks it again before clicking. Right-clicking the effect label opened the clip context menu, where Delete targets the entire shot.

With Rolling film 02 at 0.50 and A01 at 80%, the client opened Adjust through the timeline filter label and through the three-dot menu. Both routes checked the selected shot, linked resource, A01 caption, switch and strength. Use `dji_inspector` with `via="timeline"`, the selected `clip_id` and `section="adjust"` when status lists that badge. If Studio clips the code, zoom in or check `via="more"`.

### Video inspectors with text and overlapping soundtracks

At 100% Windows scaling the test timeline contained a Free View OSV, a three-second native title and two five-second independent sounds starting twelve frames apart. The client selected the video, changed Rolling film 02 intensity from 1.00 to 0.41, applied A01 at 80%, set strength to 37% and replaced the effect with Videotape. The dashboard reported six available or selected indicators out of sixteen. The client hid the date indicator, disabled Videotape and reset A01 to 80%. Each edit checked the saved project including the title, both soundtracks and their assets.

On the same layered timeline, the client verified optical flow stitching, set proportional scale to 108%, contrast to 12 and blue HSL saturation to 17. It then read both color wheel modes and the Color Recovery switch and profile. Each edit changed only the requested video settings. The layered test did not apply a recovery profile or a project watermark.

Show all rows from frame zero. With titles, keep at least one pixel per frame and enough room for both title handles. Selection checks reject extra outlines on text and sound clips. The same selection checks cover custom LUT application and the dashboard source selector. This run used a built-in filter and video data.

### Applied effects menu

With a title and two soundtracks, Studio drew the three dots one pixel higher and softened the popup borders. The connector checks the surrounding margins and both rules in that case. Status identified Adjust and Dashboard for the OSV with A01 and Videotape. Selecting Adjust from the menu opened the filter inspector and confirmed A01 at 37%.

At 100% Windows scaling the three dots sit inside the right outline of the selected shot. The MCP checks both features before pressing the button. The popup covers the editor in the accessibility tree. The connector identifies its heading and row spacing visually, compares the captions with the selected shot and checks the requested row twice. Status closes the popup without navigating. The menu and the timeline badges can show different sets of controls.

On a Free View OSV the menu initially contained General Dashboard. With Videotape, the A01 filter and constant speed applied, Studio listed Filter, Speed and Dashboard. Videotape still had its own inspector and was absent from the menu. At 4× the client opened Speed, Dashboard and Adjust > Filter through the three-dot menu. The Adjust tab was outside the visible strip after switching from Dashboard. The connector identified the filter switch, slider and A01 caption, and checked the saved strength of 80%. Filter matching currently covers the verified resource IDs for A01, A02 and BW01. Other filters remain accessible through `dji_filter`.

### Effects inspector

#### Mixed video and separate audio

With an eight-second OSV and a five-second independent WAV, the client applied Film frame 03, read one intensity slider, set it to 0.41 and disabled and enabled the effect. The saved value was 0.41000000000000003. The connector allows a difference of at most 1e-12 between a slider and its stored value. It compares all other saved nodes by ID, including the full audio settings and dashboard.

On a three-second MP4 appended to the OSV, the client applied Film frame 04 at frame 250, set intensity to 0.60 and reset it to 1.00. Applying the same effect to the OSV gave one shared resource with two references. Replacing only the MP4 effect with Film scratches left Film frame 04 on the OSV. The MP4 inspector reported zero sliders for Film scratches. A second timeline had an MP4, a MOV and a separate five-second WAV starting at three seconds. At frame 158 the client applied Film frame 03 to the MOV and set intensity to 0.70. All 20 protected nodes matched, including the preceding MP4 and the soundtrack.

Rolling film 02 used the same intensity control on an OSV. The field saved 0.70 and the arrow restored 1.00. Its first download populated Studio's cache before the library caption could be confirmed. The connector now checks the caption up to three times without another press. A missing caption still prevents the drag. When Windows split the shortened Rolling film 02 caption into two lines, isolated reads at 2× and 3× agreed on both ends of the label. The connector required a unique match in Retro, applied it to an OSV and read back the intensity of 1.00.

#### Restore one effect parameter

For a single row, use `dji_effect` with `action="reset_parameter"`, the current effect ID and the parameter key from status. On Rolling film 02 this restored `style_factor` from 0.50 to 1.00 with A01 still at 80%. The operation uses the numeric controls. The arrow belongs to the whole effect.

Use `preview=true` to check a planned edit before committing it. An application preview of cached Videotape returned Speed 0.33, Horizontal 0.45 and Vertical 0.40 and left the project unchanged. To watch a sample instead, use `dji_effect_library`.

After applying Videotape, the client previewed disabling the effect and replacing it with Rolling film 02. Both checks left Videotape active. With Speed set to 0.50 and Vertical to 0.70, previewing a reset of Speed returned one slider step. The actual edit saved Speed 0.33 and kept Horizontal 0.45 and Vertical 0.70.

#### Edit several effect controls

On Videotape, the client requested Vertical 0.60, Speed 0.41 and Horizontal 0.52 in a single call. Preview reported the three edits in inspector order. Studio used the Speed and Horizontal sliders and the Vertical field. The connector verified the saved effect and all unrelated nodes after each change. Repeating the request produced zero edits. Previewing `reset` with `parameter="all"` showed one operation. The native arrow restored 0.33, 0.45 and 0.40. Four Undo commands stepped through the edited values in reverse and recovered the original draft.

Use `python tests/live_effects.py --edit-scratch-project ID --rows` on EffectBench with Videotape installed and applied at its defaults. The test also checks the mark on the Videotape tile. Studio's mark on the Film frame 04 tile was verified separately.

On Film frame 04, typing 0.370 or .37 into the intensity field saved 0.30. A request for 0.06 using `values={"style_factor": 0.06}` previewed a slider adjustment to 0.07 and one down arrow press. Both matched the saved project and Undo returned to 0.07 and then 1.00. The reported count covers edits made by the connector. Manually submitting an unchanged value can leave an Undo step with no visible project difference.

#### Library mark and applied effect

On Rolling film 02 the dark left film strip softened the first pixel of the checkmark. The connector now accepts the dimmer tip only when the bright continuation, both strokes and surrounding gaps are present. A fresh client reported the mark on Rolling film 02 alone among nine visible Retro tiles. Clicking the checkmark started the library preview and left the effect attached. The timeline command returned to the original paused frame. The three-dot menu showed only General Dashboard on this shot. Right-clicking the tile did not open a removal menu.

#### Inspector fields

On Snow 01 the circular arrow left the enabled effect and its saved ID unchanged. Right-clicking the effect name and the inspector heading produced no menu. The clip context menu deletes the entire shot. Use the Effects switch to hide the effect while retaining its settings.

Snow 01 and Blur 01 displayed the Effects switch and name with no parameter slider. Fisheye reported zero sliders through MCP. Vignette and Noise also had no numeric parameters in the saved EffectFilter. Mosaic exposed a slider, a numeric field, two stepper buttons and a reset arrow. The switch and the name were verified separately from each numeric change.

On the Spanish build the field accepted 0.60, but typing 0.37 saved 0.30. The slider spans 92 pixels and skips eight hundredths. The client now sets 0.37 with the slider, increases to 0.38, decreases back to 0.37 and types 0.6 into the field. For 0.06 and 0.94 the client checked the intermediate slider values 0.07 and 0.93 before using the appropriate stepper. The upper endpoint saved 1.00. The circular arrow restored zero without removing the effect. Repeating reset at zero made no edit.

B&W Film showed Strength and Speed in that order. Moving Strength to 0.50 left Speed at 0.30. The Speed slider reached 1.00 and 0.00 without changing Strength. Through MCP the numeric field set Speed to 0.60, its down arrow set 0.59 and the up arrow on Strength set 0.51. The connector checked both labels, both slider values, the raw effect and the timeline after each edit. A reset with `parameter="all"` restored Strength to 1.00 and Speed to 0.30.

The installed Soft light configuration and the Spanish inspector agreed on a single intensity slider at 0.80. Through stdio the slider reached 0.37, both steppers moved one hundredth each way, the field saved 0.60 and the reset arrow restored 0.80. Backlight used the same label but stored `style_factor`. Its slider changed 0.60 to 0.40 and reset restored the initial summary.

Bubbles Zoom exposed Speed before Strength. With Speed at 0.70 the client adjusted Strength to 0.31, then used Reset to restore 0.30 and 1.00. Studio serialized Speed as 0.7000000000000001. The connector tolerates rounding differences up to 1e-12 on the requested value while requiring all untouched fields to match exactly.

Burst used Strength and Speed in that order. The client set `style_factor` to 0.50 and `speed` to 0.40, then verified that Reset restored 0.60 and 0.30. To repeat the row checks for these four effects, apply one at its defaults on the fixture below. Run `python tests/live_effects.py --edit-scratch-project ID --installed FT_ShootingExtract`, substituting `FT_BubbleZoom`, `FT_BacklightFocus` or `FT_SoftLight` as appropriate.

Videotape displayed Speed, Horizontal and Vertical. The `--installed FT_OldVhs` test checked saved values of 0.41, 0.52 and 0.63 one by one before resetting all three to 0.33, 0.45 and 0.40. Film frame 02 displayed only Horizontal and Vertical with both starting at 0.55. A separate stdio run changed the first to 0.43 and the second to 0.68, then reset both. These two effects use `horizon` for the Horizontal row. The connector checks the label order even when both numbers match.

Rolling film 01 stored speeds from 1.00 to 10.00. The numeric field saved 8.40 for both 8.4 and 8.42. The center slider pixel gave 5.50. Through MCP the client reached 1.00 and 10.00, stepped down to 9.99 and up to 10.00 and used the field to save 8.40. On a request for 4.25 Studio stopped responding after the slider saved 4.23. The single-project recovery prompt restored the same summary. After reopening, the client resumed at 4.23, verified both stepper edits to 4.25 and reset to 5.00. Error messages now include the last saved numeric parameters when the effect ID and keys can still be checked.

Focus used `FT_FocusV2` in the library and saved project but `FT_Focus02` inside the installed configuration. The Spanish interface showed the same truncated internal string as Mosaic. The `--installed FT_FocusV2` test checked one `blurSize` row, set it to 0.41, reset to 1.00 and verified the original summary. The alias is limited to this one preset.

To repeat the Mosaic test, use an expendable project named EffectBench with a single eight-second Free View OSV shot at 30 fps. Apply Mosaic with its default value and pause at frame zero. Run `python tests/live_effects.py --edit-scratch-project ID` with that project's ID. It checks the timeline after each edit and ends with the original effect enabled at zero. For B&W Film, start with that effect at its defaults and add `--film` to the same command.

The eight-second 2x Horiz render contained 240 H.264 frames at 1920 × 1080 and 30 fps. A local check sampled two frames per second in grayscale at 640 × 360. The mean absolute difference between corresponding pixels in the left and right halves was 0.16 on a 0–255 scale. The mean difference between the top and bottom halves was 124.31.

### Create Project on Home

In the Spanish build at 100% scaling, Create Project opened one empty editor with a date-based name. The client confirmed a single new project ID and used Project Settings to enter a unique name and change 16:9 to 9:16. On the first save Studio added one empty, unmuted video track at unit volume. One test project stayed listed after closing. A second project received an OSV through the Windows picker. The saved timeline stayed empty after import.

### Insert the first video

The first OSV entered an empty vertical project as Camera View. A white preview cursor obscured one side of the red source outline. Studio then opened the region-key tutorial. On a second OSV the client checked the complete path, file size and duration against the read-only project catalog and verified the drag. The 25.526 s source produced a 25.5 s timeline at 30 fps. Inserting into the reopened empty project changed 9:16 to 16:9. The client restored 9:16 with Project Settings, checked the full saved shot again and reported the separate ratio change. Undo required two steps. On a separate horizontal project the same tool placed a three-second MP4, undid the insertion and placed a four-second MOV.

### Insert at a cut

With a four-second MOV followed by a three-second MP4, the client inserted another MOV at indices 0, 1 and 2 in separate trials. The new ranges were 0–4, 4–8 and 7–11 seconds. Each Undo restored the previous timeline summary.

In a vertical Camera View project the client appended the same OSV at frame 765 and checked an end frame of 1530. Prepending a different OSV moved the original shot to 31.733–57.233 seconds. In both tests Undo restored the single shot. The tool requires a visible, contiguous video track with the main track magnet enabled and no transitions or markers.

### Home cards and inline rename

On a catalog of 25 projects the connector returned 22 uniquely readable cards. It excluded uncertain labels. The Home rename menu opened an inline text editor with no accessible text value. Padding the selected text before OCR preserved a final letter that touched the dark background. A fresh MCP connection renamed one closed scratch project in both directions and verified a repeated name without typing. The full saved draft data and the other project names were unchanged. The original name was restored.

### Home card menu and draft directory

On Spanish Home a new disposable duplicate had four menu rows. The client matched Rename, Copy draft, Delete and Draft directory in order and dismissed the menu on the header strip. A second call chose Draft directory. Studio opened File Explorer on the local projects directory with exactly the requested numeric folder selected. The client checked the path and selection through the Windows shell and verified all catalog names and the original draft. It sends no input to Explorer.

### Device connection

On Spanish Home at 100% scaling, the stdio client verified the two navigation labels and active red icon, opened the device page, read the camera power and USB file transfer guide, then returned to the grid. A second check started and ended on the device tab. Both direct tab switches preserved the active catalog and the two test drafts. A connected camera was unavailable. The connector only reports the waiting guide when the instructions match.

### Home multi-selection

Through MCP, the Spanish Home toolbar entered selection mode and checked two requested cards. The red checkmarks and the native counter matched. Replacing the selection with one ID unchecked the other card. Clear returned the counter to zero. Select All then reported 25 selected, including the three cards without confirmed names. Clear used Deselect All and Cancel returned to the normal grid. The catalog and both test drafts matched the initial reads. The connector does not click Delete.

### Recently Deleted

The Spanish Home grid opened Recently Deleted. Studio reported zero drafts and a 30-day retention notice. Both toolbar buttons were disabled. The MCP client confirmed the header twice, used the back arrow and verified the original grid and catalog. The empty bin had no recoverable drafts.

In a separate test the client duplicated a closed three-shot test project, verified the Spanish confirmation for one draft and canceled. Home still listed the copy. A second call backed up the draft and confirmed the move. The active count fell by one, Recently Deleted showed one card and the read-only catalog contained the same ID with a deletion timestamp. The original project retained its data.

A recovery preview checked the copy's name and 30 remaining days and returned Home. The confirmed call right-clicked that card and selected the upper Recover row. The count returned to zero and the original project and duplicate both matched their initial data. A second pass rejected a stale revision before recycling and rejected a recycling revision for recovery. Both valid confirmations succeeded again. The test did not use permanent deletion or Empty bin.

### Duplicate on Home

The native Duplicate command copied a closed eight-second OSV project and preserved the full draft data. Rename changed the new project's name. Reopening the copy confirmed the expected frame range and linked source. The tool leaves the source closed and does not rewrite either draft.

### Filter library

On the Spanish UI, the connector opened the LUT page and visited Pro, Urban, Nature, Portrait, Retro, Food, Film, Night, Texture, Black & White and Aerial. It matched 131 preset captions across the grid, including the last rows of Texture and Aerial after scrolling. The third Retro tile shows only an ellipsis. It has no selectable code. Caption matching alone does not establish that a preset can be applied.

With the library at the end of Aerial, Studio sometimes left a highlighted category 549 pixels above its normal position. The first repeat scan recognized 73 captions. After measuring the offset from at least two rows across the continuous grid and checking each tile again, a fresh MCP scan found all 131 codes across eleven categories. Run `python tests/live_filters.py --edit-scratch-project ID --scan` on the fixture below. It checks captions without applying or downloading presets.

The live MCP check rejected an unapproved download of A02, then let Studio fetch it with explicit permission. A02 saved as FT_StyleAir06. A01 saved as FT_StyleAir08. Both resource names differ from the displayed numbers. The client verified a new filter, replacement in both directions and a no-op on an already selected preset. A later test applied BW01, replaced it with A01 and then A02. Repeating each request with the current filter ID returned `unchanged`. The three Undo steps restored the preceding drafts. The other captions have not all been applied.

BW01 saved as FT_StyleStyle at 80%. On the same frame the Spanish OCR engine read nothing at 3×, BW01 at 4× and BWOI at 2× and 5×. The connector checks at least two matching readings and rejects conflicting codes. For these three presets the saved resource must also agree. The BW01 grid checkmark stayed visible after deselecting the shot and disappeared when the filter was disabled. The library identified the matching mark on A01 and A02 after each replacement.

To repeat a single add and undo, open only a disposable project named EffectBench with one unfiltered eight-second 30 fps Free View OSV shot, pause at frame zero and run `python tests/live_filters.py --edit-scratch-project ID --category aerial --preset A01` in the project environment. Replace ID with the scratch ID. Add `--download` only if you intend to fetch the selected asset through Studio.

### Filter download button

The client opened Black & White, verified the BW01 caption and arrow, then downloaded BW01 through Studio without dropping it on a shot. The one new configuration was FT_StyleStyle. On a repeat request the arrow was gone, the cache stayed unchanged and the client did not infer a resource ID. A separate preview restored frame zero with a maximum channel difference of one level. The project summary stayed unchanged throughout.

With permission to add the filter to the shared cache, run `python tests/live_filters.py --edit-scratch-project ID --category black_white --preset BW01 --download-only` to check the button and repeated request.

### Filter previews

Opening the last category with its heading visible placed the first tile at y=116 instead of y=123. Measuring the caption rows recovered 16 download arrows and both installed filters on that page. A01 and A02 previewed directly on the paused shot. The playhead stayed enabled. Reselecting the same category removed the outline but could leave the preview active after a scroll. The connector switches to Media and back to Filters to clear the preview and verifies the player image.

The client previewed A01 at frames 0 and 145 and A02 at frame 73. The timeline summary stayed identical. Some redraws were pixel-identical and others differed by up to two 8-bit levels in individual channels. In a three-call MCP run starting at the bottom of the grid the largest mean channel difference after restoration was 0.002941. Repeated seeks without any filter also reached a peak of two levels and a channel mean of 0.002942. An earlier check failed at frame 73, so treat an unconfirmed restoration as a reason to inspect the player. The tool rejects a peak above 2 or a channel mean above 0.01. During preview at least one channel must change by more than 0.1 on average, with the selected tile outlined.

On the EffectBench fixture with both presets already installed, run `python tests/live_filters.py --edit-scratch-project ID --category aerial --preset A01 --preset A02 --preview` to check both previews at frame zero.

### Local LUTs

Run `python tests/live_luts.py --edit-scratch-project ID --manage-test-lut` on EffectBench to exercise one new synthetic table. This changes Studio's shared catalog, backs up the new table and removes only the verified test entry. The test stops if the table was already present.

On this build, Delete removed the selected entry immediately. The test imported a third synthetic table, checked for references through the preview, confirmed deletion and compared the resulting catalog with its original two entries. The backup and source were byte-identical and the project remained unchanged.

The MCP returned preview images for a neutral and a cooler table on the same paused shot. It identified the neutral table by checking all 4,913 RGB samples and the input domain. The cooler table showed a visible color change. Both selected tiles were outlined in Studio. Leaving the Filters panel cleared each outline and restored the original player within one level per channel. The catalog and timeline stayed unchanged.

During a fresh LUT import test the outline disappeared while the player still showed the altered colors. Its largest channel mean difference was 14.707784. Advancing one frame and returning restored the original colors. The MCP allows one such round trip only when the image still matches the captured preview on an unchanged, paused timeline. It verifies the returned frame and repeats the image comparison.

The native tile menu exposed Rename and Delete. With a synthetic 17-point LUT, the MCP changed the name, repeated the same request without editing and restored the original name. Each check preserved the catalog IDs, table bytes, frame and project summary. Studio displayed the menu on its shared overlay but handled the inline text field in the main window. When Studio displayed a selection without keyboard focus it ignored input. The connector checks focus before typing and permits one fresh menu visit only after dismissing the untouched editor and rechecking the catalog. Windows OCR read Cool2 as C0012. The connector checks both menu labels and refuses a tile if that substitution could identify a different LUT.

The native Windows Open dialog imported two synthetic 17-point 3D tables into the shared Studio catalog. The first import used the empty panel and the second used the smaller Import button above the grid. The saved files matched the input bytes. A repeated import returned the existing ID. The test applied a neutral LUT and a cooler LUT on the second of two shots and checked the saved resource UUID, filter strength and inspector caption. Studio shortened the cooler LUT's caption in the library. Uniqueness is checked against the entire local catalog.

### Filter inspector

With A01 active at 80%, `dji_apply_filter` preview reported zero edits for A01 and one replacement for A02. A strength preview targeted 37%. The client set that value, disabled the filter and enabled it again. Both switch previews and the saved project kept the same strength. A reset preview left the target strength unknown. One reset press produced no change. After checking the saved filter and the enabled arrow, a separate request restored 80%. The connector checks the arc and arrowhead and sends a single press per request. Check the current strength before retrying an unconfirmed edit.

On a 30 fps timeline with an MP4, a MOV and a WAV on frames [90, 240), the connector applied A01 to the MOV, reduced it to 40% and disabled the filter. With the magnet off, a split at frame 180 produced MOV intervals [135, 180) and [180, 255). Both retained the 40% setting and the disabled state. The earlier MP4 and the audio interval stayed unchanged.

After Undo restored the enabled filter, replacing A01 with A02 kept an unused A01 asset in the draft. Studio omitted its reference list. The connector checks the asset ID, its original position, all metadata and the absence of other references. A repeated live replacement verified A02 and restored the preceding state with Undo.

On the first MP4 of the same sequence, the client applied an existing local 17 × 17 × 17 identity LUT through the Filters panel. The inspector reported 80%. The client set it to 60% and checked that the MOV and independent WAV stayed unchanged.

The Aerial filter A01 saved a StyleFilter linked to FT_StyleAir08. Strength was 80% by default and was changed to 40%. Disabling and re-enabling it preserved both the filter ID and the 40% value. The MCP client also checked both slider endpoints and reset the strength to 80%. Studio omits the factor at zero. The test read back the checkbox, slider and saved draft after every edit.

The Apply to all check used two four-second OSV shots. The first held A01 at 80% and the second held A02 at 40%. Applying from the second replaced the first with A02 at 40%. Both shots received distinct new StyleFilter IDs. Undo restored the previous pair. The check compared the saved resource, factor, links and remaining track properties and repeated the request to verify the unchanged case.

### General dashboard

Studio's Recommended page contained a General template. Studio downloaded it through its own arrow button. Dragging it onto an OSV shot imported the clip's sports data and opened the dashboard inspector. The test read all 16 icon states. Date and altitude started selected. Timer, altimeter, power and torque were also selectable. The other ten icons were unavailable on this recording. The MCP client refused a request to show unavailable speed data.

The live client added General to a clean eight-second shot and undid the edit. The original saved track matched. On a separate copy it hid altitude, showed the timer and altimeter, toggled the entire dashboard off and back on, then reset the display to date and altitude. If the Reset tooltip remains over the first row, the connector checks the tooltip text and dismisses it on the General label.

A synthetic cycling FIT with 120 samples made 11 indicators available, including speed, distance, slope, cadence and heart rate. Studio moved the available indicators to the front of the grid. The connector recognizes each label on the current screen and checks their order again before clicking. Returning to the clip uses a videoSource sentinel in the saved filter.

The saved CustomRenderFilter records the indicator types, while disabling the panel also sets a flag on the parent filter node. The MCP reports indicator names, state and whether a separate data source is present. It omits overlay text, activity paths and raw measurements. Changing an indicator requires a matching dashboard ID, labeled control, visual confirmation and a matching saved selection.

### General on a mixed video track with independent audio

The test added General to a 360 clip between a MOV and an MP4. A separate five-second WAV overlapped the OSV at frame 165. On this recording the inspector enabled six indicators, including the two selected by default. In an 868 × 488 viewer the MCP changed altitude from metres to feet, dragged it to the previewed position and closed it with the corner button. Date stayed visible.

Both synthetic flat clips started with no indicators selected. Only Timer was available. On the MOV, Studio initially stored zero for both coordinates and anchored the 426 × 132 timer at the top center. Its actual top-left position was (747, 47.52) on the reference canvas. Two consecutive moves matched the preview within 0.001 canvas units. Disabling and re-enabling the MP4 dashboard preserved both other panels and the audio nodes.

Eleven consecutive Undo operations restored each previous set of saved nodes, including the independent soundtrack. The connector checks all neighboring nodes by ID, including unrounded audio values, and rejects duplicate dashboard references. This test used video data only. It did not import an activity.

To repeat the timer test, cache General first and use an InsertBench fixture with an optional independent WAV. Start with a clip without a dashboard. Run `python tests/live_mixed.py --edit-scratch-project ID --dashboard mp4`. This passed on the MP4. The test adds General, shows Timer, previews a move, applies it, then checks all three Undo steps. The test also accepts `mov` or `osv` if Timer starts available and unselected. The template can reveal recording details in the local preview.

### Ratio changes with an existing dashboard

Changing a square project to 4:3 recalculated the General date and altitude positions and returned a moved timer to its template. In this OSV test the first Undo removed the timer, the second left only altitude, the third recovered the saved positions, and the fourth restored the original ratio. History can contain additional intermediate states. Read the ratio and layout after each step. The number of steps is specific to this run.

When a ratio edit affects a project with linked dashboards, `dji_display` returns the IDs whose saved geometry changed. The comparison also checks metric membership, unit selection and activity source without returning source paths. Place indicators after choosing the project aspect.

### Dashboard placement and units

The live MCP client checked both observed inspector offsets, including the narrower gap between the player and the checkbox. The connector locates the 16 grid cells relative to that checkbox. On a paused 16:9 OSV shot the 1234 × 694 render occupied part of a wider player overlay. Studio stored indicator positions on a 1920 × 1080 reference canvas. The saved position matched the preview after a 200-pixel horizontal and 50-pixel vertical drag. A second horizontal drag changed only the position. Undo, redo and two undo steps restored the exact original dashboard.

Selecting an indicator reveals a white outline on a separate window. The upper right cross hid the date while leaving altitude unchanged. The two arrows on altitude switched metres to feet and back. Studio can reorder indicators and regenerate their text during these edits. The connector matches indicators by type, verifies the saved change and checks the selection outline or refreshed inspector. It never returns the generated text. Undo restored the original data after each test.

Reset also worked directly after a move. One click can clear a selection without changing the saved layout. The connector checks the overlay and saved controls before retrying once. Studio stored a date width of 500 after Reset, while the actual width after moving it was 277.6875. The client measured the live outline and verified the requested position after Studio recalculated the text widths. A stale revision was rejected without moving the date again.

The FIT distance switch cycled from metres through feet and miles and back to metres. The new width lagged behind by one save. The client measured the current selection on the overlay before each click and compared any stored width change with that measurement. Three undo operations restored the initial dashboard including its unmeasured template fields.

Studio used bottom-right alignment for speed. The client switched the gauge from km/h to mph and previewed a move 200 viewer pixels left and 50 up. The saved position matched the preview. Studio measured the new unit text on that drag. The comparison allows changes to the horizontal positions and widths of text inside the selected gauge while checking that its contents remain intact.

### Dashboard coordinates by project ratio

Studio stores placement in a reference canvas independent of the export resolution. The General template starts with a centered timer and unmeasured text. The first edit can change the stored geometry of every visible indicator. The tests used 100% Windows scaling. The four additional ratios used the same paused OSV on a mixed video track.

| Ratio | Reference canvas | Visible player | Timer width × height | Timer left, top |
|---|---|---|---|---|
| 16:9 | 1920 × 1080 | 868 × 488 | 426 × 132 | 747, 47.52 |
| 9:16 | 1080 × 1920 | 275 × 488 | 426 × 132 | 327, 84.48 |
| 1:1 | 1080 × 1080 | 488 × 488 | 340.8 × 105.6 | 369.6, 38.016 |
| 4:3 | 1440 × 1080 | 651 × 488 | 383.4 × 118.8 | 528.3, 42.768 |
| 3:4 | 1080 × 1440 | 366 × 488 | 426 × 132 | 327, 63.36 |

General scales its default graphics to 80% in 1:1 and 90% in 4:3. Both portrait formats use full size. The connector projects the initial date and altitude positions from the template, then uses the saved coordinates directly after Studio measures them. The revision includes the canvas and the viewer rectangle.

The MCP client moved the timer in all four additional ratios. It also moved the date directly from a fresh square template and moved altitude to (470.78, 1270.24) on a fresh vertical template. The saved coordinates matched the preview within 0.001 canvas units. On both 3:4 and 9:16, selecting the altitude arrows changed metres to feet and the date cross removed only the date. In the 275-pixel-wide player the visible date border was one pixel left of the rounded projection. The connector measured the live border before matching the cross. Each test checked the saved indicators and the draft after Undo.

The OSV offered six General indicators. The live client checked each one on the 9:16 player. Date and altitude were visible by default. Timer, altimeter, power and torque were added separately. The altimeter started at (378, 672) and its arrows changed metres to feet. Power started at (540, 1344) and the visible label was only 26 pixels wide. Its close button removed power and kept date and altitude. Torque started at (264.72, 990.72) because Studio measures its initial inset from the right edge. All three instrument moves matched their previews on both 9:16 and 1:1. The square player also confirmed that torque uses a scaled inset from the right. These results verify the controls and saved placements. They do not establish that each recording contains valid power or torque samples.

Use `python tests/live_mixed.py --edit-scratch-project ID --dashboard osv --indicator altimeter` to check a fresh template, movement and three Undo operations. Replace `altimeter` with `power`, `torque` or `timer` for another available indicator. The test stops if the recording lacks the requested control.

Placement requires recognizable coordinates and a visible selection outline. A drag on the lower right corner moved the indicator without resizing it. Custom sizes, unrecognized templates and switches with more than three units remain unverified.

### Dashboard data source

Tests used synthetic cycling FIT files with invented measurements. The client switched to video data, selected a previously listed activity and imported another local activity through the Windows picker. It verified the stored path internally, checked the exact dashboard and clip, and read the refreshed indicator states. The test enabled cadence and heart rate and hid distance and speed on the activity grid. Switching back to video restored the original date and altitude choices. Studio kept the imported file in its list.

With three synthetic activities, the third opened the list scrolled past the video option. The MCP scrolled back to the top and restored video data. Starting from video, it found both the third and the second activity and verified the exact saved source after each selection. Undo restored the previous video configuration. A separate import followed by Undo removed the newly added list entry on this build. A switch back to video kept the entry.

Selecting a second listed FIT directly from the first kept the same five indicators and the same public project summary. The client verified the saved path privately, reported a repeated selection as unchanged and verified Undo back to the first source. The next Undo recovered the original clip dashboard including its saved layout and the activity catalog was unchanged.

### Shared FIT activity list

The client opened the native data source dialog and checked its list against Studio's read-only activity catalog. It showed three entries with filenames omitted, then with filenames requested. A deliberately stale confirmation failed before the remove action. The verified removal targeted a newly generated unused cycling activity on the third row after scrolling. The connector checked the inactive radio, the adjacent trash icon and the exact filename, then verified the two remaining registrations, the original FIT bytes and the unchanged project. Studio removed the registration immediately without a confirmation dialog.

Undo restored the previous source on the shot while leaving its registration absent. The list tool reported the external source as unlisted. A further Undo restored the test shot and the complete original activity catalog matched the baseline.

### Dashboard time alignment

The synthetic activity enabled the alignment popup. The live test stepped from zero to +100 ms and back and from zero to +1 s and back, verifying the signed offset in the saved dashboard. The unit selector offered 100 ms, 1 s, 10 s, 1 min, 10 min and 60 min in that order. The connector checks the unit after selection and the exact offset after one press. Unit selection and offset adjustment are separate Studio saves.

## Startup dialogs

The Spanish desktop build displayed a native software update over a startup recovery dialog. The stdio client read the offer and invoked Remind me later. The update dialog closed. The recovery popup used reversed accessibility IDs for Cancel and Restore. The connector checks the complete message and both visible button labels before pressing Restore.

The recovered editor showed one tab while Studio's open-project list was missing. Returning to Home and selecting the tab again did not fix the mismatch. The client verified the name and path in Project Information, backed up the draft, closed the tab and opened its card. The registry then identified the correct project. Both 120-sample tracking groups matched their original saved nodes. The recovery flow does not edit Studio's open-project list.

### Recovery after an editor freeze

During a Camera View test, the editor window stopped responding after a Windows accessibility failure. The project still contained the split at 120 and the original three keys per region. The test operator verified a separate backup before restarting the frozen editor. The MCP restored the single project, recognized the unregistered tab, reopened it and checked the draft against the last saved state. Undo was unavailable for changes made before the restart. The client then verified a handle adjustment and Undo on the restored shot.

## Other surfaces

| Area | Live checks so far | Still to check |
|---|---|---|
| Projects | Postpone an update, restore and reopen a single recovered tab, create an empty project from Home, set its name and ratio, duplicate a full project, rename a copy, list readable cards, manage multi-selection, inspect the card menu, reveal the selected folder, recycle and recover a single draft, inspect the USB guide and rename a closed project, open, close, project readback | Home sorting if available, multiple deleted cards, bulk actions and connected-camera controls |
| Preferences | Project settings, global pages, both cache menus, system size changes, the environment check and five persistent switches, [global path controls](#global-folder-settings) and download destination changes, three shortcut tabs, four profiles, confirmed custom bindings and native profile reset | Resource limits, numeric age changes, confirmed mode changes through MCP, a live draft storage change and assigning modifier combinations |
| Library | Music and sound effect categories and search, local audio import and [layered insertion](#add-multiple-local-sounds), titles and styles, camera movement previews and application, native favorites for movements, effects and transitions, effect browsing, application, replacement and enable switch, ten Basic transitions, filter library, application, replacement, strength and local LUT import, preview, application, rename and removal, General dashboard, indicator placement, unit switch, close button, FIT sources, shared activity list and time alignment, open all eight tabs, local OSV import, first-clip placement and insertion at cuts for OSV, MP4 and MOV, filtering, sorting, layout and favorites | Online asset insertion, remaining filter presets, additional effect parameters, longer activity lists, other dashboard layouts and unit options |
| Player | Commands above, [native 360° wheel zoom](#native-360-player-wheel) on static views, manual and grouped keys and tracking paths, composition guides, multiple views, snapshots, full screen, all five ratios and three preview qualities, four auxiliary angles on tracking, linked movements, manual keys and static shots, Camera View region previews and navigation between keys | Additional layouts where available, GPU preview capture when the native window returns black |
| Timeline | [Horizontal and vertical scrolling, zoom to fit and divider height](#scroll-and-resize-the-timeline), playback, video splits and trims over music, switches, [speakers on overlapping tracks](#speakers-on-overlapping-audio-tracks), flat clip audio extraction, volume, fades, [soundtrack and segment movement and trims](#move-and-trim-split-audio), audio splits, segment mixing and removal across gaps, [cross-track selection](#select-across-audio-layers), [moving one or more shots](#move-a-shot-to-a-different-cut), [mixed selections](#select-across-title-video-and-audio-tracks), [group moves](#slide-a-selection-across-layers), [group removal](#remove-a-selection-across-layers), removal of separated video groups, clearing, scoped video, timeline and music markers | Other track headers and simultaneous nonconsecutive selection |
| Inspector | Open video, image, audio, adjust, beauty, speed, effects and dashboard tabs, check the selected panel and visible strip, six shared edits on MOV, OSV and MP4 in one project | Remaining combinations per clip type |
| Speed | [Seeking to recorded tracking samples](#seek-by-tracking-sample), constant rates on two clips, eight variable speed choices, custom graph editing, all six built-in graph edits, zoom and reset, Jump export, mixed MOV, OSV and MP4 retiming, direct graph zoom, pan, zoomed point edits and constant speed slider, [all seven timeline menu rates](#timeline-speed-menu) and tracking at [constant rates](#tracking-at-constant-playback-rates) and [on Jump](#tracking-on-a-speed-curve) | Long source intervals, other tracking curves and exact sample mapping at variable rates |
| Smart Tracking | Free View and Direction Lock on a single OSV, mixed video sequences with music, consecutive shots, two ranges on one shot, verified splits through tracked shots, changing subject after a split and [on one continuous shot](#change-subjects-without-a-cut), speed multiplier checkbox, target preview and Cancel, cross-shot pose checks, selective removal, all four range handles, retracking a gap, absolute input on recorded paths and gap keys, [starting, trimming, switching subjects, removing and resetting tracking with titles and audio](#starting-and-removing-tracking-with-titles-and-sound), numeric and drag corrections at 949 × 534, inspector and viewer corrections, four lens presets, yaw after trimming, manual gap keys, timing, animation curves and a full framing reset | Uninterrupted retargeting within one path, additional source combinations and more player sizes for calibrated drag corrections |
| Export | Standard and panoramic output, job status, timeline and selected shot settings previews, single shots, batches and separated selections, all regular resolutions and frame rates, eight official export presets, Custom, saving and selecting personal presets, bitrate presets and custom slider, native folder selection, [27 export watermark designs](#export-watermark-designs), exact destination checks, task progress, [history and folder buttons](#reveal-a-completed-export), [individual record removal](#remove-one-history-record), single-file and batch cancellation | Additional settings, pause and resume if available |

Check each new Studio version before relying on icon positions. Do not publish local project files, media, identifiers or screenshots in test reports.
