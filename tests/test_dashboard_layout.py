from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from dji360 import dashboard_layout as dl, gui


VIEW = (159, 0, 1234, 694)


def sample():
    date = dict(type="date", x=48, y=48, width=277.6875, height=115, unitOption=0,
                units=[""], items=["private"], xAlignment=0, yAlignment=0, graphicRatio=1)
    altitude = dict(date, type="altitude", y=190, width=128.25, height=156, units=["m", "ft"])
    return dict(stickers=[altitude, date], fitDataPath="private")


def test_projection_and_readback():
    items = dl.layout(sample())
    assert "private" not in str(items)
    assert items["altitude"]["unit"] == "m" and items["date"]["unit"] is None
    assert dl.geometry((435, 80, 1986, 774), (594, 80, 1828, 774)) == VIEW
    assert dl.rect(items["date"], VIEW) == (190, 31, 368, 105)
    target, end = dl.plan(items, VIEW, "move", "date", 359.2, 125.8)
    assert end == (479, 118)
    assert target == pytest.approx({"x": 359.183144, "y": 125.809798})
    assert dl.plan(items, VIEW, "next_unit", "altitude", None, None) == ({"unit_index": 1}, (190, 122))


@pytest.mark.parametrize("changes", [dict(x=-1), dict(width=0), dict(y=float("nan")), dict(y=1081),
                                     dict(unitOption=True), dict(units=[]), dict(xAlignment=1),
                                     dict(graphicRatio=2), dict(type="date"), dict(type="notKnown")])
def test_unknown_saved_geometry(changes):
    data = sample()
    data["stickers"][0].update(changes)
    with pytest.raises(gui.StudioError):
        dl.layout(data)


@pytest.mark.parametrize("render", [(0, 0, 300, 180), (-1, 0, 1279, 720), (0, 0, 720, 720)])
def test_bad_render(render):
    with pytest.raises(gui.StudioError):
        dl.geometry((0, 0, 1551, 900), render)


@pytest.mark.parametrize("action,metric,x,y", [("move", "timer", 80, 90), ("move", "date", 1800, 150),
                                              ("move", "date", 30, 180), ("next_unit", "date", None, None)])
def test_refuse_hidden_indicator_bad_destination_or_no_switch(action, metric, x, y):
    with pytest.raises(ValueError):
        dl.plan(dl.layout(sample()), VIEW, action, metric, x, y)


@pytest.mark.parametrize("action,frame,metric,x,y,rev,preview", [
    ("status", 0, None, None, None, None, True), ("status", 0, "date", None, None, None, False),
    ("move", -1, "date", 5, 6, "rev", False), ("move", 0, "date", 5, 6, None, False),
    ("move", 0, "date", True, 6, "rev", False), ("move", 0, "date", 3, float("inf"), "rev", False),
    ("next_unit", 0, "date", 5, None, "rev", False), ("remove", 0, "date", None, None, "rev", False)])
def test_invalid_requests_never_touch_studio(action, frame, metric, x, y, rev, preview):
    with pytest.raises(ValueError):
        dl.change(None, 1, "clip", "id", frame, action, metric, x, y, rev, preview)


def test_require_outline_and_unit_arrows():
    image = Image.new("L", (400, 300))
    box = dl.rect(dl.layout(sample())["altitude"], VIEW)
    draw = ImageDraw.Draw(image)
    draw.rectangle(box, outline=255)
    assert dl.selected(image, box)
    assert not dl.selected(image, box, True)
    l, t = box[:2]
    draw.ellipse((l-19, t-19, l+19, t+19), fill=255)
    assert not dl.selected(image, box, True)
    for dy in (-4, 4):
        draw.line((l-10, t+dy, l+10, t+dy), fill=0, width=2)
    assert dl.selected(image, box, True)
    assert not dl.selected(image, (l+4, t, box[2], box[3]), True)


def test_only_the_requested_change_may_be_saved():
    old = sample()
    before = {"tracks": [{"clips": [{"dashboard": {"metrics": ["altitude", "date"]}}]}]}
    after = deepcopy(before)
    after["tracks"][0]["clips"][0]["dashboard"]["metrics"].reverse()
    new = deepcopy(old)
    new["stickers"].reverse()
    new["stickers"][0]["x"] += 200
    args = before, after, 0, old, new, "date", {"x": 248, "y": 48}
    assert dl.verified(*args)
    new["stickers"][1]["x"] += 1
    assert not dl.verified(*args)
    new["stickers"][1]["x"] -= 1
    new["fitDataPath"] = "other"
    assert not dl.verified(*args)
    new = deepcopy(old)
    new["stickers"][0].update(unitOption=1, items=["new"])
    args = before, before, 0, old, new, "altitude", {"unit_index": 1}
    assert dl.verified(*args)
    new["stickers"][0]["width"] += 1
    assert not dl.verified(*args)


