# nb-gpt desktop companion · 0.1.1 preview

This read-only companion connects to a running nb-gpt-usage-tracker v0.1.0 server. Start the server using the [project instructions](https://github.com/Nullbytes-Ltd/nb-gpt-usage-tracker#run-with-docker-compose). The companion itself does not collect ChatGPT or Codex activity.

## Windows 11 x64

Extract the entire Windows ZIP, keeping the _internal directory beside nb-gpt.exe. Run nb-gpt.exe. Find the pulse icon in the system tray near the clock, including the hidden icons menu. Click for the summary. To keep it visible, drag it out of the overflow area. This preview is unsigned.

## macOS 27 Golden Gate

The Mac package contains source and a local builder. Install Python 3.13 from python.org. In Terminal, change to the extracted desktop folder and run `bash build-mac.command`. The script installs dependencies into a local virtual environment and builds dist/nb-gpt.app for the current Mac architecture. Move the app to Applications and open it. Look for a pulse icon in the menu bar. No Dock window is required. The bundle is locally built, without Apple notarization. This target needs testing on a Mac.

## Connect

The default is http://127.0.0.1:8000. On connection failure a dialog opens. Enter the server address and the TRACKER_TOKEN from its .env file, then choose Connect. Use only a trusted tracker. Remote servers require HTTPS. The token stays in process memory until quit. Changing the address clears the token field. Environment overrides TRACKER_URL and TRACKER_TOKEN are optional. Never enter an OpenAI key.

Choose Connection to switch to a server-provided synthetic demo. Demo is labeled and suppresses notifications. Open dashboard opens the server root in your browser without passing your token or demo state.

## Reading the menu

The companion refreshes the full dashboard snapshot every minute and on demand. Purple indicates a connection, amber indicates budget alerts and gray indicates offline or connecting. Offline mode clears old figures. Day boundaries use UTC. A dash means unavailable. API equivalents use known estimates only. Reported charges are separate, often arriving after the day ends. Only complete input and output records contribute to token totals.

Budget alerts cover all configured agents and their own calendar periods. The menu shows up to three alerts and three current subscription snapshots. New alerts request a system notification where supported. OS notification preferences apply. Use the dashboard for the complete list. Choose Quit nb-gpt to stop polling.

## Build from the repository

Install desktop/requirements.txt with Python 3.13. Run `python desktop/companion.py` or `python -m PyInstaller desktop/companion.spec`. Use `python -m unittest discover -s desktop` for projection tests. With requirements-dev.txt also installed, run `PYTHONPATH=. python desktop/check_connection.py` on macOS or set $env:PYTHONPATH to the repository root in PowerShell first. The integration test starts a temporary local tracker.

## Distribution

Project code uses the MIT license. The Windows preview dynamically loads unmodified Qt, PySide6 and Shiboken 6.12.1 under LGPLv3. Their source is available from [Qt](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/) and [Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.12.1). Shared libraries can be replaced in _internal with compatible builds. The package includes Python 3.13.5. See licenses for notices.
