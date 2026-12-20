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

The saved state check covers one populated video track for cuts and view keys. A clip marker can be stored in source time even when the displayed position is in project time. Avoid placing overlapping clip and timeline markers. Studio can retain keys outside a trimmed source range. Their reported clip-relative times can be negative.

## Other surfaces

| Area | Live checks so far | Still to check |
|---|---|---|
| Projects | Duplicate, rename copy, open, close, project readback | Home card commands, sorting, new project form |
| Preferences | Open global, project and shortcut pages | Settings within pages, persistence and restoration |
| Library | Open all eight tabs, local OSV import, MP4 placement | Subcategories, search, presets and insertion per resource type |
| Player | Commands above | Preview modes, display options, screenshot and full screen |
| Timeline | Playback and edits above | Remaining toolbar controls, zoom, track headers, context menus and multi-selection |
| Inspector | Open video, image, adjust, beauty and speed tabs | Individual controls and combinations per clip type |
| Speed | Saved constant rates and Jump curve, export | Full preset matrix, point editing and multiple clips |
| Smart Tracking | Single OSV selection and saved samples | Multiple ranges, correction and removal |
| Export | Standard and panoramic output, job status | Settings combinations and queue management |

Check each new Studio version before relying on icon positions. Do not publish local project files, media, identifiers or screenshots in test reports.