def test_only_hide_a_single_indicator_using_the_upper_right_cross():
    old = sample()
    new = deepcopy(old)
    new["stickers"].pop()
    before = {"tracks": [{"clips": [{"dashboard": {"metrics": ["altitude", "date"]}}]}]}
    after = {"tracks": [{"clips": [{"dashboard": {"metrics": ["altitude"]}}]}]}
    assert dl.verified(before, after, 0, old, new, "date", {"visible": False})
    assert not dl.verified(before, after, 0, old, new, "altitude", {"visible": False})
    with pytest.raises(ValueError):
        dl.plan(dl.layout(new), VIEW, "hide", "altitude", None, None)
    target, point = dl.plan(dl.layout(old), VIEW, "hide", "date", None, None)
    assert target == {"visible": False} and point == (368, 31)
    box = dl.rect(dl.layout(old)["date"], VIEW)
    image = Image.new("L", (400, 300))
    draw = ImageDraw.Draw(image)
    draw.ellipse((349, 12, 387, 50), fill=255)
    assert not dl.close_icon(image, box)
    draw.line((361, 24, 375, 38), fill=0, width=3)
    draw.line((361, 38, 375, 24), fill=0, width=3)
    assert dl.close_icon(image, box)
    assert not dl.close_icon(image, (190, 31, 390, 105))


def test_first_move_after_reset_measures_template_text_and_preserves_other_data():
    old = sample()
    for entry in old["stickers"]:
        entry.update(graphicRatio=0, width=500 if entry["type"] == "date" else 258,
                     items=[dict(x=0, width=210, text="private")])
    items = dl.layout(old)
    assert items["date"]["template_width"]
    plan, end = dl.plan(items, VIEW, "move", "date", 359.2, 125.8)
    assert end == (418, 118)
    image = Image.new("L", (800, 300))
    box = dl.rect(items["date"], VIEW)
    with pytest.raises(gui.StudioError):
        dl.measured(image, box)
    draw = ImageDraw.Draw(image)
    draw.rectangle((190, 31, 368, 105), outline=255)
    assert dl.measured(image, box) == (190, 31, 368, 105)
    draw.line((401, 40, 401, 80), fill=255)
    with pytest.raises(gui.StudioError):
        dl.measured(image, box)
    new = sample()
    for entry in new["stickers"]:
        entry.update(shouldNoEdge=None, items=[dict(x=10, width=110, text="private", maxLength=None)])
    new["stickers"][1].update(plan)
    summary = {"tracks": [{"clips": [{"dashboard": {"metrics": ["altitude", "date"]}}]}]}
    args = summary, summary, 0, old, new, "date", plan
    assert dl.verified(*args)
    new["stickers"][0]["items"][0]["text"] = "other"
    assert not dl.verified(*args)
    new["stickers"][0]["items"][0]["text"] = "private"
    new["stickers"][0]["x"] += 1
    assert not dl.verified(*args)


def test_bottom_right_speed_and_three_distance_units():
    old = sample()
    old["stickers"][0].update(type="totalmMileage", units=["M", "FT", "MILE"], width=357.875,
                              unitOption=1, x=48, y=558)
    old["stickers"][1].update(type="speed", units=["KM/H", "MPH"], x=1596, y=756, height=276,
                              width=276, xAlignment=2, yAlignment=2)
    items = dl.layout(old)
    assert items["speed"]["unit"] == "KM/H"
    assert dl.rect(items["speed"], VIEW) == (1185, 486, 1362, 663)
    assert dl.plan(items, VIEW, "next_unit", "totalMileage", None, None)[0] == {"unit_index": 2}
    items["totalMileage"]["unit_index"] = 2
    assert dl.plan(items, VIEW, "next_unit", "totalMileage", None, None)[0] == {"unit_index": 0}
    new = deepcopy(old)
    new["stickers"][0].update(width=369.875, unitOption=2, items=["new"])
    summary = {"tracks": [{"clips": [{"dashboard": {"metrics": ["totalMileage", "speed"]}}]}]}
    args = summary, summary, 0, old, new, "totalMileage", {"unit_index": 2}
    assert not dl.verified(*args)
    assert not dl.verified(*args, measured_width=(230, 1234))
    assert dl.verified(*args, measured_width=(238, 1234))
    new["stickers"][1]["width"] -= 1
    assert not dl.verified(*args, measured_width=(238, 1234))


