from unittest.mock import Mock

import pytest
from PIL import Image

from dji360 import gui, shortcut_binding as binding, shortcuts as sk


@pytest.mark.parametrize("changes", [
    {"page": "menu"}, {"slot": "left_0"}, {"slot": "right_7"}, {"profile": "premiere_pro"},
    {"profile": "final_cut_pro"}, {"key": "Ctrl+S"}, {"key": "Enter"}, {"key": "F12"},
    {"key": "j"}, {"key": "SPACE"}, {"key": " "}, {"confirm": True}, {"revision": "a"*64},
    {"confirm": 1, "revision": "a"*64}, {"confirm": True, "revision": "z"*64},
])
def test_bad_request_never_opens_dialog(changes):
    params = dict(page="player", slot="left_1", profile="custom_2", key="J", confirm=False, revision=None)
    with pytest.raises(ValueError):
        binding.validate(**{**params, **changes})


@pytest.mark.parametrize("key", list(binding.KEYS)+["clear"])
def test_keys(key):
    binding.validate("edit", "right_10", "custom_1", key, True, "1"*64)


def test_release_on_interrupted_keypress(monkeypatch):
    user = Mock()
    user.MapVirtualKeyW.return_value = 22
    monkeypatch.setattr(gui, "_user32", user)
    monkeypatch.setattr(binding, "time", Mock())
    binding.time.sleep.side_effect = RuntimeError
    with pytest.raises(RuntimeError):
        binding.send_key(765, "J")
    code = (22 << 16) | 1
    assert [c.args for c in user.PostMessageW.call_args_list] == [
        (765, 256, 74, code), (765, 257, 74, code | 0xC0000000)]


def blank(page="player"):
    card = Image.new("RGB", (600, sk.HEIGHTS[sk.PAGES.index(page)]), (47, 48, 50))
    card.putpixel((391, card.height-38), binding.DIM)
    return card


def focus(card, slot):
    x, y, r, b = dict(sk.slots("player"))[slot]
    for pt in [(x, y+12), (r-1, y+12), (x+42, y), (x+42, b-1)]:
        card.putpixel(pt, binding.RED)
    card.putpixel((x+106, y+12), (98,)*3)


def test_field_state_and_cell_fingerprints_are_independent():
    card = blank()
    before = binding.cells(card, "player")
    focus(card, "left_1")
    assert binding.focused(card, "player") == ["left_1"]
    focus(card, "right_6")
    assert binding.focused(card, "player") == ["left_1", "right_6"]
    assert binding.cells(card, "player") == before
    card.putpixel((555, 276), (208,)*3)
    after = binding.cells(card, "player")
    assert [k for k in after if after[k] != before[k]] == ["right_6"]


def test_footer_rejects_mismatched_labels_and_button_state():
    st = Mock()
    card = blank()
    cancel = ("Cancelar", (502, 334, 553, 346))
    save = ("Guardar", (400, 336, 447, 347))
    st.ocr.return_value = [cancel]
    assert not binding.footer(st, card)
    card.putpixel((391, 342), binding.RED)
    with pytest.raises(gui.StudioError):
        binding.footer(st, card)
    st.ocr.return_value = [cancel, save]
    assert binding.footer(st, card)
    st.ocr.return_value = [(cancel[0], save[1]), (save[0], cancel[1])]
    with pytest.raises(gui.StudioError):
        binding.footer(st, card)


