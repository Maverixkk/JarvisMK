"""Which copy of Jarvis this is: the owner's, or a public / friend copy (bug_report.FRIEND_BUILD, set by the
friend builder).

Nov 23 (owner: "yes to the hiding claude features thing"): features that only work with the Claude app are kept
for the owner and hidden everywhere else: Ask Claude (hand a job to the Claude app), the coding session (opens
the Claude app, Roblox Studio and Roblox) and the "Claude chats" switch in Phone PIN.
"""
OWNER_ONLY_TOOLS = {"ask_claude", "coding_session", "discord_changelog"}   # (Nov 24: + posting updates to his Discord)


def public() -> bool:
    """True in every copy but the owner's."""
    try:
        import bug_report
        return bool(bug_report.FRIEND_BUILD)
    except Exception:
        return False


def tool_hidden(name: str) -> bool:
    return name in OWNER_ONLY_TOOLS and public()
