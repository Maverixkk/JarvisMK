"""Which microphone Jarvis listens on: list them, or switch (instantly, remembered across restarts)."""


def mic_input(action: str = "list", name: str = "", **_) -> str:
    import voice_io
    if (action or "list").lower() in ("list", "which", "current", "status"):
        return voice_io.set_mic("list")
    return voice_io.set_mic(name)


TOOLS = {"mic_input": mic_input}
DECLARATIONS = [{
    "name": "mic_input",
    "description": ("Which microphone YOU (Jarvis) listen on. 'list' = the mics on the PC and which one you're using; "
                    "'set' = switch to one by (part of) its name, e.g. 'USB', 'AirPods', 'webcam', or 'default' "
                    "for the Windows default. Instant, remembered. (Not the user's Discord/Windows mic.)"),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "list | set"},
        "name": {"type": "string", "description": "for set: the mic's name or part of it, or 'default'"}},
        "required": ["action"]},
}]
