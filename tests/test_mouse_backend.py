import sys

from hand_mouse.mouse_backend import NullMouseBackend, create_mouse_backend


def test_null_backend_records_clicks_and_never_sticks():
    mouse = NullMouseBackend(width=1280, height=720)
    assert mouse.screen_size() == (1280, 720)
    mouse.move(10, 20)
    mouse.button_down("left")
    assert "left" in mouse.buttons_down
    mouse.release_all()
    assert mouse.buttons_down == set()
    mouse.click("right")
    assert ("click", "right") in mouse.history
    assert mouse.buttons_down == set()


def test_linux_and_demo_use_null_backend():
    backend = create_mouse_backend(demo=True)
    assert isinstance(backend, NullMouseBackend)
    if sys.platform != "win32":
        backend = create_mouse_backend(demo=False)
        assert isinstance(backend, NullMouseBackend)


def test_os_mouse_live_moves_immediately_when_armed():
    mouse = NullMouseBackend()
    mouse.set_armed(False)
    mouse.move(40, 50)
    assert ("move", 40, 50) not in mouse.history
    mouse.set_armed(True)
    mouse.move(40, 50)
    mouse.move(80, 90)
    assert mouse.history[-2:] == [("move", 40, 50), ("move", 80, 90)]
