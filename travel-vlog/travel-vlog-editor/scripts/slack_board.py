"""Optional render progress notifier. Copy this file next to the render script and use it:

    import slack_board
    BOARD = slack_board.start("片名｜版本", [("seg", "分段编码", None), ("mix", "最终合成", None)])
    BOARD.step("seg", done, total)                    # as segments / scenes finish
    BOARD.follow("mix", progress_file, duration_s)    # an ffmpeg that runs with -progress <progress_file>
    BOARD.start("mix"); BOARD.done("mix")             # or just mark a stage started / finished
    BOARD.ok()                                        # the film is written; an exit without it closes the board as failed

This file only looks for a notifier you provide: a module named `render_progress` with a function
`open_board(title, items)` that returns an object with the methods above (for example one that posts a
live progress message to your own chat tool). Put it on the Python path or in the folder named by the
environment variable RENDER_PROGRESS_DIR.

Where no such module exists, or anything goes wrong, the render runs exactly the same without a board:
every call here then does nothing. RENDER_BOARD=off switches the lookup off.
"""
import os
import sys


class _Off:
    """Stands in for the board: every method exists and does nothing."""

    def __getattr__(self, name):
        return lambda *a, **k: None


def start(title, items, off=False):
    if off or os.environ.get("RENDER_BOARD", "").lower() == "off":
        return _Off()
    try:
        tools = os.environ.get("RENDER_PROGRESS_DIR")
        if tools and tools not in sys.path:
            sys.path.append(tools)
        from render_progress import open_board
        return open_board(title, items)
    except BaseException as e:      # no notifier, no token, no network: never a reason to stop a render
        if isinstance(e, KeyboardInterrupt):
            raise
        print("slack_board: no progress board (%s)" % (str(e) or type(e).__name__), flush=True)
        return _Off()
