#!/usr/bin/env bash
# Copy a master workbook into one numbered output per report ID.
# Filesystem-only operation: preserves every sheet, formula, dropdown and format.
# Usage: copy_templates.sh <source.xlsx> <target_dir> <id_prefix> <start> <end> [<digits>]
# Example: copy_templates.sh "/path/master.xlsx" "/path/dd" HD022624000 1 28 2
# Produces: HD02262400001.xlsx ... HD02262400028.xlsx

set -euo pipefail

if [ "$#" -lt 5 ] || [ "$#" -gt 6 ]; then
  echo "Usage: $0 <source.xlsx> <target_dir> <id_prefix> <start> <end> [<digits>]" >&2
  exit 2
fi

source_file="$1"
target_dir="$2"
id_prefix="$3"
start="$4"
end="$5"
digits="${6:-2}"

if [ ! -f "$source_file" ]; then
  echo "Source not found: $source_file" >&2
  exit 1
fi

mkdir -p "$target_dir"

for (( n = start; n <= end; n++ )); do
  id=$(printf "%s%0*d" "$id_prefix" "$digits" "$n")
  dest="$target_dir/$id.xlsx"
  if [ -e "$dest" ]; then
    echo "Refusing to overwrite existing file: $dest" >&2
    exit 1
  fi
  cp "$source_file" "$dest"
done

echo "Created $((end - start + 1)) copies in $target_dir"
