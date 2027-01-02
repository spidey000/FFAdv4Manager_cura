"""Exercise restoration against real IndexedDB, Cura profiles and the Mosaic viewer."""
import os

from playwright.sync_api import sync_playwright


with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME_BIN") or None,
        args=["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader"],
    )
    page = browser.new_page()
    page.goto(os.getenv("AD4_TEST_URL", "http://127.0.0.1:8123/FFAdv4Manager_cura/"), wait_until="domcontentloaded")
    page.wait_for_function("""() => document.body.dataset.ad4EditorState === 'ready' &&
        (!globalThis.__AD4_STATIC_PREVIEW__ || app.gui.slicer.exported_gcode)""")
    page.evaluate("""async () => {
      const {model_viewer: viewer, last_slice: storage, slicer} = app.gui;
      const profile = app.settings.active_containers;
      for (const id of Object.keys(viewer.models)) viewer.ad4_delete_model(id);
      const data = new ArrayBuffer(134);
      new DataView(data).setUint32(80, 1, true);
      new Float32Array(data, 84, 12).set([0,0,1, 0,0,0, 10,0,0, 0,10,5]);
      const mesh = await viewer.load_model(data, 'stl', 'current.stl');
      const hash = await crypto.subtle.digest('SHA-256', viewer.export_stl());
      const context = {
        models: [{data, type:'stl', name:'saved.stl', position:mesh.position.toArray(),
                  rotation:mesh.rotation.toArray(), scale:mesh.scale.toArray()}],
        stlHash: Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join(''),
        prefs:profile.export_prefs(), settings:profile.export_settings(),
      };
      const info = {id:'saved', name:'saved.gcode', createdAt:Date.now(), centered:true, width:220, depth:200};
      await storage.saveLastSlice(info, ';LAYER:0', context);
      context.settings.global.layer_height = context.settings.global.layer_height === 0.2 ? 0.21 : 0.2;
      await storage.saveLastSlice({...info, id:'mismatch'}, ';LAYER:1', context);
      const restore = id => storage.restoreLastSlice(app, id, {replace:true});
      const before = JSON.stringify(profile.export_prefs());
      function checkOriginal() {
        if (viewer.models[mesh.uuid]?.mesh !== mesh || Object.keys(viewer.models).length !== 1 ||
            slicer.exported_gcode || mesh.position.x !== 12 || JSON.stringify(profile.export_prefs()) !== before)
          throw Error('Workspace lost or stale G-code active');
      }
      const pending = restore('saved');
      mesh.position.x = 12;
      if (await pending) throw Error('Overwrote an edit during the IndexedDB read');
      checkOriginal();
      if (await restore('mismatch')) throw Error('Accepted mismatched Cura settings');
      checkOriginal();
      document.addEventListener('ad4:profiles-restored', () => slicer.cancel_slice(), {once:true});
      if (await restore('saved')) throw Error('Ignored late invalidation');
      checkOriginal();
      if (!await restore('saved') || slicer.exported_gcode !== ';LAYER:0' ||
          viewer.models[mesh.uuid] || viewer.models[viewer.focused]?.name !== 'saved.stl')
        throw Error('Verified job did not replace the current plate');
    }""")
    browser.close()
