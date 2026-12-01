# Changelog

All notable changes to Maya GLB I/O are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/), and this project adheres to
[Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-02

Thanks to **Vadim Rychkov** ([@Snuux](https://github.com/Snuux)), who fixed and extended the
plugin in his fork for [bmaya-cli](https://github.com/Snuux/bmaya-cli) (AI agents driving
Maya). His changes are merged here, so everyone gets them.

### Fixed — Export
- **Rigged characters bind in the right place in engines.** Inverse bind matrices were
  written transposed.
- Scenes in metres, millimetres or inches export at their real size.
- Animation is sampled from each node's matrix, so constraints, IK, expressions and driven
  keys export. Constraints, IK handles and effectors are no longer written as empty nodes.
- Every UV set exports: the current one as TEXCOORD_0, the others as TEXCOORD_1, 2...
- A missing texture file no longer stops an export (warning, map left out).

### Fixed — Import
- Dragging a .glb into Maya no longer wraps the whole scene (UI included) in a namespace.
- Animations that overlap in time are laid out one after another, each with a time slider
  bookmark; keys land on whole frames.
- Undoing an import with morph targets no longer leaves a stray mesh.
- A missing texture file no longer stops an import.

### Added
- Names Maya can't hold (`Bone.001`, `mixamorig:Hips`, non-ASCII...) are kept and written
  back on export, for nodes, materials and morph targets.
- Draco-compressed meshes keep their skin on import.
- CUBICSPLINE animation keeps its tangents on import.
- Export option **Reduce keys** (on by default): a hold or an even move is two keys, not one
  per frame.
- Several named animation clips in one file (script options `clips`, `frameRange`,
  `animationName`).
- `MAYA_GLB_IO_OFFLINE=1` turns off the update check and the decoder download.
- The Draco decoder installs into the plug-in's own folder.

## [1.0.3] - 2026-12-02

### Changed
- **Tidier GLB I/O menu.** *Import...* and *Export...* now run straight away with your saved
  options; click the **□** option box next to each to change them (Maya-style option windows
  with Import/Export · Apply · Close). Material Variants Switch and Install Draco Decoder moved
  under **Tools**. The separate Import / Export Preferences entries are gone.

### Added
- **Normal maps are: OpenGL / DirectX** export option. glTF is always OpenGL; pick DirectX
  if your scene uses DirectX-style maps (e.g. taken from Unreal) and the export writes a
  green-flipped copy. Your files on disk are not touched.
- The update popup now lists **what's new** in the latest release.

### Fixed — Import
- Meshes are now **welded** on import (glTF splits vertices at every UV seam / hard edge;
  some files split every triangle). The file's normals become Maya **hard / soft edges**,
  so models shade like the file instead of faceted or fully smoothed. Skinning and
  blendshapes are re-mapped to the welded vertices.

## [1.0.2] - 2026-12-02

### Fixed — Export
- **Unreal / other engines showed black or wrong materials.** When a map was plugged into
  a slot, the export wrote Maya's evaluated slot value (often 0) as the glTF factor, and
  glTF multiplies factor × map. A plugged slot now exports factor 1.0 (OpenPBR: the Base
  Weight).
- **Roughness map came back in Metalness.** A roughness-only map with metalness 0 now
  exports `metallicFactor: 0`, and import no longer wires a map channel whose factor is 0
  (OpenPBR, StingrayPBS, Arnold).
- **Streaky normal maps in Unreal.** Meshes are now welded (one vertex per unique
  position + normal + UV + colour) instead of three loose vertices per triangle, and the
  wrong per-triangle tangents are no longer written — engines build MikkTSpace tangents,
  the space Substance & co. bake in. Smaller files too.
- **Hard edges / locked normals** now export exactly as Maya shows them (per face-vertex
  normals instead of one averaged normal per vertex).
- Normal map found on whichever normal slot is actually plugged (Normal Camera or
  Geometry Normal).

### Added — Export (OpenPBR)
- Every OpenPBR map with a glTF slot is now exported: Specular Color / Weight
  (`KHR_materials_specular`), Specular IOR (`KHR_materials_ior`), Coat
  (`KHR_materials_clearcoat`), Fuzz (`KHR_materials_sheen`), Transmission
  (`KHR_materials_transmission` + `KHR_materials_volume`), Thin Film
  (`KHR_materials_iridescence`), Anisotropy (`KHR_materials_anisotropy`).
- Specular factors are always written in full — Unreal reads a missing
  `specularColorFactor` as black.
- Maps with no glTF slot (e.g. a Specular Weight map) export their value and print a
  warning naming the map.

### Fixed — Import
- Non-glass `KHR_materials_ior` now sets OpenPBR Specular IOR.

## [1.0.1] - 2026-06-22

### Added
- **In-plugin update check** — tells you inside Maya when a newer release is available
  (automatic once per day on load, fail-silent offline), plus a
  *GLB I/O → Check for Updates...* menu item.

### Changed
- Renamed the top menu to **GLB I/O**.
- Plug-in now reports its correct version in the Plug-in Manager.
- The landing page offers a direct one-click download of the release zip; install docs
  point at the release installer.

## [1.0.0] - 2026-06-03

First public release — a complete, free, MIT-licensed glTF 2.0 importer **and** exporter for
Autodesk Maya 2022+.

### Added — Import
- `.glb` (binary) and `.gltf` (+ external `.bin`) import, auto-detected.
- Full node hierarchy; multi-mesh and multi-primitive (per-material) meshes.
- UVs (correct V-flip), vertex colors, and UV-derived tangents.
- Drop-to-floor toggle and a clean-import bake that removes leftover root scale / junk nodes.
- Namespace-safe import (auto-flattens Maya's File > Import namespace wrapping).
- Automatic unit conversion (glTF metres → Maya scene units).
- Per-import shader target: openPBR / StingrayPBS / Arnold / Maya Phong.
- PBR materials: base color, metallic-roughness, normal, ambient occlusion, emissive.
- Emissive with `KHR_materials_emissive_strength` and tunable emission luminance (nits).
- Transparency (alpha BLEND / MASK).
- `KHR_materials_transmission` + `_ior` + `_volume` → refractive glass.
- `KHR_materials_clearcoat`, `_sheen`, `_anisotropy`, `_iridescence`, `_specular`.
- Full legacy `KHR_materials_pbrSpecularGlossiness` (diffuse + spec/gloss).
- `KHR_materials_variants` → live "Material Variant" dropdown in the Channel Box / Attribute Editor
  (scriptJob-driven, pre-warmed for instant switching).
- Skinning (joints + skinCluster, bulk weights) and skeletal animation (with euler unrolling, fps
  mapping).
- Morph targets / blendshapes with animated weights.
- Cameras (perspective + orthographic) and `KHR_lights_punctual` (directional / point / spot).
- `KHR_draco_mesh_compression` decode (auto-installs the DracoPy decoder once).
- `KHR_mesh_quantization` dequantization.

### Added — Export
- `.glb` and `.gltf` (+ external `.bin`); selection or whole scene.
- Materials → glTF metallic-roughness (from openPBR / StingrayPBS / aiStandardSurface / lambert /
  blinn / phong); embedded or referenced textures.
- Node hierarchy + transforms (pivots baked; roots carry world transform).
- Skinning export (joints + inverse-bind matrices + JOINTS_0 / WEIGHTS_0).
- Animation export (animCurves → samplers) and morph-target export (blendShapes → glTF morph
  targets + weights).
- Faithful round-trip with the importer.

### Added — UX / install
- Top-level **GLB I/O** menu and File > Import file translator with an options panel.
- Import and Export Preferences windows; one-time Draco-decoder installer.
- Drag-and-drop `install.py`, a Maya module `.mod`, and Plug-in Manager loading.

[1.1.0]: https://github.com/annomodtutorials/maya-glb-io/releases/tag/v1.1.0
[1.0.3]: https://github.com/annomodtutorials/maya-glb-io/releases/tag/v1.0.3
[1.0.2]: https://github.com/annomodtutorials/maya-glb-io/releases/tag/v1.0.2
[1.0.1]: https://github.com/annomodtutorials/maya-glb-io/releases/tag/v1.0.1
[1.0.0]: https://github.com/annomodtutorials/maya-glb-io/releases/tag/v1.0.0
