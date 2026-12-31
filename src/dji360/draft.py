"""Read and write DJI Studio (1.0.x, "nova" draft format) projects.

Layout, mapped from DJI Studio 1.0.0.30440:
  %LOCALAPPDATA%/DJI Studio/media_db/data.db      table project_draft_v2: id, name, suffixNumber, duration (1/30000 s)
  %LOCALAPPDATA%/DJI Studio/project_json.json      {"openedProject": [ids of open tabs]}
  %LOCALAPPDATA%/DJI Studio/project/<id>/nova/draft.proj/<generation>/draft.json
      {"signature": crc32(compact JSON of data), "signature_method": "crc32", "data": {"nodes": [...]}}

Units: all times are microseconds. Track clip {"s","e"} and PanoramaVideo.time_range are timeline
time; SourceRangeFilter.source_range is [in, out] in source time; keyframe "p" is SOURCE time.
Keyframe "v" = [pitch rad, yaw rad, roll rad, fov deg, distortion]; "e" = easing (3 = smoothstep).
DJI omits zero-valued fields ("p": 0, "s": 0).
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import shutil
import sqlite3
import stat
import tempfile
import time
import uuid
import zlib
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path

import psutil

from . import install, media

LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
DJI_ROOT = LOCAL_APP_DATA / "DJI Studio"
PROJECTS = DJI_ROOT / "project"
DATA_DB = DJI_ROOT / "media_db" / "data.db"
OPEN_JSON = DJI_ROOT / "project_json.json"
BACKUPS = Path(os.environ.get("DJI360_BACKUPS") or LOCAL_APP_DATA / "dji-avata360-mcp" / "backups")
LUT_DLOGM = "LOG_Avata360_DLogM"
TITLE_ALIGNMENT = ("align_left", "center_x", "align_right", "align_top", "center_y", "align_bottom")


def new_id() -> str:
    return base64.urlsafe_b64encode(uuid.uuid4().bytes).decode().rstrip("=")


def dump_signed(data: dict) -> str:
    s = json.dumps(data, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
    return '{"signature":"%s","signature_method":"crc32","data":%s}' % (format(zlib.crc32(s.encode("utf-8")), "08x"), s)


def studio_processes() -> list[psutil.Process]:
    """The DJI Studio editor itself. Its helpers run the same exe with --type=..., such as the quick look that
    previews .OSV files in Explorer; they have no window and keep no project open."""
    found = []
    for p in psutil.process_iter(["name"]):
        if (p.info.get("name") or "").lower() != "dji studio.exe":
            continue
        try:
            args = p.cmdline()
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            # Treat an inaccessible Studio instance as open to protect its draft.
            args = []
        if not any(a.startswith("--type=") for a in args):
            found.append(p)
    return found


def studio_running() -> bool:
    return bool(studio_processes())


def open_project_ids(*, require_explicit=False) -> list[int]:
    try:
        state = json.loads(OPEN_JSON.read_text(encoding="utf-8"))
        # On a fresh launch Studio can omit the list until the first tab opens.
        # This specific home state is useful for navigation, never for draft writes.
        if (not require_explicit and isinstance(state, dict) and len(state) == 1
                and state.get("isNormalClosed") is False):
            return []
        ids = state["openedProject"]
        if not isinstance(ids, list) or not all(type(x) is int and x > 0 for x in ids):
            raise ValueError
        return ids
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("Cannot verify Studio's open tabs. Wait for it to finish loading and retry.") from exc


def _db_rows(sql: str, parameters: tuple = ()) -> list[tuple]:
    # Copying a locked SQLite database can miss recent WAL changes.
    con = sqlite3.connect(DATA_DB.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    try:
        return con.execute(sql, parameters).fetchall()
    finally:
        con.close()


@dataclass
class ProjectInfo:
    id: int
    name: str
    duration_s: float
    modified: str
    created: str
    path: str
    format: str
    open_in_studio: bool

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _fmt_ms(ms: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ms / 1000)) if ms else ""


def _local_storage_path(path: Path) -> Path:
    """Reject remote or redirected storage before inspecting a project tree."""
    import win32file

    reserved = (os.path.isreserved(path) if hasattr(os.path, "isreserved")
                else any(Path(p).is_reserved() for p in path.parts[1:]))
    if (not path.is_absolute() or len(path.drive) != 2 or ".." in path.parts
            or ":" in str(path)[2:] or reserved
            or win32file.GetDriveType(path.anchor) not in (2, 3, 6)):
        raise ValueError("Studio project storage must be on a local drive")
    for parent in (*reversed(path.parents), path):
        try:
            attrs = parent.lstat().st_file_attributes
        except FileNotFoundError:
            break
        if attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise RuntimeError("Refusing to follow redirected project storage")
    return path


def _project_path(pid: int, storage: str | None) -> Path:
    if type(pid) is not int or pid <= 0 or storage is not None and not isinstance(storage, str):
        raise ValueError("Invalid Studio project location")
    return _local_storage_path(Path(storage or PROJECTS) / str(pid))


def project_dir(pid: int) -> Path:
    """Use the per-project catalog entry, including for a recycled draft."""
    if type(pid) is not int or not 0 < pid < 2**63:
        raise ValueError("Expected a positive Studio project ID")
    rows = _db_rows("select projectPath from project_draft_v2 where id = ?", (pid,))
    if len(rows) != 1:
        raise FileNotFoundError("Cannot identify one project in Studio's catalog")
    return _project_path(pid, rows[0][0])


def draft_dir(pid: int) -> Path:
    return _local_storage_path(project_dir(pid) / "nova" / "draft.proj")


def list_projects() -> list[ProjectInfo]:
    rows = _db_rows("select id, name, suffixNumber, duration, modifyTime, createTime, projectPath "
                    "from project_draft_v2 where coalesce(is_deleted,0)=0 order by modifyTime desc")
    opened = set(open_project_ids()) if studio_running() else set()
    out = []
    for pid, name, suffix, dur, mtime, ctime, ppath in rows:
        try:
            d = _project_path(pid, ppath)
            nova = _local_storage_path(d / "nova" / "draft.proj")
            fmt = "nova" if nova.is_dir() else ("legacy" if any(d.glob("*.proj")) else "missing")
        except (ValueError, RuntimeError, OSError):
            # One unavailable external drive must not hide other usable projects.
            d, fmt = "", "unavailable"
        out.append(ProjectInfo(pid, f"{name} ({suffix})" if suffix else name, round((dur or 0) / 30000, 2),
                               _fmt_ms(mtime), _fmt_ms(ctime), str(d), fmt, pid in opened))
    return out


def latest_generation(pid: int) -> Path:
    d = draft_dir(pid)
    gens = [int(p.name) for p in d.iterdir()
            if p.name.isascii() and p.name.isdigit() and _local_storage_path(p).is_dir()] if d.is_dir() else []
    if not gens:
        raise FileNotFoundError(f"project {pid} has no nova draft (legacy or empty project)")
    return _local_storage_path(d / str(max(gens)) / "draft.json")


def load(pid: int) -> tuple[Path, dict]:
    """Read the newest generation, allowing for Studio's non-atomic autosave."""
    for delay in (.05, .1, .2, .4, .8, None):
        try:
            path = latest_generation(pid)
            doc = json.loads(path.read_text(encoding="utf-8"))
            if path == latest_generation(pid):
                return path, doc
        except (FileNotFoundError, PermissionError, UnicodeDecodeError, json.JSONDecodeError):
            if delay is None:
                raise
        if delay is not None:
            time.sleep(delay)
    raise RuntimeError("Studio kept changing the draft generation. Pause and read the project again.")


