"""Launch the Hand Mouse Controller desktop app."""

from hand_mouse.dpi import enable_dpi_awareness

enable_dpi_awareness()

from hand_mouse.gui import main

if __name__ == "__main__":
    raise SystemExit(main())
