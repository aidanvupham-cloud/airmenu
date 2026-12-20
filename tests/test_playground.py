from hand_mouse.playground import HoloPlayground


def test_cards_can_be_grabbed_and_dragged():
    hud = HoloPlayground()
    card = hud.cards[0]
    assert hud.begin_drag(card.x + 10, card.y + 10)
    hud.drag_to(card.x + 80, card.y + 40, (0, 0, 800, 600))
    assert hud.cards[0].x > 36
    hud.end_drag()
    assert hud.dragging_id is None


def test_monitor_tiles_and_buttons_are_hit_testable():
    hud = HoloPlayground()
    desktop_monitors = [
        type("M", (), {"index": 1, "label": "MON 1"})(),
        type("M", (), {"index": 2, "label": "MON 2"})(),
    ]
    hud.layout_tiles(desktop_monitors, active_index=2)
    tile = hud.tile_at(hud.tiles[1].x + 4, hud.tiles[1].y + 4)
    assert tile is not None and tile.index == 2
    button = hud.button_at(hud.buttons[0].x, hud.buttons[0].y)
    assert button is not None and button.button_id == "takeover"


def test_pinch_accuracy_scores_hits_and_misses():
    hud = HoloPlayground()
    hud.accuracy_active = True
    hud.accuracy_target = (100.0, 100.0)
    hud.register_accuracy_shot(102.0, 98.0)
    hud.register_accuracy_shot(180.0, 180.0)
    assert hud.accuracy_hits == 1
    assert hud.accuracy_shots == 2
