#!/usr/bin/env bash
# build.sh — build and install the local PKGBUILD in this directory

set -euo pipefail

# Ensure we're in the directory containing the PKGBUILD
if [[ ! -f PKGBUILD ]]; then
    echo "Error: PKGBUILD not found in $(pwd)" >&2
    echo "Run this script from the project root (the directory containing PKGBUILD)." >&2
    exit 1
fi

# Check that paru is installed
if ! command -v paru &>/dev/null; then
    echo "Error: paru is not installed." >&2
    echo "Install it with: git clone https://aur.archlinux.org/paru.git && cd paru && makepkg -si" >&2
    exit 1
fi

# Update package database (optional, but keeps things fresh)
echo "==> Updating package database..."
sudo pacman -Sy --noconfirm

echo "==> Building and installing from local PKGBUILD..."
paru -Bi . --noconfirm --skipreview

echo "==> Done. Package installed."
