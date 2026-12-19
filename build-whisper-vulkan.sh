#!/usr/bin/env bash
# whisper.cpp з Vulkan для Windows x64 — розпізнавання мови на відеокартах AMD та Intel (faster-whisper там уміє лише процесор).
# Офіційні релізи whisper.cpp під Windows — лише CPU й CUDA, тож збираємо самі й викладаємо в реліз ReCut:
#
#   ./build-whisper-vulkan.sh            →  dist/whisper-vulkan-win-x64.zip
#   gh release create whisper-vulkan-<WCPP_COMMIT[:8]> dist/whisper-vulkan-win-x64.zip   (тег — WCPP_TAG у app/recut/wcpp.py)
#
# Потрібно MSYS2 (https://www.msys2.org), у ньому один раз:
#   pacman -S --needed mingw-w64-ucrt-x86_64-{gcc,cmake,ninja,vulkan-devel,shaderc,python} git
# Запуск — з оболонки MSYS2 UCRT64 або з Git Bash із MSYS2=<тека msys64>.
# Exe статичний: окрім системних DLL потрібен лише vulkan-1.dll, який ставить драйвер відеокарти.
set -euo pipefail
cd "$(dirname "$0")"
COMMIT=$(sed -n 's/^WCPP_COMMIT = "\([0-9a-f]*\)".*/\1/p' app/recut/wcpp.py)   # закріплений коміт: формат JSON не зміниться під ногами
[ -n "$COMMIT" ] || { echo "немає WCPP_COMMIT в app/recut/wcpp.py" >&2; exit 1; }
if [ -n "${MSYS2:-}" ]; then export PATH="$MSYS2/ucrt64/bin:$MSYS2/usr/bin:$PATH" MSYSTEM=UCRT64; fi
W=dist/.cache/whisper.cpp
[ -d "$W/.git" ] || git init -q "$W"
git -C "$W" fetch -q --depth 1 https://github.com/ggml-org/whisper.cpp.git "$COMMIT" && git -C "$W" checkout -q FETCH_HEAD
cmake -S "$W" -B "$W/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_VULKAN=ON -DGGML_NATIVE=OFF -DCMAKE_SYSTEM_PROCESSOR=AMD64 -DBUILD_SHARED_LIBS=OFF \
      -DWHISPER_BUILD_TESTS=OFF -DWHISPER_SDL2=OFF -DCMAKE_EXE_LINKER_FLAGS="-static -static-libgcc -static-libstdc++"
cmake --build "$W/build" --target whisper-cli -j "$(nproc)"
OUT=dist/whisper-vulkan; rm -rf "$OUT" dist/whisper-vulkan-win-x64.zip; mkdir -p "$OUT"
cp "$W/build/bin/whisper-cli.exe" "$W/LICENSE" "$OUT/" && echo "$COMMIT" > "$OUT/COMMIT"
python -c "import sys, zipfile; z = zipfile.ZipFile(sys.argv[1], 'w', zipfile.ZIP_DEFLATED, compresslevel=9); [z.write(f'$OUT/' + n, n) for n in sys.argv[2:]]" \
       dist/whisper-vulkan-win-x64.zip whisper-cli.exe LICENSE COMMIT
echo "dist/whisper-vulkan-win-x64.zip (whisper.cpp $COMMIT)"
