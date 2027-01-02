# Printer integration

Start the integrated UI/API with `.venv/bin/ffadv4manager-cura` or
`.venv/bin/ffadv4manager slicer`. GitHub Pages remains a static editor preview.
For step-by-step operation, see the [user guide](GUIA_DE_USO.md).

The web editor does not invoke Chrome extension messaging, even when a browser
extension exposes `chrome.runtime` on a normal webpage. Slice progress distinguishes
upload, accepted/starting engine, actual CuraEngine phases, temporary loss of
polling, result download and browser recovery storage. Numeric progress comes
only from CuraEngine; an unknown phase is indeterminate. A cancelled job is not
reported as cancelled until the server confirms it; errors remain dismissible.

## Browser recovery and saved jobs

Completed G-code, source models and Cura settings are saved in the current
browser profile and origin in IndexedDB for **up to** seven days.
**App → Saved jobs** is collapsed by default, with the job count still visible.
Opening it exposes search, Restore, read-only View layers, Download G-code, and
Delete. The list reads metadata without loading large G-code files. Storage is
limited to 20 jobs and 250 MB total; older jobs are evicted first, and the
browser may evict them earlier. Unsliced model imports are not saved here.

On a fresh page with an empty workspace, the prompt offers the selected saved
job if it has a model, or the newest one that does. **Accept** attempts to
restore it. **Discard** or a ten-second timeout keeps the workspace empty
without deleting the job or suppressing the next page reload. A G-code-only
entry does not trigger a prompt. Replacing an already loaded workspace via
the library requires confirmation.

Restoring a job as printable requires the re-exported STL SHA-256 to match the
original CuraEngine input and every resolved Cura setting to match the saved
one. G-code-only entries and failed verifications remain view/download-only.
The static GitHub Pages demo does not use the library. Reloading does not
reattach to a slice still running on the server. Deleting a library entry does
not delete a model or G-code already open in the editor.

## Printer setup and tools

The fixed Adventurer 4 profile uses a 0.4 mm nozzle. Its built-in process
choices are 0.20 mm and 0.30 mm layer height (with matching first layer);
0.40 mm appears as unavailable because it requires a verified larger nozzle
and matching machine profile. Custom settings remain distinct from these
built-in defaults.

Unverified SD trigger and home observations are documented separately in
[AD4 SD trigger and coordinates](descubrimientos/AD4_DISPARO_SD_Y_HOMING.md).
They do not justify adding automatic printer commands to this release.

**Printer → Discover** runs on demand from the Linux server, not from the
browser's network. It uses `iproute2` to find directly connected private IPv4
LANs, checks TCP `8899` (up to 4096 addresses) and accepts only devices that
report Adventurer 4 as their machine type in `M115`. The name and open port
alone do not qualify. Wi-Fi works if the server can reach the printer; guest
network isolation or a separate subnet can prevent discovery. This is separate
from the CLI's [UDP discover command](CLI.md#discover).

