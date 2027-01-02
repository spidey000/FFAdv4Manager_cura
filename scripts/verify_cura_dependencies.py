"""Regression cases for the AD4 browser and the pinned native CuraEngine.

Run via verify_native_slicing.py, with a temporary server and no printer.
"""
import json
import math
import re
from statistics import median
import struct

from scripts.verify_cura_catalog import checked_export, verify_catalog
from server.mosaic_slicer import SlicingError, parse_frame, slice_model

MODIFIERS = {"anti_overhang_mesh", "support_mesh", "infill_mesh", "cutting_mesh"}


def overhang():
    # A single closed L-shaped extrusion, with a 32 mm unsupported ledge.
    front = [(x,-12,z) for x,z in [(-20,0),(-12,0),(-12,8),(20,8),(20,10),(-20,10)]]
    vertices = front+[(x,12,z) for x,_,z in front]
    faces = [(0,1,2),(0,2,5),(2,3,4),(2,4,5)]
    faces += [(c+6,b+6,a+6) for a,b,c in faces]
    for i in range(6):
        j = (i+1)%6
        faces.extend([(i,i+6,j+6),(i,j+6,j)])
    return b"AD4 overhang".ljust(80,b" ")+struct.pack("<I",len(faces))+b"".join(
        struct.pack("<12fH",0,0,0,*vertices[a],*vertices[b],*vertices[c],0) for a,b,c in faces)


def support_pitch(gcode, layer=10, feature="SUPPORT"):
    """Measure parallel deposited passes inside the ledge, excluding its outline."""
    body = gcode.split(f";LAYER:{layer}\n", 1)[1].split(";LAYER:", 1)[0]
    selected = False
    positions = set()
    point = None
    for line in body.splitlines():
        if line.startswith(";TYPE:"):
            selected = line == ";TYPE:" + feature
        if not line.startswith(("G0 ", "G1 ")):
            continue
        coords = dict(re.findall(r"([XYE])(-?[\d.]+)", line))
        if not {"X", "Y"} <= coords.keys():
            continue
        x, y = float(coords["X"]), float(coords["Y"])
        inside = -20 < x < -12 if feature == "FILL" else -10 < x < 18
        if (selected and line.startswith("G1 ") and "E" in coords and point
                and inside and abs(point[0] - x) < .001 and abs(point[1] - y) > 15):
            positions.add(x)
        point = x, y
    xs = sorted(positions)
    return median(b - a for a, b in zip(xs, xs[1:])) if len(xs) >= 3 else None


# Native DOM events, including controls that only appear under specific flags.
CONTROLS = """() => {
  const group = app.settings.active_containers, stack = group.containers.extruders[0];
  const field = key => document.querySelector('#sections [name="' + key + '"]');
  const change = el => el.dispatchEvent(new Event('change', {bubbles:true}));
  window.testSettings = {
    edit(values) {
      for (const [k,v] of Object.entries(values)) {
        const input = field(k);
        if (input.disabled) throw Error('Locked setting ' + k);
        if (input.type==='checkbox') input.checked=v;
        else input.value=Array.isArray(v)?JSON.stringify(v):v;
        change(input);
      }
    },
    preset(type,name) {
      const input=document.getElementById('ad4-'+type+'-preset');
      input.value=name;
      if (input.value!==name) throw Error('Unknown preset ' + name);
      change(input);
    },
    reset(k) {field(k).closest('.setting-bar').querySelector('.ad4-setting-reset').click()},
    snapshot() {
      const issue = document.getElementById('ad4-validation').textContent;
      if (issue) throw Error(issue);
      const exported = group.export_settings(), enabled = {};
      const fields = new Map([...document.querySelectorAll('#sections .setting-value > [name]')]
        .map(input => [input.name, input]));
      const descriptors = {...group.containers.global.settings,...stack.settings};
      const same = (left,right) => JSON.stringify(left)===JSON.stringify(right);
      for (const [k,s] of Object.entries(descriptors)) {
        const val=stack.resolve_setting(k), input=fields.get(k);
        enabled[k]=Boolean(stack.is_setting_enabled(k));
        if (!Object.values(exported).some(g=>Object.hasOwn(g,k))) throw Error('Missing '+k);
        for (const g of Object.values(exported)) {
          if (Object.hasOwn(g,k) && !same(g[k],val)) throw Error('Export mismatch '+k);
        }
        if (!input) continue;
        if ((input.closest('.setting').dataset.is_enabled==='true')!==enabled[k])
          throw Error('Enabled mismatch '+k);
        if (input.type==='checkbox' ? input.checked!==val :
            input.type==='number' ? (!input.value || Math.abs(Number(input.value)-val)>.000051) :
            input.value!==(Array.isArray(val)?JSON.stringify(val):String(val)))
          throw Error('Field mismatch '+k+' '+input.value+' vs '+val);
      }
      return {exported,enabled};
    }
  };
}"""


