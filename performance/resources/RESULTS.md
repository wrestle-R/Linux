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

Run `python3 check_typing.py` from this directory with QuickShell and the ii shell installed. The current replay uses a disposable home with 80 synthetic apps, fixes the input order for tied scores and compares all result IDs, names, types, verbs, icons and action names against commit `99a7e15`. The two versions returned identical results. The replay observed 80 app list updates before batching and one after. Preparing seven visible rows created 80 app objects before and seven after. It also measures a 12-edit sequence. Times varied with laptop load, especially for repeated typing. These measurements exclude drawing.

An earlier replay measured result construction alone. The two original run medians were 1.3 and 0.6 ms per sequence. With reusable command and web rows they were 0.2 and 0.4 ms. IDs, names, types and verbs matched. This measures result construction only.

Run check_images.py for the synthetic image test. Loading placeholders only when needed saved roughly 0.14 MiB across 500 decorative images. This small difference may be within measurement noise. The drawer and OCR sources have separate Git histories.

## Clipboard and HyprTrack

| Operation | Before | After | Measurement |
| --- | ---: | ---: | --- |
| Buffer a 32 MiB paste | 168.6 ms | 41.2 ms | Median elapsed time for nine runs per version |
| Paste helper peak RSS | 82.3 MiB | 18.7 MiB | Same runs, Python parent only |
| List 40 pinned items | 209 ms | 130 ms | Median elapsed time for 11 launches per version under load |
| Process a 4,096-row network report | 20.3 ms | 10.9 ms | CPU per report with 64 KiB reads |
| Compute the seven-day sidebar summary | 192.4 ms | 97.6 ms | Median CPU for 11 reads per version on the live database |

The paste benchmark used a zero-filled stream and a byte counter in place of the decoder and Wayland client. It excludes focus restoration and delivery. The new path still needs a temporary, memory-backed file the size of the payload. Its pages and child processes are outside the Python RSS measurement. A separate virtual Wayland session verified clipboard round trips for text, a PNG and a 1 MiB selection. A failed decoder leaves the clipboard alone.

The pin test used a synthetic index and compared the JSON byte for byte. Startup time varies with other workloads. Each file still gets an individual check for paths outside the pin folder.

The network test replayed 12 synthetic reports per batch, alternating seven batches per build. With 8 KiB reads, CPU time fell from 21.1 to 11.2 ms per report. Both versions produced the same totals. The collector checks physical interfaces once per second, so it may take up to a second to notice a change. The test excludes NetHogs itself.

The live database comparison used a cutoff two minutes in the past to exclude incoming traffic. Summaries matched across nine time windows. The end-time index occupied 1.7 MiB at the time of measurement and adds some work when intervals open and close. Older databases without the index remain readable.

