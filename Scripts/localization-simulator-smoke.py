#!/usr/bin/env python3
"""Capture both locales on one simulator in an isolated GitHub Actions matrix job."""

import argparse
import json
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import time
import uuid


def simctl(*args, timeout=45, capture=False, check=True):
    if not capture:
        print(f"simctl {args[0]} (up to {timeout} s)", flush=True)
    return subprocess.run(
        ["xcrun", "simctl", *map(str, args)],
        timeout=timeout, check=check, text=True, capture_output=capture,
    )


def capture(device, bundle, app, out, family):
    udid = device["udid"]
    print(f'{family}: {device["name"]} ({device["runtime"]}), {device["state"]}', flush=True)
    started = device["state"] != "Booted"
    try:
        # A cold hosted simulator can spend several minutes starting system services after
        # data migration. Let installation and launch finish before trying another device.
        simctl("bootstatus", udid, "-b", timeout=540)
        simctl("install", udid, app, timeout=300)
        layout = "700x900" if family == "iPad" else "390x650"
        captures = []
        for language, locale, title in (("en", "en_US", "Done"), ("zh-Hans", "zh_CN", "完成")):
            probe = uuid.uuid4()
            log = out.resolve() / f"{family}-{language}-launch.log"
            log.unlink(missing_ok=True)
            simctl("launch", "--terminate-running-process", f"--stdout={log}", udid, bundle,
                   "-AppleLanguages", f"({language})", "-AppleLocale", locale,
                   "-SillLayout", layout, "-SillSettings", "1", "-SillScreenshotProbe", probe,
                   timeout=240)
            wait_for_settings(log, probe, title)
            time.sleep(2)
            target = out / f"{family}-{language}.png"
            simctl("io", udid, "screenshot", "--type=png", target, timeout=90)
            data = target.read_bytes()
            if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise RuntimeError(f"Invalid screenshot: {target}")
            captures.append(data)
        if captures[0] == captures[1]:
            raise RuntimeError(f"{family} screenshots are identical")
    finally:
        try:
            if started:
                simctl("shutdown", udid, check=False)
            else:
                simctl("terminate", udid, bundle, check=False)
        except subprocess.TimeoutExpired as error:
            print(f"Simulator cleanup: {error}", file=sys.stderr, flush=True)


def wait_for_settings(log, probe, expected):
    deadline = time.monotonic() + 90
    prefix = f"sill-screenshot-{probe}:"
    while time.monotonic() < deadline:
        if log.is_file():
            for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith(prefix):
                    actual = line.removeprefix(prefix)
                    if actual != expected:
                        raise RuntimeError(f"Settings displayed {actual!r}, expected {expected!r}")
                    print(f"Verified that the Settings pane displayed {actual!r}", flush=True)
                    return
        time.sleep(0.5)
    raise RuntimeError(f"Settings did not appear with the {expected!r} button")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("family", choices=("iPhone", "iPad"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.app / "Info.plist").open("rb") as info:
        bundle = plistlib.load(info)["CFBundleIdentifier"]
    runtimes = json.loads(simctl("list", "devices", "available", "--json", capture=True).stdout)
    devices = [
        dict(device, runtime=runtime)
        for runtime, entries in runtimes["devices"].items() for device in entries
        if device["isAvailable"] and device["name"].startswith(args.family)
    ]
    def priority(device):
        runtime = device["runtime"].rsplit(".", 1)[-1]
        version = tuple(-int(part) for part in re.findall(r"\d+", runtime))
        # Both iPhone 18 models reached the running app on 27.0 in previous CI runs.
        compatible = args.family != "iPhone" or runtime == "iOS-27-0"
        return device["state"] != "Booted", not compatible, "Duo" in device["name"], version

    devices.sort(key=priority)
    for device in devices[:2]:
        try:
            capture(device, bundle, args.app, args.out, args.family)
            return
        except (subprocess.SubprocessError, RuntimeError) as error:
            print(f'{device["name"]}: {error}', file=sys.stderr, flush=True)
    sys.exit(f"No {args.family} simulator completed both screenshot captures")


if __name__ == "__main__":
    main()