def test_measure_both_longer_and_shorter_units():
    saved = (190, 359, 420, 459)
    for right in (396, 428):
        image = Image.new("L", (800, 700))
        box = (190, 359, right, 459)
        ImageDraw.Draw(image).rectangle(box, outline=255)
        assert dl.measured(image, saved) == box


def test_drag_after_switch_allows_only_selected_text_geometry_to_reflow():
    old = sample()
    old["stickers"][0]["items"] = [{"x": 2, "width": 70, "text": "first"}]
    new = deepcopy(old)
    new["stickers"][0].update(x=230, y=50)
    new["stickers"][0]["items"][0].update(x=8, width=65)
    summary = {"tracks": [{"clips": [{"dashboard": {"metrics": ["altitude", "date"]}}]}]}
    args = summary, summary, 0, old, new, "altitude", {"x": 230, "y": 50}
    assert not dl.verified(*args)
    assert dl.verified(*args, measured_width=(82, 1234))
    new["stickers"][0]["items"][0]["text"] = "other"
    assert not dl.verified(*args, measured_width=(82, 1234))


def test_compact_unit_switch_requires_both_arrows_and_rejects_close():
    image = Image.new("L", (160, 125))
    box = (24, 24, 81, 94)
    draw = ImageDraw.Draw(image)
    draw.rectangle(box, outline=255)
    draw.ellipse((10, 11, 36, 37), fill=255)
    draw.line((16, 21, 31, 21), fill=0)
    assert not dl.selected(image, box, True)
    draw.line((16, 27, 31, 27), fill=0)
    assert dl.selected(image, box, True)
    draw.ellipse((10, 11, 36, 37), fill=255)
    for sign in (-1, 1):
        draw.line((18, 24-6*sign, 30, 24+6*sign), fill=0, width=2)
    assert not dl.selected(image, box, True)


def timer_template():
    return dict(type="timer", x=0, y=0, xAlignment=1, yAlignment=0, xRatio=0, yRatio=.044,
                width=426, height=132, units=[""], unitOption=0, items=[dict(x=102, width=273)])


def test_centered_timer_uses_fractional_inset_and_uniform_scale_on_first_move():
    old = {"stickers": [timer_template()]}
    items = dl.layout(old)
    view = (53, 0, 868, 488)
    assert items["timer"]["x"] == 747
    assert items["timer"]["y"] == pytest.approx(47.52)
    assert items["timer"]["template_width"]
    assert dl.rect(items["timer"], view) == (391, 21, 583, 81)
    target, end = dl.plan(items, view, "move", "timer", 465, 247)
    assert target == pytest.approx(dict(x=466.078341, y=246.598341))
    assert end == (292, 141)
    new = deepcopy(old)
    new["stickers"][0].update(**target, graphicRatio=1, shouldNoEdge=None,
                              items=[dict(x=102, width=227.3125, fontOpacity=None)])
    summary = {"tracks": [{"clips": [{"dashboard": {"metrics": ["timer"]}}]}]}
    assert dl.verified(summary, summary, 0, old, new, "timer", target)
    assert not dl.layout(new)["timer"]["template_width"]
    assert old["stickers"][0] == timer_template()
    new["stickers"][0]["y"] += .5
    assert not dl.verified(summary, summary, 0, old, new, "timer", target)


@pytest.mark.parametrize("changes", [dict(type="date"), dict(width=427), dict(x=1), dict(yRatio=.05),
                                     dict(xAlignment=0), dict(yAlignment=2), dict(graphicRatio=None)])
def test_reject_unknown_centered_timer_defaults(changes):
    with pytest.raises(gui.StudioError):
        dl.layout({"stickers": [dict(timer_template(), **changes)]})