def load_for_write(pid: int) -> tuple[Path, dict]:
    """Like load, but refuses a draft that is not in the known format (DJI Studio may change it in an update)."""
    check_writable(pid)
    path = latest_generation(pid)
    if path.resolve() != path.absolute():
        raise RuntimeError("Refusing to edit a redirected project")
    raw = path.read_text(encoding="utf-8")
    try:
        doc = json.loads(raw)
        nodes = doc["data"]["nodes"]
        root = next(n for n in nodes if n["__type__"] == "Draft")
        known = (doc.get("signature_method") == "crc32" and isinstance(root["tracks"], list)
                 and any(n["id"] == root["draft_settings"] for n in nodes))
        body = raw[raw.index('"data":') + len('"data":'):raw.rindex("}")].strip()
        signed = format(zlib.crc32(body.encode("utf-8")), "08x") == doc["signature"]
    except (ValueError, KeyError, TypeError, StopIteration):
        known = signed = False
    if not (known and signed):
        raise RuntimeError(f"project {pid} is not in the project format this server knows, so it was left alone. "
                           f"{install.version_warning() or 'The draft file may be damaged.'}")
    return path, doc


def save(pid: int, path: Path, doc: dict) -> None:
    """Stage a complete file. Recheck the opened tabs, generation and original CRC before swapping."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(dump_signed(doc["data"]), encoding="utf-8", newline="")
        current, previous = load_for_write(pid)
        if current != path or previous["signature"] != doc["signature"]:
            raise RuntimeError("The draft changed during editing. Read it again before retrying.")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- reading

def _deg(r: float) -> float:
    return round(math.degrees(r), 2)


def _kf_out(k: dict, in_us: int) -> dict:
    v = k.get("v", [0, 0, 0, 60, 1])
    return {"t": round((k.get("p", 0) - in_us) / 1e6, 3), "yaw": _deg(v[1]), "pitch": _deg(v[0]),
            "roll": _deg(v[2]), "fov": round(v[3], 2), "distortion": round(v[4], 3), "ease": k.get("e", 0)}


FLIGHT_MODES = {-1: "auto", 0: "follow", 1: "fpv"}


BASIC_FIELDS = ("exposure", "brightness", "contrast", "highlights", "shadows", "whites", "blacks",
                "temperature", "tint", "saturation", "vibrance", "sharpness", "vignette")


def basic_values(node):
    # The panel reverses the internal signs of Blacks and Vignette.
    return {"enabled": not node.get("disable", False),
            **{name: round(node.get(name, 0)*(-100 if name in ("blacks", "vignette") else 100), 4)
               for name in BASIC_FIELDS}}


BEAUTY = {
    "smooth": "smooth", "brightness": "whiten", "tan": "palette_light",
    "slim_face": "Internal_Deform_Face", "eyes": "reshape_eye", "eye_bags": "beauty_remove_pouch",
    "nose": "reshape_nose", "mouth": "reshape_zoom_mouth", "teeth": "beauty_whiten_teeth",
    "chin": "Internal_Deform_Chin", "lipstick": "lip", "blush": "blush", "eyebrows": "brow",
    "legs": "body_long_leg", "head": "body_shrink_head",
}


def beauty_values(node):
    return {"enabled": not node.get("disable", False),
            **{name: round(node.get(field, 0)*100, 4) for name, field in BEAUTY.items()}}


WHEELS = ("lift", "gamma", "gain", "offset")
LOG_WHEELS = ("shadow", "midtone", "highlights", "offset")


def wheel_values(node, names=WHEELS):
    return {"enabled": not node.get("disable", False),
            **{name: {ch: round(node.get(name+"_"+ch, 0), 6) for ch in "rgbsy"} for name in names}}


HSL_COLORS = ("red", "orange", "yellow", "green", "cyan", "blue", "purple", "magenta")
HSL_FIELDS = ("hue", "saturation", "lightness")


def hsl_selection(item):
    """Report the nine saved selection controls in Studio's inspector units."""
    result = {}
    for axis, name in zip("hsl", HSL_FIELDS):
        row = item["selection"][axis]
        values = {}
        for field in ("center", "range", "softness"):
            number = row.get(field, 0)
            if type(number) not in (int, float) or not math.isfinite(number):
                raise ValueError("Invalid HSL selection")
            if axis == "h" and field == "center":
                # Studio's hue strip starts at magenta. Red is at 25%.
                number = (number+.25) % 1
            values[field] = round(number*100, 1) if axis == "h" else round(number*100)
        result[name] = values
    return result


