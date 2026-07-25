#!/usr/bin/env bash
set -euo pipefail

script_dir="$(CDPATH= cd -- "$(dirname "$0")" && pwd)"
project_dir="$(CDPATH= cd -- "$script_dir/.." && pwd)"
dist_dir="$project_dir/dist"
stage_dir="$(mktemp -d "${TMPDIR:-/tmp}/figma-screen-sync.XXXXXX")"
addon_files=(
  __init__.py
  bridge.py
  constants.py
  conversion.py
  device_parameters.py
  device_properties.py
  models.py
  naming.py
  operators.py
  panel.py
  protocol.py
  screen_service.py
  template_resources.py
  texture_storage.py
)
resource_files=(
  resources/screen_creator_library.blend
)
figma_files=(
  manifest.json
  code.js
  protocol.js
  ui.html
)

cleanup() {
  rm -rf "$stage_dir"
}

trap cleanup EXIT

mkdir -p "$dist_dir" "$stage_dir/blender/figma_screen_sync" "$stage_dir/figma"

for file_name in "${addon_files[@]}"; do
  source_path="$script_dir/figma_screen_sync/$file_name"
  if [[ ! -f "$source_path" ]]; then
    printf 'Missing required Blender add-on file: %s\n' "$source_path" >&2
    exit 1
  fi
  cp "$source_path" "$stage_dir/blender/figma_screen_sync/$file_name"
done

for file_name in "${resource_files[@]}"; do
  source_path="$script_dir/figma_screen_sync/$file_name"
  if [[ ! -f "$source_path" ]]; then
    printf 'Missing required Blender add-on resource: %s\n' "$source_path" >&2
    exit 1
  fi
  destination_path="$stage_dir/blender/figma_screen_sync/$file_name"
  mkdir -p "$(dirname "$destination_path")"
  cp "$source_path" "$destination_path"
done

for file_name in "${figma_files[@]}"; do
  source_path="$project_dir/figma-plugin/$file_name"
  if [[ ! -f "$source_path" ]]; then
    printf 'Missing required Figma plugin file: %s\n' "$source_path" >&2
    exit 1
  fi
  cp "$source_path" "$stage_dir/figma/$file_name"
done

find "$stage_dir" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$stage_dir" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete
find "$stage_dir" -type d -exec chmod 0755 {} +
find "$stage_dir" -type f -exec chmod 0644 {} +
find "$stage_dir" -exec touch -h -t 200001010000 {} +

blender_archive="$dist_dir/figma-screen-sync-blender-0.2.0.zip"
figma_archive="$dist_dir/figma-screen-sync-figma-development-source-0.2.0.zip"
legacy_archives=(
  "$dist_dir/figma-screen-sync-blender-0.1.0.zip"
  "$dist_dir/figma-screen-sync-figma-development-source-0.1.0.zip"
  "$dist_dir/figma-screen-sync-figma-0.1.0.zip"
)
rm -f "$blender_archive" "$figma_archive" "${legacy_archives[@]}"

(
  cd "$stage_dir/blender"
  for file_name in "${addon_files[@]}" "${resource_files[@]}"; do
    printf 'figma_screen_sync/%s\n' "$file_name"
  done | LC_ALL=C sort | zip -X -q "$blender_archive" -@
)
(
  cd "$stage_dir/figma"
  printf '%s\n' "${figma_files[@]}" | zip -X -q "$figma_archive" -@
)

printf 'Created %s\nCreated %s\n' "$blender_archive" "$figma_archive"