@pytest.mark.parametrize("ratio,render,origin,timer", [
    ((9, 16), (275, 488), (27, 85.333333), (327, 84.48, 426, 132)),
    ((1, 1), (488, 488), (21.6, 38.4), (369.6, 38.016, 340.8, 105.6)),
    ((4, 3), (651, 488), (32.4, 43.2), (528.3, 42.768, 383.4, 118.8)),
    ((3, 4), (366, 488), (27, 64), (327, 63.36, 426, 132)),
])
def test_general_templates_and_measurement_by_canvas(ratio, render, origin, timer):
    canvas = dl.CANVASES[ratio]
    w, h = render
    box = (100, 40, 1074, 528)
    assert dl.geometry(box, (130, 40, 130+w, 40+h), canvas) == (30, 0, w, h)
    with pytest.raises(gui.StudioError):
        dl.geometry(box, (130, 40, 140+w, 40+h), canvas)
    old = sample()
    for entry in old["stickers"]:
        entry.update(graphicRatio=0, width=500 if entry["type"] == "date" else 258)
    placed = dl.layout(old, canvas)
    assert (placed["date"]["x"], placed["date"]["y"]) == pytest.approx(origin)
    assert placed["altitude"]["height"] == pytest.approx(156*canvas.scale)
    old = {"stickers": [timer_template()]}
    old["stickers"][0]["items"][0].update(y=36, height=54, fontSize=48, text="private")
    items = dl.layout(old, canvas)
    assert tuple(items["timer"][k] for k in ("x", "y", "width", "height")) == pytest.approx(timer)
    view = (30, 0, w, h)
    target, _ = dl.plan(items, view, "move", "timer", 465, 480, canvas)
    assert target == pytest.approx(dict(x=timer[0]+round((465-timer[0])*w/canvas.width)*canvas.width/w,
                                       y=timer[1]+round((480-timer[1])*h/canvas.height)*canvas.height/h))
    new = deepcopy(old)
    new["stickers"][0].update(**target, shouldNoEdge=None, graphicRatio=canvas.scale, width=timer[2], height=timer[3])
    text = new["stickers"][0]["items"][0]
    text.update(y=36*canvas.scale, height=54*canvas.scale, fontSize=48*canvas.scale, width=185)
    summary = {"tracks": [{"clips": [{"dashboard": {"metrics": ["timer"]}}]}]}
    args = summary, summary, 0, old, new, "timer", target
    assert dl.verified(*args, canvas=canvas)
    assert not dl.layout(new, canvas)["timer"]["template_width"]
    for field in ("y", "height", "fontSize", "text"):
        prior = text[field]
        text[field] = 4
        assert not dl.verified(*args, canvas=canvas)
        text[field] = prior


def test_portrait_distinguishes_top_edge_buttons_and_measures_narrow_altitude():
    image = Image.new("L", (490, 180))
    box = (356, 86, 388, 125)
    draw = ImageDraw.Draw(image)
    draw.rectangle(box, outline=255)
    assert dl.measured(image, (356, 86, 422, 126)) == (356, 86, 388, 126)
    for x in (356, 388):
        draw.ellipse((x-7, 79, x+7, 93), fill=255)
    assert not dl.selected(image, box, True, 8)
    assert not dl.close_icon(image, box, 8)
    for side in (-1, 1):
        draw.line((352, 86+side*2, 360, 86+side*2), fill=125)
        draw.line((385, 86+side*3, 391, 86-side*3), fill=65)
    assert dl.selected(image, box, True, 8)
    assert dl.close_icon(image, box, 8)
    assert not dl.close_icon(image, (324, 86, 356, 125), 8)
    draw.line((352, 84, 360, 84), fill=255)
    assert not dl.selected(image, box, True, 8)


def test_portrait_uses_tall_bounds_and_rejects_stale_scale():
    canvas = dl.CANVASES[9, 16]
    view = (349, 0, 275, 488)
    items = dl.layout({"stickers": [timer_template()]}, canvas)
    dl.validate("move", 1, "timer", 300, 1500, "revision", False)
    target, _ = dl.plan(items, view, "move", "timer", 300, 1500, canvas)
    assert abs(target["y"]-1500) < 2
    for x, y in ((800, 100), (100, 1800)):
        with pytest.raises(ValueError):
            dl.plan(items, view, "move", "timer", x, y, canvas)
    with pytest.raises(gui.StudioError):
        dl.layout(sample(), dl.CANVASES[1, 1])
    with pytest.raises(gui.StudioError):
        dl.layout({"stickers": [dict(timer_template(), graphicRatio=0)]}, canvas)


def test_portrait_close_uses_visible_right_edge_after_rounding():
    image = Image.new("L", (520, 200))
    projected = (356, 22, 427, 51)
    visible = (356, 22, 426, 51)
    draw = ImageDraw.Draw(image)
    draw.rectangle(visible, outline=255)
    draw.ellipse((419, 15, 433, 29), fill=255)
    for side in (-1, 1):
        draw.line((423, 22+side*3, 429, 22-side*3), fill=65)
    assert dl.measured(image, projected) == visible
    assert dl.close_icon(image, visible, 8)
    assert not dl.close_icon(image, (356, 22, 430, 51), 8)