def hsl_sample(item):
    rgba, levels = item["rgba"], item["hsl"]
    if (type(rgba) is not int or not 0 <= rgba <= 0xffffffff or not isinstance(item["id"], str)
            or not item["id"] or len(levels) != 3 or any(type(v) not in (int, float)
            or not -1 <= v <= 1 for v in levels)):
        raise ValueError("Invalid custom HSL sample")
    return {"id": item["id"], "rgb": [(rgba >> shift) & 255 for shift in (24, 16, 8)],
            "hue_available": not item.get("hue_invalid", False),
            "levels": {k: round(v*100, 3) for k, v in zip(HSL_FIELDS, levels)},
            "selection": hsl_selection(item)}


def hsl_values(node):
    presets = {item.get("preset"): item for item in node.get("presets", [])}
    colors = {}
    for i, name in enumerate(HSL_COLORS, 4):
        values = presets.get(i, {}).get("hsl", [0, 0, 0])
        colors[name] = {key: round(v*100, 3) for key, v in zip(HSL_FIELDS, values)}
    result = {"enabled": not node.get("disable", False), "colors": colors}
    if node.get("customs"):
        result["samples"] = [hsl_sample(item) for item in node["customs"]]
    return result


def dashboard_summary(node, clip_id):
    """Report controls only. Omit external file paths, overlay text and telemetry samples."""
    result = {"id": node.get("id"), "linked": False}
    if (node.get("__type__") != "CustomRenderFilter" or node.get("parent_id") != clip_id
            or not node.get("id") or not isinstance(node.get("custom_data"), str)):
        return result
    try:
        data = json.loads(node["custom_data"])
        if (data["category"] != "general" or type(data["enabled"]) is not bool
                or not isinstance(data["stickers"], list)):
            return result
        items = [item["type"] for item in data["stickers"]]
        items = ["totalMileage" if name == "totalmMileage" else name for name in items]
        external = data.get("fitDataPath") not in (None, "", "videoSource")
        timing = {}
        if external:
            timing = {"offset_ms": data.get("offsetTime"), "unit_index": data.get("timeType")}
        if (not all(isinstance(t, str) and t.isascii() and t.isalnum() and len(t) <= 32 for t in items)
                or len(set(items)) != len(items)):
            return result
        return dict(result, linked=True, template="general", enabled=data["enabled"] and not node.get("disable"),
                    metrics=items, external_data=external,
                    time_alignment=bool(data.get("offsetTimeEnabled")), **timing)
    except (KeyError, TypeError, ValueError, RecursionError):
        return result


def dashboard_controls(doc, dashboard_id=None, *, include_source=False):
    """Compare native edits omitted from the public shot summary."""
    state = {}
    for node in doc["data"]["nodes"]:
        if node.get("__type__") != "CustomRenderFilter" or (dashboard_id and node.get("id") != dashboard_id):
            continue
        if not dashboard_summary(node, node.get("parent_id")).get("linked"):
            continue
        data = json.loads(node["custom_data"])
        layout = {item["type"]: tuple(item.get(k) for k in ("x", "y", "width", "height", "unitOption"))
                  for item in data["stickers"]}
        state[node["id"]] = (layout, data.get("fitDataPath")) if include_source else layout
    return state


def recovery_id(locator):
    """Distinguish custom recovery filters in timeline history without exposing local paths."""
    if (isinstance(locator, str) and locator.startswith("LOG_CUSTOM/") and 11 < len(locator) <= 266
            and locator.lower().endswith((".cube", ".3dl")) and locator.isprintable()
            and not any(ch in locator[11:] for ch in "/\\:")):
        return hashlib.sha256(locator.encode("utf-8")).hexdigest()
    return None


def watermark_summary(doc):
    """Read the project watermark separately from the timeline and transient export options."""
    nodes = doc.get("data", {}).get("nodes", [])
    by = {node["id"]: node for node in nodes if "id" in node}
    root = next((node for node in nodes if node.get("__type__") == "Draft"), {})
    if not root.get("watermark"):
        return None
    mark = by.get(root["watermark"], {})
    asset = by.get(mark.get("resource_asset"), {})
    name = asset.get("locator")
    builtin = (asset.get("scheme") == 5 and isinstance(name, str) and name.isascii()
               and name.isidentifier() and len(name) <= 64)
    linked = (mark.get("__type__") == "Watermark" and mark.get("parent_id") == root.get("id")
              and asset.get("__type__") == "Asset" and asset.get("type") == 16
              and mark.get("id") in asset.get("ref_nodes", []) and asset.get("id") in root.get("assets", []))
    x, y = mark.get("translate_x", 0), mark.get("translate_y", 0)
    position = None
    if (type(x) in (float, int) and type(y) in (float, int)
            and -1 <= x <= 1 and 0 < abs(y) <= 1):
        position = ("top" if y < 0 else "bottom") + ("_left" if x < 0 else "_right" if x > 0 else "")
    return {"enabled": not mark.get("disable", False), "linked": linked,
            "design": name if builtin else None, "position": position,
            "translate_x": x, "translate_y": y, "scale_x": mark.get("scale_x", 1),
            "scale_y": mark.get("scale_y", 1), "content_mode": mark.get("content_mode", 0)}


def tracking_sample_stop(frames, start, stop, fps):
    """Exclude a terminal pose just before the exclusive end, without deleting it."""
    if len(frames) < 3 or not fps or fps <= 0:
        return stop
    previous, last = (k.get("p") for k in frames[-2:])
    if type(last) is not int or type(previous) is not int or not start <= previous < last < stop:
        return stop
    # Studio can record 23,999,967 us at a 24 s end on a 30 fps shot.
    # Require the preceding frame on-grid and the extra key within 0.1% of a frame.
    if ((stop-last)*fps <= 1000 and abs((stop-previous)*fps-1e6) <= 2*fps
            and abs((stop-start)*fps/1e6-round((stop-start)*fps/1e6)) <= .001):
        return last
    return stop


