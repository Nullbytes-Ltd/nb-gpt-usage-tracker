# nb-gpt desktop companion · 0.2.0

This read-only companion connects to a running nb-gpt-usage-tracker v0.2.0 server. Start the server using the [project instructions](https://github.com/Nullbytes-Ltd/nb-gpt-usage-tracker#run-with-docker-compose). The companion itself does not collect ChatGPT or Codex activity.

## Windows 11 x64

Extract the entire Windows ZIP, keeping the _internal directory beside nb-gpt.exe. Run nb-gpt.exe. Find the cat icon in the system tray near the clock, including the hidden icons menu. Left-click to toggle Token Cat and right-click for the summary. To keep it visible, drag it out of the overflow area. This preview is unsigned.

## macOS · Apple silicon and Intel

Choose Apple menu → About This Mac. Download the arm64 DMG for an Apple chip or the x86_64 DMG for an Intel processor. Requires macOS 14 or newer on compatible hardware. Open the image, drag nb-gpt.app to Applications, eject the disk and launch from Applications. The app is ad-hoc signed without Apple Developer ID or notarization. macOS may block it. For a local build with Python 3.13, run `bash build-mac.command` in the desktop directory.

Use the cat in the menu bar to show, hide or pin Token Cat, refresh data, change the connection, open the dashboard or quit. There is no Dock icon. The unpinned widget can sit behind other windows. Pin it to keep it above ordinary windows. Widget graphics and icons render at the display’s pixel density.

## Connect

The default is http://127.0.0.1:8000. On connection failure a dialog opens. Enter the server address and the TRACKER_TOKEN from its .env file, then choose Connect. Use only a trusted tracker. Remote servers require HTTPS. The token stays in process memory until quit. Changing the address clears the token field. Environment overrides TRACKER_URL and TRACKER_TOKEN are optional. Never enter an OpenAI key.

Choose Connection to switch to a server-provided synthetic demo. Demo is labeled and suppresses notifications. Open dashboard opens the server root in your browser without passing your token or demo state.

## Token Cat

Drag the widget to position it. Click the diamond to pin or unpin it and the cross to hide it. Reopen from the tray or menu bar. Hover the total for exact measured usage, the bars for minute details, the costs for estimate coverage and the allowance for observation and reset times. The arrows refresh and the three dots open Connection. A token increase briefly replaces the run count.

## Reading the menu

The companion refreshes the full dashboard snapshot every five seconds and on demand. Purple indicates a connection, amber indicates budget alerts and gray indicates offline or connecting. Offline mode clears old figures. Day boundaries use UTC. A dash means unavailable. API equivalents use known estimates only. Reported charges are separate, often arriving after the day ends. Only complete input and output records contribute to token totals.

Budget alerts cover all configured agents and their own calendar periods. The menu shows up to three alerts and three current subscription snapshots. New alerts request a system notification where supported. OS notification preferences apply. Use the dashboard for the complete list. Choose Quit nb-gpt to stop polling.

## Build from the repository

Install desktop/requirements.txt with Python 3.13. Run `python desktop/companion.py` or `python -m PyInstaller desktop/companion.spec`. Use `python -m unittest discover -s desktop` for projection tests. With requirements-dev.txt also installed, run `PYTHONPATH=. python desktop/check_connection.py` on macOS or set $env:PYTHONPATH to the repository root in PowerShell first. The integration test starts a temporary local tracker.

## Distribution

Project code uses the MIT license. The desktop builds dynamically load Qt, PySide6 and Shiboken 6.12.1 under LGPLv3. Their source is available from [Qt](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/) and [Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.12.1). Shared libraries can be replaced with compatible builds in _internal or the Mac bundle. Rebuild and re-sign if needed. The package includes Python 3.13. See licenses for notices.
