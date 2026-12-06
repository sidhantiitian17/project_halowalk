#!/bin/bash
# Reset the namespaces recorded by rig_up.sh.
set -e
source "$(dirname "$0")/namespaces.sh"
rig_lock
rig_down
