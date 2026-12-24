"""In-app copy: how to export a deed .MAP from the game, and where the file is saved."""
from . import paths

STEPS = (
    "1. Go to your settlement token.\n"
    "2. Open the Settlement tab.\n"
    "3. Click Settlement Plan.\n"
    "4. In the bottom right of that window, click Export."
)

FILENAME = "deed.<Deed_Name>.YYYYMMDD.HHMM.MAP"

WHERE = (
    "Wurm saves it in your Wurm folder as %s "
    "(for example %s)." % (FILENAME, paths.wurm_folder_example() + ("/" if paths.uses_slash() else "\\"))
)

HOWTO = "How to export your deed plan from Wurm Online:\n\n%s\n\n%s" % (STEPS, WHERE)

FIRSTRUN_TIP = (
    "Deed tip: on the Deed tab you can open a settlement plan export. In game: settlement token → "
    "Settlement tab → Settlement Plan → Export (bottom right). The file is saved in your Wurm folder as %s."
    % FILENAME
)

EMPTY_PANEL = (
    "No deed plan loaded yet.\n\n%s\n\nThen press Rescan, or Browse to pick the file."
    % HOWTO
)

EMPTY_CANVAS = (
    "No deed plan loaded.\n\n%s\n\nThen press Rescan, or use Browse."
    % HOWTO
)