def tracking_indices(frames, start, stop, source_range):
    """Report inclusive recorded indices. Handles and the trimmed shot can hide different samples."""
    times = [k.get("p", 0) for k in frames]
    if (any(type(t) is not int for t in times) or any(b <= a for a, b in zip(times, times[1:]))
            or not start < stop or not source_range[0] < source_range[1]):
        raise ValueError("Cannot verify ordered tracking samples and source ranges")

    def interval(low, high):
        left = bisect_left(times, low)
        right = bisect_left(times, high)
        return [left, right-1] if left < right else None

    return {"active_indices": interval(start, stop),
            "visible_indices": interval(max(start, source_range[0]), min(stop, source_range[1]))}


def summarize(doc: dict, *, include_tracking_indices: bool = False) -> dict:
    nodes = doc["data"]["nodes"]
    by = {n["id"]: n for n in nodes}
    draft = next(n for n in nodes if n["__type__"] == "Draft")
    settings = by.get(draft.get("draft_settings"), {})
    markers = [{"id": m.get("id"), "name": m.get("n", ""), "seconds": m.get("p", 0)/1e6,
                "scope": "timeline"} for m in by.get(draft.get("marks_id"), {}).get("marks", [])]
    tracks = []
    for ti, tid in enumerate(draft.get("tracks", [])):
        tr = by.get(tid, {})
        clips = []
        for c in tr.get("clips", []):
            node = by.get(c["id"], {})
            filt = {f["k"]: by.get(f["v"], {}) for f in node.get("filters", [])}
            asset = by.get(node.get("resource_asset"), {})
            sr = filt.get("SourceRangeFilter", {}).get("source_range", [0, 0])
            item = {"clip_id": c["id"], "type": node.get("__type__"), "file": asset.get("locator"),
                    "timeline": [round(c.get("s", 0) / 1e6, 3), round(c["e"] / 1e6, 3)],
                    "source_in": round(sr[0] / 1e6, 3), "source_out": round(sr[1] / 1e6, 3)}
            if node.get("right_trans"):
                transition = by.get(node["right_trans"], {})
                resource = by.get(transition.get("resource_asset"), {})
                linked = (transition.get("__type__") == "TransitionClip" and transition.get("parent_id") == tid
                          and transition.get("left_clip") == c["id"] and resource.get("__type__") == "Asset"
                          and bool(resource.get("locator")))
                item["transition_out"] = {
                    "id": node["right_trans"], "resource": resource.get("locator"),
                    "seconds": transition.get("duration", 0) / 1e6, "linked": linked,
                }
            if "CustomRenderFilter" in filt:
                item["dashboard"] = dashboard_summary(filt["CustomRenderFilter"], c["id"])
            if "StyleFilter" in filt:
                style = filt["StyleFilter"]
                resource = by.get(style.get("resource_asset"), {})
                linked = (style.get("__type__") == "StyleFilter" and style.get("parent_id") == c["id"]
                          and resource.get("__type__") == "Asset" and resource.get("type") == 7
                          and style.get("id") in resource.get("ref_nodes", []) and bool(resource.get("locator")))
                item["filter"] = {"id": style.get("id"), "resource": resource.get("locator"),
                                  "enabled": not style.get("disable", False), "linked": linked,
                                  "strength": round(style.get("factor", 0)*100, 4)}
            if "EffectFilter" in filt:
                effect = filt["EffectFilter"]
                resource = by.get(effect.get("resource_asset"), {})
                linked = (effect.get("__type__") == "EffectFilter" and effect.get("parent_id") == c["id"]
                          and resource.get("__type__") == "Asset" and resource.get("type") == 6
                          and effect.get("id") in resource.get("ref_nodes", []) and bool(resource.get("locator")))
                item["effect"] = {"id": effect.get("id"), "preset": resource.get("locator"),
                                  "enabled": not effect.get("disable", False), "linked": linked}
                params = effect.get("effect_params")
                if isinstance(params, dict) and params and len(params) <= 32 and all(
                        isinstance(k, str) and k.isascii() and k.isidentifier() and len(k) <= 64
                        and type(v) in (float, int) and -1e9 <= v <= 1e9 for k, v in params.items()):
                    item["effect"]["parameters"] = dict(params)
            if "AudioBasicFilter" in filt:
                audio = filt["AudioBasicFilter"]
                fade = filt.get("FadeFilter", {})
                flags = by.get(node.get("metadata_id"), {}).get("entries", {})
                item["audio"] = {
                    "muted": bool(audio.get("is_muted")),
                    "volume": round(audio.get("volume", 0)*100, 4),
                    "fade_in": fade.get("fade_in", 0)/1e6,
                    "fade_out": fade.get("fade_out", 0)/1e6,
                    "separated": flags.get("clip.isAudioSeparation") == "1",
                    "extracted": flags.get("clip.audioIsFormSeparation") == "1",
                }
            if node.get("__type__") == "TextClip":
                style = filt.get("TextBasicFilter", {})
                item["font"], item["file"] = item["file"], None
                item["text"] = node.get("text", "")
                meta = by.get(node.get("metadata_id"), {})
                aligned = meta.get("entries", {}).get("clip.lastAlign")
                if (meta.get("__type__") == "Metadata" and meta.get("parent_id") == c["id"]
                        and type(aligned) is int and 0 <= aligned < len(TITLE_ALIGNMENT)):
                    item["last_canvas_alignment"] = TITLE_ALIGNMENT[aligned]
                item["text_style"] = {
                    k: v for k, v in style.items()
                    if k not in ("id", "__type__", "parent_id", "layer", "local_range", "resource_asset")
                }
            if node.get("__type__") in ("PanoramaVideo", "VideoClip"):
                item["dlogm_lut"] = "LutRecoveryFilter" in filt
                if "LutRecoveryFilter" in filt:
                    recovery = filt["LutRecoveryFilter"]
                    resource = by.get(recovery.get("resource_asset"), {})
                    flags = by.get(node.get("metadata_id"), {}).get("entries", {})
                    locator = resource.get("locator")
                    # Never expose a custom LUT's path as a built-in camera profile.
                    builtin = (resource.get("scheme") == 5 and isinstance(locator, str)
                               and locator.startswith("LOG_") and locator.isascii()
                               and locator.isidentifier() and len(locator) <= 80)
                    item["log_recovery"] = {
                        "profile": locator if builtin else None,
                        "manual": flags.get("clip.colorRestoreManual") is True,
                        "linked": (recovery.get("__type__") == "LutRecoveryFilter"
                                   and recovery.get("parent_id") == c["id"]
                                   and resource.get("__type__") == "Asset" and resource.get("type") == 17
                                   and recovery.get("id") in resource.get("ref_nodes", [])),
                        "enabled": not recovery.get("disable", False),
                        "factor": recovery.get("factor"),
                    }
                    if resource.get("scheme") == 3 and recovery.get("recovery_type") == 3:
                        custom_id = recovery_id(locator)
                        if custom_id:
                            item["log_recovery"]["custom_id"] = custom_id
                item["basic"] = basic_values(filt.get("ColorAdjustFilter", {}))
                item["beauty"] = beauty_values(filt.get("BytedEffectsFilter", {}))
                item["wheels"] = wheel_values(filt.get("PrimaryWheelsFilter", {}))
                item["log_wheels"] = wheel_values(filt.get("LogWheelsFilter", {}), LOG_WHEELS)
                item["hsl"] = hsl_values(filt.get("HslFilter", {}))
                curve = filt.get("CurveColorFilter", {})
                item["curves"] = {"enabled": not curve.get("disable", False)}
                for color in "yrgb":
                    knots = curve.get("knots_"+color)
                    item["curves"][color] = [p[0] for p in knots] if knots else [[0, 0], [1, 1]]
            if "TransformFilter" in filt:
                transform = filt["TransformFilter"]
                item["transform"] = {
                    "scale_x": round(transform.get("scale_x", 1)*100, 4),
                    "scale_y": round(transform.get("scale_y", 1)*100, 4),
                    "proportional": not transform.get("non_uniform_scale", False),
                    "rotation": transform.get("rotation", 0),
                    "translate_x": transform.get("translate_x", 0),
                    "translate_y": transform.get("translate_y", 0),
                }
            speed_filter = filt.get("SourceRangeFilter", {})
            if "speed_type" in speed_filter or "speed" in speed_filter:
                item["speed_type"] = speed_filter.get("speed_type", 0)
                if item["speed_type"] == 3:
                    item["curve_type"] = speed_filter.get("curve_type", 0)
                    item["curve_speeds"] = [{"t": (k.get("position", 0)-sr[0])/1e6, "rate": k.get("speed")}
                                            for k in speed_filter.get("curve_speeds", [])]
                else:
                    item["speed"] = speed_filter.get("speed", 1.0)
            if node.get("__type__") == "PanoramaVideo":
                pf = filt.get("PanoramaFilter", {})
                mode = node.get("view_type", 0)
                item["view_mode"], prefix = {
                    0: ("free view", "freedom"), 1: ("direction lock", "dir_lock"), 2: ("camera view", "viewing")
                }.get(mode, ("unknown", "unknown"))
                channel = by.get(node.get(f"{prefix}_kfs_id"), {})
                kfs = channel.get("keyframes", [])
                groups = []
                for ref in channel.get("group_refs", []):
                    group = by.get(ref.get("g"), {})
                    if group.get("__type__") != "PanoramaKeyframeGroup":
                        continue
                    frames = group.get("keyframes", [])
                    groups.append({"id": group["id"], "type": group.get("type"), "samples": len(frames),
                                   "source_in": ref.get("ss", 0) / 1e6, "source_out": ref.get("se", 0) / 1e6,
                                   "first": _kf_out(frames[0], sr[0]) if frames else None,
                                   "last": _kf_out(frames[-1], sr[0]) if frames else None})
                    if group.get("type") == 3:
                        groups[-1]["keyframes"] = [_kf_out(k, sr[0]) for k in frames]
                    if group.get("type") == 2:
                        # Dragging a green handle edits the active range, not the recorded samples.
                        start, stop = ref.get("ss", 0), ref.get("se", 0)
                        rate = settings.get("fps")
                        if isinstance(rate, list) and len(rate) == 2 and all(type(n) is int and n > 0 for n in rate):
                            stop = tracking_sample_stop(frames, start, stop, rate[0]/rate[1])
                        active = [k for k in frames if start <= k.get("p", 0) < stop]
                        groups[-1]["active_samples"] = len(active)
                        if include_tracking_indices:
                            groups[-1].update(tracking_indices(frames, start, stop, sr))
                        if len(active) != len(frames):
                            groups[-1]["active_first"] = _kf_out(active[0], sr[0]) if active else None
                            groups[-1]["active_last"] = _kf_out(active[-1], sr[0]) if active else None
                    asset = by.get(group.get("asset_id"), {})
                    if (group.get("type") == 1 and asset.get("__type__") == "Asset"
                            and asset.get("type") == 15 and group["id"] in asset.get("ref_nodes", [])):
                        groups[-1]["movement"] = {"preset": asset.get("locator"), "name": asset.get("name")}
                        groups[-1]["keyframes"] = [_kf_out(k, sr[0]) for k in frames]
                if groups:
                    item["keyframe_groups"] = groups
                item["keyframes"] = [_kf_out(k, sr[0]) for k in kfs]
                view = by.get(node.get(f"{prefix}_view_id"), {})
                fv = view.get("view_param")
                # Camera View follows the recorded flight view. Its default parameters are not a static pose.
                if fv and mode in (0, 1) and not kfs and not groups:
                    # Without keys Studio stores inspector edits in a separate vector.
                    # Compose in native units before converting the three angles to degrees.
                    offset = view.get("view_offset") or [0] * 5
                    if (isinstance(fv, list) and isinstance(offset, list) and len(fv) == len(offset) == 5
                            and all(type(v) in (float, int) and math.isfinite(v) for v in (*fv, *offset))):
                        pose = [a+b for a, b in zip(fv, offset)]
                        item["static_view"] = _kf_out({"v": pose, "p": sr[0]}, sr[0])
                item["stabilize"] = bool(pf.get("stabilize_inter_frame_freedom", pf.get("stabilize_inter_frame", 0)))
                item["horizon_correct"] = bool(pf.get("horizon_correct_freedom", pf.get("horizon_correct", 0)))
                item["image"] = {
                    "chromatic_correction": bool(pf.get("stitcher_color_adjust")),
                    "stitching": "high_precision" if pf.get("stitcher_precise") else "optical_flow",
                    "composition_correction": bool(pf.get("eis_intrinsic_extrinsic")),
                    "spherical_correction": bool(pf.get("de_distortion")),
                    "deflicker": ("off" if "DeflickerFilter" not in filt else
                                  "high" if filt["DeflickerFilter"].get("high_level") else "default"),
                }
                if "base_mode" in pf:
                    item["image"]["flight_mode"] = FLIGHT_MODES.get(pf["base_mode"], "unknown")
            for m in by.get(node.get("marks_id"), {}).get("marks", []):
                source = m.get("p", 0)
                offset = source - sr[0]
                speed = item.get("speed", 1)
                position = None if item.get("speed_type") == 3 or speed <= 0 else (
                    c.get("s", 0) + offset / speed) / 1e6
                markers.append({"id": m.get("id"), "name": m.get("n", ""), "scope": "clip",
                                "seconds": position, "source_seconds": source / 1e6, "clip_id": c["id"]})
            clips.append(item)
        tracks.append({"track": ti, "id": tid, "type": tr.get("type"),
                       "muted": bool(tr.get("is_muted")), "volume": tr.get("volume", 1.0), "clips": clips})
    return {"fps": settings.get("fps"), "ratio": settings.get("ratio"), "tracks": tracks,
            "markers": markers}