@pytest.fixture
def dialog(monkeypatch):
    st = Mock()
    state = (10, 12, 14, (1,), (), ((0, 0, 1000, 800),))
    player = Mock(scale=1, state=state)
    player.running.return_value = False
    monkeypatch.setattr(sk, "Player", Mock(return_value=player))
    monkeypatch.setattr(sk, "saved", lambda: "custom_2")
    monkeypatch.setattr(binding, "time", Mock())
    monkeypatch.setattr(binding.preferences, "check_idle", Mock())
    monkeypatch.setattr(binding.draft, "load", lambda pid: (None, {}))
    monkeypatch.setattr(binding.draft, "summarize", lambda doc: {})
    monkeypatch.setattr(binding.ui, "identity", lambda st: state)
    monkeypatch.setattr(binding.ui, "editor", Mock())
    monkeypatch.setattr(binding.ui, "open_settings", Mock())
    st.maps = {p: dict.fromkeys(binding.sm.ALL) for p in binding.sm.PROFILES}
    st.maps["custom_2"]["Pause"] = "Space"
    monkeypatch.setattr(binding.sm, "read", lambda: {p: dict(m) for p, m in st.maps.items()})
    monkeypatch.setattr(sk, "rows", lambda st, page, card: [
        dict(slot=slot, label_ocr="Play", assigned=sk.assigned(sk.key_image(card, box)))
        for slot, box in sk.slots(page)])
    monkeypatch.setattr(binding, "footer", lambda st, card: card.getpixel((391, 342)) == binding.RED)
    monkeypatch.setattr(binding, "current_card", lambda *args: st.card)
    monkeypatch.setattr(sk, "visit", lambda st, s, tab, profile: ((0, 0), st.card.copy() if tab == "player"
                                                               else st.other[tab]))
    st.other = {p: blank(p) for p in ("edit", "basic")}
    st.card = blank()
    st.card.putpixel((245, 116), (255,)*3)
    st.original = st.card.copy()
    st.saves = 0
    st.reject = False
    st.extra = False

    def click(hwnd, x, y, hover):
        assert hwnd == 14
        if (x, y) == (242, 116):
            focus(st.card, "left_1")
        elif (x, y) == (424, 342):
            st.saves += 1
            if not st.reject:
                st.maps["custom_2"]["Pause"] = binding.proposed(st.staged)
                st.original = blank()
                st.original.paste(st.card.crop((176, 106, 268, 126)), (176, 106))
            st.card = st.original.copy()
        elif (x, y) == (528, 342):
            st.card = st.original.copy()
        elif (x, y) == (280, 116):
            stage(None, "clear")
        else:
            pytest.fail("Unknown click")

    def stage(hwnd, key):
        assert binding.focused(st.card, "player") == ["left_1"]
        st.staged = key
        st.card = blank()
        if key != "clear":
            st.card.putpixel((258, 116), (255,)*3)
        if st.extra:
            st.other["edit"].putpixel((555, 116), (225,)*3)
        st.card.putpixel((391, 342), binding.RED)

    def discard(st, state, origin, card, kind):
        assert kind == "discard"
        if st.extra:
            st.other["edit"] = blank("edit")

    st._send.side_effect = click
    monkeypatch.setattr(binding, "send_key", stage)
    monkeypatch.setattr(binding, "prompt", discard)
    return st


def attempt(st, key="J", token=None):
    return binding.change(st, 1, "player", "left_1", "custom_2", key, token is not None, token)


@pytest.mark.parametrize("key", ["J", "clear"])
def test_preview_is_discarded_and_confirm_reopens_all_tabs(dialog, key):
    result, images = attempt(dialog, key)
    assert result["status"] == "preview" and dialog.saves == 0
    assert len(images) == 2 and images[0].tobytes() == dialog.card.tobytes()
    confirmed, (old, saved) = attempt(dialog, key, result["expected_revision"])
    assert confirmed["status"] == "verified" and dialog.saves == 1
    assert binding.cells(saved, "player") == binding.cells(images[1], "player")
    assert binding.cells(saved, "player") != binding.cells(old, "player")


@pytest.mark.parametrize("scenario", ["revision", "other_tab", "key", "collateral", "save_rejected"])
def test_stale_or_unverifiable_change(dialog, scenario):
    result, _ = attempt(dialog)
    token = result["expected_revision"]
    if scenario == "other_tab":
        dialog.other["basic"].putpixel((555, 116), (223,)*3)
    dialog.extra = scenario == "collateral"
    dialog.reject = scenario == "save_rejected"
    with pytest.raises(gui.StudioError):
        attempt(dialog, "B" if scenario == "key" else "J", "1"*64 if scenario == "revision" else token)
    assert dialog.saves == int(dialog.reject)
    assert dialog.original.tobytes() == dialog.card.tobytes()


@pytest.mark.parametrize("kind", ["conflict", "discard"])
@pytest.mark.parametrize("invalid", [None, "title", "labels", "geometry", "owner"])
def test_prompt_only_cancels_conflicts_or_discards_own_preview(monkeypatch, kind, invalid):
    st = Mock()
    state = (10, 12, 14, (1,), (), ((0, 0, 1000, 800),))
    current = (*state[:-1], state[-1]+((200, 210, 800, 590),))
    monkeypatch.setattr(binding.ui, "identity", Mock(side_effect=[current, state if invalid == "owner" else current]))
    monkeypatch.setattr(binding, "time", Mock())
    x, y = 448, 444
    left = x-44, y-14, x+44, y+14
    right = x+60, y-14, x+148, y+14
    items = [(dict(role="Button", enabled=True, box=r), None) for r in [left, right]]
    if invalid == "geometry":
        items[1][0]["box"] = (x+51, y-14, x+148, y+14)
    monkeypatch.setattr(binding.ui, "controls", lambda st: items)
    im = Image.new("RGB", (1000, 800))
    im.putpixel((x+65, y), binding.RED)
    st.shot.return_value = im
    title = ["Cambiosnoguardados"] if kind == "discard" else ["Conflictodeatajosde", "teclado"]
    labels = [("Cancelar", left), ("Cancelar" if kind == "discard" else "Sobrescribir", right)]
    st.ocr.side_effect = [[(t, left) for t in (["Other"] if invalid == "title" else title)],
                          labels[:1] if invalid == "labels" else labels]
    if invalid:
        with pytest.raises(gui.StudioError):
            binding.prompt(st, state, (200, 210), blank(), kind)
        st._send.assert_not_called()
    else:
        binding.prompt(st, state, (200, 210), blank(), kind)
        st._send.assert_called_once_with(14, x if kind == "conflict" else x+104, y, hover=.15)


