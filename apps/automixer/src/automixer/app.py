"""
Main graphical user interface (TUI) for Automixer using Textual.

This application allows users to configure tracks, routing, dynamics processing,
and run analyses or full mix renders interactively from the terminal.
"""

import contextlib
import json
import os
import sys
import threading
from typing import ClassVar

import sounddevice as sd
import soundfile as sf
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    Checkbox,
    Footer,
    Header,
    Input,
    Label,
    ListItem,
    ListView,
    Log,
    ProgressBar,
    SelectionList,
    TabbedContent,
    TabPane,
)
from textual.widgets.selection_list import Selection

from automixer.analyzer import SpotAnalyzer
from automixer.cli_mix import (
    Mixer,
    load_plugin_state,
    parse_plugin_params,
    parse_track_params,
)
from automixer.keys import KEYS_BINDINGS, KeysHelp
from automixer.roles import ROLE_BINDINGS, TrackRoleActions
from speechmix import chain, earshot, editor

#: Liitännäisen oma tila (dxReviven malli) jakson kansiossa, jotta seuraava
#: ajo samasta jaksosta saa saman mallin. Sama muoto kelpaa
#: komentorivin `--plugin-state`ille.
PLUGIN_STATE_FILE = "automixer-plugin.json"


def plugins_for(list_id: str, plugins: list[str]) -> list[str]:
    """Earshot korjaa puhetta; musiikin se veisi vikana."""
    return [p for p in plugins if p != earshot.SPEC or "speech" in list_id]


class LogScreen(ModalScreen):
    """
    A modal screen for displaying the system log.
    """

    def compose(self) -> ComposeResult:
        """
        Composes the log screen layout.

        Returns:
            ComposeResult: The yielded widgets.
        """
        yield Vertical(
            Label("SYSTEM LOG (Press F12 or Esc to close)", id="log_header"),
            Log(id="debug_log"),
            id="log_container",
        )

    def on_mount(self):
        """
        Called when the screen is mounted.
        """

    def action_close(self):
        """
        Closes the modal log screen.
        """
        self.app.pop_screen()

    BINDINGS: ClassVar[list] = [
        ("f12", "app.pop_screen", "Close Log"),
        ("escape", "app.pop_screen", "Close Log"),
    ]


