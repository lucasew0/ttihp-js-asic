#!/bin/sh
# Judge the judge: right sensors must get full marks, no planted mistake may. Needs Icarus Verilog and Python 3.
cd "$(dirname "$0")" || exit 1
out=$(mktemp -d); trap 'rm -rf "$out"' EXIT; export out
iverilog -g2012 -o "$out/t.vvp" judge.v device.v tb.v || exit 1
jobs=$(nproc 2>/dev/null || echo 2)
{ for b in 0 100 101 102 103 104 105 106; do for s in 1 2 3; do echo "$b $s"; done; done
  b=1; while [ $b -le 45 ]; do echo "$b 1"; b=$((b + 1)); done; } |
  xargs -P "$jobs" -L 1 sh -c 'vvp -n "$out/t.vvp" +BUG=$0 +SEED=$1 +SHOW=0 > "$out/$0.$1"'
bad=0
for b in 0 100 101 102 103 104 105 106; do for s in 1 2 3; do
  r=$(grep '^DONE' "$out/$b.$s"); set -- $r
  if [ -n "$2" ] && [ "$2" = "$3" ]; then v=accepted; else v="REFUSED, WRONGLY"; bad=1; fi
  echo "right sensor $b, seed $s: $r, $v"
done; done
b=1; while [ $b -le 45 ]; do
  r=$(grep '^DONE' "$out/$b.1"); set -- $r
  if [ -n "$2" ] && [ "$2" != "$3" ]; then v=refused; else v="ACCEPTED, WRONGLY"; bad=1; fi
  echo "mistake $b, $(sed -n "s/^$b //p" mistakes.txt): $r, $v; $(sed -n 's/ *wrong because: //p' "$out/$b.1")"
  b=$((b + 1))
done
# the judge's own requests, read back from the wire by a separate script
vvp -n "$out/t.vvp" +BUG=42 +SEED=4 +SHOW=0 +EDGES > "$out/edges" && python3 -I check_requests.py "$out/edges" || bad=1
if [ $bad = 0 ]; then echo "ALL AS IT SHOULD BE"; else echo "THE JUDGE IS WRONG SOMEWHERE"; fi
exit $bad