The relevant changes are in [Linux](https://github.com/wrestle-R/Linux/compare/791f678...57512ae) and [HyprTrack](https://github.com/wrestle-R/HyprTrack/compare/ba526f8...0e7626b).

## Memory follow-up

The everyday saving is modest. In nine paired collector runs with 40 simulated network processes, median anonymous RAM fell from 10.2 to 8.9 MiB. With 12,000 process rows it fell from 19.2 to 16.5 MiB. Each run used a temporary database, a window interval and cumulative network reports. Restarting a collector also resets its history in memory, so the measurements compare fresh processes at the same workload.

The larger savings occur during individual operations. Each row below measures peak resident memory for one process.

| Operation | Before | After |
| --- | ---: | ---: |
| Pin a 32 MiB image fixture | 80.6 MiB | 20.9 MiB |
| Pin 32 MiB of text | 84.7 MiB | 27.7 MiB |
| OCR on the 14 bundled examples | 191.4 MiB | 157.6 MiB |
| OCR on one 4096 × 3072 capture | 515.5 MiB | 413.2 MiB |
| Compact 15,000 history records | 21.0 MiB | 18.5 MiB |

**Clipboard.** Five runs per version used a fixture decoder, a PNG padded with zeroes and a separate text file. The helper writes to a private staging file, validates the whole stream in chunks and renames the file once complete. Each result matched the original bytes, MIME type and preview. The numbers exclude filesystem cache and the decoder process. Pinning still takes disk space equal to the saved data.

**OCR.** The same 1.6-second selection delay was used for both builds. Median resident memory while waiting fell from 127.8 to 118.3 MiB on the bundled examples. Text, boxes, scores and inversion matched on all 15 images. The new launcher lets glibc return large buffers sooner. More allocations can mean extra system calls. The large example used 5.68 CPU seconds versus 5.54 in the earlier run. Timing varies under load.

**History.** Seven paired runs used 5,000 each of network, coverage and activity records. All totals matched and a repeat pass had no records left to archive. The collector still keeps 30 complete days of detail plus today.

Changes are in [HyprTrack](https://github.com/wrestle-R/HyprTrack/commit/63a304a), [Linux](https://github.com/wrestle-R/Linux/commit/4f80262) and [screen-ocr](https://github.com/wrestle-R/screen-ocr/commit/6c83ec2).

## Idle services

**Spotify recovery.** The player was closed. The watcher woke 11 times in 30 seconds and held about 1.4 MiB proportional RAM plus 8.7 MiB of swap. A transient systemd user path unit now waits for the player socket. The Python process exits when the socket disappears. Two isolated socket sessions verified activation, position saving and exit. The fallback keeps three-second polling on systems without a working user manager. An unchanged paused track no longer causes a file replacement.

**Lid watcher.** A 30-second paired measurement on a stationary closed lid compared the running watcher with a separate process using the same sensor and a pipe in place of the logind inhibitor. Proportional RAM fell from 17.2 to 5.5 MiB, voluntary context switches from 120 to 30 and read calls from 120 to 30. The watcher keeps the inhibitor descriptor while replacing its interpreter after setup. A dedicated ACPI lid switch wakes it on changes. A missed event can take up to two seconds to catch. Without a dedicated switch it keeps the original half-second polling. Simulations covered transitions, sensor fallback and descriptor lifetime. The active watcher was left in place while locked. The updated helper starts with the next shell session. Physical open and close transitions remain untested.

**HyprTrack.** In a replay of 600 one-second checks with stable interfaces, full interface scans fell from 600 to 20. Seven batches gave median CPU times of 456 ms and 11 ms for those checks alone. The collector checks for kernel link events every second and rescans at least every 30 seconds. If the event socket fails, the original one-second scan resumes. This saves a small amount of background work. The separate NetHogs capture engine and its reporting interval are unchanged.

## HyprTrack follow-up, 27 December 2026

The window tracker now sleeps until a compositor event, shutdown or the next 15-second checkpoint. In an isolated trial with a quiet socket, voluntary context switches fell from 16 to 1 in 16.1 seconds. Both versions saved the checkpoint and closed the interval on SIGTERM. The network worker and NetHogs run at nice 4 while the window tracker stays at nice 0. Under CPU contention the desktop gets priority and network processing may lag. This scheduling change does not cap CPU consumption.

| Synthetic workload | Previous | Updated |
| --- | ---: | ---: |
| CPU per repeat report, 300 rows, 15 changing | 1.04 ms | 0.44 ms |
| CPU per repeat report, 12,000 rows, 20 changing | 33.5 ms | 16.4 ms |
| Anonymous memory after the 12,000-row replay | 15.5 MiB | 12.3 MiB |
| CPU per repeat report, 4,096 rows, all changing | 17.4 ms | 10.8 ms |
| CPU for archiving 3,000 expired records | 43.7 ms | 30.0 ms |
| Offline status writes over two minutes | 24 | 2 |

The network replay used five alternating launches per build and 12 frames per launch. Times include synthetic line construction and exclude the first frame and the separate NetHogs process. The 300-row replay saved under 0.1 MiB. The larger memory saving is a stress result. The collector retains the previous frame for comparison and caches up to 128 short executable names. A separate 1,000-frame comparison matched all pending totals across 349,563 rows, including malformed lines, resets and process churn.

History cleanup used seven paired temporary databases with 45,500 activity intervals and 101,500 coverage rows. The 30-day retention rule and totals were unchanged. The offline status timestamp now refreshes once per minute while disconnected. Reconnect checks still run every five seconds.

[Collector changes](https://github.com/wrestle-R/HyprTrack/compare/0b33920...2f87772)

### Live check

In three 30-second sessions sampled every half second, the Python collector peaked at 4% of one core before restart and 2% in each follow-up. Its voluntary context switches went from 43 to 16 and 14. NetHogs itself peaked at 24% before and 56% and 54% afterwards. Traffic and the number of tracked processes differed. These samples do not establish a decrease in desktop-wide spikes or steady-state RAM. Both the network thread and NetHogs were running at nice 4. The window thread remained at nice 0.

## Window changes and capture trials, 27 December

The activity collector now reuses one SQLite connection during a burst of title or focus changes. Each update commits independently. A checkpoint, pause, disconnect or failed transaction closes the handle. The connection asks SQLite for a 128 KiB page cache while it is open.

| 1,000 simulated window changes | Before | After |
| --- | ---: | ---: |
| CPU time with a checkpoint every 20 changes | 249 ms | 144 ms |
| Read calls in the same run | 16,544 | 2,882 |
| Write calls in the same run | 27,558 | 27,558 |
| CPU time with a checkpoint after every change | 297 ms | 248 ms |

The benchmark compared seven alternating pairs in temporary databases with 25,000 existing intervals. All 1,000 new rows matched for each pair. Anonymous RAM after the run differed by about 20 KiB. No idle memory saving is claimed. To repeat, run `python3 check_activity.py BEFORE AFTER` with local copies of the HyprTrack monitor from commits `2f87772` and `9685e6e`.

**NetHogs experiments.** The installed private helper and the system binary averaged 5.92% and 5.79% of a core in one simultaneous 90-second trial. The small difference did not justify switching. The tracking service still uses its original private executable.

Two trials paired fresh copies of the private helper on the same interface. At a quota of 40% of one core, the half-second peak fell from 98% to 42%, but the limited copy emitted 118 complete reports versus 120 and its totals differed. With a 60% quota, both copies emitted 180 reports and aggregate byte deltas matched after warmup and cooldown, but the unattributed byte delta was 739,125 versus 410,811. The peaks were 58% and 52%. Start and refresh timing can affect attribution. The results do not establish causation. Four separate loopback trials matched the test application's final byte counts. Neither quota was installed.

## Pasting pinned data

Pinned pastes now validate a private snapshot in 128 KiB chunks. The same helper becomes the Wayland copy client after the digest matches. Automatic paste still checks focus separately.

Nine alternating runs per version used generated bytes and a checksum sink. With 32 MiB of data, median peak child RSS fell from 52.1 to 19.3 MiB and child CPU time from 237 to 171 ms. The snapshot itself still needs 32 MiB of memory-backed storage. With a 64-byte selection, median elapsed time fell from 123 to 65 ms under concurrent load. These measurements exclude keyboard delivery.

An isolated Wayland compositor verified the installed helpers with Unicode text, a PNG and a 2 MiB selection. The read, direct copy and automatic copy paths all returned the original bytes. Changing a pin after saving it left the test clipboard untouched. No user clipboard data was read.

[Clipboard changes](https://github.com/wrestle-R/Linux/commit/ea92a6d)

## Wallpaper picker cache, 27 December

The installed Python environment lacks GnomeDesktop 4.0, so this machine uses the ImageMagick fallback. The fallback now computes cache keys in one Perl process using core modules. Conversion still uses one low-priority ImageMagick worker at a time. Only complete PNGs enter the cache.

Seven alternating pairs of warm scans of 16 synthetic files used a median 202 ms of CPU before and 16 ms after. Elapsed time went from 190 to 16 ms. At 150 files the CPU medians were 1,600 and 13 ms. These are separate runs under variable load. Five pairs with an empty cache and 16 copies of the same image used 491 and 325 ms of CPU, and a sampled output had identical decoded pixels. The helper exits when the scan finishes. This saves work when opening the picker and has no idle RAM effect.

Run `python3 check_thumbnails.py` for dimensions, repeat visits, cache paths, filenames, aliases, broken inputs and retries. The helper now requires Perl with Digest::MD5, File::Temp, File::Spec and File::Path. The comparison concerns the batch fallback only.

## Wi-Fi service and sidebar, 27 December

Internet Swap's user service can run the same Rust daemon without the Tauri window libraries. The desktop launcher keeps the graphical build. The service asks NetworkManager for the current connection, saved profiles and adapter through D-Bus. It falls back to the existing commands for missing objects, unavailable services and ambiguous adapter selection. The visible access point scan, health probes and speed tests retain their existing schedules.

| Read-only operation | Previous CPU | Revised CPU |
| --- | ---: | ---: |
| Active connection | 38.3 ms | 2.8 ms |
| Saved Wi-Fi profiles | 50.5 ms | 7.3 ms |
| Single Wi-Fi adapter | 38.7 ms | 3.7 ms |

These are medians from 15 alternating pairs per lookup. The active UUID, all 23 saved Wi-Fi profile identifiers and names, and the selected adapter matched on every pair. Times include the lookup program and its children. They exclude work inside NetworkManager and the bus broker. The revised profile lookup reads public settings for non-Wi-Fi profiles too, which may cost more on hosts with many virtual connections.

### Service memory

Five alternating pairs of new processes on simulated networks measured median proportional resident memory of 22.51 MiB with the installed desktop binary and 1.30 MiB with the headless service. The private dirty pages were 8.45 and 1.25 MiB. These fresh starts have different memory sharing and swap conditions from a long-running desktop.

Before replacement, the live service had 1,962 KiB PSS in RAM and 8,300 KiB proportional swap. The replacement had 1,483 KiB PSS and no swap in a follow-up sample. This is a point-in-time comparison. Swap counts represent logical pages and do not directly measure physical RAM savings.

The final isolated outage trial probed at 15.04 seconds and switched at 20.46 seconds. An initial live upgrade rolled back because visible networks differed across two scans. The cause was not established. Both builds then produced identical results on 12 paired replays with shared scan input, including a change in the number of visible access points. The final upgrade matched each running service to its own scan, preserved the active adapter and connection, retained saved measurements for other networks, and left the launcher and automatic switching setting unchanged.

[Internet Swap changes](https://github.com/wrestle-R/Internet-swap/compare/baaf3be...902a787)

### Sidebar helpers

| First update with the sidebar open | Previous CPU | Revised CPU | Previous PSS | Revised PSS |
| --- | ---: | ---: | ---: | ---: |
| Internet Swap | 65.7 ms | 40.1 ms | 8.29 MiB | 6.04 MiB |
| Spotify with player closed | 88.3 ms | 47.4 ms | 10.78 MiB | 6.36 MiB |

Each comparison used 15 alternating pairs. The Wi-Fi helper read the live service without sending commands to change the connection. The Spotify test used an empty private runtime directory. Both watchers already stop when the sidebar closes. These savings apply while it is open. The desktop's local Spotify window detection remains in place.

[Sidebar changes](https://github.com/wrestle-R/Linux/commit/3c8d80c)

## NetHogs connection turnover, 27 December

**New connections produced the largest bursts.** Sending the same payload in eight times as many data segments over one connection barely changed median CPU usage. Opening four connections per second raised it to 20.27% of a core. In a separate control, using 40 connections opened and warmed before timing cost 0.71–0.94% during transfer. Opening the 40 as the test ran cost 16.70–17.11%. Warming moves the connection setup work outside the measurement.

| Loopback workload | Data segments | Mean CPU | Peak over 500 ms | Median report gap |
| --- | ---: | ---: | ---: | ---: |
| Idle | 0 | 0.55% | 1.80% | 1.006 s |
| One persistent connection | 320 | 0.62% | 1.77% | 1.000 s |
| One connection, smaller writes | 2,560 | 0.62% | 1.89% | 1.000 s |
| Two new connections per second | 320 | 9.58% | 16.33% | 1.000 s |
| Four new connections per second | 320 | 20.27% | 40.05% | 1.003 s |

Each table entry is the median of three 10-second runs in varied order. A separate instance of the installed private NetHogs binary listened on loopback with a filter for the local test port, cumulative byte mode, TCP and UDP support and one-second reports. The live collector stayed on its physical interface. One test process owned both ends of each TCP connection. It sent and verified 2,621,440 payload bytes in each active run at 256 KiB/s with TCP_NODELAY. Linux TCP_INFO supplied the data segment counts. Protocol overhead varies with segmentation and connection count.

CPU is the capture process's scheduler runtime as a percentage of one core, sampled about every 10 ms. Half-second windows advanced by 100 ms. Report gaps measure receipt of successive refresh markers, including the boundary of the timed transfer. The longest gap was 1.70 seconds. In 100 ms windows with no marker from 50 ms before the window to 60 ms after it, median run-average CPU was 0.05% for a steady connection and 17.34% for four new connections per second. Reporting alone cannot explain the bursts.

The results are consistent with finding owners of new connections. They do not separate that cost from other setup and teardown work or establish the cause of every physical-interface spike. Other builds were running on the machine. One high-churn trial recorded 66,336 bytes as unknown and four fewer captured bytes overall than the other two. All application payloads arrived. The original NetHogs configuration remains in use. No caps, filters or changes to reporting were applied to live tracking.

[Aggregate measurements for all 19 trials](nethogs-loopback.csv). The control rows exclude the warmup bytes. No packet contents, addresses or process names are included.

## HyprTrack report processing

The Python collector now decodes complete rows together, keeps an unfinished UTF-8 sequence for the next read and shares process path strings across consecutive reports. It skips attribution arithmetic for a direction without a positive byte change or a credit to apply.

| Synthetic report | CPU before | CPU after | Additional anonymous PSS before | After |
| --- | ---: | ---: | ---: | ---: |
| 1,300 rows, 8 KiB reads | 1.61 ms | 1.38 ms | 460 KiB | 360 KiB |
| 1,300 rows, 64 KiB reads | 1.79 ms | 1.58 ms | 644 KiB | 612 KiB |
| 12,000 rows, 64 KiB reads | 21.65 ms | 16.77 ms | 4,384 KiB | 3,340 KiB |
| 4,096 changing counters, 8 KiB reads | 12.08 ms | 10.71 ms | 2,580 KiB | 1,868 KiB |

Run [check_frames.py](check_frames.py) with copies of the collector's network module from [9685e6e and 0fcaef6](https://github.com/wrestle-R/HyprTrack/compare/9685e6e...0fcaef6) as the two arguments. Seven alternating pairs ran on the same logical CPU. One in 200 counters changed in the first three cases. The last case changed every counter. The script checks totals, excluding live capture and disk writes. Memory is the increase from just before replay to the final flush. Allocator behavior varies between runs. The extra reference per row can cost memory on a first report or when every process is new.

A separate comparison matched each frame's pending totals, identities and unknown counters across 311,180 rows in 1,500 frames. All 75 collector tests passed. The updated file is installed for the next normal collector start. The live process stayed running to avoid a gap in tracking. These figures describe the Python reader only.

## Task-tick desktop sync, 27 December

The desktop still checks for missed events every 30 seconds. It used to save the final sync result again after saving the same checkpoint. A successful checkpoint now finishes that work. The retry remains if the save fails. The native store checks the account and version before comparing the full state. An unchanged committed state skips the database update, version increment and sidebar marker. Edits, changed history, acknowledgements and advances to the sync cursor still count as changes.

| Items and workload | Syncs | CPU before → after | Peak RSS before → after | SQLite updates before → after | Bytes written before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 unchanged | 200 | 790 → 269 ms | 5,888 → 5,368 KiB | 400 → 0 | 1,724,960 → 0 |
| 100 with an edit each sync | 200 | 686 → 266 ms | 5,876 → 5,492 KiB | 400 → 200 | 2,705,520 → 1,880,120 |
| 1,000 unchanged | 20 | 732 → 252 ms | 14,768 → 9,340 KiB | 40 → 0 | 465,840 → 0 |
| 1,000 with an edit each sync | 20 | 668 → 276 ms | 14,780 → 10,748 KiB | 40 → 20 | 1,434,040 → 1,351,500 |

For the 100-item idle case, this saved about 2.6 ms of CPU per check. The larger list saved about 5.3 MiB of peak memory during the replay. These results cover native storage work in isolation. They do not measure total desktop idle RAM or include the webview, network or rendering.

Run [check_tick.py](check_tick.py) with the old and new copies of `desktop/src-tauri/src/main.rs` from [Task-tick 8d98180 and 9b9577d](https://github.com/wrestle-R/Task-tick/compare/8d98180...9b9577d). The script compiles the storage functions and sidebar marker writer with bundled SQLite and uses temporary databases with WAL and full synchronization. The desktop callback tests established the sequence to replay. Each sync starts with one read, then two load/save pairs in the old version and one in the revised version. The edit case changes the first title, its confirmed copy and the cursor.

Figures are medians of seven alternating pairs on one logical CPU. Each process starts fresh. CPU includes fixture setup and marker checks. Memory is Linux VmHWM before the final verification. Bytes are the increase in /proc/self/io wchar during the loop on tmpfs, so they measure writes issued by the process, including the marker, without estimating physical disk traffic. Marker counts matched database changes exactly. The final account contents matched apart from the expected version counters. Stale versions and inactive accounts were rejected.

All 14 core tests, ten regular Rust tests, type checks and both production frontend builds passed. The notification round trip used a private D-Bus test service. Twenty isolated desktop and browser callback cases covered retries, multi-batch failures, account changes and concurrent edits with and without browser locks. Both desktop binaries started on an isolated display with an empty profile and no external network. The test checked the sign-in boundary, socket permissions, sidebar marker and watcher disconnect. No live account was used.

## Internet Swap profile decoding, 27 December

[Internet Swap 695cb94](https://github.com/wrestle-R/Internet-swap/commit/695cb94) reads four fields from NetworkManager's public settings reply. It skips allocating dictionaries for unrelated settings such as IP addresses and proxy configuration. Every scan still fetches fresh profiles.

| Isolated measurement | Before | After |
| --- | ---: | ---: |
| Daemon PSS after startup | 1,468 KiB | 1,157 KiB |
| Daemon private dirty pages | 1,400 KiB | 1,084 KiB |
| CPU to list saved profiles | 2.61 ms | 2.06 ms |
| CPU per complete scan including nmcli | 23.85 ms | 23.37 ms |

The memory figures are medians of nine alternating pairs of fresh headless daemons, sampled 1.15 seconds after the first simulated speed test saved its results. Only one test daemon ran at a time. The old release build matched the installed binary byte for byte. The new build used the same lockfile and compiler. These figures describe a fresh service. The long-running service stayed up throughout.

CPU medians come from 11 alternating pairs pinned to one logical CPU after a warmup pair. Each run made 20 profile reads or two complete scans against a private D-Bus service with 23 saved Wi-Fi profiles, three wired profiles and seven visible access points. The six secured matches, ordering and active connection agreed. Timings include the client and its children, excluding the simulated NetworkManager process. Complete scan times overlapped, and peak RSS including nmcli was roughly 10.2 MiB for both versions. The clearer benefits were lower daemon memory and less CPU spent decoding settings.

### Process startup and fresh HTTPS checks

The live daemon's children used 430 ms of CPU in 68 seconds, including a speed test. The following breakdown used a separate network namespace with only loopback, a temporary local certificate and synthetic Wi-Fi data. Each value is the median of 15 trials in shuffled order after warmup.

| Command or workload | CPU | Peak RSS |
| --- | ---: | ---: |
| curl version query | 6.55 ms | 11,100 KiB |
| Same query through timeout | 7.27 ms | 11,080 KiB |
| HTTP 204 on loopback through timeout | 7.43 ms | 11,240 KiB |
| HTTPS 204 on loopback through timeout | 11.45 ms | 12,924 KiB |
| nmcli version query | 5.65 ms | 7,640 KiB |
| Same query through timeout | 6.59 ms | 7,736 KiB |
| nmcli Wi-Fi listing through timeout | 18.16 ms | 10,332 KiB |

Version queries approximate process startup. The local HTTPS test excludes public DNS, internet traffic and the remote server's certificate chain. The timeout wrapper cost less than a millisecond in the version tests. Both health checks and their fresh connections remain in place. The local server observed separate connections without session reuse. Curl rejected an untrusted certificate and a missing interface, and timed out a stalled response after 3.02 seconds.

### Recovery

Both builds ran the same scripted outage with isolated settings, real timers and simulated connection changes. After the initial pair of health checks, the next two probes ran at five-second intervals. The steady link then waited 15 seconds. Both endpoints failed twice, five seconds apart. The first candidate also failed, so each build restored the original profile before switching to the working candidate. Both retained the same measurements and enabled setting. The scheduled scan occurred at 30.54 seconds in both runs. Additional checks matched Unicode names, ignored a wired profile and confirmed the original nmcli fallback for missing or invalid Wi-Fi names. No live network was switched.

## NetHogs trace experiment, 27 December

[The patch](nethogs/trace.patch) targets [NetHogs 0.8.8](https://github.com/raboof/nethogs/tree/632a78846eb3cc3259dc45c59a47fa9c293a2831), the version of the private capture helper. The first tests ran in isolation. The [later installation](#hyprtrack-capture-and-adapter-changes-27-december) also includes exact byte counters and the address correction.

The trace writer used to count the whole process list for every output row. It now checks the final count once, retains the per-row bounds check and flushes the process rows together. A separate driver called the normal refresh function with synthetic process lists. Every pair produced identical output, including line order and counters.

| Processes per report | Original CPU | Patched CPU |
| ---: | ---: | ---: |
| 24 | 1.286 ms | 1.275 ms |
| 1,300 | 4.886 ms | 2.064 ms |
| 4,096 | 28.821 ms | 3.950 ms |

These are medians of seven alternating pairs per size, including startup amortized over 40, 10 and 4 reports respectively. Small reports changed little. Large cumulative reports benefited most. This test used regular files for output and an isolated network namespace.

Socket lookup now reads descriptor links relative to the open directory. Plain traces retain only the program name from each socket owner's command line. Interactive mode, debugging and explicit argument display still keep the arguments.

| Four seconds of TCP connection churn | Original | Patched |
| --- | ---: | ---: |
| Capture CPU | 483.9 ms | 432.8 ms |
| Highest CPU in a half-second window | 76.5 ms | 69.0 ms |
| Anonymous resident memory | 4,824 KiB | 756 KiB |

Five alternating pairs each opened 16 connections and verified 128 KiB of payload. Both builds attributed 136,608 bytes including overhead to the same synthetic owner with zero unknown bytes in every run. A sixth pair enabled argument display and verified that the fixture argument appeared only when requested. All runs completed seven refreshes. CPU uses scheduler runtime sampled every 50 ms. Memory is a snapshot after the transfer. The fixture holds 12,000 open descriptors to `/dev/null`, 2,000 Unix sockets and a 1 KiB argument to stress repeated command-line storage. The figures depend on that workload.

Separate loopback checks sent 32 UDP datagrams of 800 bytes per address family. Both builds attributed 26,944 bytes on IPv4 and 27,584 bytes on IPv6 to the sender. The script below covers the report and TCP trials.

To reproduce on Linux, run `bash nethogs/check.sh /path/to/nethogs` from this directory with a local upstream clone containing the linked revision. The check uses GCC, make, patch, libpcap, ncurses, Python 3, iproute2, unprivileged user namespaces and a file limit above 14,100. It builds in a temporary directory, creates private loopback traffic and installs nothing. The patch follows NetHogs' GPL-2.0-or-later license.

## Weekly sidebar summary, 27 December

The sidebar now adds activity intervals in fixed-offset IST. Local timestamps skip a timezone conversion for each endpoint. Imported timestamps still convert to IST, missing offsets still fail validation and the latest checkpoint still includes its UTC offset. The summary runs when the panel opens and every 15 seconds while visible.

| Activity rows | Previous CPU | Revised CPU |
| --- | ---: | ---: |
| 1,000, IST | 2.34 ms | 1.85 ms |
| 40,000, IST | 88.49 ms | 68.94 ms |
| 40,000, mixed offsets | 107.78 ms | 93.96 ms |

Each row gives the median of nine alternating pairs on one logical CPU using temporary indexed databases. Two separate read-only checks on the live database took 22.45 and 22.41 ms before and 20.21 and 20.98 ms after, using the same pair count after warmup and a fixed cutoff for each check. All returned fields matched. Another 120 randomized weeks covered fractional seconds, different UTC offsets, long sessions and open intervals. All 40 sidebar tests passed. The measurements cover the summary calculation while the panel is open.

## Long-lived NetHogs traces, 27 December

[The second patch](nethogs/totals.patch) applies after [the first trace patch](nethogs/trace.patch). In cumulative trace mode, NetHogs kept packet history for a rate calculation it never performed. It also kept a connection record for each attributed UDP datagram. The patch skips rate history in fixed cumulative traces. It still resolves the UDP owner for each datagram, then merges the byte counters only when that owner already has an exact match for the addresses and ports.

| Replay | CPU with first patch | CPU with both | Added anonymous RAM with first patch | With both |
| --- | ---: | ---: | ---: | ---: |
| TCP | 32.91 ms | 18.58 ms | 21,604 KiB | 8 KiB |
| UDP | 476.74 ms | 64.20 ms | 94,504 KiB | 8 KiB |

Each replay passed 86,400 outgoing and 86,400 incoming packets through the capture callbacks with synthetic timestamps one second apart per direction. The driver checked exact 64-bit totals every 600 simulated seconds. These are medians of seven alternating pairs. They include the cost of constructing test inputs and checking totals. They exclude real network waits and use preloaded socket ownership.

Three more pairs per address family sent 16,384 real 800-byte UDP datagrams through one connected loopback socket in private namespaces. Median anonymous RAM growth fell from 8,956 to 8 KiB on both IPv4 and IPv6. Every payload arrived, the reported owner and formatted totals matched and the unknown counters stayed at zero. Counters in the trace output have limited precision. Separate callback checks covered unknown traffic, owners changing on the same endpoints, mixed address families, totals above 4 GiB and switching from totals to a rate in the interactive path. All six TCP capture pairs still attributed 136,608 bytes to the expected owner.

Run `bash nethogs/check.sh /path/to/nethogs` as above to build all three variants. These experiments leave the privileged helper alone. New endpoints and process identities can still grow the tables. The measurements describe repeated traffic on fixed endpoints and do not predict total RAM or CPU on a live desktop.

## Starting the sidebar helpers, 27 December

The four read-only sidebar commands now use Python's `-S` option. They need only the standard library, so they can skip site initialization. The weekly summary also resolves the database path without importing pathlib. The database still opens read-only with URI quoting and sees committed WAL updates.

| Helper | Previous startup CPU | Updated startup CPU | Previous PSS | Updated PSS |
| --- | ---: | ---: | ---: | ---: |
| Weekly summary | 27.08 ms | 22.54 ms | — | — |
| Network speed | 16.32 ms | 15.32 ms | 6,564 KiB | 6,223 KiB |
| Internet Swap | 16.65 ms | 15.33 ms | 6,604 KiB | 6,329 KiB |
| Spotify | 17.57 ms | 16.35 ms | 6,894 KiB | 6,608 KiB |

Each row gives medians of 15 alternating pairs after warmup on one logical CPU. Each process ran separately. The summary read 1,000 synthetic intervals. The speed reader sampled local counters. The two socket clients used an empty runtime directory to test unavailable services. First responses matched in every pair. Watcher memory was sampled after the first response, followed by termination. CPU includes process exit. A second series measured 26.51 and 21.92 ms for the weekly summary. These figures describe helper launches, not the time to render the whole sidebar.

An isolated Quickshell session opened, closed and reopened the three components with simulated Wi-Fi and playback services. Both opens returned seven usage days, a ready speed sample, the expected network and the expected track. The rebuild packages also include the earlier directory initialization and Spotify window detection changes.

## HyprTrack capture and adapter changes, 27 December

The private build identifies itself as `0.8.8-hyprtrack.1`. It includes the two trace patches above, [correct local address formatting](nethogs/addresses.patch) and [integer byte output](nethogs/bytes.patch). The previous IPv6 code passed the address of a pointer instead of the IPv6 address itself. The IPv4 output buffer also needed room for the terminating byte at maximum length. AddressSanitizer and UndefinedBehaviorSanitizer passed the synthetic traffic scenarios after the fix, with leak detection disabled.

At cumulative totals just above 16 GiB sent and 8 GiB received, adding 80 and 160 bytes produced displayed changes of 0 and 10,000 bytes with the old six-digit output. The new byte trace prints the two exact 64-bit counters. Rate units and the original sort keys stay unchanged.

[HyprTrack](https://github.com/wrestle-R/HyprTrack/commit/709966f18e67e439b6121ca01cb96ffb9f37bdd4) now starts a replacement capture after an adapter change as soon as the old helper closes and its completed frames flush. It also checks the adapter set when the pipe closes first. A failure on unchanged interfaces still has a ten-second retry delay. The worker never fills historical gaps with invented coverage.

Two runs with the final binary and a temporary database reproduced the handoff in 0.226 and 0.195 seconds. The test changes the reported interface list in a private namespace and measures time to launch the new process, excluding time to its first report. The real worker captured 16,384 loopback datagrams before the change and 17 after. SQLite held exactly 13,809,642 sent bytes including overhead and zero unattributed bytes. The simulated interface change does not measure physical USB or Wi-Fi reconnection time.

The final build kept the 8 KiB median increase in anonymous RAM on both UDP loopback tests. The 86,400-second callback replay used 57.13 ms CPU for UDP and 18.61 ms for TCP, compared with 379.31 and 31.18 ms for the first trace patch alone. The separate TCP capture test used 376.29 ms compared with 415.75 ms for the baseline. All six pairs attributed 136,608 bytes to the fixture.

Two freshly launched helpers watched the same physical interface for 40 seconds after two seconds of warmup. The original consumed 636.25 ms of CPU, the replacement 580.62 ms. The busiest 500 ms windows used 84.24 and 75.94 ms respectively. Both emitted 43 refresh markers across the full run. Anonymous RAM at the end was 1,072 and 736 KiB respectively. This was one paired trial with variable traffic. It does not establish long-term savings.

The installed private helper now uses the tested binary. The distribution executable stays untouched. The current collector also [ignores stale focus on a locked start](https://github.com/wrestle-R/HyprTrack/commit/f0dd712f9dedfb541aa7f98166661a63bc416e8c) while the network worker continues. Both collector changes are on main. Older desktop packages can restore their bundled Python scripts on launch, which affects the next collector start.

To repeat from this directory, use a local NetHogs clone with the pinned commit and a HyprTrack checkout with the reconnect fix. Choose an unused output path. Both scripts run unprivileged. Neither installs a helper or assigns capabilities.

```sh
bash nethogs/check.sh /path/to/nethogs ./tested-nethogs
unshare -Urnpf --mount-proc python3 nethogs/check_collector.py /path/to/HyprTrack/collector ./tested-nethogs
```

The script applies the address correction to every comparison build and uses the same compiler hardening flags throughout. The normal HyprTrack network setup still installs the distribution build. Running it again replaces this local build.

## NetHogs with no traffic, 27 December

With no packets to report, the capture helper spent most of its CPU time reading the IPv4 and IPv6 TCP socket tables. Reading both empty tables alone took about 1.16 ms per pass in a separate warm loop.

The [idle patch](nethogs/idle.patch) checks the TCP counters in `/proc/net/snmp` before each cumulative byte report on Linux. If the row is unchanged, the helper can reuse TCP mappings for up to 29 reports. It scans both tables on the first report, on counter changes, on lookup misses and when the counters are unavailable. UDP sockets can change owners silently, so their tables still refresh every second.

| Median per 32 quiet reports | Private build .1 | Test build .2 |
| --- | ---: | ---: |
| NetHogs CPU | 91.32 ms | 10.64 ms |
| Network collector CPU | 11.59 ms | 11.94 ms |
| Combined CPU | 103.53 ms | 23.07 ms |
| Helper voluntary context switches | 32 | 32 |
| Collector voluntary context switches | 64 | 64 |

Five alternating pairs ran on one logical CPU. Each trial used a fresh network and PID namespace, a synthetic interface directory, the [HyprTrack network worker](https://github.com/wrestle-R/HyprTrack/commit/f0dd712) and a temporary SQLite database. Timing started at the second report. Each run kept continuous coverage with zero bytes. The combined figure is the median of the paired process sums. Voluntary context switches approximate wakeups. The one-second report cadence stayed the same.

The collector figures include 32 netlink checks, one directory scan and SQLite writes. Their respective median CPU costs in the baseline were 1.23, 0.12 and 5.31 ms. The helper saved 88% of its quiet CPU time, about 0.25% of one core. System-wide TCP activity within the network namespace can cancel that saving. In seven separate pairs of 200 reports with a loopback transfer before each report, median report CPU rose from 1.194 to 1.208 ms. That comparison excluded packet capture.

The same TCP traffic after idle produced 1,456 bytes in both traces, all assigned to the test process. The adapter handoff test recorded exactly 13,809,642 sent bytes. In another trial a real loopback link event with a simulated adapter list triggered a replacement after 1.02 seconds. Taking loopback down marked the worker offline in 1.05 seconds. It relaunched 4.98 seconds after reconnect and attributed the first 142 bytes correctly. These timings cover a private namespace, with no physical adapter changes.

To repeat the idle comparison, use the same pinned NetHogs clone and a HyprTrack collector directory. The idle mode builds both versions in a temporary directory and exports neither. The installed helper and the default build remain on .1.

```sh
bash nethogs/check.sh /path/to/nethogs --idle /path/to/HyprTrack/collector
```

## HyprTrack collector, 27 December

[Collector 8f2ff36](https://github.com/wrestle-R/HyprTrack/commit/8f2ff36) lets the next report wake the interface check, with up to 50 ms of slack if the pipe stalls. In two alternating pairs of 12 quiet reports using the same .2 helper, collector voluntary context switches fell from 24 to 12 both times. Collector CPU fell from 2.51 to 1.78 ms and from 4.10 to 2.96 ms. A separate simulated adapter change took 1.02 seconds, disconnect took 1.05 seconds and reconnect took 4.99 seconds. The first 142 bytes and all 13,809,642 bytes in the handoff test matched.

When every process repeats its counters, the collector can skip two passes over the report. A replay of 24 unchanged rows took 6.75 ms instead of 9.85 ms per 833 reports. With all 24 rows changing, it took 24.30 ms instead of 23.65 ms. These are medians of seven pairs. Another 10,000 reports with duplicates, missing rows and changing counters matched the old totals.

The collector reuses a SQLite connection during capture with a 128 KiB page cache target. Each flush commits separately. Both versions produced identical database dumps and passed integrity checks in all 28 pairs.

| Median CPU for 100 transactions | Open per flush | Reuse |
| --- | ---: | ---: |
| Default journal, quiet | 23.12 ms | 7.14 ms |
| Default journal, 24 apps | 44.86 ms | 25.51 ms |
| WAL, quiet | 28.86 ms | 3.30 ms |
| WAL, 24 apps | 51.97 ms | 20.82 ms |

Run the database comparison with the updated collector. Only temporary databases change journal mode.

```sh
python3 -B nethogs/check_writes.py /path/to/HyprTrack/collector
```
