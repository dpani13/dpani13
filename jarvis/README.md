# Jarvis

A personal voice assistant that runs as a private page on claude.ai. There is
nothing to install and no API key: it uses the Claude account of whoever opens it.

- Talk (tap the reactor or press Space) or type. It answers aloud.
- Full-length answers with formatting and code, photos and text files, a deeper-thinking mode, separate chats.
- Web search, tasks, reminders, long-term memory, and lookup of WhisperAI recordings.
- Reminders go off only while the page is open.
- The default voice is the best British male voice the device offers; without one it uses a Claude voice.
- Voice input needs Chrome or Edge, or the Claude desktop app. Typing works elsewhere.

`index.html` is the whole app. It relies on these page capabilities, declared when
it is published: `sample` (with `webSearch` and `images`), `tts`, `dictation`, `db`, `user` and
`mcp` (WhisperAI, read-only tools). Opened straight from disk it shows the
interface, but cannot think, speak or save.
