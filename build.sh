# Builds the shareable package: package/iRacingBenchmark/ (app + replays + readme) and a zip of it.
set -e
cd "$(dirname "$0")"
# one folder, not one file: a one-file exe unpacks itself to a temp folder on every start, which took seconds
python -m PyInstaller --noconfirm --onedir --windowed --uac-admin --name iRacingBenchmark --workpath build/work \
  --add-data "irbench/presets;irbench/presets" --add-data "irbench/assets;irbench/assets" --collect-all customtkinter --collect-submodules comtypes --hidden-import comtypes.stream --icon irbench/assets/app.ico --add-data "irbench/PresentMon-2.6.1-x64.exe;irbench" run_irbench.py
mkdir -p package/iRacingBenchmark && find package -mindepth 1 -not -path package/iRacingBenchmark -delete; mkdir -p package/iRacingBenchmark/replays
cp -r dist/iRacingBenchmark/. package/iRacingBenchmark/
cp replays/*.rpy package/iRacingBenchmark/replays/
cp README.md package/iRacingBenchmark/README.md
cd package && powershell -NoProfile -Command "Compress-Archive -Path iRacingBenchmark -DestinationPath iRacingBenchmark.zip -CompressionLevel Fastest -Force"
ls -la
