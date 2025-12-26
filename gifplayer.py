#!/usr/bin/env python3
"""
Terminal GIF Player
-------------------
Steuerung:
  q - Beenden
  n - Nächstes GIF
  p - Vorheriges GIF
  r - Random-Modus ein/aus (alle 10 Sekunden neues GIF)
  a - GIF hinzufügen (Pfad eingeben)
  h - Hilfe anzeigen
  m - Render-Modus wechseln
"""

import gc
import os
import sys
import time
import random
import select
import termios
import tty
import shutil
import base64
import io
from pathlib import Path

try:
    from PIL import Image, ImageSequence
except ImportError:
    print("Pillow wird benötigt. Installiere mit: pip install Pillow")
    sys.exit(1)


# Farben (ähnlich Terminal Radio)
class Colors:
    RESET = "\033[0m"
    OUTER_BORDER = "\033[38;2;199;84;80m"
    HEADER_BG = "\033[48;2;100;149;186m"
    HEADER_FG = "\033[38;2;40;42;46m"
    INNER_BG = "\033[48;2;40;42;46m"
    INNER_BG_RGB = (40, 42, 46)
    INNER_BORDER = "\033[38;2;70;75;80m"
    STATUS_FG = "\033[38;2;100;149;186m"
    PLAYING = "\033[38;2;120;190;120m"
    DIM = "\033[38;2;100;100;100m"
    RANDOM_ON = "\033[38;2;120;190;120m"
    RANDOM_OFF = "\033[38;2;100;100;100m"


class RenderMode:
    ITERM2 = "iterm2"
    HALFBLOCK = "halfblock"
    BLOCK = "block"


