from copy import deepcopy
from unittest.mock import Mock

import pytest

from dji360 import gui, title_color as color, titles
from tests.test_titles import fixture


@pytest.mark.parametrize("setting,values", [
    ("color", []), ("color", [0, 0, 256]), ("stroke_color", [-1, 0, 1]),
    ("color", [True, 1, 2]), ("color", [1., 1, 2]), ("color", [0, 1, 2, 3]),
    ("stroke_color", "abc"), ("stroke_color", None), ("left", [1, 2, 3]),
])
def test_bad_rgb_rejected_before_ui(setting, values):
    with pytest.raises(ValueError):
        titles.format_title(None, 1, "id", setting, rgb_values=values)


@pytest.mark.parametrize("setting", ["color", "stroke_color"])
def test_accept_only_requested_channels_at_float32_precision(setting):
    old = fixture()
    titles.title(old)["text_style"]["stroke_color"][3] = 166/255
    new = deepcopy(old)
    item = titles.title(new)
    target = (30, 66, 156)
    item["text_style"][setting][:3] = [v/255+1e-8 for v in target]
    assert color.accepted(old, new, setting, target)
    for problem in ("alpha", "other", "channel", "text"):
        changed = deepcopy(new)
        title = titles.title(changed)
        if problem == "alpha":
            title["text_style"]["stroke_color"][3] = 1
        if problem == "other":
            changed["tracks"][0]["clips"][0]["timeline"] = [0, 5]
        if problem == "channel":
            title["text_style"][setting][0] += .00001
        if problem == "text":
            title["text"] = "different"
        assert not color.accepted(old, changed, setting, target)


@pytest.mark.parametrize("case", ["ok", "hsv", "value", "offset", "readonly", "missing", "extra"])
def test_require_rgb_mode_and_exact_edit_triplet(monkeypatch, case):
    st = Mock()
    st.ocr.return_value = [("HSV" if case == "hsv" else "RGB", (0, 0, 1, 1))]
    items = []
    for j in range(3):
        x = 1730+j*54
        c = Mock(ClassName="TextField_QMLTYPE_21", IsPassword=False)
        c.GetValuePattern.return_value.IsReadOnly = case == "readonly"
        i = dict(role="Edit", enabled=True, value=str(j), box=(x, 695, x+50, 719))
        items.append((i, c))
    if case == "offset":
        items[1][0]["box"] = (1785, 695, 1835, 719)
    if case == "value":
        items[0][0]["value"] = "2"
    if case == "missing":
        items.pop()
    if case == "extra":
        items.append(items[1])
    monkeypatch.setattr(color.ui, "controls", lambda _: reversed(items))
    args = st, (1644, 511, 1900, 856), (0, 1, 2)
    if case == "ok":
        assert color.fields(*args) == items
    else:
        with pytest.raises(gui.StudioError):
            color.fields(*args)
