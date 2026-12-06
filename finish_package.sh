# Waits for the benchmark window to close, then refreshes package/ and the zip from dist/.
cd "$(dirname "$0")"
while tasklist | grep -qi iRacingBenchmark; do sleep 3; done
cp -r dist/iRacingBenchmark/. package/iRacingBenchmark/
cp README.md package/iRacingBenchmark/README.md
cd package && powershell -NoProfile -Command "Compress-Archive -Path iRacingBenchmark -DestinationPath iRacingBenchmark.zip -CompressionLevel Fastest -Force" && ls -la iRacingBenchmark/iRacingBenchmark.exe iRacingBenchmark.zip