If one printer is found, the UI selects it; with more than one, the user
chooses. The server verifies the model again and saves its host and port as
the persistent default before updating the active connection. Other settings
and named profiles are not rewritten. Run Discover again if DHCP changes the
address. Discovery neither runs in the background nor requests any motion,
heating or print start. The [API reference](WEB_API.md#descubrimiento-y-guardado-de-la-conexión)
describes the two separate requests.

The Printer workspace also lets you:

- Add or edit a named connection profile with TCP port, timeout and camera
  configuration. Selecting a named profile alone does not save it as the
  persistent default; Diagnostics exposes separate save/reset actions.
- Upload an external GX/G-code, inspect its metadata and SHA-256, convert G-code
  to a downloadable GX, or export the current server slice as GX.
- Printer files default to newest recorded upload date first (undated files follow).
  Tapping the filename no longer requests an M662 thumbnail. **View** downloads
  the GX from the printer through the CLI download path, validates it, retains
  it with `printer_download` provenance and opens its layers in the read-only
  sliced viewer, where file metadata and a separate **Print stored file** action
  are available. Each row also has a red **X** delete action with confirmation;
  deletion requires READY/IDLE and verifies the name disappeared from M661.
  Stored-print confirmation may still request a single on-demand thumbnail.
- Read the raw M661 listing, rename the physical printer and open the CLI guide.
  Every Diagnostics action has a separate ? explanation button, including
  disabled actions. Tapping the ? shows an inline tooltip without running the
  action; keyboard focus and desktop hover also expose explanations.
  The Diagnostics page separates connection profiles, read-only checks and
  optional tools. History/wait badges indicate server-reported state only;
  connection selection does not prove that the printer is reachable.
- Start/stop a bounded one-hour status history and download JSONL. Browser alerts
  require the browser's notification permission and an open page. Linux desktop
  alerts use the existing CLI `notify` and require `notify-send` on the server.
- Wait for bed cooling or a specific machine state. The worker is owned by the
  server and stops after one hour; closing the browser does not cancel it.

All file/tool routes use the bridge's existing same-origin authentication.
Uploads, new print starts and connection changes are serialized. All control-port
traffic also shares a per-host/port reentrant lock across service-user processes
(status, file listings, previews, position, monitor and timelapse readers). Status
holds it across M119/M105/M27; upload/start holds it from fresh preflight through
M29, listing verification and M23/M24. Lock acquisition fails busy after two
seconds instead of opening a concurrent TCP session. Pause, resume and cancel
bypass server bookkeeping and video encoding, but cannot interrupt an active
control-port transaction; a busy response means no control command was sent.
Camera HTTP traffic remains independent.
Tool routes never accept
arbitrary server file paths or shell commands. Connection forms accept private
IPv4 printer addresses. Diagnostics remain available if the printer is offline.

Fan control remains on/off: the layer fan uses M106/M107 and the chamber/enclosure
fan uses M651 P100/M652. The AD4 firmware references examined do not establish
variable physical speed control over LAN. Printer controls present both fans with
their On/Off pairs on the same compact row. Extruder light control uses M146
with white RGB values (`r255 g255 b255 F0` on, `r0 g0 b0 F0` off) and has its
own On/Off pair; the command was verified physically through camera brightness.
The read-only live status view
provides the equivalent of CLI `watch`; CLI `camera open` is represented by the
embedded camera and does not open a browser on the Linux host. `--force` and
`--no-convert` remain terminal-only options.

## Incomplete state and failed transfers

`status --json` and `/api/printer/status` expose `connection_status` (`online`,
`partial` or `unavailable`), `status_available`, `ready_to_print` and per-command
`status_errors`. M27 answering while M119/M105 are empty is a partial response,
not proof of disconnection. Each status command uses a two-second read budget
(or the configured timeout if shorter). Service display consumers share a
sample keyed by their pinned CLI connection. Status HTTP requests return
immediately with the latest sample and its age, starting at most one background
reader per connection (two globally). There is no queue of pending samplers.
Healthy observations can refresh after three seconds; incomplete/failed readings
back off for fifteen seconds. Observations older than fifteen seconds cannot
report READY. Mutation invalidation also discards observations that were still
being read before that mutation. Source
association/download validation always reads fresh status before and after
obtaining G-code, so the cache cannot hide a change of current job.

Desktop offline notifications and monitor offline records still report total
communication loss. Partial responses or a busy control lock are unknown-state
observations, not disconnect alerts. Doctor reports unavailable/partial status
as a failed check even when the camera remains accessible.

Only explicit READY/IDLE permits upload/start by default. The CLI repeats this
check under the control lock; the display cache never authorizes a print.
`--force` remains a terminal-only override for a known busy state and cannot
bypass an unknown state. No write or print-start command is automatically retried.

A failed transfer/start reports its `stage` (`preflight`, `upload_and_verify` or
`print_start`) and `outcome`. `unknown` with `retry_safe: false` means bytes or a
start command may already have reached the printer: inspect the printer before
retrying. Structured command/transaction errors appear both in operations.jsonl
and the service journal. Different Unix users, containers with separate temp
filesystems, different host aliases and unrelated third-party printer clients
do not share this cooperative lock; use one service account and a consistent
printer address for managed workers.

## Model editor workflow

**Layers** opens the read-only sliced preview (or a no-layers-yet explanation);
**Slice model** is the explicit CuraEngine slicing action. Move/Rotate
handles snap to 5 mm/5° when enabled; dragged Scale dimensions snap the driven
axis to 5 mm. Exact numeric edits bypass snap. Visible Rotate and Scale resets
restore 0° and 100% respectively (Scale respects locked axes). Clone focuses
and reattaches the transform gizmo. Arrange preserves the entire plate if no
valid layout exists; after trying the current orientations, it tries 90° turns
with 2 mm clearance.

## Demand-driven UI requests

The header, Printer workspace and live viewer share GET requests in flight.
The browser reuses short-lived status/recording samples and caches file lists,
profiles, sessions and galleries for thirty seconds. Mutations discard relevant
cached observations; explicit Refresh bypasses browser and file-list caches.

| Data | When requested |
| --- | --- |
| Header printer status | While visible and Printer is closed: every 45 seconds when idle, 12 seconds when printing. For a print with a retained source it uses live status and Z instead of status alone (3 seconds while acquiring the layer). No camera or file download. |
| Printer status | Every 10 seconds while open; 30 seconds when unavailable |
| Initial background sample | A short follow-up while `refreshing` is true |
| Live status/position | Every 3 seconds while Toolpath is enabled on the visible Printer overview; slower when idle or failing |
| Printer files | Opening Files, explicit refresh, or a completed upload while Files is visible |
| Gallery | Opening Timelapses, explicit refresh, deletion, or recording completion |
| Profiles | Opening Diagnostics or after editing a connection |
| Printer discovery | Pressing Discover in the Printer header, never in the background |
| History/wait telemetry | While Diagnostics is visible, in the opened history/wait panel, or for explicitly enabled browser alerts |
| Engine availability | Initially; retry every minute only while unavailable and visible |
| Backend version | Initially and on a later return to the tab, not periodically |
| Slice progress | At most once a second while slicing and visible |

Closed panels and hidden tabs stop automatic reads. Entering the Printer overview
enables both read-only camera and toolpath by default; their independent switches
can stop either stream. Explicit browser desktop alerts retain their requested
monitoring. Camera-only viewing does not start M114/toolpath sampling. Status included in live tracking also updates the header
and dashboard, so they do not run additional status pollers. M114 is skipped
when no active job exists or a status read is already in progress.

Concurrent cold file-list/current-job reads are rejected with 503 instead of
waiting in a queue. A second printer transaction returns 409 before sending
anything; writes are never automatically retried. HTTP status latency measures
reading the sample, not the physical printer response time. Hardware command
durations and background sampling failures remain in the operation logs under
the initiating request trace.

## Validation

`python -m pytest -q tests/cli tests/server tests/integration tests/cura tests/ui`
includes real HTTP authorization checks and protocol/controller regressions.
`python tests/ui/printer_manager_browser.py` exercises the actual manager modules
against a simulated API at 390 and 1280 px. It sends no commands to hardware.

The **Verify native CuraEngine slicing** workflow compiles the pinned engine on
Ubuntu 24.04 and exercises the real browser → HTTP API → native G-code → GX →
deposited-layer parser flow. It intercepts printer requests and retains output
and logs as artifacts. It also checks the Slice model label, the Saved jobs
disclosure and recovery by acceptance, discard and timeout. With the app,
native engine and Playwright installed, run the same check locally with:

```sh
.venv/bin/python scripts/verify_native_slicing.py --output-dir /tmp/ad4-native-validation
```

The server accepts the complete resolved Cura catalog within a bounded 1024
settings per group and 512 KiB JSON envelope. Machine, temperature and value
validation also applies to settings exported by the browser.

Physical firmware behavior, real camera frames and printing still need a local
hardware check; the static Pages preview cannot verify them.

## Current print, live layers and camera

Open **Printer**. The overview enables read-only toolpath status/M114 sampling
and the camera by default, with separate switches above each preview. Both
remain side by side on mobile. The 3D toolpath uses the same deposited-bead
geometry and shader as the sliced-layer viewer, without omitting distant layers.
The initial view looks from the bed's right wall (+X), with printer Z upright;
small objects are framed to remain legible. Leaving the overview, hiding the tab
or closing the manager stops automatic reads and closes the stream; switching
off Toolpath releases its renderer without stopping the camera. When an active
print has no retained G-code source, the overview automatically downloads the
current GX/G-code from the printer and renders the resulting toolpath; **Fetch
printer file** remains available for a manual retry. The existing editor model,
slicing settings and exported G-code are not changed.

The parser extracts deposited layer heights from G-code/GX, supports absolute and
relative moves/extrusion, extrusion resets, FlashPrint A extrusion, and XY arcs.
Travel Z-hops do not create layers. The estimator requires separated stable M114
observations over at least 2.5 seconds, handles variable layer heights, avoids
advancing during PAUSED, and resets when the file/progress changes. Brief Z-hop
travels are filtered, but sustained Z-hop or parking within the model's Z range
can still overestimate the deposited layer. It cannot identify the exact
executed G-code line. The reported XYZ nozzle position is shown using a
high-contrast red downward-pointing cone whose tip marks the M114 coordinates. The camera stream
and position polling are not frame-synchronized. Timelapse by estimated layer can
use the exact uploaded G-code layer heights for automatic print sessions before
starting M24; if the uploaded file cannot be parsed, it explicitly falls back
to a uniform height, not the previous job's source.

**Elapsed** measures wall time since the printer acknowledged a scheduled,
uploaded or stored-file start from AD4 Studio. It includes warm-up and pauses.
The start survives a server restart and is scoped to the printer and file.
For a print already running during an upgrade, AD4 Studio can recover the
acknowledgement from retained logs if the filename and upload time identify
one printer and no intervening stop or restart is recorded. An unknown start
is never inferred from SD progress. The header hides unavailable timing pairs.
**Remaining** is an estimate based on stable Z observations and the G-code
timeline. Cura's `TIME_ELAPSED` markers describe completed layers, so the
estimate includes the current layer. It is not a second-by-second countdown.
Without a recent layer or usable timing it displays `—`.

The live view renders estimated completed layers opaque and the current and
remaining layers in neutral grey at 28% opacity using the same deposited-bead geometry. Z-based
layer estimates cannot establish progress within the current layer. If no stable
layer estimate exists yet, the entire path remains translucent rather than
asserting that any part is printed.

Printed segments are never sampled. A toolpath exceeding 500,000 deposited
segments is not drawn at all: the full layer-height table remains available for
estimation, and the preview reports its limit instead of fabricating gaps.
Non-planar jobs, more than one million lines/two million deposited segments,
and non-XY arcs return an explicit preview limitation rather than inventing
geometry. Source files are limited to 100 MB and retained in a bounded
20-entry/512 MiB server archive.

### File provenance and the AD4 download path

M661 lists filenames and M662 retrieves a thumbnail; neither downloads executable
G-code. Remote file access uses the M28/M29 discovery documented in
`docs/descubrimientos/AD4_ACCESO_DATA_Y_DESCARGA_REMOTA.md`, exposed through
`ffadv4manager files download` and `ffadv4manager files delete`. The integration
validates the requested name against M661, uses a one-shot authenticated LAN
receiver and writes downloaded files atomically. Deletion is confirmed in the UI
and verified by re-reading M661. This path depends on the discovered firmware
behavior (including shell injection in M28/M29 names) and should be treated as a
verified stock-Adventurer-4 v2.2.4 workflow, not a generic AD5M/FTP transport.
References examined:

- https://github.com/Parallel-7/flashforge-api-docs/wiki/Adventurer-4-Series
- https://github.com/Parallel-7/flashforge-api-docs/wiki/TCP-Protocol

`/api/printer/files/source?file=...` serves a SHA-256-checked, locally retained
executable source scoped to the current connection and still listed on that
printer. **View** instead calls `/api/printer/files/open`, which downloads the
printer's GX through `files download`, validates its layout, retains it as
`printer_download` and returns the executable text for the read-only sliced
viewer. The sliced viewer remains read-only without an STL: it cannot re-slice
or change Cura parameters. Starting a stored print uses the listed printer
filename, subject to the live-status confirmation, not the browser's retained
G-code bytes.

The backend records source provenance in `/api/printer/current-job`; the compact
Printer overview does not repeat file names, hashes or provenance text available
from that API. A retained local source does not prove that the
printer's remote file is byte-identical:

1. **Retained server upload:** actual source bytes used for a successful transfer;
   not a printer readback, and not proof that another application has not later
   overwritten that remote filename.
2. **User association:** the user confirms the exact file for the current job.
   The server rechecks the current filename before accepting the association.
3. **Printer download:** obtained by the integrated `files download` path (or
   the optional `AD4_JOB_DOWNLOAD_ARGV` adapter) when the user views a file or
   the active toolpath has no retained source.

Without an available source, live XYZ and camera remain usable and the toolpath
states why it cannot be drawn; the UI attempts an automatic download for the
active job when the selected printer address is a private LAN IPv4. There is no
use of an AD5M-only HTTP endpoint or a made-up AD4 G-code command.

The optional `AD4_JOB_DOWNLOAD_ARGV` environment variable is a JSON argv array for
an administrator-provided downloader, for example:

```json
["/opt/ad4/read-job", "--host", "{host}", "--file", "{remote_file}", "--output", "{output}"]
```

`{host}`, `{port}`, `{remote_file}` and `{output}` are substituted without a shell.
The supplied program must download that printer file to the temporary output
path. Execution is bounded to 90 seconds; output is checked as a print file and
the current printer filename is rechecked before use. This adapter is not a
requirement for the integrated downloader; its hardware transport must be
validated independently if configured.

`python tests/ui/live_job_browser.py` tests the actual bundled Three.js renderer,
side-by-side camera layout, discovery feedback, cleanup and editor isolation
at 320, 390 and 1280 px against a simulated printer API.