# ---------------------------------------------------------------- writing

@dataclass
class ClipSpec:
    file: str
    source_in: float
    source_out: float
    keyframes: list[dict]
    stabilize: bool = True
    horizon_correct: bool = True
    dlogm_lut: bool | None = None  # None = auto from the SRT colour mode


def _kf_in(k: dict, in_us: int) -> dict:
    d = {"v": [math.radians(float(k.get("pitch", 0))), math.radians(float(k.get("yaw", 0))),
               math.radians(float(k.get("roll", 0))), float(k.get("fov", 60)), float(k.get("distortion", 1.0))],
         **({"e": int(k.get("ease", 3))} if int(k.get("ease", 3)) else {})}
    p = in_us + int(round(float(k.get("t", 0)) * 1e6))
    if p:
        d = {"p": p, **d}
    return d


def unwrap_yaw(keyframes: list[dict]) -> list[dict]:
    """DJI interpolates yaw numerically; make each step take the short way round."""
    out, prev = [], None
    for k in sorted(keyframes, key=lambda k: float(k.get("t", 0))):
        k = dict(k)
        y = float(k.get("yaw", 0))
        if prev is not None:
            while y - prev > 180:
                y -= 360
            while y - prev < -180:
                y += 360
        k["yaw"] = y
        prev = y
        out.append(k)
    return out


