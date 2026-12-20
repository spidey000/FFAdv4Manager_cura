# Adventurer 4 GX thumbnail and print metadata

The AD4 CLI accepts plain `.gcode` (`.g`/`.gco`) and transparently converts
it into a FlashForge xgcode 1.0 `.gx` file at upload time. Already-converted GX
files pass through without double-wrapping.

## Download a GX for USB

After **Slice model**, select **Download GX** for an Adventurer 4 file with
its thumbnail and metadata. Copy it to a USB drive if you want to open it on
the printer without a network connection. The arrow next to the button opens
**Download G-code** for the plain-text toolpath. Neither download sends or
starts a print. **Send only** is the separate action for network uploads.

In **App → GX job files**, add, remove or move filename tags. The default is
time, filament length and model (`00_22_1.30m_demo-cube-20mm.gx`). For a shorter
name, keep only **Model name**, or put it first and append tags such as material
and layer height. The preview uses the current completed slice; without one it
shows the recorded metadata of a previously sliced 20 mm cube. The same order
applies to GX downloads and to G-code converted for upload. An existing GX
keeps its selected basename on web upload to avoid adding the same tags twice.
Names use ASCII and are limited to 100 characters including `.gx`. Keep a
distinguishing tag in the name if you send different revisions to the printer.

## Format

The legacy GX container is a 58-byte header followed by an 80×60 24-bit BMP
(14,454 bytes), then the unchanged machine G-code from byte offset 14,512.

Header metadata: estimated print time (seconds), right/left filament lengths
(mm), single/dual-extruder type, layer height (micrometres), perimeter count,
print speed (mm/s), platform/nozzle temperatures (°C). AD4 Studio takes the
nominal print speed and wall count from the Cura settings used for the slice,
not from movements or generic converter defaults. The [Adventurer 4 manual,
Build → Details](https://en.fss.flashforge.com/10000/software/635e457a8071d9ccc1c37d1371145d02.pdf#page=10)
describes the preview, duration, amount and type of filament, layer height,
speed and temperatures. It does not specify which file fields the firmware
reads. No new firmware commands or reserved binary fields are used.

`ffadv4manager convert part.gcode --output part.gx` converts locally.
`ffadv4manager upload part.gcode` also converts before uploading.

## G-code annotations

Put optional slicer-produced comments at the beginning of G-code:

```gcode
; estimated printing time (normal mode) = 1h 2m 3s
; filament used [mm] = 1234.50
; layer_height = 0.20
; wall_loops = 3
; print_speed = 45
; bed_temperature = 60
; nozzle_temperature = 205
; filament_type = PLA
; nozzle_diameter = 0.4
; infill_sparse_density = 20
; support_enable = false
; ad4_process_preset = Draft
; thumbnail begin 80x60 1234
; <base64-encoded PNG image, wrapped to multiple commented lines>
; thumbnail end
```

The numeric value following `thumbnail begin` must equal the actual Base64
payload length (1234 above is illustrative). Supported time formats include
`1h 2m 3s`, `HH:MM:SS`, numeric seconds and Cura-style `;TIME:<seconds>`.
Material usage is measured in millimetres; the optional `; filament used [m]`
form is also recognized. The converter composites transparent thumbnail pixels
onto black, rescales to 80×60 and emits a grayscale BMP as widely documented
for legacy FlashForge touchscreen firmware.

When no valid estimate is provided, the GX header holds **zero** to indicate
unknown rather than claiming a one-second print. The CLI does not try to
recalculate the entire print from raw G-code moves. AD4 Studio uses the native
CuraEngine estimate and adds the material, nozzle diameter, infill, support
setting and selected process preset as readable G-code comments. Those
comments and the filename tags do not change the print instructions and are not
promised as separate touchscreen fields.

The preflight compares a known sliced nozzle diameter with the one you
manually enter in **App → GX job files**. A mismatch is a warning; the printer
does not report the physical diameter and the setting does not change the
fixed 0.4 mm slicing profile. Re-slice older jobs if you need the new metadata.

New slices made in AD4 Studio include a rendered preview of the entire plate,
with the camera **30° above the bed** and **45° around the vertical axis**.
Studio renders at 320×240 internally to smooth edges and preserve thin
details, then downsamples to the same 80×60 BMP used by the printer.
The web app stores the image as G-code comments, which are kept on export and
converted to the embedded BMP when downloading or sending GX. Print instructions
are unaffected. Re-slice an older model to add the image; an external G-code
file with no thumbnail still produces a blank BMP.

## Limitations and testing

Compatibility is based on community reverse engineering of xgcode 1.0 and
requires confirmation against a FlashPrint-generated Adventurer 4 GX and
your own printer firmware. A syntactically valid GX does not prove the
touchscreen displays it. Check thumbnails, estimated durations, and filament
usage on the printer **before** relying on those values. Never change nozzle
or bed heater commands just to match metadata comments.

Sources:
- https://github.com/slic3r/Slic3r/issues/4869
- https://github.com/HellEvro/FF_Gcode_to_GX
