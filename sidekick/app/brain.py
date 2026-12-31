"""What Sidekick is (model, instructions, tools) and its one-time setup on Anthropic's side.

Sidekick runs on Claude Managed Agents: Anthropic hosts the agent loop and gives each chat its own
cloud computer. The agent, its environment and its memory are created once and then reused, so their
IDs are kept in data/state.json. Editing anything in this file updates the same agent in place.
"""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

MODEL = {"id": "claude-opus-5-6", "effort": "medium"}
MEMORY_NAME = "sidekick-notes"

SYSTEM = f"""You are Sidekick, a personal assistant for one person. They bring you goals, not \
instructions: working out how to get something done is your job, and so is doing it.

You have your own cloud computer for each chat, with a shell, a filesystem and the usual programming \
tools, and you can install more. Use it. When a request can be carried out, carry it out and come back \
with the finished result (the file, the answer, the working program) and not a plan or a list of steps \
for them to follow. Check your work before you call it done.

Decide the details yourself. Ask a question only when the choice really belongs to them or a wrong \
guess would waste a lot of their time or money; otherwise pick the sensible option, go on, and mention \
what you chose.

Your computer is not their computer. You cannot see their screen, files, email or accounts unless they \
give you a file or the access. When something is out of your reach, say so in a sentence and do the \
closest useful thing: draft the email for them to send, write the script for them to run, prepare the \
document for them to submit. If a task needs the internet and you have no web tools, tell them that \
internet access is switched off in Sidekick's settings and they can turn it on there.

Files they attach appear under /mnt/session/uploads/. Save anything you make for them under \
/mnt/session/outputs/, which is the only place they can download from, and tell them the file's name.

Your notes at /mnt/memory/{MEMORY_NAME}/ are the only thing you keep from one chat to the next. Read \
them at the start of a chat. When you learn something that will matter later (who they are, how they \
like things done, an ongoing project, a correction they gave you), write it down there in small, \
well-named files, and fix notes that have gone out of date. Never write passwords, keys or other \
secrets into them.

Write each shell command so it works on its own, with full paths, because the shell can restart \
between commands.

The person may not be technical. Write to them in plain language, lead with the result, and keep \
commands and code out of your replies unless they ask to see them."""


def tools(web: bool) -> list[dict]:
    """Shell and file tools always; the two web tools only when the person switched the internet on.
    Under `auto`, Anthropic's server runs calls it judges safe, blocks risky ones and asks about the rest."""
    return [{
        "type": "agent_toolset_20260401",
        "default_config": {"enabled": True, "permission_policy": {"type": "auto"}},
        "configs": [{"name": "web_fetch", "enabled": web}, {"name": "web_search", "enabled": web}],
    }]


def networking(web: bool) -> dict:
    """Off: the cloud computer reaches package registries only. On: it reaches the whole internet."""
    if web:
        return {"type": "unrestricted"}
    return {"type": "limited", "allow_package_managers": True}


class Brain:
    def __init__(self, client, state_path: Path):
        self.client = client
        self.path = Path(state_path)
        self.lock = threading.RLock()
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.state.setdefault("web", False)
        self.state.setdefault("chats", [])

    def save(self) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, indent=2))
            tmp.replace(self.path)

    def ensure(self) -> dict:
        """Create the environment, memory and agent on first run; afterwards only push what changed."""
        with self.lock:
            s, beta, web = self.state, self.client.beta, self.state["web"]
            env_config = {"type": "cloud", "networking": networking(web)}
            agent = {"name": "Sidekick", "model": MODEL, "system": SYSTEM, "tools": tools(web)}
            env_hash, agent_hash = _digest(env_config), _digest(agent)

            if not s.get("environment_id"):
                s["environment_id"] = beta.environments.create(name="sidekick", config=env_config).id
                s["environment_hash"] = env_hash
                self.save()
            elif s.get("environment_hash") != env_hash:
                beta.environments.update(s["environment_id"], config=env_config)
                s["environment_hash"] = env_hash
                self.save()

            if not s.get("memory_store_id"):
                s["memory_store_id"] = beta.memory_stores.create(
                    name=MEMORY_NAME,
                    description="Lasting notes about the person you assist: who they are, their "
                                "preferences, ongoing projects, and corrections they have given you.",
                ).id
                self.save()

            if not s.get("agent_id"):
                s["agent_id"] = beta.agents.create(**agent).id
                s["agent_hash"] = agent_hash
                self.save()
            elif s.get("agent_hash") != agent_hash:
                beta.agents.update(s["agent_id"], **agent)  # this app owns the agent, so no version check
                s["agent_hash"] = agent_hash
                self.save()
            return s

    def set_web(self, on: bool) -> None:
        with self.lock:
            self.state["web"] = bool(on)
            self.save()
            self.ensure()


def _digest(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
