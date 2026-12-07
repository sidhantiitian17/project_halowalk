"""Classify detect-secrets hits. Any hit that is not a digest, digest prefix or run/file path is printed and fails."""
import collections, json, os, re, sys
results = json.load(open(sys.argv[1]))["results"]
counts, suspicious = collections.Counter(), []
for name, hits in results.items():
    lines = open(os.path.join(sys.argv[2], name), errors="replace").read().splitlines()
    for hit in hits:
        line = lines[hit["line_number"] - 1]
        counts[hit["type"]] += 1
        hexes = re.findall(r"[0-9a-fA-F]{16,}", line)
        if hit["type"].startswith("Hex") and hexes and all(len(t) in (32, 40, 64, 128) for t in hexes):
            counts["benign: digest"] += 1
        elif hit["type"].startswith("Hex") and re.search(r'"recorded_prefix": "[0-9a-f]{16}"', line):
            counts["benign: digest prefix"] += 1
        elif re.search(r"results/raw|/out/|\.json|\.csv|/r\d\d", line):
            counts["benign: run or file path"] += 1
        else:
            suspicious.append((name, line.strip()[:160]))
print(f"files with hits: {len(results)}")
for k, v in sorted(counts.items()):
    print(f"{k}: {v}")
print(f"suspicious: {len(suspicious)}")
for s in suspicious:
    print(s)
sys.exit(1 if suspicious else 0)