def test_subpixel_rounding_does_not_change_revision():
    card = blank()
    card.putpixel((244, 115), (145, 183, 187))
    card.putpixel((555, 116), (188, 110, 57))
    original = binding.cells(card, "player")
    card.putpixel((244, 115), (145, 183, 188))
    card.putpixel((555, 116), (189, 110, 57))
    assert binding.cells(card, "player") == original
    card.putpixel((244, 115), (47, 48, 50))
    assert binding.cells(card, "player") != original


@pytest.mark.parametrize("page", sk.PAGES)
def test_probe_visits_all_fields_without_keypresses(page, monkeypatch):
    st = Mock()
    state = Mock()
    card = blank(page)
    slots = list(dict(sk.slots(page)))
    original = binding.cells(card, page)
    monkeypatch.setattr(sk, "rows", lambda *args: [dict(slot=name) for name in slots])
    monkeypatch.setattr(sk, "saved", lambda: "custom_2")
    monkeypatch.setattr(binding, "footer", lambda *args: False)
    monkeypatch.setattr(binding, "current_card", lambda *args: card)
    monkeypatch.setattr(binding, "send_key", Mock(side_effect=AssertionError))
    probe = Mock(side_effect=[None]+[card]*(len(slots)-1))
    monkeypatch.setattr(binding, "select", probe)
    result = binding.check_fields(st, state, page, "custom_2", (0, 0), card)
    assert [r["editable"] for r in result] == [False]+[True]*(len(slots)-1)
    assert [call.args for call in probe.call_args_list] == [
        (st, state, page, "custom_2", slot, (0, 0), original) for slot in slots]
    st._send.assert_not_called()


@pytest.mark.parametrize("saved,profile", [("premiere_pro", None), (None, None), ("custom_1", "custom_2")])
def test_probe_cannot_switch_profile(monkeypatch, saved, profile):
    monkeypatch.setattr(sk, "saved", lambda: saved)
    with pytest.raises(ValueError):
        sk.show(None, 1, "player", profile, saved, binding.check_fields)


def test_lost_focus_is_never_treated_as_a_locked_slot(monkeypatch):
    st = Mock()
    state = (10, 12, 14)
    card = blank()
    monkeypatch.setattr(binding, "time", Mock())
    monkeypatch.setattr(binding.ui, "identity", Mock(return_value=state))
    monkeypatch.setattr(binding, "current_card", lambda *args: card)
    monkeypatch.setattr(binding, "footer", lambda *args: False)
    with pytest.raises(gui.StudioError, match="exclusive focus"):
        binding.select(st, state, "player", "custom_1", "left_1", (0, 0), binding.cells(card, "player"))


@pytest.mark.parametrize("message,active,locked", [
    ("Nosepuedeeditarelatajo", "left_1", True),
    ("Nosepuedeeditarelatajo", None, True),
    ("Nosepuedeeditarelatajo", "right_1", False),
    ("Other", "left_1", False),
])
def test_only_locked_toast_may_retain_previous_field(monkeypatch, message, active, locked):
    st = Mock()
    state = (10, 12, 14)
    prior = blank()
    focus(prior, "left_1")
    after = blank()
    if active:
        focus(after, active)
    st.shot.return_value = Image.new("RGB", (1000, 800))
    st.ocr.return_value = [(message, (420, 395, 580, 405))]
    monkeypatch.setattr(binding, "time", Mock())
    monkeypatch.setattr(binding.ui, "identity", Mock(side_effect=[state, None, state]))
    monkeypatch.setattr(binding, "current_card", Mock(side_effect=[prior, after]))
    monkeypatch.setattr(binding, "footer", lambda *args: False)
    args = (st, state, "player", "custom_2", "left_2", (0, 0), binding.cells(prior, "player"))
    if locked:
        assert binding.select(*args) is None
    else:
        with pytest.raises(gui.StudioError, match="exclusive focus"):
            binding.select(*args)
    st._send.assert_called_once_with(14, 242, 148, hover=.15)


@pytest.mark.parametrize("profile", ["custom_2", "custom_1", "final_cut_pro", "premiere_pro"])
def test_changes_outside_visible_rows_invalidate_preview(profile, dialog):
    token = attempt(dialog)[0]["expected_revision"]
    dialog.maps[profile]["Cut"] = "Ctrl+X"
    with pytest.raises(gui.StudioError, match="preview changed"):
        attempt(dialog, token=token)
    assert dialog.saves == 0


def test_reject_saved_value_when_pixels_match_but_key_does_not(dialog):
    token = attempt(dialog)[0]["expected_revision"]
    original = dialog._send.side_effect

    def wrong_value(hwnd, x, y, hover):
        original(hwnd, x, y, hover)
        if x == 424:
            dialog.maps["custom_2"]["Pause"] = "Ctrl+J"

    dialog._send.side_effect = wrong_value
    with pytest.raises(gui.StudioError, match="saved keyboard profiles"):
        attempt(dialog, token=token)
    assert dialog.saves == 1