def instrument(metric):
    align, x, y, w, h = {
        "power": (0, .5, .7, 315, 156),
        "torque": (2, .516, .516, 258, 156),
        "altimeter": (0, .35, .35, 240, 483),
    }[metric]
    units = {"power": ["W"], "torque": ["N.M"], "altimeter": ["M", "FT"]}
    return dict(type=metric, x=0, y=0, xRatio=x, yRatio=y, xAlignment=align, yAlignment=0,
                width=w, height=h, unitOption=0, units=units[metric], items=[dict(x=0, width=220)])


@pytest.mark.parametrize("metric,x,y,width,left,right,unit", [
    ("altimeter", 378, 672, 240, 445, 505, "M"),
    ("power", 540, 1344, 108.1875, 487, 513, "W"),
    ("torque", 264.72, 990.72, 139.6875, 416, 451, "N.M"),
])
def test_first_drag_of_a_fractionally_positioned_gauge(metric, x, y, width, left, right, unit):
    canvas = dl.CANVASES[9, 16]
    view = (349, 0, 275, 488)
    old = {"stickers": [instrument(metric)]}
    items = dl.layout(old, canvas)
    entry = items[metric]
    assert entry["x"] == pytest.approx(x) and entry["y"] == pytest.approx(y)
    assert entry["template_width"] and entry["unit"] == unit
    box = dl.rect(entry, view, canvas)
    assert box[0] == left
    start = dl.start_point(entry, box, metric)
    assert left+11 <= start[0] <= right-11
    target, end = dl.plan(items, view, "move", metric, x+134, y-201, canvas)
    assert end == (start[0]+34, start[1]-51)
    assert target == pytest.approx({"x": x+34*1080/275, "y": y-51*1920/488})
    new = deepcopy(old)
    new["stickers"][0].update(**target, width=width, graphicRatio=1, shouldNoEdge=None)
    summary = {"tracks": [{"clips": [{"dashboard": {"metrics": [metric]}}]}]}
    assert dl.verified(summary, summary, 0, old, new, metric, target, canvas=canvas)
    saved = dl.layout(new, canvas)[metric]
    assert not saved["template_width"] and saved["x"] == target["x"]
    assert dl.plan({metric: saved}, view, "move", metric, x, y, canvas)[0] == pytest.approx(dict(x=x, y=y))


@pytest.mark.parametrize("metric", ["altimeter", "power", "torque"])
@pytest.mark.parametrize("change", [dict(xRatio=.8), dict(yRatio=.8), dict(x=1), dict(width=30), dict(yAlignment=2)])
def test_refuse_unknown_instrument_templates(metric, change):
    with pytest.raises(gui.StudioError):
        dl.layout({"stickers": [dict(instrument(metric), **change)]}, dl.CANVASES[9, 16])


def test_small_cross_has_a_dark_center_and_four_distinct_diagonals():
    image = Image.new("L", (135, 120))
    draw = ImageDraw.Draw(image)
    box = (45, 50, 72, 92)
    draw.ellipse((64, 42, 80, 58), fill=255)
    draw.point((72, 50), fill=80)
    for dx, dy in ((-2, -2), (-2, 2), (2, -2), (2, 2)):
        assert not dl.close_icon(image, box, 8)
        draw.point((72+dx, 50+dy), fill=132)
    assert dl.close_icon(image, box, 8)
    draw.point((72, 50), fill=255)
    assert not dl.close_icon(image, box, 8)


@pytest.mark.parametrize("metric,box,right", [
    ("altimeter", (380, 137, 466, 311), 465),
    ("power", (438, 273, 552, 330), 477),
    ("torque", (436, 201, 530, 258), 486),
])
def test_square_gauges_keep_their_own_anchor_and_use_live_width(metric, box, right):
    canvas = dl.CANVASES[1, 1]
    item = dl.layout({"stickers": [instrument(metric)]}, canvas)[metric]
    assert dl.rect(item, (243, 0, 488, 488), canvas) == box
    image = Image.new("L", (974, 488))
    measured = (box[0], box[1], right, box[3])
    ImageDraw.Draw(image).rectangle(measured, outline=255)
    assert dl.measured(image, box) == measured
    assert dl.selected(image, measured)
    assert box[0]+17 <= dl.start_point(item, box, metric)[0] <= right-17
