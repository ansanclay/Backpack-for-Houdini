"""Movies from frame sequences (Hassan Flipbook, Hassan Wedge Compare)."""

import os
import subprocess

import hou


def make_movie(folder: str, name: str, start: int, fps: float = None):
    """<folder>/<name>.mp4 from <folder>/<name>.%04d.jpg, starting at frame
    `start`, with Houdini's hffmpeg; None when it could not."""
    expand = hou.text.expandString if hasattr(hou, "text") else hou.expandString
    movie = os.path.join(folder, name + ".mp4")
    base = [expand("$HFS/bin/hffmpeg"), "-y", "-loglevel", "error", "-framerate", "%g" % (fps or hou.fps()),
            "-start_number", str(int(start)), "-i", os.path.join(folder, name + ".%04d.jpg"),
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
    # Houdini's hffmpeg has OpenH264 (no x264); a system ffmpeg build may have x264.
    for codec in (["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18"],
                  ["-c:v", "libopenh264", "-pix_fmt", "yuv420p", "-b:v", "12M"],
                  ["-c:v", "mpeg4", "-q:v", "3"]):
        if subprocess.run(base + codec + [movie], capture_output=True).returncode == 0:
            return movie
    return None
