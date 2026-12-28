# Cutledger

**Find the clips that need attention before an edit.** Cutledger reads MP4 headers and compares them with a CSV inventory. It reports missing files, dimensions, duration, audio presence and timing without decoding any pictures. Python 3.9+ and its standard library are enough.

## The last timing entry can change the answer

An early version of this archive tool read the first 1,000 entries of the sample timing table. Consider a timebase of 1,000 ticks per second. The [regression fixture](test_cutledger.py) has 1,000 one-frame entries at 40 ticks apiece, followed by one entry covering 1,000 frames at 60 ticks apiece.

| Entries read | Frames | Seconds | Average rate |
|---|---:|---:|---:|
| First 1,000 | 1,000 | 40 | 25 fps |
| All 1,001 | 2,000 | 100 | 20 fps |

Cutledger sums every run in blocks of up to 4,096. The example sets `varying_delta` to true. An editor can flag that clip for a timing check before conforming it to a fixed frame rate.

## Check a delivery

```sh
python3 cutledger.py --files exports/one.mp4 exports/two.mp4
python3 cutledger.py --manifest exports/manifest.csv > review.jsonl
python3 -m unittest -v
```

A manifest lives alongside the files it describes. Use relative paths within that folder.

```csv
file,width,height,fps,length_s
one.mp4,1920,1080,24,10
two.mp4,1080,1920,30,15
```

Each line of JSON contains either observations and a `mismatch` list or an `error`. Exit status 1 means an empty inventory, a failed read or at least one discrepancy. The check continues past a missing file. Keep the output local if file names are sensitive.

| Manifest column | Accepted difference |
|---|---|
| `width`, `height`, `bytes` | Exact |
| `fps` | 0.01 frames per second |
| `length_s` or `duration_s` | 0.05 seconds |

Only `file` (alias `filename`) is required. Blank expectations are skipped. The duration is the movie header duration. The average rate comes from the first video track's decode timing, before edit lists. Dimensions come from its track header, before rotation. Audio presence means a sound track exists. `faststart` describes header order. These checks cannot establish that a file decodes correctly, has audible sound or is licensed. Fragmented movies require another inspection tool.