def _clip_nodes(spec: ClipSpec, track_id: str, t0: int, t1: int, in_us: int, out_us: int,
                asset_id: str, lut_asset_id: str | None) -> tuple[str, list[dict]]:
    c, ab, sr, pf, fv, vv, fk, vk = (new_id() for _ in range(8))
    filters = [{"k": "AudioBasicFilter", "v": ab}]
    nodes = [{"__type__": "AudioBasicFilter", "id": ab, "parent_id": c, "layer": -1, "local_range": [0, 0], "volume": 1.0}]
    if Path(spec.file).suffix.lower() in (".mp4", ".mov"):
        if spec.keyframes or spec.dlogm_lut:
            raise ValueError("Flat clips cannot carry panoramic keyframes or the Avata LUT")
        filters.extend([{"k": "SourceRangeFilter", "v": sr}, {"k": "TransformFilter", "v": pf}])
        nodes.extend([
            {"__type__": "SourceRangeFilter", "id": sr, "parent_id": c, "layer": -1, "local_range": [0, 0],
             "source_range": [in_us, out_us], "speed": 1.0},
            {"__type__": "TransformFilter", "id": pf, "parent_id": c, "layer": -1, "local_range": [0, 0],
             "scale_x": 1.0, "scale_y": 1.0},
            {"__type__": "VideoClip", "id": c, "parent_id": track_id, "resource_asset": asset_id,
             "time_range": [t0, t1], "filters": filters, "media_cate": 4},
        ])
        return c, nodes
    if lut_asset_id:
        lf = new_id()
        filters.append({"k": "LutRecoveryFilter", "v": lf})
        nodes.append({"__type__": "LutRecoveryFilter", "id": lf, "parent_id": c, "resource_asset": lut_asset_id,
                      "layer": -1, "local_range": [0, 0], "factor": 1.0})
    st, hz = int(spec.stabilize), int(spec.horizon_correct)
    # Studio silently drops Image > Transform edits when this filter is missing.
    transform = new_id()
    filters += [{"k": "PanoramaFilter", "v": pf}, {"k": "SourceRangeFilter", "v": sr},
                {"k": "TransformFilter", "v": transform}]
    nodes.append({"__type__": "TransformFilter", "id": transform, "parent_id": c, "layer": -1,
                  "local_range": [0, 0], "scale_x": 1.0, "scale_y": 1.0})
    kfs = [_kf_in(k, in_us) for k in unwrap_yaw(spec.keyframes)] if spec.keyframes else []
    base_view = kfs[0]["v"] if kfs else [0.0, 0.0, 0.0, 60.0, 1.0]
    nodes += [
        {"__type__": "PanoramaFilter", "id": pf, "parent_id": c, "layer": -1, "local_range": [0, 0], "base_mode": -1,
         "de_distortion": 1, "viewing_mode": 6, "stitcher_color_adjust": 1, "stitcher_sdk": 1,
         "stabilize_intra_frame": st, "stabilize_inter_frame": st, "horizon_correct": hz,
         "stabilize_intra_frame_freedom": st, "stabilize_inter_frame_freedom": st, "horizon_correct_freedom": hz,
         "diff_color_intensity": 2},
        {"__type__": "SourceRangeFilter", "id": sr, "parent_id": c, "layer": -1, "local_range": [0, 0],
         "source_range": [in_us, out_us], "speed": 1.0},
        {"__type__": "PanoramaViewData", "id": fv, "parent_id": c, "view_param": base_view, "view_offset": [0.0] * 5},
        {"__type__": "PanoramaViewData", "id": vv, "parent_id": c, "view_type": 2,
         "view_param": [0.0, 0.0, 0.0, 60.0, 1.0], "view_offset": [0.0] * 5},
        {"__type__": "PanoramaViewKeyframes", "id": fk, "parent_id": c, **({"keyframes": kfs} if kfs else {})},
        {"__type__": "PanoramaViewKeyframes", "id": vk, "parent_id": c, "view_type": 2},
        {"__type__": "PanoramaVideo", "id": c, "parent_id": track_id, "resource_asset": asset_id,
         "time_range": [t0, t1], "filters": filters, "media_cate": 7, "freedom_view_id": fv, "viewing_view_id": vv,
         "freedom_kfs_id": fk, "viewing_kfs_id": vk},
    ]
    return c, nodes