class TerminalGIFPlayer:
    PLAYER_WIDTH = 70
    PLAYER_HEIGHT = 28
    GIF_WIDTH = 64
    GIF_HEIGHT = 20

    def __init__(self, gif_directory: str):
        self.gif_directory = Path(gif_directory)
        self.gifs = self._scan_gifs()
        self.current_index = 0
        self.running = True
        self.random_mode = False
        self.last_random_switch = time.time()
        self.random_interval = 10
        self.show_help = False
        self.status_message = ""
        self.status_time = 0
        self.old_settings = termios.tcgetattr(sys.stdin)

        # Render-Modus Detection
        self.available_modes = self._detect_render_modes()
        self.render_mode = self.available_modes[0]
        self.mode_index = 0

        # Frame Cache
        self._frame_cache = {}
        self._current_gif_path = None

    def _detect_render_modes(self) -> list:
        """Erkennt verfügbare Render-Modi."""
        modes = []

        term_program = os.environ.get('TERM_PROGRAM', '')
        iterm_session = os.environ.get('ITERM_SESSION_ID', '')

        # iTerm2 erkennen
        if term_program == 'iTerm.app' or iterm_session:
            modes.append(RenderMode.ITERM2)

        # Half-Block funktioniert überall
        modes.append(RenderMode.HALFBLOCK)

        # Standard Block als Fallback
        modes.append(RenderMode.BLOCK)

        return modes

    def _clear_cache(self):
        """Bereinigt den Frame-Cache um Speicher freizugeben."""
        self._frame_cache.clear()
        gc.collect()

    def _cycle_render_mode(self):
        """Wechselt zum nächsten Render-Modus."""
        self.mode_index = (self.mode_index + 1) % len(self.available_modes)
        self.render_mode = self.available_modes[self.mode_index]
        mode_names = {
            RenderMode.ITERM2: "iTerm2 Images",
            RenderMode.HALFBLOCK: "Half-Block (2x)",
            RenderMode.BLOCK: "Block (Standard)"
        }
        self.status_message = f"Modus: {mode_names[self.render_mode]}"
        self.status_time = time.time()

    def _scan_gifs(self) -> list:
        gifs = list(self.gif_directory.glob("*.gif"))
        gifs.sort()
        return gifs

    def _get_terminal_size(self) -> tuple:
        return shutil.get_terminal_size()

    def _clear_screen(self):
        print("\033[2J\033[H", end="")

    def _hide_cursor(self):
        print("\033[?25l", end="")

    def _show_cursor(self):
        print("\033[?25h", end="")

    def _move_cursor(self, x: int, y: int):
        print(f"\033[{y};{x}H", end="")

    def _get_start_position(self) -> tuple:
        term_width, term_height = self._get_terminal_size()
        start_x = max(1, (term_width - self.PLAYER_WIDTH) // 2)
        start_y = max(1, (term_height - self.PLAYER_HEIGHT) // 2)
        return start_x, start_y

    def _draw_box(self, x: int, y: int, width: int, height: int, color: str):
        tl, tr, bl, br = "╭", "╮", "╰", "╯"
        h, v = "─", "│"

        self._move_cursor(x, y)
        print(f"{color}{tl}{h * (width - 2)}{tr}{Colors.RESET}", end="")

        for i in range(1, height - 1):
            self._move_cursor(x, y + i)
            print(f"{color}{v}{Colors.RESET}", end="")
            self._move_cursor(x + width - 1, y + i)
            print(f"{color}{v}{Colors.RESET}", end="")

        self._move_cursor(x, y + height - 1)
        print(f"{color}{bl}{h * (width - 2)}{br}{Colors.RESET}", end="")

    def _draw_frame(self, start_x: int, start_y: int):
        W = self.PLAYER_WIDTH
        H = self.PLAYER_HEIGHT

        self._draw_box(start_x, start_y, W, H, Colors.OUTER_BORDER)

        self._move_cursor(start_x + 1, start_y + 1)
        print(f"{Colors.HEADER_BG}{Colors.HEADER_FG}{' ' * (W - 2)}{Colors.RESET}", end="")

        title = "TERMINAL GIF"
        title_x = start_x + (W - len(title)) // 2
        self._move_cursor(title_x, start_y + 1)
        print(f"{Colors.HEADER_BG}{Colors.HEADER_FG}{title}{Colors.RESET}", end="")

        for i in range(2, H - 4):
            self._move_cursor(start_x + 1, start_y + i)
            print(f"{Colors.INNER_BG}{' ' * (W - 2)}{Colors.RESET}", end="")

        gif_box_x = start_x + 3
        gif_box_y = start_y + 3
        gif_box_w = W - 6
        gif_box_h = self.GIF_HEIGHT + 2
        self._draw_box(gif_box_x, gif_box_y, gif_box_w, gif_box_h, Colors.INNER_BORDER)

        for i in range(1, gif_box_h - 1):
            self._move_cursor(gif_box_x + 1, gif_box_y + i)
            print(f"{Colors.INNER_BG}{' ' * (gif_box_w - 2)}{Colors.RESET}", end="")

    def _draw_status(self, start_x: int, start_y: int):
        W = self.PLAYER_WIDTH
        H = self.PLAYER_HEIGHT

        if self.gifs:
            gif_name = self.gifs[self.current_index].name
            if len(gif_name) > 35:
                gif_name = gif_name[:32] + "..."
        else:
            gif_name = "Keine GIFs"

        info_y = start_y + H - 4
        self._move_cursor(start_x + 1, info_y)
        print(f"{Colors.INNER_BG}{' ' * (W - 2)}{Colors.RESET}", end="")

        self._move_cursor(start_x + 4, info_y)
        print(f"{Colors.INNER_BG}{Colors.STATUS_FG}▶ {self.current_index + 1}. {gif_name}{Colors.RESET}", end="")

        random_x = start_x + W - 14
        if self.random_mode:
            self._move_cursor(random_x, info_y)
            print(f"{Colors.INNER_BG}{Colors.RANDOM_ON}[R] RANDOM{Colors.RESET}", end="")
        else:
            self._move_cursor(random_x, info_y)
            print(f"{Colors.INNER_BG}{Colors.RANDOM_OFF}[r] random{Colors.RESET}", end="")

        counter_y = start_y + H - 3
        self._move_cursor(start_x + 1, counter_y)
        print(f"{Colors.INNER_BG}{' ' * (W - 2)}{Colors.RESET}", end="")

        # Render-Modus anzeigen
        mode_short = {"iterm2": "IMG", "halfblock": "HLF", "block": "BLK"}
        counter_text = f"{self.current_index + 1}/{len(self.gifs)} [{mode_short[self.render_mode]}]"
        self._move_cursor(start_x + 4, counter_y)
        print(f"{Colors.INNER_BG}{Colors.DIM}{counter_text}{Colors.RESET}", end="")

        if self.status_message and time.time() - self.status_time < 3:
            self._move_cursor(start_x + 25, counter_y)
            print(f"{Colors.INNER_BG}{Colors.PLAYING}{self.status_message}{Colors.RESET}", end="")

        controls_y = start_y + H - 2
        self._move_cursor(start_x + 1, controls_y)
        print(f"{Colors.INNER_BG}{' ' * (W - 2)}{Colors.RESET}", end="")

        controls = "q exit │ n/p next/prev │ r random │ m mode │ h help"
        controls_x = start_x + (W - len(controls)) // 2
        self._move_cursor(controls_x, controls_y)
        print(f"{Colors.INNER_BG}{Colors.DIM}{controls}{Colors.RESET}", end="")

    # ==================== iTERM2 INLINE IMAGES ====================

    def _render_iterm2(self, frame: Image.Image, start_x: int, start_y: int):
        """Rendert Frame mit iTerm2 Inline Images Protocol."""
        if frame.mode != 'RGBA':
            frame = frame.convert('RGBA')

        orig_w, orig_h = frame.size

        # Zielgröße in Pixeln (großzügig für gute Qualität)
        max_w = self.GIF_WIDTH * 10
        max_h = self.GIF_HEIGHT * 20

        # Skaliere unter Beibehaltung des Seitenverhältnisses
        ratio = min(max_w / orig_w, max_h / orig_h)
        new_w = int(orig_w * ratio)
        new_h = int(orig_h * ratio)

        frame = frame.resize((new_w, new_h), Image.Resampling.LANCZOS)

        # Konvertiere zu PNG
        buffer = io.BytesIO()
        frame.save(buffer, format='PNG', optimize=True)
        image_data = base64.standard_b64encode(buffer.getvalue()).decode('ascii')

        # Cursor positionieren
        gif_area_x = start_x + 4
        gif_area_y = start_y + 4
        self._move_cursor(gif_area_x, gif_area_y)

        # iTerm2 Inline Images Protocol
        osc = f"\033]1337;File=inline=1;width={self.GIF_WIDTH};height={self.GIF_HEIGHT};preserveAspectRatio=1:{image_data}\a"
        sys.stdout.write(osc)

    # ==================== HALF-BLOCK RENDERING ====================

    def _render_halfblock(self, frame: Image.Image) -> tuple:
        """Rendert Frame mit Half-Block Characters (▀▄) für 2x vertikale Auflösung."""
        if frame.mode != 'RGB':
            frame = frame.convert('RGB')

        orig_w, orig_h = frame.size

        # Zielgröße: Jedes Zeichen = 1 Pixel breit, 2 Pixel hoch
        max_pixel_width = self.GIF_WIDTH
        max_pixel_height = self.GIF_HEIGHT * 2  # 2x Auflösung vertikal

        # Seitenverhältnis (Terminal-Zeichen ~2:1)
        aspect = orig_w / orig_h
        effective_aspect = aspect * 0.5

        if max_pixel_width / max_pixel_height > effective_aspect:
            new_h = max_pixel_height
            new_w = int(new_h * effective_aspect)
        else:
            new_w = max_pixel_width
            new_h = int(new_w / effective_aspect)

        # Höhe muss gerade sein für Half-Block
        new_h = max(2, new_h - (new_h % 2))
        new_w = max(1, new_w)

        frame = frame.resize((new_w, new_h), Image.Resampling.LANCZOS)

        lines = []
        for y in range(0, new_h, 2):
            line = ""
            for x in range(new_w):
                # Oberes Pixel
                r1, g1, b1 = frame.getpixel((x, y))
                # Unteres Pixel
                if y + 1 < new_h:
                    r2, g2, b2 = frame.getpixel((x, y + 1))
                else:
                    r2, g2, b2 = Colors.INNER_BG_RGB

                # ▀ = obere Hälfte (Vordergrundfarbe), untere Hälfte (Hintergrundfarbe)
                line += f"\033[38;2;{r1};{g1};{b1}m\033[48;2;{r2};{g2};{b2}m▀{Colors.RESET}"

            lines.append(line)

        return lines, new_w, len(lines)

    # ==================== STANDARD BLOCK RENDERING ====================

    def _render_block(self, frame: Image.Image) -> tuple:
        """Standard Block-Rendering (2 Zeichen pro Pixel)."""
        if frame.mode != 'RGB':
            frame = frame.convert('RGB')

        orig_w, orig_h = frame.size

        max_pixel_width = self.GIF_WIDTH // 2
        max_pixel_height = self.GIF_HEIGHT

        aspect = orig_w / orig_h
        effective_aspect = aspect * 0.5

        if max_pixel_width / max_pixel_height > effective_aspect:
            new_h = max_pixel_height
            new_w = int(new_h * effective_aspect)
        else:
            new_w = max_pixel_width
            new_h = int(new_w / effective_aspect)

        new_w = max(1, new_w)
        new_h = max(1, new_h)

        frame = frame.resize((new_w, new_h), Image.Resampling.LANCZOS)

        lines = []
        for y in range(new_h):
            line = ""
            for x in range(new_w):
                r, g, b = frame.getpixel((x, y))
                line += f"\033[48;2;{r};{g};{b}m  {Colors.RESET}"
            lines.append(line)

        return lines, new_w * 2, new_h

    def _draw_gif_frame(self, lines: list, line_width: int, line_height: int, start_x: int, start_y: int):
        """Zeichnet einen GIF-Frame in den GIF-Bereich."""
        gif_area_x = start_x + 4
        gif_area_y = start_y + 4
        gif_area_w = self.GIF_WIDTH
        gif_area_h = self.GIF_HEIGHT

        pad_x = (gif_area_w - line_width) // 2
        pad_y = (gif_area_h - line_height) // 2

        # Leere Zeilen oben
        for i in range(pad_y):
            self._move_cursor(gif_area_x, gif_area_y + i)
            print(f"{Colors.INNER_BG}{' ' * gif_area_w}{Colors.RESET}", end="")

        # GIF-Zeilen
        for i, line in enumerate(lines):
            self._move_cursor(gif_area_x, gif_area_y + pad_y + i)
            if pad_x > 0:
                print(f"{Colors.INNER_BG}{' ' * pad_x}{Colors.RESET}", end="")
            print(line, end="")
            right_pad = gif_area_w - line_width - pad_x
            if right_pad > 0:
                print(f"{Colors.INNER_BG}{' ' * right_pad}{Colors.RESET}", end="")

        # Leere Zeilen unten
        for i in range(pad_y + line_height, gif_area_h):
            self._move_cursor(gif_area_x, gif_area_y + i)
            print(f"{Colors.INNER_BG}{' ' * gif_area_w}{Colors.RESET}", end="")

    def _draw_help(self, start_x: int, start_y: int):
        gif_area_x = start_x + 4
        gif_area_y = start_y + 4
        gif_area_w = self.GIF_WIDTH
        gif_area_h = self.GIF_HEIGHT

        help_text = [
            "┌──────────────────────────────────┐",
            "│      Terminal GIF Player         │",
            "├──────────────────────────────────┤",
            "│  q - Beenden                     │",
            "│  n - Nächstes GIF                │",
            "│  p - Vorheriges GIF              │",
            "│  r - Random-Modus ein/aus        │",
            "│  m - Render-Modus wechseln       │",
            "│  a - GIF hinzufügen              │",
            "│  h - Hilfe schließen             │",
            "└──────────────────────────────────┘",
        ]

        help_start_y = gif_area_y + (gif_area_h - len(help_text)) // 2
        help_start_x = gif_area_x + (gif_area_w - 36) // 2

        for i in range(gif_area_h):
            self._move_cursor(gif_area_x, gif_area_y + i)
            print(f"{Colors.INNER_BG}{' ' * gif_area_w}{Colors.RESET}", end="")

        for i, line in enumerate(help_text):
            self._move_cursor(help_start_x, help_start_y + i)
            print(f"{Colors.INNER_BG}{Colors.STATUS_FG}{line}{Colors.RESET}", end="")

    def _get_key(self) -> str:
        if select.select([sys.stdin], [], [], 0)[0]:
            return sys.stdin.read(1)
        return ""

    def _add_gif(self, start_x: int, start_y: int):
        self._show_cursor()
        prompt_y = start_y + self.PLAYER_HEIGHT - 3
        self._move_cursor(start_x + 4, prompt_y)
        print(f"{Colors.INNER_BG}{Colors.STATUS_FG}Pfad: {Colors.RESET}", end="")
        sys.stdout.flush()

        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_settings)

        try:
            path = input().strip()
            if path:
                source = Path(path).expanduser()
                if source.exists() and source.suffix.lower() == '.gif':
                    dest = self.gif_directory / source.name
                    shutil.copy2(source, dest)
                    self.gifs = self._scan_gifs()
                    self.status_message = f"Hinzugefügt: {source.name}"
                else:
                    self.status_message = "Fehler: Keine GIF-Datei"
                self.status_time = time.time()
        except Exception as e:
            self.status_message = f"Fehler: {e}"
            self.status_time = time.time()
        finally:
            tty.setraw(sys.stdin.fileno())
            self._hide_cursor()

    def _play_gif(self, gif_path: Path):
        # Cache bereinigen wenn GIF gewechselt wurde
        if self._current_gif_path != gif_path:
            self._clear_cache()
            self._current_gif_path = gif_path

        try:
            img = Image.open(gif_path)
        except Exception as e:
            self.status_message = f"Fehler: {e}"
            self.status_time = time.time()
            return

        start_x, start_y = self._get_start_position()

        # Extrahiere alle Frames (als PIL Images)
        raw_frames = []
        durations = []
        try:
            for frame in ImageSequence.Iterator(img):
                raw_frames.append(frame.copy())
                durations.append(frame.info.get('duration', 100) / 1000.0)
        except Exception:
            raw_frames = [img.copy()]
            durations = [0.1]

        # Pre-render Frames für aktuelle Modus (mit Cache)
        current_mode = self.render_mode

        def render_frames_for_mode(mode):
            frames = []
            for raw_frame in raw_frames:
                if mode == RenderMode.HALFBLOCK:
                    frames.append(self._render_halfblock(raw_frame))
                elif mode == RenderMode.BLOCK:
                    frames.append(self._render_block(raw_frame))
                else:
                    frames.append(raw_frame)  # iTerm2 rendert live
            return frames

        if current_mode not in self._frame_cache:
            self._frame_cache[current_mode] = render_frames_for_mode(current_mode)

        frame_index = 0
        last_start_pos = (start_x, start_y)

        while self.running and not self.show_help:
            key = self._get_key()
            if key:
                if key == 'q':
                    self.running = False
                    break
                elif key == 'n':
                    self.current_index = (self.current_index + 1) % len(self.gifs)
                    return
                elif key == 'p':
                    self.current_index = (self.current_index - 1) % len(self.gifs)
                    return
                elif key == 'r':
                    self.random_mode = not self.random_mode
                    self.last_random_switch = time.time()
                    self.status_message = "Random " + ("AN" if self.random_mode else "AUS")
                    self.status_time = time.time()
                elif key == 'm':
                    self._cycle_render_mode()
                    if self.render_mode not in self._frame_cache:
                        self._frame_cache[self.render_mode] = render_frames_for_mode(self.render_mode)
                    current_mode = self.render_mode
                    self._clear_screen()
                    self._draw_frame(start_x, start_y)
                elif key == 'a':
                    self._add_gif(start_x, start_y)
                    self._clear_screen()
                    self._draw_frame(start_x, start_y)
                elif key == 'h':
                    self.show_help = True
                    return

            if self.random_mode and time.time() - self.last_random_switch >= self.random_interval:
                self.current_index = random.randint(0, len(self.gifs) - 1)
                self.last_random_switch = time.time()
                return

            new_start_x, new_start_y = self._get_start_position()
            if (new_start_x, new_start_y) != last_start_pos:
                start_x, start_y = new_start_x, new_start_y
                last_start_pos = (start_x, start_y)
                self._clear_screen()
                self._draw_frame(start_x, start_y)

            # Render Frame
            if self.render_mode == RenderMode.ITERM2:
                self._render_iterm2(raw_frames[frame_index], start_x, start_y)
            else:
                lines, w, h = self._frame_cache[self.render_mode][frame_index]
                self._draw_gif_frame(lines, w, h, start_x, start_y)

            self._draw_status(start_x, start_y)
            sys.stdout.flush()

            time.sleep(durations[frame_index])
            frame_index = (frame_index + 1) % len(raw_frames)

    def run(self):
        if not self.gifs:
            print("Keine GIF-Dateien gefunden!")
            return

        # Zeige erkannte Modi
        mode_names = {
            RenderMode.ITERM2: "iTerm2 Images",
            RenderMode.HALFBLOCK: "Half-Block (2x)",
            RenderMode.BLOCK: "Block"
        }
        print(f"Erkannte Modi: {', '.join(mode_names[m] for m in self.available_modes)}")
        print(f"Aktiver Modus: {mode_names[self.render_mode]}")
        print("Starte in 1 Sekunde... (Drücke 'm' zum Wechseln)")
        time.sleep(1)

        try:
            tty.setraw(sys.stdin.fileno())
            self._hide_cursor()
            self._clear_screen()

            start_x, start_y = self._get_start_position()
            self._draw_frame(start_x, start_y)

            while self.running:
                start_x, start_y = self._get_start_position()

                if self.show_help:
                    self._draw_help(start_x, start_y)
                    self._draw_status(start_x, start_y)
                    sys.stdout.flush()

                    while self.show_help and self.running:
                        key = self._get_key()
                        if key == 'h' or key == '\x1b':
                            self.show_help = False
                            self._clear_screen()
                            self._draw_frame(start_x, start_y)
                        elif key == 'q':
                            self.running = False
                        time.sleep(0.05)
                else:
                    self._play_gif(self.gifs[self.current_index])

        finally:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_settings)
            self._show_cursor()
            self._clear_screen()
            print("Auf Wiedersehen!")


def main():
    gif_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))

    if not os.path.isdir(gif_dir):
        print(f"Verzeichnis nicht gefunden: {gif_dir}")
        sys.exit(1)

    player = TerminalGIFPlayer(gif_dir)
    player.run()


if __name__ == "__main__":
    main()
