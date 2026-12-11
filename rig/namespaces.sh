# Shared by rig_up.sh and rig_down.sh. Keep the legacy names for scenario scripts.
RIG_BASE_HOSTS=(laptop gamer tv1 tv2 tv3 pc)
RIG_EXTRA_HOSTS=(phone backup)
# Teardown recognizes the optional hosts even if the next run does not need them.
RIG_NAMESPACES=(sw gw modem isp wan "${RIG_BASE_HOSTS[@]}" "${RIG_EXTRA_HOSTS[@]}")
RIG_MANIFEST=/run/halo_rig

rig_lock() {
  exec 9>/run/halo_rig.lock && flock -x 9
}

namespace_id() {
  stat -Lc '%d:%i' "/run/netns/$1"
}

rig_down() {
  local name id extra pids result=0
  [[ -f $RIG_MANIFEST ]] || return 0
  while read -r name id extra; do
    # Legacy manifests contained only rate/delay data. Only act on our recorded namespace identities.
    [[ " ${RIG_NAMESPACES[*]} " == *" $name "* && $id =~ ^[0-9]+:[0-9]+$ && -z $extra ]] || continue
    [[ $(namespace_id "$name" 2>/dev/null) == "$id" ]] || continue
    if ! pids=$(ip netns pids "$name"); then
      result=1
      continue
    fi
    for pid in $pids; do kill -KILL "$pid" 2>/dev/null || true; done
    ip netns del "$name" || result=1
  done < "$RIG_MANIFEST"
  # Namespace deletion owns cleanup of its interfaces, including any gateway-local IFB.
  (( result == 0 )) && rm -f "$RIG_MANIFEST"
}
