"""Preserve Studio video effects and style filters through native splits and trims."""
from __future__ import annotations

from copy import deepcopy

from . import gui

KINDS = {"effect": ("EffectFilter", 6), "filter": ("StyleFilter", 7)}


def linked(clip):
    """Reject incomplete links even when another valid attachment is present."""
    result = {}
    for key in KINDS:
        if key not in clip:
            continue
        item = clip[key]
        if (not isinstance(item, dict) or item.get("linked") is not True
                or not isinstance(item.get("id"), str) or not item["id"]):
            raise ValueError("Check the selected shot's effect and filter links")
        result[key + "_id"] = item["id"]
    return result


def snapshot(doc, summary):
    """Require one owner per filter, including filters sharing a single resource."""
    nodes = doc["data"]["nodes"]
    by = {n["id"]: n for n in nodes}
    roots = [n for n in nodes if n["__type__"] == "Draft"]
    if len(by) != len(nodes) or len(roots) != 1:
        raise gui.StudioError("Cannot verify unique project nodes")
    catalog = roots[0].get("assets", [])
    keep, references = {}, {}
    for clip in summary["tracks"][0]["clips"]:
        owner = clip["clip_id"]
        shot = by.get(owner, {})
        if shot.get("__type__") != clip["type"]:
            raise gui.StudioError("Cannot verify filter ownership on the video track")
        for key, (kind, code) in KINDS.items():
            refs = [row.get("v") for row in shot.get("filters", []) if row.get("k") == kind]
            if key not in clip and not refs:
                continue
            item = clip.get(key, {})
            fid = item.get("id")
            node = by.get(fid, {})
            aid = node.get("resource_asset")
            asset = by.get(aid, {})
            if (not fid or fid in keep or refs != [fid] or not item.get("linked")
                    or node.get("__type__") != kind or node.get("parent_id") != owner
                    or not aid or catalog.count(aid) != 1 or asset.get("__type__") != "Asset"
                    or asset.get("type") != code):
                raise gui.StudioError("Cannot verify unique effect and filter links")
            keep[fid] = node
            references.setdefault(aid, set()).add(fid)
    for aid, expected in references.items():
        asset = by[aid]
        refs = asset.get("ref_nodes", [])
        if len(refs) != len(expected) or set(refs) != expected:
            raise gui.StudioError("Unexpected shared filter resource references")
        # A reference list has no playback order. Validate membership above.
        keep[aid] = {k: v for k, v in asset.items() if k != "ref_nodes"}
    for node in nodes:
        if node["__type__"] in ("EffectFilter", "StyleFilter") and node["id"] not in keep:
            raise gui.StudioError("Unexpected detached effect or filter")
    return keep


def resolve(expected, after, index, command, original, saved, old_ids):
    """Substitute only the new IDs of exact right-hand copies before timeline verification."""
    if not after["tracks"]:
        return None
    clips = after["tracks"][0]["clips"]
    if len(clips) != len(expected["tracks"][0]["clips"]):
        return None
    try:
        actual = snapshot(saved, after)
    except gui.StudioError:
        return None
    if command != "split":
        return (expected, {}) if actual == original else None
    right = clips[index+1]
    owner = right["clip_id"]
    if not owner or owner in old_ids:
        return None
    plan = deepcopy(expected)
    target = plan["tracks"][0]["clips"][index+1]
    wanted = original.copy()
    changes = {}
    for key in KINDS:
        if key not in target:
            continue
        new = right.get(key, {}).get("id")
        old = target[key]["id"]
        if not new or new in old_ids or new in wanted or old not in original:
            return None
        wanted[new] = dict(original[old], id=new, parent_id=owner)
        target[key]["id"] = new
        changes["right_" + key + "_id"] = new
    return (plan, changes) if wanted == actual else None
