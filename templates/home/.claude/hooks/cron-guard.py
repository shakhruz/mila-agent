#!/usr/bin/env python3
"""cron-guard.py — PreToolUse on CronCreate: a saved (durable) cron is refused with a pointer to the Scheduler.

Why: since Claude Code 2.1.329 a task saved to .claude/scheduled_tasks.json by an earlier version, or under another sign-in,
is skipped in a new signed-in session — silently, with one notice. A Mila that is updated or moved to another subscription
loses every routine she kept there. The Scheduler (skills/raspisanie, mila_cron.py) lives in the home and in a service
outside the session: no version, sign-in or session change touches it.

A cron for this session only (durable absent or false: «remind me in an hour») is let through untouched.
Fail open: input it cannot read → allow. It never reads or logs the prompt of the task."""
import json
import sys

REASON = ("Не сохраняю крон через CronCreate: сохранённая задача (durable) не переживает обновления Claude Code и смены входа — "
          "её молча пропустят. Рутину ставлю в Планировщик: python3 ~/.claude/skills/raspisanie/mila_cron.py add <id> \"<cron>\" \"<текст>\" "
          "(сначала next — посмотреть сроки). Напоминание только на эту сессию — CronCreate без durable.")


def durable(tool_input):
    v = tool_input.get("durable") if isinstance(tool_input, dict) else None
    return v is True or (isinstance(v, str) and v.strip().lower() in ("true", "1", "yes"))


def main():
    try:
        p = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(p, dict) or p.get("tool_name") != "CronCreate" or not durable(p.get("tool_input")):
        return 0
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": REASON}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
