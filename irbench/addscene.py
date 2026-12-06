"""Add a new benchmark scene (for the leaderboard owner).

1. In iRacing, launch the replay you want to use, pick the car whose cockpit the test should ride in
   (that car is the camera car) and go to the moment the test should start (a few seconds before
   the action). Leave the replay paused there.
2. Run:  python -m irbench.addscene --map <track map picture> [--name "Spa"] [--file <replay .rpy>]
   It reads the track, time of day, weather, car and frame from the running replay, copies the replay
   under its benchmark name, works out its size and SHA-256, and draws the scene's icon.
3. Upload the replay and the icon from the folder it opens to the benchmark Drive folder
   (shared as "anyone with the link"), paste the two links when asked, and paste the row it gives you
   into the Scenes tab of the leaderboard Sheet. The app picks the new scene up the next time it starts.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import irsdk, sceneicon, scenes

OUT = Path(__file__).resolve().parent.parent / "new_scenes"


def _period(time_of_day):
    """'Night', 'Day' or 'Dusk' from iRacing's TimeOfDay text, e.g. '12:00 am' or '2:30 pm'."""
    m = re.match(r"\s*(\d+):(\d+)\s*([ap]m)", str(time_of_day).lower())
    if not m:
        return "Day"
    h = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0)
    if 7 <= h < 17:
        return "Day"
    if 17 <= h < 20 or 5 <= h < 7:
        return "Dusk"
    return "Night"


def _drive_id(link):
    m = re.search(r"/d/([\w-]{20,})", link) or re.search(r"[?&]id=([\w-]{20,})", link)
    return m.group(1) if m else link.strip()


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(4 << 20):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--map", required=True, help="picture of the track layout (PNG/JPG, dark line on light)")
    ap.add_argument("--name", help="short track name for the icon, e.g. 'Spa' (default: from iRacing)")
    ap.add_argument("--file", help="the replay .rpy (default: the newest one in your iRacing replay folder)")
    ap.add_argument("--time", help="Night, Day or Dusk (default: from the replay)")
    ap.add_argument("--weather", help="Rain or Dry (default: from the replay)")
    ap.add_argument("--version", default="1", help="scene version, bump it if you replace a scene's replay")
    a = ap.parse_args()

    v, info = irsdk.snapshot(("ReplayFrameNum",))
    if not info or not irsdk.live():
        raise SystemExit("Launch the replay in iRacing first, and leave it paused at the start point.")
    track = irsdk.info_value(info, "TrackDisplayName")
    tod = irsdk.info_value(info, "TimeOfDay")
    rain = irsdk.info_value(info, "TrackPrecipitation")
    car_idx, car_num = irsdk.player(info)
    cars = irsdk.car_count(info)
    frame = int(v.get("ReplayFrameNum") or 0)
    time = (a.time or _period(tod)).title()
    wet = str(rain).strip() not in ("0 %", "0%", "0", "")
    weather = (a.weather or ("Rain" if wet else "Dry")).title()
    name = a.name or re.sub(r"\b(International|Speedway|Raceway|Circuit|Motor|Park|Grand Prix)\b", "", track).strip()
    sid = re.sub(r"[^a-z0-9]+", "-", f"{name} {time} {weather}".lower()).strip("-") + f"-v{a.version}"
    title = f"iRacing Benchmark - {name} {time} {weather}"
    print(f"Replay: {track}, {tod} ({time}), rain {rain} ({weather}), {cars} cars, camera car #{car_num}, frame {frame}")

    src = Path(a.file) if a.file else max(scenes.folder().glob("*.rpy"), key=os.path.getmtime)
    dest_dir = OUT / sid
    dest_dir.mkdir(parents=True, exist_ok=True)
    rpy = dest_dir / f"{title}.rpy"
    print(f"Copying {src.name} -> {rpy}")
    shutil.copyfile(src, rpy)
    shutil.copyfile(src, scenes.folder() / rpy.name)        # so it shows under its benchmark name in iRacing too
    size, sha = rpy.stat().st_size, _sha(rpy)
    icon = dest_dir / f"{sid}.png"
    sceneicon.make(a.map, icon, name, time, weather, cars)
    print(f"Icon: {icon}")
    subprocess.Popen(["explorer", str(dest_dir)])

    print("\nUpload both files in that folder to the benchmark Drive folder, then paste their share links.")
    rlink = input("Link to the replay (.rpy): ").strip()
    ilink = input("Link to the icon (.png): ").strip()
    row = {"id": sid, "title": title, "short": f"{name} {time.lower()} {weather.lower()}", "track": track,
           "time": time, "weather": weather, "cars": cars, "file": rpy.name, "size": size, "sha256": sha,
           "drive_id": _drive_id(rlink), "icon_drive_id": _drive_id(ilink), "start_frame": frame,
           "car_number": car_num, "time_of_day": tod, "precipitation": rain, "active": "yes", "order": ""}
    line = "\t".join(str(row[k]) for k in scenes.FIELDS)
    (dest_dir / "sheet_row.tsv").write_text("\t".join(scenes.FIELDS) + "\n" + line + "\n", encoding="utf-8")
    try:
        subprocess.run("clip", input=line.encode("utf-16-le"), check=True, shell=True)
        print("\nThe Sheet row is on your clipboard: click the first empty cell in column A of the Scenes tab and paste.")
    except (OSError, subprocess.CalledProcessError):
        print(f"\nPaste this row into the Scenes tab (also saved in {dest_dir / 'sheet_row.tsv'}):\n{line}")


if __name__ == "__main__":
    main()
