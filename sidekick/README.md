# Sidekick

A personal AI assistant with Claude as its brain. You tell it what you want done; it works out how
and does it on its own cloud computer, then hands you the result.

It can write and run code, build spreadsheets, documents and PDFs, analyse files you attach, and
(when you switch it on) search and read the web. It keeps notes about you between chats, so you
don't have to repeat yourself.

## Start it

**Windows:** double-click `start.bat`. **Mac / Linux:** run `./start.sh`.

Then open http://localhost:8002. The first run asks for an Anthropic API key
(get one at https://platform.claude.com/settings/keys) and saves it in `.env` on your computer.
You need Python 3.11 or newer.

Instead of a key you can sign in once from a terminal:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

## What to know

- **It costs money.** Usage is billed to your Anthropic account: Claude's tokens, plus a small
  charge for the time its cloud computer runs. Each chat pauses at $5 until you allow more.
  Change the amount with `SIDEKICK_BUDGET_USD` in `.env` (0 removes the limit).
- **It works on its own computer, not yours.** It can't see your files, email or accounts.
  Attach files with the **+** button; download what it makes from "Files Sidekick made".
- **Internet access is off until you turn it on** (bottom left). On, Sidekick can search and read
  the web and its cloud computer can reach any site, so don't hand it secrets in that mode.
  The switch applies to new chats.
- **It asks before risky actions.** Anthropic's servers run actions they judge safe, block ones
  they judge dangerous, and pause on the rest so you can press Allow or Don't allow. An approval
  covers that one action; Sidekick can keep doing other work while it waits.
- **Your chats are kept** by Anthropic until deleted, and the model it uses (Claude Opus 5.6)
  requires 30-day data retention on your account. See them all in the Console under
  Managed Agents → Sessions.

## How it is built

Sidekick runs on [Claude Managed Agents](https://platform.claude.com/docs/en/managed-agents/overview)
(beta): Anthropic hosts the agent loop and a sandboxed computer per chat, and this app is the
window onto it.

| File | What it does |
|---|---|
| `app/brain.py` | The assistant itself: model, instructions, tools. Created once, updated in place when you edit it. |
| `app/chats.py` | One session per chat: sending messages, following events, approvals, files, spending limit. |
| `app/server.py` | The local web server (this computer only). |
| `app/web/` | The chat page. |
| `data/state.json` | IDs of what was created on your account, and your list of chats. |

To change how Sidekick behaves, edit `SYSTEM` in `app/brain.py` and restart. To use a different
Claude model or effort level, edit `MODEL` there.

Run the tests (they use a stand-in for Claude, so they cost nothing):

```bash
python -m pytest tests
```
