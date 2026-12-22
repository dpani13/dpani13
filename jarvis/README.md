# Jarvis

A personal voice assistant that runs as a private page on claude.ai. There is
nothing to install and no API key: it uses the Claude account of whoever opens it.

- Talk (tap the reactor or press Space) or type. It answers aloud.
- Full-length answers with formatting and code, photos and text files, a deeper-thinking mode, separate chats.
- Web search, tasks, reminders, long-term memory, and lookup of WhisperAI recordings.
- Reminders go off only while the page is open.
- The default voice is the best British male voice the device offers; without one it uses a Claude voice.
- Voice input needs Chrome or Edge, or the Claude desktop app. Typing works elsewhere.

- Builds apps, games, sites and code, with a sandboxed live preview, one-step undo and download.
- Reads PDF and Word (.docx) files, images and text files.
- Gmail and Google Calendar, once connected in claude.ai. Drafts and new events need approval.
- Optional wake word in Chrome or Edge. While on, the browser's own speech service hears the microphone.

`index.html` is the whole app. Page capabilities, declared when it is published:
`sample` (`webSearch`, `images`), `tts`, `dictation`, `speech`, `downloads`, `db`,
`user` and `mcp` (WhisperAI, Gmail, Google Calendar). Opened straight from disk it
shows the interface, but cannot think or save.

## Jarvis Desktop

`./make-desktop.sh out/index.html` writes the installable version, which adds files
and commands on the computer. Every write, delete and command waits for an Allow
press. It is a separate page, with its own memory, because a page with full access
may not search the web. It declares `desktop` and leaves out `speech` and `webSearch`.
