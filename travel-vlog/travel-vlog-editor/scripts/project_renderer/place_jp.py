# Chinese chapter "place" -> local-language spelling for the TV-style caption, and glow kind (city = blue, spot = red).
# The table is project data, not skill content: it is read from the EDL key "place_jp" (set by render_p via configure())
# or from VLOG_PROJECT/work/place_jp.json: {"<chapter place>": ["<local spelling, two spaces between levels>", "city" | "spot"]}.
# A place with no entry keeps its Chinese name and is drawn as a spot.
from renderer_config import load_json
JP = {k: tuple(v) for k, v in load_json("place_jp.json", {}).items()}

def configure(edl):
    """Merge the EDL's own table (key "place_jp") over the project file; returns the number of entries."""
    JP.update({k: tuple(v) for k, v in (edl.get("place_jp") or {}).items()})
    return len(JP)

def label(place):
    """(local spelling, chinese line or None, kind). The Chinese line is shown only when the spellings differ."""
    jp, kind = JP.get(place, (place, "spot"))
    zh = place if jp.replace("  ", " · ") != place and jp != place else None
    return jp, zh, kind
