OWNER_ONLY_TOOLS = set()


def public() -> bool:
    try:
        import bug_report
        return bool(bug_report.FRIEND_BUILD)
    except Exception:
        return False


def tool_hidden(name: str) -> bool:
    return name in OWNER_ONLY_TOOLS and public()
