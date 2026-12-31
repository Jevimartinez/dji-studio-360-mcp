"""Verify the native color picker and target Studio’s rendered player surface."""
import time

from . import gui, studio_ui as ui


def dropper(image, point):
    x, y = point
    crop = image.crop((x-12, y-12, x+13, y+13)).convert("RGB")
    pixels = zip(*(c.tobytes() for c in crop.split()))
    red = sum(r > 165 and g < 100 and b < 120 for r, g, b in pixels)
    white = sum(crop.convert("L").histogram()[175:])
    if 38 <= red <= 86 and white < 8:
        return True
    if 32 <= white <= 86 and red < 8:
        return False
    raise gui.StudioError("Cannot verify the Studio eyedropper icon")


def point(render, overlay, x, y):
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise ValueError("Use normalized player coordinates")
    l, t, r, b = render
    if not (overlay[0] <= l < r <= overlay[2] and overlay[1] <= t < b <= overlay[3]):
        raise gui.StudioError("Fit the entire picture in the Studio player")
    return l+round((r-l-1)*x), t+round((b-t-1)*y)


def pick(st, guard, picker, x, y, *, hover=.15):
    overlay = st.by_id("playerOverlay")
    hwnd = overlay.NativeWindowHandle
    render = st.player()[0]
    target = point(render, st.rel(overlay), x, y)

    def check():
        guard()
        if (st.by_id("playerOverlay").NativeWindowHandle != hwnd or not hwnd
                or overlay.ProcessId != st.root().ProcessId or not gui._user32.IsWindowVisible(hwnd)
                or st.player()[0] != render or point(render, st.rel(overlay), x, y) != target):
            raise gui.StudioError(ui.STALE)

    check()
    if dropper(st.shot(), picker):
        raise gui.StudioError("Exit the active eyedropper before sampling")
    # The first click after a drag may only return focus to the inspector.
    # Retry only the white, inactive icon. Never repeat the sample on the picture.
    for _ in range(2):
        st._send(st.hwnd, *picker, hover=hover)
        time.sleep(.55)
        check()
        if dropper(st.shot(), picker):
            st._send(hwnd, *target, hover=.4)
            return
    raise gui.StudioError("Studio did not activate its eyedropper")
