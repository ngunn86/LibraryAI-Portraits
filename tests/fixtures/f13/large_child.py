"""F-13's large-original run, in a child process so its time and peak memory are its own.

Run as `python large_child.py` with the recipe settings as JSON on stdin. It builds the
4,000 x 5,000 synthetic screened original (not timed), then times F-12's `working_region` plus
`grey` plus F-13's `descreen`, and prints one JSON line: `elapsed_s`, `max_rss_bytes` (this
process's own peak, the original and the imports included: VmHWM, which unlike `ru_maxrss` is not
inherited across exec from the pytest parent), the region's shape and the `ScreenInfo`.
"""

from __future__ import annotations

import json
import sys
import time

import numpy as np
from f13_helpers import large_screened_original


def _peak_rss_bytes() -> int:
    """This process's own peak resident memory: VmHWM on Linux, `ru_maxrss` elsewhere."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def main() -> None:
    settings = json.loads(sys.stdin.read())
    from portraits.imaging.crop import working_region
    from portraits.imaging.descreen import descreen

    original = large_screened_original()
    # A crop square of 2,500 original px (frame scale 0.4) with its top-left at (750, 1000):
    # with 25% a side it is 3,750 px, so the region is reduced to 2,000 px.
    frame_scale = 0.4
    transform = np.array(
        [[frame_scale, 0, -frame_scale * 750], [0, frame_scale, -frame_scale * 1000]], np.float32
    )

    t0 = time.perf_counter()
    region = working_region(original, transform, settings["max_working_px"])
    rgb = np.asarray(region.image)
    grey = ((rgb.astype(np.float32) / 255) @ np.array([0.299, 0.587, 0.114], np.float32)).astype(
        np.float32
    )
    cell = (settings["size_px"] / settings["dots_across"]) / frame_scale * float(region.scale)
    out, info = descreen(grey, cell, settings)
    out = np.asarray(out)
    elapsed = time.perf_counter() - t0

    print(
        json.dumps(
            dict(
                elapsed_s=elapsed,
                max_rss_bytes=_peak_rss_bytes(),
                region_shape=list(rgb.shape),
                out_shape=list(out.shape),
                out_finite=bool(np.isfinite(out).all()),
                cell_px=cell,
                screen_found=bool(info.screen_found),
                n_peaks=len(list(info.screen_peaks)),
                edge_blur_sigma_px=float(info.edge_blur_sigma_px),
            )
        )
    )


if __name__ == "__main__":
    main()
