#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p public
cp ../../app/dashboard.html public/index.html

mkdir -p public/assets
cp ../../app/assets/* public/assets/
