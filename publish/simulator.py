"""Attach the browser simulator to main's generated frontend, never to its source."""

import os
from pathlib import Path
import shutil


def replace_once(filename, before, after):
    path = Path(filename)
    text = path.read_text(encoding="utf-8")
    if text.count(before) != 1:
        raise SystemExit(f"Incompatible main: expected one {before!r} in {path}")
    path.write_text(text.replace(before, after), encoding="utf-8")


rev = os.environ["GITHUB_SHA"][:8]
for asset in ("ad4-ui-demo.js", "ad4-ui-demo.css"):
    shutil.copyfile(Path(__file__).with_name(asset), Path("public") / asset)
requests = f'<script src="ad4-requests.js?rev={rev}"></script>'
replace_once(
    "public/index.html", requests,
    f'<link rel="stylesheet" href="ad4-ui-demo.css?rev={rev}">'
    f'<script src="ad4-ui-demo.js?rev={rev}"></script>' + requests,
)

# Expose main's sample model alongside slicing, not instead of it.
replace_once("public/ad4-v3.js", "staticPreview?demoModel:runSlice", "demoModel,runSlice")
replace_once("public/ad4-v3.js", 'apiStamp.textContent = "API v" + info.version + rev;',
             'apiStamp.textContent = "API · simulated";')
replace_once("public/ad4-studio.js", 'state.location === "server"', 'state.location === "demo"')
replace_once("public/ad4-studio.js", "CuraEngine ready · server", "Simulated slicing · no CuraEngine")
replace_once("src/gui/slicer.mjs", 'payload.engine !== "server"', 'payload.engine !== "demo"')
replace_once("src/gui/slicer.mjs", "if (globalThis.__AD4_STATIC_PREVIEW__ !== true) {",
             "if (!globalThis.__AD4_UI_DEMO__) {")

# Image sources bypass fetch. Use the local SVG even when the camera is opened.
camera = "globalThis.AD4DemoBackend.cameraImage"
replace_once("public/ad4-live-job.js", '"./api/printer/camera/live"', camera)
replace_once("public/ad4-manager.js", 'root+"/camera/live"', camera)
replace_once("public/ad4-manager.js", 'root+"/timelapses/frame?id="+encode(item.id)+"&index=0"', camera)
replace_once("public/ad4-manager.js", "Live camera streaming via protected server", "Simulated camera preview")
