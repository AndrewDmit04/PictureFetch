#!/bin/bash
# Makes the test pictures that the fake web server in run_tests.py serves. Needs ffmpeg.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
D=site/img
rm -rf site && mkdir -p "$D"
q() { ffmpeg -nostdin -v error -y "$@"; }
for i in $(seq 1 14); do      # transparent PNGs: a disc on a see-through background
  q -f lavfi -i "color=c=black@0.0:s=640x480,format=rgba" \
    -vf "geq=r='40+${i}*12':g='200-${i}*8':b='90':a='if(lt(hypot(X-320,Y-240),150+${i}*4),255,0)'" \
    -frames:v 1 "$D/trans$i.png"
done
for i in $(seq 1 12); do q -f lavfi -i "testsrc2=s=1280x720" -vf "hue=h=${i}0" -frames:v 1 -q:v 4 "$D/photo$i.jpg"; done
for i in 1 2 3 4; do q -f lavfi -i "smptebars=s=800x600" -vf format=rgba -frames:v 1 "$D/opaque$i.png"; done   # alpha channel, all opaque
q -i "$D/trans1.png" -c:v libwebp -lossless 1 "$D/sticker.webp"
q -i "$D/trans2.png" -vf "scale=320:240,split[a][b];[a]palettegen=reserve_transparent=1[p];[b][p]paletteuse=alpha_threshold=128" -frames:v 1 "$D/anim.gif"
# a "transparent PNG" that is really a JPEG with a checkerboard painted in
q -f lavfi -i "color=c=gray:s=480x320" -vf "geq=lum='if(mod(floor(X/12)+floor(Y/12),2),214,170)':cb=128:cr=128,drawbox=x=140:y=60:w=200:h=200:color=red:t=fill" -frames:v 1 -f mjpeg "$D/fakecheck.png"
echo "<html>blocked</html>" > "$D/blocked.png"   # an error page pretending to be a picture
echo "made $(ls "$D" | wc -l | tr -d ' ') test files in tests/$D"
