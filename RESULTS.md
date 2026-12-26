# CPU and memory on 26 December 2026

The desktop uses the low-CPU OCR worker and bounded search caches. The older latency report describes earlier builds.

## OCR

Median of 14 bundled images in separate processes, with 1.6 seconds allowed for region selection. CPU time sums work across threads. Elapsed time starts when the image is submitted. The two batches ran sequentially under varying desktop load.

| Per capture | Previous | Installed |
| --- | ---: | ---: |
| CPU time | 5.91 s | 1.61 s |
| Peak resident memory | 211.2 MiB | 191.0 MiB |
| Wait after selection | 505 ms | 764 ms |
| Memory while waiting | 128.1 MiB | 127.8 MiB |

All 14 returned identical text, line text, boxes and contrast decisions. Confidence changed in two images by at most 0.00001. The worker uses one inference thread and a lower scheduling priority. Three immediate cancellations peaked around 18.5 MiB. Cancelling after startup still costs CPU. A selection arriving within the first 250 ms starts loading immediately. The desktop releases an unused worker at eight seconds, down from 30. Later submissions load on demand.

## Shell

- The shared fuzzy matcher keeps up to 128 queries and 2,048 targets. In two isolated runs per version with 10,000 distinct queries, anonymous proportional memory averaged 48.9 MiB before and 25.7 MiB after. This is a stress test.
- A shorter session with 750 synthetic clipboard rows released 65 cached app rows and rebuilt both search indexes. Process memory varied without a consistent reduction. The test shortens the 30-second timers and requests garbage collection. The live shell decides when to collect.
- Quick launch unloads after one minute hidden. The next open may take longer. Title updates can lag by 120 ms. The fallback compositor refresh runs after 15 quiet seconds.
- The wallpaper fallback processes files sequentially with one ImageMagick thread per conversion. This takes longer on large folders and may use disk for large images. All 14 sample thumbnails matched the requested size and a repeat run left them untouched.

The running shell measured about 128 MiB resident PSS plus 159 MiB swap PSS before reload and 232 MiB plus 68 MiB shortly after. These snapshots include changes in memory residency and other desktop activity. They do not establish a whole-system RAM improvement.

## Recheck

Run check_cache.py, check_idle.py, check_expiry.py and check_thumbnails.py with Python 3 in this directory. The expiry test shortens the drawer timeout and uses the real eight-second OCR timeout. Run ocr_cost.py with a screen-ocr checkout path for each version and save stdout separately. Pass the two output paths to compare_ocr.py. The measurements use test images only.

## Launcher follow-up

Run check_typing.py to replay 12 search edits per sequence. The two original run medians were 1.3 and 0.6 ms per sequence. With reusable command and web rows they were 0.2 and 0.4 ms. IDs, names, types and verbs matched. This measures result construction only.

Run check_images.py for the synthetic image test. Loading placeholders only when needed saved roughly 0.14 MiB across 500 decorative images. This small difference may be within measurement noise. The drawer and OCR sources have separate Git histories.