def _outgoing_transitions(nodes, track_id, clip_ids):
    refs = {n["right_trans"]: n["id"] for n in nodes if n["id"] in clip_ids and n.get("right_trans")}
    linked = {n["id"]: n.get("left_clip") for n in nodes
              if n.get("__type__") == "TransitionClip" and n.get("parent_id") == track_id}
    if refs != linked or len(refs) != sum(bool(n.get("right_trans")) for n in nodes if n["id"] in clip_ids):
        raise ValueError("Unrecognized transition links. Inspect this track in Studio before replacing it.")
    return set(linked)


def _descendants(nodes: list[dict], root_ids: set[str]) -> set[str]:
    kids = set(root_ids)
    changed = True
    while changed:
        changed = False
        for n in nodes:
            if n.get("parent_id") in kids and n["id"] not in kids:
                kids.add(n["id"])
                changed = True
    return kids


def backup(pid: int) -> Path:
    src = draft_dir(pid)
    if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)() for p in src.rglob("*")):
        raise RuntimeError("Refusing to back up a linked draft")
    base = BACKUPS / f"project{pid}"
    base.mkdir(parents=True, exist_ok=True)
    dst = Path(tempfile.mkdtemp(dir=base, prefix=time.strftime("%Y%m%d-%H%M%S-")))
    shutil.copytree(src, dst / "draft.proj")
    return dst


def make_blank(pid: int, ratio: str | None = None) -> None:
    """Empty a (freshly duplicated) project: one video track, no clips."""
    path, doc = load_for_write(pid)
    nodes = doc["data"]["nodes"]
    d = next(n for n in nodes if n["__type__"] == "Draft")
    settings = next(n for n in nodes if n["id"] == d["draft_settings"])
    if ratio:
        settings["ratio"] = [int(x) for x in ratio.replace("/", ":").split(":")]
    track = {"__type__": "Track", "id": new_id(), "parent_id": d["id"], "type": 1, "volume": 1.0}
    d["tracks"], d["assets"] = [track["id"]], []
    doc["data"]["nodes"] = [track, d, settings]
    backup(pid)
    save(pid, path, doc)


def check_writable(pid: int) -> None:
    if type(pid) is not int or pid <= 0:
        raise ValueError("Invalid project ID")
    if studio_running() and pid in open_project_ids(require_explicit=True):
        raise RuntimeError(f"project {pid} is open in DJI Studio. Close its tab first (dji_close_project), "
                           "otherwise DJI Studio overwrites the change when it saves.")


def _main_track(tracks: list[dict], by: dict[str, dict]) -> dict | None:
    """The video track to fill: the first one holding video, else an empty one. Never a track that holds
    anything else, such as music."""
    def is_video(clip: dict) -> bool:
        return "Video" in str(by.get(clip["id"], {}).get("__type__"))

    video = [t for t in tracks if t.get("type") == 1 and all(is_video(c) for c in t.get("clips", []))]
    return next((t for t in video if t.get("clips")), None) or next(iter(video), None)


@dataclass
class Soundtrack:
    file: str
    start: float
    duration: float


def _add_music(nodes, root, music, end):
    """Match the audio-only asset and negative track index used by Studio's Extract Audio."""
    start = round(music.start * 1e6)
    if start < 0 or start + end > round(music.duration * 1e6):
        raise ValueError("Soundtrack does not cover the timeline")
    path = media.source(music.file, (".wav", ".mp3", ".flac", ".m4a"))
    asset, track, clip, volume, source = (new_id() for _ in range(5))
    nodes.extend([
        {"__type__": "Asset", "id": asset, "type": 2, "locator": path, "name": Path(path).name,
         "duration_us": round(music.duration * 1e6), "checksum_method": "md5", "ref_nodes": [clip]},
        {"__type__": "Track", "id": track, "parent_id": root["id"], "type": 2, "index": -1,
         "volume": 1.0, "clips": [{"e": end, "id": clip}]},
        {"__type__": "AudioClip", "id": clip, "parent_id": track, "resource_asset": asset,
         "time_range": [0, end], "filters": [{"k": "AudioBasicFilter", "v": volume},
                                            {"k": "SourceRangeFilter", "v": source}]},
        {"__type__": "AudioBasicFilter", "id": volume, "parent_id": clip, "layer": -1,
         "local_range": [0, 0], "volume": 1.0},
        {"__type__": "SourceRangeFilter", "id": source, "parent_id": clip, "layer": -1,
         "local_range": [0, 0], "source_range": [start, start + end], "speed": 1.0},
    ])
    root["assets"].append(asset)
    root["tracks"].append(track)


