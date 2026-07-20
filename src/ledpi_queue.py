#!/usr/bin/env python3

import json
import re
import shutil
import subprocess
import time
import threading
from pathlib import Path

BASE = Path("/home/howard/ledpi")
INBOX = BASE / "inbox"
CONVERTED = BASE / "converted"
ORIGINALS = BASE / "originals"
FAILED = BASE / "failed"
STATUS = BASE / "status"

CURRENT_JSON = STATUS / "current.json"
CLOCK_SECONDS = 10

conversion_lock = threading.Lock()
conversion_active = False

SUPPORTED = {
    ".mp4", ".mov", ".mkv", ".avi", ".mpeg",
    ".mpg", ".m4v", ".webm", ".flv", ".gif"
}


def safe_name(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem)
    return stem.strip("_") or "video"


def probe_duration(path: Path) -> float:
    command = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path)
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True
        )
        return max(float(result.stdout.strip()), 1.0)
    except Exception:
        return 10.0


def file_is_stable(path: Path) -> bool:
    try:
        first_size = path.stat().st_size
        time.sleep(2)
        second_size = path.stat().st_size
        return first_size == second_size and second_size > 0
    except FileNotFoundError:
        return False


def convert_video(source: Path) -> None:
    output_name = safe_name(source.name) + "-led.mp4"
    destination = CONVERTED / output_name

    counter = 2
    while destination.exists():
        destination = CONVERTED / (
            safe_name(source.name) + f"-led-{counter}.mp4"
        )
        counter += 1

    source_duration = probe_duration(source)

    command = ["ffmpeg", "-y"]

    if source_duration < 10:
        command += ["-stream_loop", "-1"]

    command += [
        "-i", str(source),
        "-vf",
        (
            "scale=128:32:flags=lanczos,"
            "fps=30,"
            "eq=contrast=1.10:saturation=1.20"
        ),
        "-an",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart"
    ]

    if source_duration < 10:
        command += ["-t", "10"]

    command.append(str(destination))

    print(
        f"Converting: {source.name} "
        f"({source_duration:.1f}s"
        + ("; looping to 10s)" if source_duration < 10 else ")"),
        flush=True
    )

    try:
        subprocess.run(command, check=True)
        shutil.move(str(source), str(ORIGINALS / source.name))
        print(f"Added to queue: {destination.name}", flush=True)
    except subprocess.CalledProcessError:
        shutil.move(str(source), str(FAILED / source.name))
        destination.unlink(missing_ok=True)
        print(f"Conversion failed: {source.name}", flush=True)

def conversion_worker(source: Path) -> None:
    global conversion_active

    try:
        convert_video(source)
    except Exception as error:
        print(
            f"Background conversion error for {source.name}: {error}",
            flush=True,
        )
    finally:
        with conversion_lock:
            conversion_active = False


def process_inbox() -> None:
    global conversion_active

    with conversion_lock:
        if conversion_active:
            return

    for source in sorted(INBOX.iterdir()):
        if not source.is_file():
            continue

        if source.suffix.lower() not in SUPPORTED:
            continue

        if not file_is_stable(source):
            continue

        with conversion_lock:
            if conversion_active:
                return
            conversion_active = True

        print(
            f"Starting background conversion: {source.name}",
            flush=True,
        )

        worker = threading.Thread(
            target=conversion_worker,
            args=(source,),
            daemon=True,
        )
        worker.start()
        return


def queue_files():
    return sorted(
        [
            path for path in CONVERTED.iterdir()
            if path.is_file() and path.suffix.lower() == ".mp4"
        ],
        key=lambda path: path.stat().st_mtime
    )


def write_status(mode, current, queue, index, seconds_remaining=0):
    data = {
        "mode": mode,
        "current": current.name if current else None,
        "current_url": (
            f"/converted/{current.name}" if current else None
        ),
        "position": index + 1 if current else 0,
        "queue_length": len(queue),
        "queue": [item.name for item in queue],
        "seconds_remaining": seconds_remaining,
        "updated": int(time.time())
    }

    temporary = CURRENT_JSON.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2))
    temporary.replace(CURRENT_JSON)


def run_clock(queue, index):
    print(f"Showing cosmic clock for {CLOCK_SECONDS} seconds", flush=True)

    for remaining in range(CLOCK_SECONDS, 0, -1):
        process_inbox()
        write_status(
            mode="clock",
            current=None,
            queue=queue,
            index=index,
            seconds_remaining=remaining
        )
        time.sleep(1)


def main():
    for folder in (INBOX, CONVERTED, ORIGINALS, FAILED, STATUS):
        folder.mkdir(parents=True, exist_ok=True)

    index = 0

    while True:
        process_inbox()
        queue = queue_files()

        if not queue:
            write_status("clock", None, [], 0, CLOCK_SECONDS)
            time.sleep(2)
            continue

        if index >= len(queue):
            index = 0

        current = queue[index]
        duration = probe_duration(current)

        write_status("video", current, queue, index)

        print(
            f"Playing {index + 1}/{len(queue)}: "
            f"{current.name} ({duration:.1f}s)",
            flush=True
        )

        started = time.monotonic()

        while time.monotonic() - started < duration:
            process_inbox()
            time.sleep(1)

        run_clock(queue, index)
        index += 1


if __name__ == "__main__":
    main()
