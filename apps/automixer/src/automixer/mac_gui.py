"""Native AppKit shell for single-file Automixer jobs (Apple Silicon).

Imported only by the GUI entry point, never the portable CLI.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from automixer.appearance import LOG_HEIGHT, bar_rects, resize_for_log
from automixer.desktop_controller import (
    COMMANDS,
    Controller,
    begin_termination,
    command_id,
    progress_percent,
    shortcut_text,
)

APP_NAME = 'Automixer'
BUNDLE_ID = 'com.sulopuis.automixer'


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--file-worker':
        from automixer.file_worker import main as worker_main
        sys.argv.pop(1)
        return worker_main()
    if sys.platform != 'darwin':
        raise RuntimeError('The native Automixer window requires macOS')
    if '--smoke' in sys.argv:
        import faulthandler
        faulthandler.dump_traceback_later(20)
    import AppKit as A
    import objc
    from Foundation import NSObject, NSThread

    from automixer.folder_events import MacFolderEvents

    class Delegate(NSObject):
        def applicationDidFinishLaunching_(self, _notification):
            # AppKit swallows exceptions raised here, which looks like a silent hang.
            try:
                self.launch()
            except Exception:
                import traceback
                traceback.print_exc()
                sys.stderr.flush()
                if '--smoke' in sys.argv:
                    import os
                    os._exit(3)
                raise

        @objc.python_method
        def launch(self):
            self.language = 'fi' if str(A.NSLocale.preferredLanguages()[0]).startswith('fi') else 'en'
            self.pending_paths = getattr(self, 'pending_paths', [])
            self.watcher = None
            self.tool_retries = set()
            self.currentSource = None
            self.state_dir = Path.home() / 'Library' / 'Application Support' / APP_NAME
            self.controller = Controller(self.state_dir, on_event=self.event)
            self.log_shown = False
            self.buttons = {}
            if '--smoke-dark' in sys.argv:
                # CI runners stay in light mode; force the same dark appearance the
                # system would give, to check every dynamic colour resolves.
                A.NSApp.setAppearance_(A.NSAppearance.appearanceNamed_(A.NSAppearanceNameDarkAqua))
            self.window = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                A.NSMakeRect(0, 0, 920, 620),
                A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable | A.NSWindowStyleMaskMiniaturizable,
                A.NSBackingStoreBuffered, False,
            )
            self.window.setTitle_(APP_NAME)
            self.window.setDelegate_(self)
            self.window.center()
            A.NSApp.setApplicationIconImage_(make_icon())
            root = self.window.contentView()
            # Controls live in `view`, pinned to the top; the log strip below it
            # is revealed by growing the window, so nothing moves.
            view = A.NSView.alloc().initWithFrame_(A.NSMakeRect(0, 0, 920, 620))
            view.setAutoresizingMask_(A.NSViewMinYMargin)
            root.addSubview_(view)
            self.buildLog(root)
            self.tabs = A.NSSegmentedControl.alloc().initWithFrame_(A.NSMakeRect(310, 554, 300, 30))
            self.tabs.setSegmentStyle_(A.NSSegmentStyleRounded)
            self.tabs.setSegmentCount_(2)
            self.tabs.setLabel_forSegment_(self.text('Files', 'Tiedostot'), 0)
            self.tabs.setLabel_forSegment_(self.text('Folder', 'Kansio'), 1)
            self.tabs.setSelectedSegment_(0)
            self.tabs.setTarget_(self)
            self.tabs.setAction_('tabChanged:')
            view.addSubview_(self.tabs)
            self.drop = DropView.alloc().initWithFrame_(A.NSMakeRect(46, 278, 828, 248))
            self.drop.owner = self
            self.drop.caption = self.text('Drop audio or video here', 'Pudota ääni tai video tähän')
            self.drop.registerForDraggedTypes_([A.NSPasteboardTypeFileURL])
            view.addSubview_(self.drop)
            self.level = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(A.NSMakeRect(385, 314, 150, 28), False)
            self.level.addItemsWithTitles_(['-16 LUFS', '-14 LUFS', '-18 LUFS', '-20 LUFS', '-23 LUFS'])
            self.level.setTarget_(self)
            self.level.setAction_('levelChanged:')
            view.addSubview_(self.level)
            self.name = A.NSTextField.labelWithString_('')
            self.name.setFont_(A.NSFont.systemFontOfSize_weight_(15, A.NSFontWeightSemibold))
            self.name.setTextColor_(A.NSColor.labelColor())
            self.name.setLineBreakMode_(A.NSLineBreakByTruncatingMiddle)
            self.name.setFrame_(A.NSMakeRect(90, 210, 690, 24))
            view.addSubview_(self.name)
            self.progress = A.NSProgressIndicator.alloc().initWithFrame_(A.NSMakeRect(90, 187, 690, 8))
            self.progress.setStyle_(A.NSProgressIndicatorStyleBar)
            self.progress.setUsesThreadedAnimation_(False)
            self.progress.setIndeterminate_(False)
            self.progress.setMinValue_(0)
            self.progress.setMaxValue_(100)
            view.addSubview_(self.progress)
            self.status = A.NSTextField.labelWithString_('')
            self.status.setFont_(A.NSFont.systemFontOfSize_(12))
            self.status.setTextColor_(A.NSColor.secondaryLabelColor())
            self.status.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
            self.status.setFrame_(A.NSMakeRect(90, 154, 690, 20))
            view.addSubview_(self.status)
            for ident, symbol, x, y, w in [('add', 'plus', 46, 206, 40), ('cancel', 'xmark', 808, 176, 40),
                                            ('start', 'play.fill', 760, 36, 114)]:
                button = A.NSButton.buttonWithTitle_target_action_(
                    self.title(next(c for c in COMMANDS if c.id == ident)) if ident == 'start' else '', self, 'command:')
                button.setIdentifier_(ident)
                button.setBezelStyle_(A.NSBezelStyleRounded)
                self.setSymbol(button, symbol, self.title(next(c for c in COMMANDS if c.id == ident)))
                button.setToolTip_(self.title(next(c for c in COMMANDS if c.id == ident)))
                button.setFrame_(A.NSMakeRect(x, y, w, 32))
                if ident == 'start':
                    # The one prominent action: accent-filled, Return triggers it.
                    button.setBezelColor_(A.NSColor.controlAccentColor())
                    button.setKeyEquivalent_('\r')
                    button.setImagePosition_(A.NSImageLeft)
                view.addSubview_(button)
                self.buttons[ident] = button
            self.installMenu()
            self.window.makeKeyAndOrderFront_(None)
            A.NSApp.activateIgnoringOtherApps_(True)
            self.addPaths(self.pending_paths)
            if '--smoke' not in sys.argv:
                self.performSelector_withObject_afterDelay_('showUpgrade:', None, .3)
            if '--smoke' in sys.argv:
                self.performSelector_withObject_afterDelay_('smoke:', None, 1.0)
            for arg in [] if '--smoke' in sys.argv else sys.argv[1:]:
                if not arg.startswith('-'):
                    self.addPaths([arg])

        @objc.python_method
        def text(self, en, fi):
            return fi if self.language == 'fi' else en

        @objc.python_method
        def title(self, command):
            return command.title_fi if self.language == 'fi' else command.title_en

        @objc.python_method
        def setSymbol(self, button, symbol, description):
            image = A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, description)
            if image is not None:
                button.setImage_(image)
            elif not button.title():
                button.setTitle_(description)

        @objc.python_method
        def buildLog(self, root):
            strip = A.NSView.alloc().initWithFrame_(A.NSMakeRect(0, 0, 920, LOG_HEIGHT))
            strip.setAutoresizingMask_(A.NSViewMaxYMargin)
            strip.setHidden_(True)
            self.logstrip = strip
            line = A.NSBox.alloc().initWithFrame_(A.NSMakeRect(0, LOG_HEIGHT - 1, 920, 1))
            line.setBoxType_(A.NSBoxSeparator)
            strip.addSubview_(line)
            heading = A.NSTextField.labelWithString_(self.text('Log', 'Loki'))
            heading.setFont_(A.NSFont.systemFontOfSize_weight_(13, A.NSFontWeightSemibold))
            heading.setFrame_(A.NSMakeRect(46, LOG_HEIGHT - 32, 200, 18))
            strip.addSubview_(heading)
            scroll = A.NSScrollView.alloc().initWithFrame_(A.NSMakeRect(46, 14, 828, LOG_HEIGHT - 56))
            scroll.setHasVerticalScroller_(True)
            scroll.setBorderType_(A.NSBezelBorder)
            self.logview = A.NSTextView.alloc().initWithFrame_(A.NSMakeRect(0, 0, 810, LOG_HEIGHT - 56))
            self.logview.setEditable_(False)
            self.logview.setSelectable_(True)
            self.logview.setFont_(A.NSFont.monospacedSystemFontOfSize_weight_(11, A.NSFontWeightRegular))
            self.logview.setTextColor_(A.NSColor.labelColor())
            self.logview.setBackgroundColor_(A.NSColor.textBackgroundColor())
            self.logview.setAutoresizingMask_(A.NSViewWidthSizable)
            scroll.setDocumentView_(self.logview)
            strip.addSubview_(scroll)
            for ident, symbol, x in [('copylog', 'doc.on.doc', 696), ('retry', 'arrow.clockwise', 786)]:
                command = next(c for c in COMMANDS if c.id == ident)
                button = A.NSButton.buttonWithTitle_target_action_(self.title(command), self, 'command:')
                button.setIdentifier_(ident)
                button.setBezelStyle_(A.NSBezelStyleRounded)
                button.setControlSize_(A.NSControlSizeSmall)
                button.setFont_(A.NSFont.systemFontOfSize_(11))
                self.setSymbol(button, symbol, self.title(command))
                button.setImagePosition_(A.NSImageLeft)
                button.setFrame_(A.NSMakeRect(x, LOG_HEIGHT - 36, 88, 24))
                strip.addSubview_(button)
                self.buttons[ident] = button
            root.addSubview_(strip)

        @objc.python_method
        def showLog(self, shown):
            if shown == self.log_shown:
                return
            self.log_shown = shown
            if shown:
                self.logstrip.setHidden_(False)
            f = self.window.frame()
            x, y, w, h = resize_for_log((f.origin.x, f.origin.y, f.size.width, f.size.height), shown)
            self.window.setFrame_display_animate_(A.NSMakeRect(x, y, w, h), True, '--smoke' not in sys.argv)
            if not shown:
                self.logstrip.setHidden_(True)
            if '--smoke' in sys.argv:
                print('Failure log ' + ('shown' if shown else 'hidden'), flush=True)

        @objc.python_method
        def installMenu(self):
            bar = A.NSMenu.alloc().init()
            for menu_id in ['Automixer', 'File', 'Process', 'Help']:
                top = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    {'File': self.text('File', 'Tiedosto'), 'Process': self.text('Process', 'Käsittely'),
                     'Help': self.text('Help', 'Ohje')}.get(menu_id, menu_id), None, '')
                menu = A.NSMenu.alloc().init()
                for command in COMMANDS:
                    if command.menu != menu_id:
                        continue
                    item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(self.title(command), 'command:', command.key)
                    item.setTarget_(self)
                    item.setRepresentedObject_(command.id)
                    menu.addItem_(item)
                top.setSubmenu_(menu)
                bar.addItem_(top)
            A.NSApp.setMainMenu_(bar)

        def command_(self, sender):
            ident = command_id(sender)
            if '--smoke' in sys.argv:
                print(f'Native command: {ident}', flush=True)
            if ident in {'add', 'folder'}:
                panel = A.NSOpenPanel.openPanel()
                panel.setCanChooseDirectories_(ident == 'folder')
                panel.setCanChooseFiles_(ident == 'add')
                panel.setAllowsMultipleSelection_(ident == 'add')
                if panel.runModal() == A.NSModalResponseOK:
                    self.addPaths([url.path() for url in panel.URLs()])
            elif ident == 'tools':
                self.chooseMediaTools()
            elif ident == 'start':
                try:
                    mode = 'folder' if self.tabs.selectedSegment() == 1 else 'files'
                    self.controller.start(mode=mode)
                    if mode == 'folder':
                        if self.watcher is not None:
                            self.watcher.close()
                        self.watcher = MacFolderEvents(
                            self.controller.folder, self.controller.scan,
                            on_error=lambda exc: self.event({'source': str(self.controller.folder), 'state': 'failed', 'error': str(exc)}),
                        )
                except Exception as exc:
                    self.status.setStringValue_(str(exc))
                    if '--smoke' in sys.argv:
                        print(f'Native start failed: {exc}', flush=True)
                        self.performSelector_withObject_afterDelay_('captureSmoke:', None, .5)
            elif ident == 'cancel':
                if self.watcher is not None:
                    self.watcher.close()
                    self.watcher = None
                self.controller.cancel()
            elif ident == 'reveal':
                if self.controller.outputs:
                    url = A.NSURL.fileURLWithPath_(list(self.controller.outputs.values())[-1])
                    A.NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_([url])
            elif ident == 'retry':
                self.retryFailed()
            elif ident == 'log':
                self.showLog(not self.log_shown)
                if self.log_shown:
                    self.refreshLog()
            elif ident == 'copylog':
                self.copyLog()
            elif ident == 'changes':
                self.showChanges()
            elif ident == 'shortcuts':
                alert = A.NSAlert.alloc().init()
                alert.setMessageText_(self.text('Keyboard Shortcuts', 'Pikanäppäimet'))
                alert.setInformativeText_(shortcut_text(self.language))
                alert.runModal()
            elif ident == 'quit':
                A.NSApp.terminate_(None)

        @objc.python_method
        def refreshLog(self):
            text = self.controller.log_text() or self.controller.log_text(self.currentSource)
            self.logview.setString_(text)
            self.logview.scrollRangeToVisible_((len(text), 0))

        @objc.python_method
        def copyLog(self):
            from automixer import __version__
            text = self.controller.failure_report(__version__) or self.logview.string()
            board = A.NSPasteboard.generalPasteboard()
            board.clearContents()
            board.setString_forType_(str(text), A.NSPasteboardTypeString)
            if '--smoke' in sys.argv:
                print(f'Log copied: {len(str(text))} characters', flush=True)

        @objc.python_method
        def retryFailed(self):
            mode = self.controller.retry_failed()
            if mode is None:
                return
            self.showLog(False)
            self.status.setStringValue_('')
            if mode == 'folder' and self.watcher is not None:
                self.watcher.changed()

        @objc.python_method
        def addPaths(self, paths):
            self.controller.add_paths(paths)
            if self.watcher is not None and not self.controller.watching:
                self.watcher.close()
                self.watcher = None
            if self.controller.folder and not self.controller.files:
                self.tabs.setSelectedSegment_(1)
                self.name.setStringValue_(self.controller.folder.name)
            elif self.controller.files:
                self.name.setStringValue_(self.controller.files[-1].name)

        def tabChanged_(self, sender):
            self.name.setStringValue_(self.controller.folder.name if sender.selectedSegment() == 1 and self.controller.folder else self.controller.files[-1].name if self.controller.files else '')

        def levelChanged_(self, sender):
            self.controller.target_lufs = float(sender.titleOfSelectedItem().split()[0])

        @objc.python_method
        def event(self, event):
            if '--smoke' in sys.argv:
                print('Worker event: ' + json.dumps(event), flush=True)
            self.performSelectorOnMainThread_withObject_waitUntilDone_('receiveEvent:', json.dumps(event), False)

        def receiveEvent_(self, raw):
            event = json.loads(str(raw))
            self.currentSource = event['source']
            self.name.setStringValue_(Path(event['source']).name)
            state = event['state']
            if state == 'failed' and event.get('error_kind') == 'missing_tools' and '--smoke' not in sys.argv:
                source = event['source']
                if source not in self.tool_retries:
                    self.tool_retries.add(source)
                    self.performSelector_withObject_afterDelay_('retryTools:', source, .3)
            if '--smoke' in sys.argv:
                print(json.dumps(event), flush=True)
            self.status.setStringValue_(event.get('error', '') if state == 'failed' and event.get('error_kind') != 'missing_tools' else '')
            if state == 'running':
                self.showLog(False)
                self.progress.setIndeterminate_(True)
                self.progress.startAnimation_(None)
            if state == 'progress':
                percent = progress_percent(event.get('line', ''))
                if percent is not None:
                    self.progress.stopAnimation_(None)
                    self.progress.setIndeterminate_(False)
                    self.progress.setDoubleValue_(percent)
            failed_for_log = state == 'failed' and event.get('error_kind') != 'missing_tools'
            if failed_for_log:
                # Open the log by itself on failure: Copy and Retry live there.
                self.status.setTextColor_(A.NSColor.systemRedColor())
                self.refreshLog()
                self.showLog(True)
            elif state != 'progress':
                self.status.setTextColor_(A.NSColor.secondaryLabelColor())
            if state in {'done', 'failed', 'cancelled'}:
                self.progress.stopAnimation_(None)
                # Replace the animated backing view so its old presentation layer
                # cannot keep displaying an indeterminate segment after publication.
                old = self.progress
                self.progress = A.NSProgressIndicator.alloc().initWithFrame_(old.frame())
                self.progress.setStyle_(A.NSProgressIndicatorStyleBar)
                self.progress.setIndeterminate_(False)
                self.progress.setMinValue_(0)
                self.progress.setMaxValue_(100)
                self.progress.setDoubleValue_(100 if state == 'done' else 0)
                old.superview().addSubview_(self.progress)
                old.removeFromSuperview()
                self.progress.setNeedsDisplay_(True)
                if '--smoke' in sys.argv:
                    self.performSelector_withObject_afterDelay_('captureSmoke:', None, .8)

        def retryTools_(self, source):
            # Recheck normal locations once before asking for a custom directory.
            from automixer.file_jobs import MissingTools, media_environment
            try:
                media_environment(tools_dir=self.controller.queue.media_tools_dir)
            except MissingTools:
                if not self.chooseMediaTools():
                    return
            self.controller.retry_source(str(source))
            if self.controller.watching:
                self.watcher.changed()
            else:
                self.controller.start(mode='files')

        @objc.python_method
        def chooseMediaTools(self):
            panel = A.NSOpenPanel.openPanel()
            panel.setMessage_(self.text('Choose the folder containing ffmpeg and ffprobe', 'Valitse kansio, jossa ovat ffmpeg ja ffprobe'))
            panel.setCanChooseDirectories_(True)
            panel.setCanChooseFiles_(False)
            panel.setAllowsMultipleSelection_(False)
            if panel.runModal() != A.NSModalResponseOK:
                return False
            try:
                self.controller.set_media_tools(panel.URL().path())
            except Exception as exc:
                self.status.setStringValue_(str(exc))
                return False
            return True

        def showUpgrade_(self, _unused):
            from automixer import __version__
            seen = self.state_dir / 'seen-version'
            try:
                previous = seen.read_text(encoding='utf-8')
            except FileNotFoundError:
                previous = None
            if previous is not None and previous != __version__:
                self.showChanges()
            self.state_dir.mkdir(parents=True, exist_ok=True)
            seen.write_text(__version__, encoding='utf-8')

        @objc.python_method
        def showChanges(self):
            alert = A.NSAlert.alloc().init()
            alert.setMessageText_(self.text("What's New", 'Uutta tässä versiossa'))
            alert.setInformativeText_(self.text(
                'Single-file and watched-folder audio processing. Files are referenced, not copied. Existing outputs are never replaced.',
                'Yksittäisten tiedostojen ja seuratun kansion äänen käsittely. Tiedostoihin viitataan, niitä ei kopioida. Olemassa olevia tuloksia ei korvata.',
            ))
            alert.runModal()

        def smoke_(self, _unused):
            import math
            import struct
            import wave
            self.state_dir.mkdir(parents=True, exist_ok=True)
            source = self.state_dir / 'native-smoke.wav'
            with wave.open(str(source), 'wb') as audio:
                audio.setparams((1, 2, 48000, 48000, 'NONE', 'not compressed'))
                audio.writeframes(b''.join(struct.pack('<h', int(800 * math.sin(i * 440 * 2 * math.pi / 48000))) for i in range(48000)))
            # Use the same native actions as a user, including tab and level changes.
            self.tabs.setSelectedSegment_(1)
            self.tabChanged_(self.tabs)
            self.tabs.setSelectedSegment_(0)
            self.tabChanged_(self.tabs)
            self.level.selectItemAtIndex_(0)
            self.levelChanged_(self.level)
            if '--smoke-fail' in sys.argv:
                # Not decodable audio: the real worker must fail and open the log.
                broken = self.state_dir / 'native-broken.wav'
                broken.write_bytes(b'not audio')
                self.addPaths([str(broken)])
            elif '--smoke-folder' in sys.argv:
                self.addPaths([str(self.state_dir)])
                self.tabs.setSelectedSegment_(1)
                self.tabChanged_(self.tabs)
            else:
                self.addPaths([str(source)])
            self.command_(self.buttons['start'])
            if not self.controller._submitted and not self.controller.watching:
                raise RuntimeError('Native Start did not submit the staged audio file')

        def captureSmoke_(self, _unused):
            import os
            import subprocess
            path = os.environ.get('AUTOMIXER_SMOKE_PNG', '/tmp/automixer-smoke.png')
            if '--smoke-fail' in sys.argv:
                assert self.log_shown and str(self.logview.string()).strip(), 'Failure must open a non-empty log'
                self.copyLog()
                board = A.NSPasteboard.generalPasteboard().stringForType_(A.NSPasteboardTypeString)
                assert board and 'Failed:' in str(board), 'Copy must put the failure report on the pasteboard'
            else:
                assert self.progress.doubleValue() == 100, 'Capture requires a completed job'
            self.window.displayIfNeeded()
            # Capture WindowServer pixels, including native layer-backed controls.
            # NSView bitmap caching omits those controls on modern macOS.
            subprocess.run(['/usr/sbin/screencapture', '-x', '-l',
                            str(self.window.windowNumber()), path], check=True)
            if self.watcher is not None:
                self.watcher.close()
            self.controller.close()
            A.NSApp.stop_(None)
            # stop: takes effect only after run receives its next event.
            event = A.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                A.NSEventTypeApplicationDefined, A.NSMakePoint(0, 0), 0, 0,
                self.window.windowNumber(), None, 0, 0, 0,
            )
            A.NSApp.postEvent_atStart_(event, True)

        def application_openFiles_(self, app, paths):
            if hasattr(self, 'controller'):
                self.addPaths(paths)
            else:
                self.pending_paths = list(paths)
            app.replyToOpenOrPrint_(A.NSApplicationDelegateReplySuccess)

        def applicationShouldTerminate_(self, _app):
            # Do not block AppKit while a child unwinds and sends its last event.
            begin_termination(self.finish, self.reply_terminate)
            return A.NSTerminateLater

        @objc.python_method
        def finish(self):
            if self.watcher is not None:
                self.watcher.close()
            self.controller.close()

        @objc.python_method
        def reply_terminate(self):
            # While AppKit waits on terminate-later it spins the run loop in the
            # modal-panel mode, so the reply must be allowed in every common mode.
            self.performSelectorOnMainThread_withObject_waitUntilDone_modes_(
                'finished:', None, False, [A.NSRunLoopCommonModes])

        def finished_(self, _unused):
            A.NSApp.replyToApplicationShouldTerminate_(True)

        def windowShouldClose_(self, _window):
            A.NSApp.terminate_(None)
            return False

    class DropView(A.NSView):
        highlighted = False
        caption = ''

        def isFlipped(self):
            return False

        def viewDidChangeEffectiveAppearance(self):
            # System light/dark switch: dynamic colours re-resolve on redraw.
            self.setNeedsDisplay_(True)

        def drawRect_(self, _rect):
            bounds = self.bounds()
            accent = A.NSColor.controlAccentColor()
            card = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                A.NSInsetRect(bounds, 1.5, 1.5), 16, 16)
            (accent.colorWithAlphaComponent_(.10) if self.highlighted else A.NSColor.controlBackgroundColor()).setFill()
            card.fill()
            accent.colorWithAlphaComponent_(.75 if self.highlighted else .45).setStroke()
            card.setLineWidth_(2)
            card.setLineDash_count_phase_([7, 5], 2, 0)
            card.stroke()
            # Waveform: the same bars as the app icon.
            width, height = 300, 70
            ox, oy = (bounds.size.width - width) / 2, 128
            accent.setFill()
            for x, y, w, h in bar_rects(width, height):
                A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    A.NSMakeRect(ox + x, oy + y, w, h), w / 2, w / 2).fill()
            attrs = {A.NSFontAttributeName: A.NSFont.systemFontOfSize_weight_(17, A.NSFontWeightMedium),
                     A.NSForegroundColorAttributeName: A.NSColor.labelColor()}
            text = A.NSString.stringWithString_(self.caption)
            size = text.sizeWithAttributes_(attrs)
            text.drawAtPoint_withAttributes_(A.NSMakePoint((bounds.size.width - size.width) / 2, 92), attrs)

        def draggingEntered_(self, _sender):
            self.highlighted = True
            self.setNeedsDisplay_(True)
            return A.NSDragOperationCopy

        def draggingExited_(self, _sender):
            self.highlighted = False
            self.setNeedsDisplay_(True)

        def performDragOperation_(self, sender):
            self.highlighted = False
            self.setNeedsDisplay_(True)
            urls = sender.draggingPasteboard().readObjectsForClasses_options_([A.NSURL], {A.NSPasteboardURLReadingFileURLsOnlyKey: True}) or []
            self.owner.addPaths([url.path() for url in urls])
            return bool(urls)

    def make_icon(size=512):
        """Blue rounded square with the waveform, drawn at run time."""
        def draw(rect):
            inset = size * .1
            body = A.NSInsetRect(rect, inset, inset)
            path = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(body, size * .18, size * .18)
            gradient = A.NSGradient.alloc().initWithStartingColor_endingColor_(
                A.NSColor.systemBlueColor().highlightWithLevel_(.25), A.NSColor.systemBlueColor().shadowWithLevel_(.2))
            gradient.drawInBezierPath_angle_(path, -90)
            A.NSColor.whiteColor().setFill()
            box_w, box_h = body.size.width * .64, body.size.height * .42
            ox, oy = body.origin.x + (body.size.width - box_w) / 2, body.origin.y + (body.size.height - box_h) / 2
            for x, y, w, h in bar_rects(box_w, box_h, count=13):
                A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    A.NSMakeRect(ox + x, oy + y, w, h), w / 2, w / 2).fill()
            return True
        return A.NSImage.imageWithSize_flipped_drawingHandler_(A.NSMakeSize(size, size), False, draw)

    assert NSThread.isMainThread()
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)
    delegate = Delegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