def write_timeline(pid: int, clips: list[ClipSpec], ratio: str | None = None, fps: int | None = None,
                   dry_run: bool = False, replace_existing: bool = False, music: Soundtrack | None = None) -> dict:
    """Replace the main video track of project `pid` with `clips`, placed back to back."""
    if not clips:
        raise ValueError("clips is empty")
    path, doc = load_for_write(pid)
    nodes: list[dict] = doc["data"]["nodes"]
    by = {n["id"]: n for n in nodes}
    draft = next(n for n in nodes if n["__type__"] == "Draft")
    settings = by[draft["draft_settings"]]
    if fps:
        settings["fps"] = [int(fps), 1]
    if ratio:
        a, b = (int(x) for x in ratio.replace("/", ":").split(":"))
        settings["ratio"] = [a, b]
    f = settings.get("fps", [30, 1])
    fps_v = f[0] / f[1]

    tracks = [by[t] for t in draft.get("tracks", []) if t in by]
    if music and any(t.get("type") == 2 for t in tracks):
        raise ValueError("Use a new project for a soundtrack")
    main = _main_track(tracks, by)
    if main is None:
        main = {"__type__": "Track", "id": new_id(), "parent_id": draft["id"], "type": 1, "volume": 1.0}
        nodes.append(main)
        draft["tracks"].append(main["id"])
    old_clip_ids = {c["id"] for c in main.get("clips", [])}
    if old_clip_ids and not dry_run and not replace_existing:
        raise ValueError("This track contains clips. Use a new project or explicitly set replace_existing=true.")
    # Native transitions belong to the track, not to the shot's child tree.
    transitions = _outgoing_transitions(nodes, main["id"], old_clip_ids)
    drop = _descendants(nodes, old_clip_ids | transitions)
    nodes[:] = [n for n in nodes if n["id"] not in drop]
    for n in nodes:
        if n["__type__"] == "Asset":
            n["ref_nodes"] = [r for r in n.get("ref_nodes", []) if r not in drop]
    keep_assets = {n["id"] for n in nodes if n["__type__"] == "Asset" and n.get("ref_nodes")}
    nodes[:] = [n for n in nodes if n["__type__"] != "Asset" or n["id"] in keep_assets]
    draft["assets"] = [a for a in draft.get("assets", []) if a in keep_assets]

    def asset_for(file: str, info: media.OsvInfo) -> dict:
        loc = media.norm(file)
        for n in nodes:
            if n["__type__"] == "Asset" and n.get("type") == 1 and str(n.get("locator", "")).lower() == loc.lower():
                return n
        n = {"__type__": "Asset", "id": new_id(), "type": 1, "locator": loc, "duration_us": int(info.duration * 1e6),
             "width": info.lens_size or 3840, "height": info.height or info.lens_size or 3840, "checksum_method": "md5",
             "checksum": "", "name": Path(loc).name, "ref_nodes": []}
        nodes.append(n)
        draft["assets"].append(n["id"])
        return n

    def lut_asset() -> dict:
        for n in nodes:
            if n["__type__"] == "Asset" and n.get("locator") == LUT_DLOGM:
                return n
        n = {"__type__": "Asset", "id": new_id(), "type": 17, "scheme": 5, "locator": LUT_DLOGM, "name": LUT_DLOGM,
             "ref_nodes": []}
        nodes.append(n)
        draft["assets"].append(n["id"])
        return n

    main["clips"] = []
    cursor = 0
    report = []
    for spec in clips:
        info = media.probe(spec.file)
        in_us = int(round(spec.source_in * 1e6))
        if not 0 <= spec.source_in < spec.source_out or spec.source_in >= info.duration:
            raise ValueError(f"{spec.file}: bad source range {spec.source_in}-{spec.source_out} (file is {info.duration:.2f}s)")
        frames = max(1, round((spec.source_out - spec.source_in) * fps_v))
        frames = min(frames, max(1, int((info.duration - spec.source_in) * fps_v)))
        out_us = min(int(info.duration * 1e6), in_us + int(round(frames * 1e6 / fps_v)))
        t0, t1 = cursor, int(round((round(cursor * fps_v / 1e6) + frames) * 1e6 / fps_v))
        asset = asset_for(info.path, info)
        use_lut = spec.dlogm_lut if spec.dlogm_lut is not None else (info.color_mode or "").lower().startswith("dlog")
        if info.video_streams == 1:
            use_lut = False
        lut = lut_asset() if use_lut else None
        cid, cnodes = _clip_nodes(spec, main["id"], t0, t1, in_us, out_us, asset["id"], lut["id"] if lut else None)
        nodes.extend(cnodes)
        asset["ref_nodes"].append(cid)
        if lut:
            lut["ref_nodes"] += [n["id"] for n in cnodes if n["__type__"] == "LutRecoveryFilter"]
        main["clips"].append({**({"s": t0} if t0 else {}), "e": t1, "id": cid})
        report.append({"file": Path(spec.file).name, "timeline": [round(t0 / 1e6, 3), round(t1 / 1e6, 3)],
                       "source": [round(in_us / 1e6, 3), round(out_us / 1e6, 3)], "keyframes": len(spec.keyframes),
                       "dlogm_lut": bool(lut)})
        cursor = t1
    nodes[:] = [n for n in nodes if not (n["__type__"] == "Asset" and not n.get("ref_nodes"))]
    live = {n["id"] for n in nodes}
    draft["assets"] = [a for a in draft["assets"] if a in live]

    if music:
        _add_music(nodes, draft, music, cursor)
        main["volume"] = 0.0
    result = {"replaces_clips": len(old_clip_ids), "project": pid, "draft": str(path), "duration": round(cursor / 1e6, 3), "clips": report,
              "fps": settings.get("fps"), "ratio": settings.get("ratio")}
    if install.version_warning():
        result["warning"] = install.version_warning()
    if dry_run:
        result["dry_run"] = True
        return result
    result["backup"] = str(backup(pid))
    save(pid, path, doc)
    return result