class AutomixerApp(TrackRoleActions, KeysHelp, App):
    """
    The main Automixer Textual application.

    Attributes:
        work_dir (str): The working directory to scan for audio files.
        config (dict): The mixing configuration state.
        log_messages (list[str]): An internal buffer of log messages.
    """

    CSS = """
    #main_container { padding: 1; }
    .field { margin: 1 0; }
    #log { height: 1fr; min-height: 5; border: solid gray; background: $surface; }
    #log_container { padding: 2; background: $surface; border: thick $primary; height: 80%; width: 80%; }
    #log_header { text-style: bold; margin-bottom: 1; }
    #debug_log { height: 1fr; }
    #mix_btn, #preview_btn { margin: 1 0; width: 100%; }
    #mix_progress { margin-bottom: 1; }
    #current_op_label { text-style: bold; color: $accent; margin: 1 0; }
    #track_selection_list { height: 10; border: solid $accent; }
    .chain_box { border: round $primary; padding: 1; margin: 1; height: auto; background: $surface; }
    .chain_header { color: $accent; text-style: bold; margin-bottom: 1; }
    .dsp_row { height: 3; align: left middle; }
    .dsp_label { width: 15; }
    .dsp_input { width: 10; }
    #spot_list, #preview_list { height: 8; border: solid $secondary; }
    #render_inputs { height: auto; }
    #render_inputs > Vertical { width: 50%; }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        # Ensimmäisenä: 80 sarakkeen päätteessä alarivi loppuu kesken
        # («space Play»), ja ? on se merkintä joka johtaa kaikkiin muihin.
        *KEYS_BINDINGS,
        *ROLE_BINDINGS,
        Binding("q", "quit", "Quit"),
        Binding("ctrl+s", "save", "Save Config"),
        Binding("r", "refresh", "Refresh Files"),
        Binding("f12", "toggle_log", "System Log"),
        Binding("space", "toggle_playback", "Play/Stop Preview"),
    ]

    def __init__(self, work_dir="."):
        """
        Initializes the AutomixerApp.

        Args:
            work_dir (str, optional): The directory containing audio assets. Defaults to ".".
        """
        super().__init__()
        self.work_dir = os.path.abspath(work_dir)
        self.log_messages = []
        self.config = {
            "project": os.path.basename(self.work_dir),
            "target_lufs": -16.0,
            "output_path": os.path.join(self.work_dir, "final_mix.wav"),
            "tracks": [],
            "ad_spot": 0.0,
            "ad_duration": 30.0,
            "buses": {
                "speech": {
                    "hp_enabled": True,
                    "peak_enabled": True,
                    "lev_enabled": True,
                    "multiband_enabled": False,
                    "plugin_paths": [],
                },
                "music": {
                    "carve_enabled": True,
                    "carve_strength": 0.5,
                    "duck_enabled": True,
                    "duck_threshold": -30,
                    "plugin_paths": [],
                },
            },
        }
        self.spots = []
        self.audio_files = []
        self.system_plugins = []
        self.selected_speech_plugins = set()
        self.selected_music_plugins = set()
        self.plugin_state = ""
        saved = os.path.join(self.work_dir, PLUGIN_STATE_FILE)
        if os.path.exists(saved):
            self.plugin_state = load_plugin_state(saved)
        self.preview_buffer = None
        self.playback_active = False

    def log_system(self, msg):
        """
        Logs a system message to internal buffers and UI widgets.

        Args:
            msg (str): The message to log.
        """
        self.log_messages.append(msg)
        # Kirjoitus ruudulle on kohteliaisuus, ei ehto: widgetiä ei
        # välttämättä ole vielä olemassa, eikä sen puute saa pudottaa
        # viestiä `log_messages`-listalta johon se jo meni.
        with contextlib.suppress(Exception):
            self.query_one("#log", Log).write_line(msg)
        for screen in self.app.screen_stack:
            if isinstance(screen, LogScreen):
                with contextlib.suppress(Exception):
                    screen.query_one("#debug_log", Log).write_line(msg)

    def action_toggle_log(self):
        """
        Toggles the modal system log screen.
        """
        ls = LogScreen()
        self.push_screen(ls)

        def populate():
            log_widget = ls.query_one("#debug_log", Log)
            for msg in self.log_messages:
                log_widget.write_line(msg)

        self.call_after_refresh(populate)

    def scan_system_plugins(self):
        """Asennetut liitännäiset kirjaston listalta.

        Oma hakemistokävely oli toisinto `chain.plugins`ista, ja se erosi
        siitä kahdella tavalla jotka näkyvät käyttäjälle: se listasi vain
        macOS:n hakemistot, ja sama liitännäinen näkyi kahdesti kun se on
        asennettu sekä VST3:na että AU:na. Kirjaston lista karsii kaksoset
        — VST3 voittaa — ja tuntee myös Linuxin ja Windowsin polut.
        """
        self.system_plugins = [found["path"] for found in chain.plugins()]

    def compose(self) -> ComposeResult:
        """
        Composes the main application UI layout across multiple tabs.

        Returns:
            ComposeResult: The yielded widgets.
        """
        yield Header(show_clock=True)
        with TabbedContent():
            with TabPane("1. Assets"):
                yield Vertical(
                    Label(f"Scanning: {self.work_dir}"),
                    SelectionList(id="track_selection_list"),
                    Horizontal(
                        Button("🎤 Speech", variant="primary", id="mark_speech_btn"),
                        Button("🎵 Music", variant="warning", id="mark_music_btn"),
                        classes="field",
                    ),
                    Label("Selected:"),
                    ListView(id="track_roles_list"),
                )
            with TabPane("2. Dynamics"):
                with Horizontal():
                    with Vertical(classes="chain_box"):
                        yield Label("SPEECH BUS", classes="chain_header")
                        with Horizontal(classes="dsp_row"):
                            yield Checkbox(
                                "De-Smacker", value=True, id="speech_desmack_enable"
                            )
                            yield Input(
                                value="0.5",
                                id="speech_desmack_sensitivity",
                                classes="dsp_input",
                            )
                        yield Checkbox(
                            "High-Pass (80Hz)", value=True, id="speech_hp_enable"
                        )
                        yield Checkbox(
                            "Multiband Mode", value=False, id="speech_multiband_enable"
                        )
                        yield Checkbox(
                            "Peak Tamer", value=True, id="speech_peak_enable"
                        )
                        yield Checkbox("Leveler", value=True, id="speech_lev_enable")
                    with Vertical(classes="chain_box"):
                        yield Label("MUSIC BUS", classes="chain_header")
                        with Horizontal(classes="dsp_row"):
                            yield Checkbox(
                                "Spectral Carve", value=True, id="music_carve_enable"
                            )
                            yield Input(
                                value="0.5",
                                id="music_carve_strength",
                                classes="dsp_input",
                            )
                        with Horizontal(classes="dsp_row"):
                            yield Checkbox(
                                "Auto-Ducking", value=True, id="music_duck_enable"
                            )
                            yield Input(
                                value="-30", id="music_duck_thresh", classes="dsp_input"
                            )
                yield Vertical(
                    Button("🔍 Scan for Ad Break", variant="primary", id="analyze_btn"),
                    ListView(id="spot_list"),
                )
            with TabPane("3. Plugins"):
                yield Vertical(
                    Input(placeholder="🔍 Search plugins...", id="plugin_search"),
                    Label("Add to SPEECH tracks:"),
                    SelectionList(id="speech_plugin_list"),
                    Checkbox(
                        "Run once on all voices together (speech bus), not on every track",
                        id="speech_plugins_on_bus",
                    ),
                    Label("Add to MUSIC bus:"),
                    SelectionList(id="music_plugin_list"),
                    Label("Parameters (Optional):"),
                    Input(
                        placeholder="e.g. WavesNS1: threshold=0.5",
                        id="plugin_params_input",
                    ),
                    Label("Per-track parameters (win over the above):"),
                    Input(
                        placeholder="e.g. panu/dxrevive:mix=50; kari/dxrevive:mix=25",
                        id="track_params_input",
                    ),
                    Horizontal(
                        Button("Open plugin window (model)…", id="plugin_editor_btn"),
                        Label(self._state_text(), id="plugin_state_label"),
                        classes="field",
                    ),
                    Button("Refresh Scan", id="refresh_plugins_btn"),
                )
            with TabPane("4. Preview"):
                yield Vertical(
                    Label("Render 30s segments to verify mix:"),
                    ListView(
                        ListItem(Label("Segment at 0 minutes"), id="prev_0"),
                        ListItem(Label("Segment at 10 minutes"), id="prev_600"),
                        ListItem(Label("Segment at 20 minutes"), id="prev_1200"),
                        ListItem(Label("Segment at 30 minutes"), id="prev_1800"),
                        ListItem(Label("Segment at 40 minutes"), id="prev_2400"),
                        ListItem(Label("Segment at 50 minutes"), id="prev_3000"),
                        id="preview_list",
                    ),
                    Button(
                        "🚀 RENDER SELECTED PREVIEW",
                        variant="primary",
                        id="render_preview_btn",
                    ),
                    Label("Ready", id="preview_status_label"),
                    Button("⏹ STOP PLAYBACK", variant="error", id="stop_playback_btn"),
                )
            with TabPane("5. Render"):
                yield Vertical(
                    Button("🚀 RENDER FINAL MIX", variant="success", id="mix_btn"),
                    Label("Ready", id="current_op_label"),
                    ProgressBar(total=100, show_eta=True, id="mix_progress"),
                    Horizontal(
                        Vertical(
                            Label("LUFS:"), Input(value="-16.0", id="target_lufs")
                        ),
                        Vertical(
                            Label("Output:"),
                            Input(value=self.config["output_path"], id="output_path"),
                        ),
                        id="render_inputs",
                    ),
                    Log(id="log"),
                )
        yield Footer()

    def on_mount(self):
        """
        Called when the app is mounted. Triggers initial file and plugin scans.
        """
        self.action_refresh()
        self.action_refresh_plugins()

    def action_refresh(self):
        """
        Refreshes the list of available audio files in the working directory.
        """
        extensions = (".wav", ".mp3", ".flac", ".m4a", ".ogg")
        self.audio_files = sorted(
            [
                os.path.join(self.work_dir, f)
                for f in os.listdir(self.work_dir)
                if f.lower().endswith(extensions)
            ]
        )
        sl = self.query_one("#track_selection_list", SelectionList)
        sl.clear_options()
        for f in self.audio_files:
            sl.add_option(Selection(os.path.basename(f), f))

    def action_refresh_plugins(self, filter_text=""):
        """
        Refreshes the plugin lists, optionally applying a filter.

        Args:
            filter_text (str, optional): Text to filter plugin names by. Defaults to "".
        """
        self.scan_system_plugins()
        filter_text = filter_text.lower()
        for id in ["#speech_plugin_list", "#music_plugin_list"]:
            sl = self.query_one(id, SelectionList)
            sl.clear_options()
            global_set = (
                self.selected_speech_plugins
                if "speech" in id
                else self.selected_music_plugins
            )
            for p in plugins_for(id.removeprefix("#"), self.system_plugins):
                name = os.path.basename(p)
                if filter_text in name.lower():
                    sl.add_option(Selection(name, p, p in global_set))

    def on_input_changed(self, event: Input.Changed):
        """
        Handles input change events, such as filtering the plugin list.
        """
        if event.input.id == "plugin_search":
            self.action_refresh_plugins(event.value)

    def on_selection_list_selected_changed(self, event: SelectionList.SelectedChanged):
        """
        Handles selection list changes to update internal plugin tracking sets.
        """
        if event.selection_list.id in ("speech_plugin_list", "music_plugin_list"):
            global_set = (
                self.selected_speech_plugins
                if "speech" in event.selection_list.id
                else self.selected_music_plugins
            )
            visible = {opt.value for opt in event.selection_list._options}
            global_set -= visible - set(event.selection_list.selected)
            global_set |= set(event.selection_list.selected)

    def on_button_pressed(self, event: Button.Pressed):
        """
        Handles global button press events.
        """
        if event.button.id in ("mark_speech_btn", "mark_music_btn"):
            if event.button.id == "mark_speech_btn":
                self.action_mark_speech()
            else:
                self.action_mark_music()
        elif event.button.id == "analyze_btn":
            self.run_analysis()
        elif event.button.id == "mix_btn":
            self.run_mix()
        elif event.button.id == "render_preview_btn":
            self.run_preview()
        elif event.button.id == "stop_playback_btn":
            self.action_stop_playback()
        elif event.button.id == "plugin_editor_btn":
            self.open_plugin_window()
        elif event.button.id == "refresh_plugins_btn":
            self.query_one("#plugin_search", Input).value = ""
            self.action_refresh_plugins()

    def _state_text(self) -> str:
        return (f"model state saved ({len(self.plugin_state)} chars)"
                if self.plugin_state else "plug-in default model")

    def open_plugin_window(self):
        """Liitännäisen oma ikkuna, josta dxReviven malli valitaan.

        Ikkuna on lapsiprosessissa (`speechmix.editor`): se estää kunnes
        ikkuna suljetaan ja vaatii pääsäikeen, jota TUI ei voi luovuttaa.
        Tila tallennetaan jakson kansioon.
        """
        plugins = sorted(self.selected_speech_plugins)
        if not plugins:
            self.notify("Select a speech plug-in first", severity="error")
            return

        def task():
            try:
                result = editor.open_editor(plugins[0], None, self.plugin_state or None)
            except Exception as exc:
                self.call_from_thread(self.log_system, f"❌ Plug-in window: {exc}")
                return
            if not result.state:
                return
            self.plugin_state = result.state
            with open(os.path.join(self.work_dir, PLUGIN_STATE_FILE), "w",
                      encoding="utf-8") as handle:
                json.dump({"plugin": plugins[0], "state": result.state}, handle)
            self.call_from_thread(
                lambda: self.query_one("#plugin_state_label", Label).update(
                    self._state_text()))

        threading.Thread(target=task, daemon=True).start()

    def update_track_roles_display(self):
        """
        Updates the UI list displaying configured track roles.
        """
        rl = self.query_one("#track_roles_list", ListView)
        rl.clear()
        for t in self.config["tracks"]:
            rl.append(
                ListItem(
                    Label(
                        f"{'🎤' if t['type'] == 'speech' else '🎵'} {t['type'].upper()}: {t['path']}"
                    )
                )
            )

    def action_toggle_playback(self):
        """
        Toggles preview audio playback on and off.
        """
        if self.playback_active:
            self.action_stop_playback()
        else:
            self.start_playback()

    def action_stop_playback(self):
        """
        Stops preview audio playback.
        """
        sd.stop()
        self.playback_active = False
        self.query_one("#preview_status_label", Label).update("Playback Stopped")

    def start_playback(self):
        """
        Starts preview audio playback if a buffer is loaded.
        """
        if self.preview_buffer is not None:
            sd.play(self.preview_buffer, 48000)
            self.playback_active = True
            self.query_one("#preview_status_label", Label).update(
                "Playing (Space to Stop)"
            )

    def run_preview(self):
        """
        Renders a short segment of the mix based on UI selection and starts playback.
        """
        pl = self.query_one("#preview_list", ListView)
        if pl.index is None:
            self.notify("Select a segment first!", severity="error")
            return
        start_sec = [0, 600, 1200, 1800, 2400, 3000][pl.index]
        self.sync_config_from_ui()
        status = self.query_one("#preview_status_label", Label)
        status.update(f"Rendering 30s @ {start_sec}s...")

        def task():
            try:
                buf = Mixer(self.config).run(
                    preview_start=float(start_sec), preview_duration=30.0
                )
                self.preview_buffer = buf
                self.call_from_thread(self.start_playback)
            except Exception as e:
                self.log_system(f"Preview Error: {e}")

        threading.Thread(target=task).start()

    def run_analysis(self):
        """
        Runs the SpotAnalyzer on the first speech track to detect ad breaks.
        """
        speech = [t for t in self.config["tracks"] if t["type"] == "speech"]
        if not speech:
            self.notify("No speech tracks!", severity="error")
            return
        path = speech[0]["path"]
        self.log_system(f"Analyzing {path}...")

        def task():
            try:
                data, sr = sf.read(path)
                if len(data.shape) > 1:
                    data = data.mean(axis=1)
                self.spots = SpotAnalyzer(sr=sr).find_spots(data)
                self.call_from_thread(self.update_spots)
            except Exception as e:
                self.log_system(f"Error: {e}")

        threading.Thread(target=task).start()

    def update_spots(self):
        """
        Updates the UI list with detected ad spot timestamps.
        """
        lv = self.query_one("#spot_list", ListView)
        lv.clear()
        for s in self.spots:
            lv.append(ListItem(Label(f"Pause at {s // 60:.0f}:{s % 60:05.2f}")))

    def sync_config_from_ui(self):
        """
        Synchronizes the internal configuration dictionary with the current UI state.
        """
        s_bus = self.config["buses"]["speech"]
        s_bus["desmack_enabled"] = self.query_one(
            "#speech_desmack_enable", Checkbox
        ).value
        s_bus["desmack_sensitivity"] = float(
            self.query_one("#speech_desmack_sensitivity", Input).value
        )
        s_bus["hp_enabled"] = self.query_one("#speech_hp_enable", Checkbox).value
        s_bus["multiband_enabled"] = self.query_one(
            "#speech_multiband_enable", Checkbox
        ).value
        s_bus["peak_enabled"] = self.query_one("#speech_peak_enable", Checkbox).value
        s_bus["lev_enabled"] = self.query_one("#speech_lev_enable", Checkbox).value
        s_bus["plugin_paths"] = list(self.selected_speech_plugins)
        s_bus["plugins_on_bus"] = self.query_one("#speech_plugins_on_bus", Checkbox).value
        m_bus = self.config["buses"]["music"]
        m_bus["carve_enabled"] = self.query_one("#music_carve_enable", Checkbox).value
        m_bus["carve_strength"] = float(
            self.query_one("#music_carve_strength", Input).value
        )
        m_bus["duck_enabled"] = self.query_one("#music_duck_enable", Checkbox).value
        m_bus["duck_threshold"] = float(
            self.query_one("#music_duck_thresh", Input).value
        )
        m_bus["plugin_paths"] = list(self.selected_music_plugins)
        parsed_params = parse_plugin_params(
            self.query_one("#plugin_params_input", Input).value
        )
        self.config["track_params"] = parse_track_params(
            self.query_one("#track_params_input", Input).value
        )

        def build_proc_list(paths):
            procs = []
            for p in paths:
                p_n = os.path.basename(p).lower()
                params = {}
                for key, val in parsed_params.items():
                    if key in p_n:
                        params = val
                        break
                procs.append({"type": "plugin", "path": p, "params": params})
            return procs

        s_bus["processors"] = build_proc_list(s_bus["plugin_paths"])
        if self.plugin_state:
            for p_cfg in s_bus["processors"]:
                p_cfg["state"] = self.plugin_state
        m_bus["processors"] = build_proc_list(m_bus["plugin_paths"])
        self.config["target_lufs"] = float(self.query_one("#target_lufs", Input).value)
        self.config["output_path"] = self.query_one("#output_path", Input).value
        sl = self.query_one("#spot_list", ListView)
        if sl.index is not None and sl.index < len(self.spots):
            self.config["ad_spot"] = self.spots[sl.index]

    def run_mix(self):
        """
        Executes the full mix render process in a background thread.
        """
        if not self.config["tracks"]:
            self.notify("Add tracks!", severity="error")
            return
        self.sync_config_from_ui()
        progress = self.query_one("#mix_progress", ProgressBar)
        op_label = self.query_one("#current_op_label", Label)
        progress.progress = 0

        def cb(v, m):
            def up():
                progress.progress = v
                op_label.update(m)
                self.log_system(f"[{v}%] {m}")

            self.call_from_thread(up)

        def task():
            try:
                Mixer(self.config).run(progress_callback=cb)
                self.call_from_thread(lambda: op_label.update("✅ Done!"))
                self.call_from_thread(lambda: self.notify("Mix Ready!"))
            except Exception as e:
                self.log_system(f"❌ Error: {e}")

        threading.Thread(target=task).start()


def main():
    """
    Main entry point to start the Automixer TUI application.
    """
    app = AutomixerApp(work_dir=sys.argv[1] if len(sys.argv) > 1 else ".")
    app.run()


if __name__ == "__main__":
    main()