def verify_layer_navigation(browser, base, output):
    """Only a successful new result may open Layers, including on re-slice."""
    from playwright.sync_api import expect

    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page.route("**/api/printer/**", lambda route: route.fulfill(status=503, json={}))
    page.goto(base, wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.ad4EditorState === 'ready'")
    page.locator("#stl-file").set_input_files({
        "name": "overhang.stl", "mimeType": "model/stl", "buffer": overhang(),
    })
    page.wait_for_function("Object.keys(app.gui.model_viewer.models).length === 1")
    page.evaluate("""() => {
      window.readyStats=[];
      document.addEventListener("ad4:new-slice-ready",()=>window.readyStats.push([
        document.getElementById("ad4-v3-time").textContent,
        document.getElementById("ad4-v3-material").textContent
      ]));
    }""")
    start = page.locator("#ad4-v3-run-slice")
    hud = page.locator("#ad4-slice-progress-hud")
    body = page.locator("body")
    page.route("**/api/slice/jobs", lambda r: r.fulfill(status=422, json={"error": "Job rejected"}), times=1)
    start.click()
    expect(hud).to_have_attribute("data-state", "failed")
    expect(body).to_have_attribute("data-ad4-screen", "preview")
    hud.get_by_role("button", name="Dismiss").click()
    expect(hud).to_be_hidden()

    # Hold a simulated job at 100% without a result, then acknowledge Cancel.
    cancelled = False

    def cancel(route):
        nonlocal cancelled
        cancelled = True
        route.fulfill(json={"cancelled": True})

    page.unroute("**/api/slice/jobs")
    page.route("**/api/slice/jobs", lambda r: r.fulfill(status=202, json={"job_id": "pending"}), times=1)
    page.route("**/api/slice/progress?job_id=pending", lambda r: r.fulfill(
        json={"state": "cancelled" if cancelled else "running", "stage": "Finishing", "percent": 100}))
    page.route("**/api/slice/cancel", cancel, times=1)
    start.click()
    expect(hud).to_contain_text("Finishing")
    expect(body).to_have_attribute("data-ad4-screen", "preview")
    hud.get_by_role("button", name="Cancel").click()
    expect(hud).to_have_attribute("data-state", "cancelled")
    assert cancelled and page.evaluate("window.readyStats") == []
    expect(body).to_have_attribute("data-ad4-screen", "preview")

    # The next two jobs use the real API. Never click the Layers tab.
    page.evaluate(CONTROLS)
    layers = []
    for count, name in enumerate(["", "builtin:0.30"], 1):
        if count > 1:
            page.locator("#ad4-v3-nav-file").click()
        page.evaluate("name => testSettings.preset('process',name)", name)
        page.evaluate("testSettings.edit({support_enable:true, support_infill_rate:30, support_infill_angles:[0]})")
        start.click()
        expect(body).to_have_attribute("data-ad4-screen", "sliced", timeout=60000)
        expect(page.locator("#ad4-v3-nav-slice")).to_have_attribute("aria-pressed", "true")
        page.wait_for_function("AD4GCodePreview.count > 1")
        stats = page.evaluate("window.readyStats")
        assert len(stats) == count and all("—" not in label for label in stats[-1]), stats
        rendered = page.evaluate("AD4GCodePreview.count")
        gcode = page.evaluate("app.gui.slicer.exported_gcode")
        assert rendered == gcode.count(";LAYER:")
        assert math.isclose(support_pitch(gcode), 40/30, abs_tol=.002)
        layers.append(rendered)
    assert layers[0] > layers[1]
    assert stats[0] != stats[1]
    expect(hud).to_be_hidden()
    expect(page.locator("#notifications")).not_to_contain_text("Job rejected")
    expect(page.locator("#ad4-viewer-error")).to_be_hidden()
    page.screenshot(path=str(output / "layers-automatic.png"))
    page.close()
    print("Automatic Layers on mobile:", layers, "failed/cancelled jobs stayed in Preview", flush=True)


def verify_dependencies(browser, base, output, *, all_settings=False):
    """Exercise preset changes, scoped manual values and the actual deposited pitch."""
    from playwright.sync_api import expect

    page = browser.new_page(viewport={"width": 390, "height": 844})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/api/printer/**", lambda route: route.fulfill(status=503, json={}))
    page.goto(base, wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.ad4EditorState === 'ready'")
    page.evaluate(CONTROLS)
    report = {}
    model = overhang()
    (output / "support-overhang.stl").write_bytes(model)

    def edit(**values):
        page.evaluate("v => testSettings.edit(v)", values)

    def preset(process="", material=None):
        page.evaluate("v => testSettings.preset('process',v)", process)
        if material is not None:
            page.evaluate("v => testSettings.preset('material',v)", material)

    def reset(key):
        page.evaluate("k => testSettings.reset(k)", key)

    def snapshot(**expected):
        state = page.evaluate("testSettings.snapshot()")
        assert len(state["enabled"]) == 710
        for key, value in expected.items():
            got = state["exported"]["global"][key]
            if isinstance(value, float):
                assert math.isclose(value, got, abs_tol=1e-8), (key, value, got)
            else:
                assert value == got, (key, value, got)
        return state

    def native(name, state, pitch=None, *, via_api=False, feature="SUPPORT", layer=10):
        settings = state["exported"]
        data = checked_export(settings)
        if via_api:
            with page.expect_response(lambda response: response.url.endswith("/api/slice/jobs")) as receipt:
                page.evaluate("""bytes => app.gui.slicer.slice(
                    Uint8Array.from(bytes).buffer, "overhang.stl")""", list(model))
            assert receipt.value.status == 202
            sent, normalized = parse_frame(receipt.value.request.post_data_buffer)
            assert sent == model
            for group in settings:
                assert normalized[group] == data[group], (name, group)
            gcode = page.evaluate("app.gui.slicer.exported_gcode")
        else:
            result = slice_model(model, data)
            assert result.filament_mm > 0 and result.seconds > 0
            gcode = result.gcode
        measured = support_pitch(gcode, layer, feature)
        if pitch is not None:
            if pitch == 0:
                assert measured is None and ";TYPE:" + feature + "\n" not in gcode.split(f";LAYER:{layer}\n")[1].split(";LAYER:")[0]
            else:
                assert measured and math.isclose(measured, pitch, abs_tol=.002), (name, measured, pitch)
        report[name] = {"layers": gcode.count(";LAYER:"), "feature": feature, "layer": layer,
                        "pitch_mm": measured, "expected_mm": pitch, "via_api": via_api,
                        "support_line_distance": settings["global"]["support_line_distance"]}
        return gcode

    initial = snapshot(speed_print=40, speed_travel=80, layer_height=.2, top_layers=4,
                       material_diameter=1.75, material_print_temperature_layer_0=210)
    assert page.locator('#sections [name="material_diameter"]').is_disabled()
    preset("builtin:0.30")
    draft = snapshot(layer_height=.3, top_layers=3, bottom_layers=3, initial_bottom_layers=3,
                     infill_sparse_thickness=.3, support_infill_sparse_thickness=.3)
    native("draft", draft)
    preset(material="")
    assert initial == snapshot()

    page.get_by_role("navigation", name="Main sections").get_by_role("button", name="Print", exact=True).click()
    page.get_by_role("button", name="Support", exact=True).click()
    page.locator('#sections > .section[data-category_id="support"] .section-title-container').click()
    page.locator('#sections [name="support_enable"]').check()
    edit(support_infill_angles=[0])
    native("support-15", snapshot(support_infill_rate=15, support_line_distance=40/15), 40/15, via_api=True)
    density = page.locator('#sections [name="support_infill_rate"]')
    distance = page.locator('#sections [name="support_line_distance"]')
    density.fill("30")
    expect(distance).to_have_value("1.3333")
    assert page.evaluate("app.gui.slicer.exported_gcode === null")
    expect(page.locator("#ad4-slice-progress-hud")).to_be_hidden()
    density.press("Tab")
    expect(distance).to_be_hidden()
    page.get_by_role("button", name="Advanced", exact=True).click()
    expect(distance).to_be_hidden()
    page.get_by_role("button", name="Expert", exact=True).click()
    expect(distance).to_be_visible()
    page.screenshot(path=str(output / "support-density.png"))
    supported = snapshot(support_line_distance=40/30, support_initial_layer_line_distance=40/30,
                         support_roof_density=100, support_bottom_density=100)
    native("support-30", supported, 40/30, via_api=True)
    edit(support_line_distance=2, support_infill_rate=10)
    expect(page.locator("#ad4-check-support_infill_rate")).to_contain_text("is fixed")
    native("manual", snapshot(support_line_distance=2, support_initial_layer_line_distance=2), 2)
    reset("support_line_distance")
    native("inherited", snapshot(support_line_distance=4, support_initial_layer_line_distance=4), 4)
    edit(support_infill_rate=0)
    off = snapshot(support_line_distance=0, support_initial_layer_line_distance=0)
    assert not off["enabled"]["support_infill_angles"]
    native("support-0", off, 0, via_api=True)
    edit(support_infill_rate=30, support_pattern="grid")
    native("grid", snapshot(support_line_distance=80/30), 80/30)
    edit(support_pattern="triangles")
    native("triangles", snapshot(support_line_distance=4), 4)
    edit(support_pattern="zigzag", line_width=.5)
    native("wide", snapshot(support_line_width=.5, support_line_distance=50/30), 50/30)
    reset("line_width")
    edit(support_interface_enable=True, support_interface_pattern="lines", support_interface_angles=[0])
    native("roof-100", snapshot(support_roof_line_distance=.4), .4, feature="SUPPORT-INTERFACE", layer=35)
    edit(support_interface_density=50)
    roof = snapshot(support_roof_density=50, support_bottom_density=50, support_roof_line_distance=.8,
                    support_bottom_line_distance=.8)
    native("roof-50", roof, .8, feature="SUPPORT-INTERFACE", layer=35)
    edit(support_roof_density=25, support_z_distance=.25)
    roof = snapshot(support_roof_line_distance=1.6, support_bottom_line_distance=.8,
                    support_top_distance=.25, support_bottom_distance=.25)
    native("roof-25", roof, 1.6, feature="SUPPORT-INTERFACE", layer=35)
    reset("support_infill_rate")
    edit(support_structure="tree")
    snapshot(support_infill_rate=0, support_line_distance=0)

    preset()
    edit(wall_thickness=1.6, layer_height=.3)
    snapshot(wall_line_count=4, top_layers=3, bottom_layers=3)
    edit(wall_line_count=2, wall_thickness=1.2)
    snapshot(wall_line_count=2)
    reset("wall_line_count")
    snapshot(wall_line_count=3)
    edit(infill_sparse_density=40, infill_angles=[0])
    native("fill-40", snapshot(infill_pattern="lines", infill_line_distance=1), 1, feature="FILL")
    expect(page.locator("#ad4-check-infill_randomize_start_location")).to_have_text("")
    edit(infill_randomize_start_location=True)
    expect(page.locator("#ad4-check-infill_randomize_start_location")).to_contain_text("Check this option")
    reset("infill_randomize_start_location")
    edit(infill_sparse_density=100)
    full = native("fill-100", snapshot(top_layers=0, bottom_layers=999999), 0, feature="FILL")
    assert ";TYPE:SKIN" in full.split(";LAYER:10\n")[1].split(";LAYER:")[0]
    edit(infill_sparse_density=0)
    empty = snapshot(infill_line_distance=0)
    assert not empty["enabled"]["infill_before_walls"] and not empty["enabled"]["infill_pattern"]
    assert ";TYPE:FILL" not in native("fill-0", empty, 0, feature="FILL")

    preset()
    for key in ("print_sequence", "user_defined_print_order_enabled"):
        expect(page.locator(f'#sections [name="{key}"]')).to_be_disabled()
    for key, value, child, limit in (
        ("speed_print", 5, "speed_travel_layer_0", 100),
        ("speed_wall", 40, "speed_wall_x", 65),
        ("acceleration_layer_0", 1000, "acceleration_travel_layer_0", 1200),
    ):
        edit(acceleration_enabled=True)
        edit(**{key: value})
        expect(page.locator("#ad4-check-" + child)).to_contain_text(f"Maximum {limit}")
        reset(key)
        reset("acceleration_enabled")
    assert snapshot() == initial
    edit(speed_print=60, speed_travel=90, material_bed_temperature=58, material_bed_temperature_layer_0=60,
         cool_fan_full_at_height=1.1, adhesion_type="brim", brim_width=12)
    thermal = snapshot(speed_infill=60, speed_wall=30, speed_support=36, speed_travel_layer_0=15,
                       material_bed_temperature=58, material_bed_temperature_layer_0=60,
                       cool_fan_full_layer=6, brim_line_count=30)
    gcode = native("temperature", thermal)
    assert "M140 S60" in gcode and "M140 S58" in gcode
    preset()
    snapshot(speed_print=40, material_bed_temperature=58)
    preset(material="")
    assert initial == snapshot()
    # A material profile owns cooling. Height belongs to the process.
    preset("builtin:0.30")
    edit(support_enable=True, support_infill_rate=30, support_pattern="zigzag", support_infill_angles=[0],
         cool_fan_full_at_height=1.1, material_bed_temperature=58, material_bed_temperature_layer_0=60)

    def save(kind, name):
        page.evaluate("""([kind,name]) => {
          document.getElementById("ad4-preset-type").value=kind;
          document.getElementById("ad4-preset-name").value=name;
          document.getElementById("ad4-save-preset").click();
        }""", [kind, name])
        expect(page.locator("#ad4-" + kind + "-preset")).to_have_value(name)

    def library():
        return page.evaluate("JSON.parse(AD4Profiles.export())")

    save("material", "Warm bed")
    save("process", "Draft support")
    profiles = library()
    assert profiles == {
        "version": 2,
        "process": [{"name": "Draft support", "values": {
            "layer_height": .3, "layer_height_0": .3, "support_enable": True,
            "support_infill_rate": 30, "support_pattern": "zigzag", "support_infill_angles": [0],
        }}],
        "material": [{"name": "Warm bed", "values": {
            "material_bed_temperature": 58, "material_bed_temperature_layer_0": 60,
            "cool_fan_full_at_height": 1.1,
        }}],
    }
    native("saved-draft", snapshot(cool_fan_full_layer=4, support_line_distance=40/30), 40/30)
    edit(support_line_distance=2)
    save("process", "Locked distance")
    edit(support_infill_rate=12, support_line_distance=3)
    reset("support_line_distance")
    snapshot(support_line_distance=2)
    reset("support_line_distance")
    snapshot(support_line_distance=40/12)
    preset("Locked distance")
    assert page.locator("#ad4-source-support_line_distance").text_content() == "Profile"
    preset("Draft support")
    snapshot(support_line_distance=40/30, material_bed_temperature=58)
    edit(support_infill_rate=15)
    assert page.locator("#ad4-source-support_infill_rate").text_content() == "Manual"
    snapshot(support_line_distance=40/15)
    reset("support_infill_rate")
    snapshot(support_line_distance=40/30)
    preset()
    snapshot(cool_fan_full_layer=6, material_bed_temperature=58, support_enable=False,
             support_infill_rate=15, support_line_distance=40/15)
    preset("Draft support", "")
    snapshot(cool_fan_full_layer=2, material_bed_temperature=55, support_line_distance=40/30)

    # A half-typed value must never send a job, even within the debounce window.
    submitted = []
    page.route("**/api/slice/**", lambda route: (submitted.append(route.request.url), route.abort()))
    failure = page.evaluate("""async () => {
      const field = document.querySelector('#sections [name="support_infill_rate"]');
      field.value='';
      field.dispatchEvent(new Event('input',{bubbles:true}));
      try { await app.gui.slicer.slice(new Uint8Array(84),'invalid.stl'); }
      catch (error) { return error.message; }
    }""")
    assert not submitted and "number" in failure, (failure, submitted)
    page.unroute("**/api/slice/**")
    reset("support_infill_rate")
    snapshot(support_line_distance=40/30)
    edit(support_infill_sparse_thickness=.3, layer_height=.32)
    expect(page.locator("#ad4-validation")).to_contain_text("Minimum 0.32")
    reset("support_infill_sparse_thickness")
    snapshot(support_infill_sparse_thickness=.32)
    expect(page.locator("#ad4-check-support_infill_sparse_thickness")).to_contain_text("Recommended")
    edit(infill_sparse_thickness=0)
    expect(page.locator("#ad4-validation")).to_contain_text("cannot calculate")
    reset("infill_sparse_thickness")
    snapshot(infill_sparse_thickness=.32)
    preset(material="")
    assert initial == snapshot()

    # Profiles are typed data. No executable expressions or hardware overrides.
    for bad in ({"layer_height": .4}, {"layer_height_0": .4}, {"speed_wall_x": 80},
                {"print_sequence": "one_at_a_time"}, {"user_defined_print_order_enabled": True},
                {"machine_width": 250}, {"support_infill_rate": "=1+2"}, {"support_pattern": "unknown"},
                {"support_infill_angles": [1.5]}, {"support_extruder_nr": 1}, {"material_diameter": 1.8}):
        rejected = page.evaluate("""values=>{
          try { AD4Profiles.import({version:2,process:[{name:"Bad",values}],material:[]}); }
          catch { return true; }
          return false;
        }""", bad)
        assert rejected, bad
    page.once("dialog", lambda dialog: dialog.accept())
    page.evaluate("x=>AD4Profiles.import(x)", profiles)
    assert library() == profiles
    preset("Draft support", "Warm bed")
    native("reimported", snapshot(support_line_distance=40/30, cool_fan_full_layer=4,
                                  material_bed_temperature=58), 40/30, via_api=True)

    # Simulate the old resolved snapshot and verify that the original stays intact.
    old = {"version": 1, "process": [{"name": "Legacy", "values": {
        **initial["exported"]["global"], "support_enable": True, "support_infill_rate": 30,
    }}], "material": []}
    page.evaluate("x=>localStorage.setItem('ffadv4-mosaic-custom-presets-v1', JSON.stringify(x))", old)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.ad4EditorState === 'ready'")
    page.evaluate(CONTROLS)
    assert library() == profiles
    page.evaluate("document.getElementById('ad4-review-legacy').click()")
    dialog = page.locator("#ad4-profile-review")
    expect(dialog.locator('[data-setting="support_infill_rate"]')).to_be_checked()
    expect(dialog.locator('[data-setting="support_line_distance"]')).not_to_be_checked()
    dialog.get_by_role("button", name="Replace local profiles").click()
    assert page.evaluate("JSON.parse(localStorage.getItem('ffadv4-mosaic-custom-presets-v1'))") == old
    preset("Legacy")
    snapshot(support_line_distance=40/30, support_initial_layer_line_distance=40/30)
    edit(support_infill_angles=[0])
    native("legacy", snapshot(support_infill_rate=30), 40/30)

    preset()
    edit(support_enable=True, support_infill_rate=30, support_infill_angles=[0],
         support_infill_density_multiplier_initial_layer=2)
    native("first-layer", snapshot(support_initial_layer_line_distance=40/30), 20/30, layer=0)
    edit(support_skip_some_zags=True)
    snapshot(support_line_distance=40/30, support_initial_layer_line_distance=40/30, support_zag_skip_count=15)
    edit(support_infill_rate=0)
    native("zero-zigzag", snapshot(support_zag_skip_count=0, support_line_distance=0), 0)
    preset(material="")
    # Some profile literals intentionally override a Cura definition. Opting
    # into the definition persists a marker, never user-provided Python.
    def follow(key):
        page.evaluate("""k => document.querySelector(
          '[data-setting_id="'+k+'"] > .setting-bar .ad4-setting-help-trigger').click()""", key)
        page.get_by_role("button", name="Use Cura formula").click()
        expect(page.locator("#ad4-source-" + key)).to_have_text("Auto")

    follow("material_bed_temperature_layer_0")
    follow("material_print_temperature_layer_0")
    follow("speed_layer_0")
    edit(speed_print=60, material_print_temperature=200, material_bed_temperature=58)
    snapshot(speed_layer_0=30, material_print_temperature_layer_0=200, material_bed_temperature_layer_0=58)
    save("material", "Linked temperatures")
    saved = library()["material"][-1]
    assert saved["values"]["material_bed_temperature_layer_0"] == "@cura"
    preset(material="")
    assert initial == snapshot()
    preset(material="Linked temperatures")
    edit(material_bed_temperature=56)
    snapshot(material_bed_temperature_layer_0=56, material_print_temperature_layer_0=200)
    reset("material_bed_temperature_layer_0")
    snapshot(material_bed_temperature_layer_0=55)
    preset(material="")

    # An imported combination which triggers a divide-by-zero in another
    # formula must not poison the current selection or either cache.
    page.once("dialog", lambda dialog: dialog.accept())
    page.evaluate("""()=>AD4Profiles.import({version:2,material:[],process:[
       {name:"Broken",values:{infill_sparse_thickness:0, speed_print:61}}
    ]})""")
    preset("builtin:0.30")
    preset("Broken")
    expect(page.locator("#ad4-process-preset")).to_have_value("builtin:0.30")
    expect(page.locator("#ad4-preset-note")).to_contain_text("Previous values restored")
    snapshot(layer_height=.3, top_layers=3, infill_sparse_thickness=.3, speed_print=40)
    preset()
    for flag in sorted(MODIFIERS):
        preset()
        edit(**{flag: True})
        data = checked_export(snapshot()["exported"])
        try:
            slice_model(model, data)
        except SlicingError as exc:
            assert "no printable layers" in str(exc), (flag, exc)
        else:
            raise AssertionError(f"Modifier-only model was accepted: {flag}")
    page.get_by_role("button", name="Print", exact=True).click()
    page.evaluate("testSettings.edit({speed_print:48,cool_fan_speed:70})")
    page.once("dialog", lambda dialog: dialog.accept("Button process"))
    page.locator("#ad4-settings-save").click()
    page.once("dialog", lambda dialog: dialog.accept("Button material"))
    page.locator("#ad4-material-save").click()
    saved = library()
    assert saved["process"][-1]["values"]["speed_print"] == 48
    assert "cool_fan_speed" not in saved["process"][-1]["values"]
    assert saved["material"][-1]["values"]["cool_fan_speed"] == 70
    assert "speed_print" not in saved["material"][-1]["values"]
    page.screenshot(path=str(output / "scoped-profile-buttons.png"), full_page=True)
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#ad4-settings-reset").click()
    snapshot(speed_print=40, cool_fan_speed=70)
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#ad4-material-reset").click()
    snapshot(speed_print=40, cool_fan_speed=100)
    if all_settings:
        verify_catalog(page, output)
    assert not errors, errors
    (output / "dependencies.json").write_text(json.dumps(report, indent=2))
    print("Cura dependency checks:", report, flush=True)
    page.close()
