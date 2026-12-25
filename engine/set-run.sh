#!/bin/bash
# usage: POB_SRC=/path/to/PathOfBuilding-PoE2/src LUAJIT=/path/to/luajit run.sh SCRIPT.lua CONFIG.json
# Paths inside the config may be relative to the config file. LUA_PATH and LUA_CPATH are respected (PoB needs lua-utf8).
[ $# -eq 2 ] || { sed -n 2,3p "$0"; exit 2; }
[ -f "$2" ] || { echo "no config file: $2" >&2; exit 2; }
D=$(cd "$(dirname "$0")" && pwd)
export GEAR_DIR=$D GEAR_CONFIG_DIR=$(cd "$(dirname "$2")" && pwd)
export GEAR_CONFIG=$GEAR_CONFIG_DIR/$(basename "$2")
LUAJIT=${LUAJIT:-luajit}
[ -f "$POB_SRC/HeadlessWrapper.lua" ] || { echo "set POB_SRC to the src folder of PathOfBuilding-PoE2" >&2; exit 2; }
case $LUAJIT in */*) LUAJIT=$(cd "$(dirname "$LUAJIT")" && pwd)/$(basename "$LUAJIT");; esac
command -v "$LUAJIT" > /dev/null || { echo "set LUAJIT to the LuaJIT that PoB uses" >&2; exit 2; }
export LUA_PATH="../runtime/lua/?.lua;../runtime/lua/?/init.lua;./?.lua;${LUA_PATH:-/usr/local/share/lua/5.1/?.lua;;}"
export LUA_CPATH="${LUA_CPATH:-/usr/local/lib/lua/5.1/?.so;;}"
cd "$POB_SRC" || exit 2
# The bigger compiler cache makes PoB several times faster.
"$LUAJIT" -Omaxmcode=65536,maxtrace=10000,maxrecord=8000,sizemcode=1024 "$D/$1" 2>&1 | grep -v "^Image\|missing node\|^Loading\|^Unicode\|^Processing\|^Startup\|^Uniques loaded\|^Rares loaded"
exit ${PIPESTATUS[0]}
