"""Maya surface shader -> glTF PBR MaterialDef (the inverse of the importer's
_materials/* builders).

Public entry:
    shader_to_material_def(shader_node, name, image_cache, options) -> MaterialDef

Supported source shaders (best-effort — unknown types fall back to a sensible
default + a warning, never a crash):

  openPBRSurface (Maya 2025+)
      baseColor / baseMetalness / specularRoughness / geometryNormal /
      emissionColor (+ emissionLuminance gate) / geometryOpacity
  StingrayPBS (shaderFXPlugin)
      TEX_color_map / TEX_normal_map / TEX_metallic_map / TEX_roughness_map /
      TEX_emissive_map / TEX_ao_map, gated by use_*_map booleans; scalar
      base_color / metallic / roughness / emissive factors.
  aiStandardSurface (Arnold / mtoa)
      baseColor / metalness / specularRoughness / normalCamera (via
      aiNormalMap / bump2d) / emissionColor (+ emission gate) / opacity
  lambert / blinn / phong (Maya legacy)
      color / normalCamera / transparency -> baseColor + normal + alpha.
      Blinn/Phong specular roughness is approximated from cosinePower /
      eccentricity. Metalness defaults to 0 (these are dielectric models).

Texture resolution: each material slot follows the Maya `file` node feeding it
(via its `fileTextureName`). We don't bake or re-channel-pack — a single Maya
`file` driving baseColor becomes one glTF baseColorTexture pointing at that same
image file. glTF's combined metallic-roughness (B=metal, G=rough) is emitted as
ONE texture only if BOTH metal and rough trace back to the *same* file node
(common for already-packed ORM maps); otherwise whichever single channel has a
texture wins and the other falls back to its factor.

The caller supplies an `image_cache` dict so identical file paths dedupe to one
ImageRef across all materials in the export.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from maya import cmds

from maya_glb_io import _glb_export as GX


# ---------------------------------------------------------------------------
# Public entry
# ---------------------------------------------------------------------------

def shader_to_material_def(shader, name, image_cache, options=None):
    # type: (str, str, dict, Optional[dict]) -> GX.MaterialDef
    """Read a Maya surface shader node and produce a glTF MaterialDef.

    `image_cache` maps normalized-abspath -> GX.ImageRef so textures dedupe.
    `options` may carry export flags (currently unused here but threaded for
    future use, e.g. forcing alpha modes).
    """
    options = options or {}
    mdef = GX.MaterialDef(name=name)

    if not shader or not cmds.objExists(shader):
        _warn("material '%s' has no source shader; emitting default" % name)
        return mdef

    node_type = cmds.nodeType(shader)

    try:
        if node_type == "openPBRSurface":
            _from_openpbr(shader, mdef, image_cache)
        elif node_type == "StingrayPBS":
            _from_stingray(shader, mdef, image_cache)
        elif node_type == "aiStandardSurface":
            _from_arnold(shader, mdef, image_cache)
        elif node_type in ("lambert", "blinn", "phong", "phongE", "anisotropic"):
            _from_legacy(shader, node_type, mdef, image_cache)
        else:
            _warn(
                "unsupported shader type '%s' on '%s'; exporting a best-effort "
                "default material" % (node_type, shader)
            )
            _from_generic(shader, mdef, image_cache)
    except Exception as exc:  # never let one bad shader abort the export
        _warn("failed reading shader '%s' (%s): %s — using defaults"
              % (shader, node_type, exc))

    # A map in the color slot replaces the Maya swatch, so glTF's multiplier
    # must be 1 (openPBR sets its own, = baseWeight).
    if mdef.base_color_texture is not None and node_type != "openPBRSurface":
        a = mdef.base_color_factor[3] if len(mdef.base_color_factor) > 3 else 1.0
        mdef.base_color_factor = [1.0, 1.0, 1.0, a]

    mdef.double_sided = bool(options.get("doubleSided", mdef.double_sided))
    return mdef


# ---------------------------------------------------------------------------
# openPBRSurface
# ---------------------------------------------------------------------------

def _from_openpbr(shader, mdef, image_cache):
    # baseColor (OpenPBR base = baseWeight * baseColor). When a map drives the
    # slot, glTF multiplies factor x texture, so the factor must be the weight
    # only — never the connected attr's evaluated value (that came out black).
    weight = _scalar_value(shader, ("baseWeight", "base_weight"))
    weight = 1.0 if weight is None else weight
    tex = _texture_for(shader, ("baseColor", "base_color"), image_cache)
    rgb = _color_value(shader, ("baseColor", "base_color"))
    alpha = None
    if not _is_connected(shader, ("geometryOpacity", "geometry_opacity")):
        alpha = _scalar_value(shader, ("geometryOpacity", "geometry_opacity", "opacity"))
    alpha = 1.0 if alpha is None else alpha
    if tex:
        mdef.base_color_texture = tex
        mdef.base_color_factor = [weight, weight, weight, alpha]
    elif rgb is not None:
        mdef.base_color_factor = [rgb[0] * weight, rgb[1] * weight,
                                  rgb[2] * weight, alpha]
    _openpbr_opacity_map(shader, mdef)

    # metalness
    metal_tex = _texture_for(
        shader, ("baseMetalness", "metalness", "base_metalness"), image_cache
    )
    metal = _scalar_value(shader, ("baseMetalness", "metalness", "base_metalness"))
    if metal is not None:
        mdef.metallic_factor = metal

    # roughness
    rough_tex = _texture_for(
        shader, ("specularRoughness", "specular_roughness"), image_cache
    )
    rough = _scalar_value(shader, ("specularRoughness", "specular_roughness"))
    if rough is not None:
        mdef.roughness_factor = rough

    _assign_metal_rough_textures(mdef, metal_tex, rough_tex)

    # normal (via bump2d -> geometryNormal)
    ntex, nscale = _normal_texture_for(
        shader, ("geometryNormal", "geometry_normal", "normalCamera"), image_cache
    )
    if ntex:
        mdef.normal_texture = ntex
        mdef.normal_scale = nscale

    # emission (luminance 0 = emission off in Maya, so nothing to export)
    etex = _texture_for(shader, ("emissionColor", "emission_color"), image_cache)
    ecol = _color_value(shader, ("emissionColor", "emission_color"))
    elum = _scalar_value(shader, ("emissionLuminance", "emission_luminance",
                                  "emission"))
    on = (elum is None or elum > 0.0
          or _is_connected(shader, ("emissionLuminance", "emission_luminance")))
    if on and etex:
        mdef.emissive_texture = etex
        mdef.emissive_factor = [1.0, 1.0, 1.0]
    elif on and ecol is not None and any(c > 0.0 for c in ecol):
        mdef.emissive_factor = [ecol[0], ecol[1], ecol[2]]

    _openpbr_specular(shader, mdef, image_cache)
    _openpbr_coat(shader, mdef, image_cache)
    _openpbr_fuzz(shader, mdef, image_cache)
    _openpbr_transmission(shader, mdef, image_cache)
    _openpbr_thin_film(shader, mdef, image_cache)
    _openpbr_anisotropy(shader, mdef, image_cache)

    _infer_alpha_mode(mdef)


# --- OpenPBR layers -> glTF KHR_materials_* (inverse of _materials/openpbr.py)

def _openpbr_opacity_map(shader, mdef):
    """glTF opacity lives in the baseColor texture's alpha. If geometryOpacity
    is fed by that same file's alpha, it round-trips; any other map can't be
    written without repacking, so say which one is dropped."""
    attrs = ("geometryOpacity", "geometry_opacity")
    if not _is_connected(shader, attrs):
        return
    ofile = _connected_file(shader, attrs)
    bfile = _connected_file(shader, ("baseColor", "base_color"))
    if ofile and bfile and _samefile(_file_texture_path(ofile) or "",
                                     _file_texture_path(bfile) or "#"):
        mdef.alpha_mode = "BLEND"
    else:
        _warn("'%s': opacity map is not the Base Color file's alpha; glTF "
              "keeps opacity in the Base Color alpha, so it was skipped."
              % shader)


def _openpbr_specular(shader, mdef, image_cache):
    ext = {}
    w_attrs = ("specularWeight", "specular_weight")
    c_attrs = ("specularColor", "specular_color")
    if _is_connected(shader, w_attrs):
        _warn("'%s': Specular Weight map skipped — glTF reads it from an alpha "
              "channel; exported its value only." % shader)
    w = _scalar_value(shader, w_attrs)
    w = 1.0 if w is None else w
    ctex = _texture_for(shader, c_attrs, image_cache)
    c = _color_value(shader, c_attrs) or [1.0, 1.0, 1.0]
    if ctex:
        ext["specularColorTexture"] = ctex
        c = [1.0, 1.0, 1.0]
    if ctex or abs(w - 1.0) > 1e-6 or any(abs(v - 1.0) > 1e-6 for v in c):
        # Always write BOTH factors, even at spec defaults: Unreal's
        # Interchange reads a missing specularColorFactor as (0,0,0), not the
        # spec's (1,1,1), and the material comes out black.
        ext["specularFactor"] = w
        ext["specularColorFactor"] = c
        mdef.extensions["KHR_materials_specular"] = ext
    ior = _scalar_value(shader, ("specularIOR", "specular_IOR", "specular_ior"))
    if ior is not None and abs(ior - 1.5) > 1e-4:
        mdef.extensions["KHR_materials_ior"] = {"ior": ior}


def _openpbr_coat(shader, mdef, image_cache):
    w_attrs = ("coatWeight", "coat_weight")
    r_attrs = ("coatRoughness", "coat_roughness")
    wtex = _texture_for(shader, w_attrs, image_cache)
    w = _scalar_value(shader, w_attrs) or 0.0
    if not wtex and w <= 0.0:
        return
    ext = {"clearcoatFactor": 1.0 if wtex else w}
    if wtex:
        ext["clearcoatTexture"] = wtex
    rtex = _texture_for(shader, r_attrs, image_cache)
    if rtex:
        ext["clearcoatRoughnessFactor"] = 1.0
        ext["clearcoatRoughnessTexture"] = rtex
    else:
        ext["clearcoatRoughnessFactor"] = _scalar_value(shader, r_attrs) or 0.0
    ntex, nscale = _normal_texture_for(
        shader, ("geometryCoatNormal", "geometry_coat_normal", "coatNormal"),
        image_cache)
    if ntex:
        n = {"_tex": ntex}
        if nscale != 1.0:
            n["scale"] = nscale
        ext["clearcoatNormalTexture"] = n
    if _is_connected(shader, ("coatColor", "coat_color")):
        _warn("'%s': Coat Color has no glTF slot; skipped." % shader)
    mdef.extensions["KHR_materials_clearcoat"] = ext


def _openpbr_fuzz(shader, mdef, image_cache):
    w_attrs = ("fuzzWeight", "fuzz_weight")
    c_attrs = ("fuzzColor", "fuzz_color")
    r_attrs = ("fuzzRoughness", "fuzz_roughness")
    w = _scalar_value(shader, w_attrs) or 0.0
    if w <= 0.0 and not _is_connected(shader, w_attrs):
        return
    ext = {}
    ctex = _texture_for(shader, c_attrs, image_cache)
    if ctex:
        ext["sheenColorTexture"] = ctex
        ext["sheenColorFactor"] = [w, w, w]
    else:
        c = _color_value(shader, c_attrs) or [1.0, 1.0, 1.0]
        ext["sheenColorFactor"] = [c[0] * w, c[1] * w, c[2] * w]
    if _is_connected(shader, r_attrs):
        _warn("'%s': Fuzz Roughness map skipped — glTF reads it from an alpha "
              "channel; exported its value only." % shader)
    ext["sheenRoughnessFactor"] = _scalar_value(shader, r_attrs) or 0.0
    mdef.extensions["KHR_materials_sheen"] = ext


def _openpbr_transmission(shader, mdef, image_cache):
    w_attrs = ("transmissionWeight", "transmission_weight")
    wtex = _texture_for(shader, w_attrs, image_cache)
    w = _scalar_value(shader, w_attrs) or 0.0
    if not wtex and w <= 0.0:
        return
    ext = {"transmissionFactor": 1.0 if wtex else w}
    if wtex:
        ext["transmissionTexture"] = wtex
    mdef.extensions["KHR_materials_transmission"] = ext
    depth = _scalar_value(shader, ("transmissionDepth", "transmission_depth"))
    tcol = _color_value(shader, ("transmissionColor", "transmission_color"))
    if depth and depth > 0.0 and tcol is not None:
        mdef.extensions["KHR_materials_volume"] = {
            "thicknessFactor": 0.0,
            "attenuationColor": tcol,
            "attenuationDistance": depth,
        }


def _openpbr_thin_film(shader, mdef, image_cache):
    w_attrs = ("thinFilmWeight", "thin_film_weight")
    wtex = _texture_for(shader, w_attrs, image_cache)
    w = _scalar_value(shader, w_attrs) or 0.0
    if not wtex and w <= 0.0:
        return
    ext = {"iridescenceFactor": 1.0 if wtex else w}
    if wtex:
        ext["iridescenceTexture"] = wtex
    ior = _scalar_value(shader, ("thinFilmIOR", "thin_film_IOR", "thin_film_ior"))
    if ior is not None:
        ext["iridescenceIor"] = ior
    thick = _scalar_value(shader, ("thinFilmThickness", "thin_film_thickness"))
    if thick is not None:
        ext["iridescenceThicknessMinimum"] = thick
        ext["iridescenceThicknessMaximum"] = thick
    mdef.extensions["KHR_materials_iridescence"] = ext


def _openpbr_anisotropy(shader, mdef, image_cache):
    import math
    a_attrs = ("specularRoughnessAnisotropy", "specular_roughness_anisotropy")
    s = _scalar_value(shader, a_attrs) or 0.0
    if _is_connected(shader, a_attrs):
        _warn("'%s': Anisotropy map skipped — glTF needs a direction map; "
              "exported its value only." % shader)
    if s <= 0.0:
        return
    ext = {"anisotropyStrength": s}
    rot = _scalar_value(shader, ("specularRoughnessAnisotropyRotation",
                                 "specular_roughness_anisotropy_rotation"))
    if rot:
        ext["anisotropyRotation"] = rot * 2.0 * math.pi
    mdef.extensions["KHR_materials_anisotropy"] = ext


# ---------------------------------------------------------------------------
# StingrayPBS
# ---------------------------------------------------------------------------

def _from_stingray(shader, mdef, image_cache):
    # base color
    if _bool_attr(shader, "use_color_map"):
        tex = _texture_for(shader, ("TEX_color_map", "color_map"), image_cache)
        if tex:
            mdef.base_color_texture = tex
    rgb = _color_value(shader, ("base_color",))
    if rgb is not None:
        mdef.base_color_factor = [rgb[0], rgb[1], rgb[2], 1.0]

    # metallic / roughness factors
    metal = _scalar_value(shader, ("metallic",))
    if metal is not None:
        mdef.metallic_factor = metal
    rough = _scalar_value(shader, ("roughness",))
    if rough is not None:
        mdef.roughness_factor = rough

    metal_tex = rough_tex = None
    if _bool_attr(shader, "use_metallic_map"):
        metal_tex = _texture_for(shader, ("TEX_metallic_map", "metallic_map"),
                                 image_cache)
    if _bool_attr(shader, "use_roughness_map"):
        rough_tex = _texture_for(shader, ("TEX_roughness_map", "roughness_map"),
                                 image_cache)
    _assign_metal_rough_textures(mdef, metal_tex, rough_tex)

    # normal (StingrayPBS takes a raw tangent-space normal file)
    if _bool_attr(shader, "use_normal_map"):
        ntex = _file_image_through(
            _connected_file(shader, ("TEX_normal_map", "normal_map")), image_cache
        )
        if ntex:
            mdef.normal_texture = GX.TextureRef(ntex)
            ns = _scalar_value(shader, ("normal_strength",))
            if ns is not None:
                mdef.normal_scale = ns

    # occlusion
    if _bool_attr(shader, "use_ao_map"):
        aoimg = _file_image_through(
            _connected_file(shader, ("TEX_ao_map", "ao_map")), image_cache
        )
        if aoimg:
            mdef.occlusion_texture = GX.TextureRef(aoimg)

    # emissive
    if _bool_attr(shader, "use_emissive_map"):
        etex = _texture_for(shader, ("TEX_emissive_map", "emissive_map"),
                            image_cache)
        if etex:
            mdef.emissive_texture = etex
            mdef.emissive_factor = [1.0, 1.0, 1.0]
    else:
        ecol = _color_value(shader, ("emissive",))
        if ecol is not None and any(c > 0.0 for c in ecol):
            mdef.emissive_factor = [ecol[0], ecol[1], ecol[2]]

    _infer_alpha_mode(mdef)


# ---------------------------------------------------------------------------
# aiStandardSurface (Arnold)
# ---------------------------------------------------------------------------

def _from_arnold(shader, mdef, image_cache):
    tex = _texture_for(shader, ("baseColor",), image_cache)
    if tex:
        mdef.base_color_texture = tex
    rgb = _color_value(shader, ("baseColor",))
    opacity = _color_value(shader, ("opacity",))
    a = opacity[0] if opacity is not None else 1.0
    if rgb is not None:
        mdef.base_color_factor = [rgb[0], rgb[1], rgb[2], a]

    metal = _scalar_value(shader, ("metalness",))
    if metal is not None:
        mdef.metallic_factor = metal
    rough = _scalar_value(shader, ("specularRoughness",))
    if rough is not None:
        mdef.roughness_factor = rough

    metal_tex = _texture_for(shader, ("metalness",), image_cache)
    rough_tex = _texture_for(shader, ("specularRoughness",), image_cache)
    _assign_metal_rough_textures(mdef, metal_tex, rough_tex)

    # normalCamera fed by aiNormalMap (.input) or bump2d (.bumpValue)
    ntex, nscale = _normal_texture_for(shader, ("normalCamera",), image_cache)
    if ntex:
        mdef.normal_texture = ntex
        mdef.normal_scale = nscale

    etex = _texture_for(shader, ("emissionColor",), image_cache)
    ecol = _color_value(shader, ("emissionColor",))
    egate = _scalar_value(shader, ("emission",))
    if etex:
        mdef.emissive_texture = etex
        mdef.emissive_factor = [1.0, 1.0, 1.0]
    elif ecol is not None and (egate is None or egate > 0.0) and any(c > 0 for c in ecol):
        mdef.emissive_factor = [ecol[0], ecol[1], ecol[2]]

    _infer_alpha_mode(mdef)


# ---------------------------------------------------------------------------
# lambert / blinn / phong (legacy)
# ---------------------------------------------------------------------------

def _from_legacy(shader, node_type, mdef, image_cache):
    tex = _texture_for(shader, ("color",), image_cache)
    if tex:
        mdef.base_color_texture = tex
    rgb = _color_value(shader, ("color",))

    # transparency: Maya uses color where (1,1,1)=fully transparent ->
    # glTF opacity = 1 - transparency (use the red channel as scalar).
    transp = _color_value(shader, ("transparency",))
    alpha = 1.0
    if transp is not None:
        alpha = max(0.0, min(1.0, 1.0 - transp[0]))
    if rgb is not None:
        mdef.base_color_factor = [rgb[0], rgb[1], rgb[2], alpha]
    elif alpha < 1.0:
        mdef.base_color_factor = [1.0, 1.0, 1.0, alpha]

    # Legacy shaders are dielectric — metalness 0.
    mdef.metallic_factor = 0.0

    # Roughness approximated from highlight tightness.
    rough = _legacy_roughness(shader, node_type)
    if rough is not None:
        mdef.roughness_factor = rough

    ntex, nscale = _normal_texture_for(shader, ("normalCamera",), image_cache)
    if ntex:
        mdef.normal_texture = ntex
        mdef.normal_scale = nscale

    inc = _color_value(shader, ("incandescence",))
    inctex = _texture_for(shader, ("incandescence",), image_cache)
    if inctex:
        mdef.emissive_texture = inctex
        mdef.emissive_factor = [1.0, 1.0, 1.0]
    elif inc is not None and any(c > 0.0 for c in inc):
        mdef.emissive_factor = [inc[0], inc[1], inc[2]]

    _infer_alpha_mode(mdef)


def _legacy_roughness(shader, node_type):
    """Approximate glTF roughness from a legacy specular model.

    blinn.eccentricity ~ roughness (0=sharp..1=broad) — use directly.
    phong.cosinePower: high=sharp. roughness ~ sqrt(2/(cosinePower+2)) clamped.
    lambert has no spec model -> rough 1.0 (fully matte).
    """
    import math
    if node_type == "lambert":
        return 1.0
    if node_type in ("blinn",):
        ecc = _scalar_value(shader, ("eccentricity",))
        if ecc is not None:
            return max(0.0, min(1.0, ecc))
        return 0.5
    if node_type in ("phong", "phongE"):
        cp = _scalar_value(shader, ("cosinePower",))
        if cp is not None and cp > 0:
            r = math.sqrt(2.0 / (cp + 2.0))
            return max(0.0, min(1.0, r))
        return 0.5
    return None


# ---------------------------------------------------------------------------
# Generic fallback — try common attribute names heuristically
# ---------------------------------------------------------------------------

def _from_generic(shader, mdef, image_cache):
    """Last-ditch: probe a few near-universal attribute names so even an
    unknown shader contributes its base color instead of a flat default."""
    for cand in (("baseColor",), ("base_color",), ("color",), ("diffuse",),
                 ("diffuseColor",)):
        rgb = _color_value(shader, cand)
        if rgb is not None:
            mdef.base_color_factor = [rgb[0], rgb[1], rgb[2], 1.0]
            tex = _texture_for(shader, cand, image_cache)
            if tex:
                mdef.base_color_texture = tex
            break
    mdef.metallic_factor = 0.0
    mdef.roughness_factor = 1.0


# ---------------------------------------------------------------------------
# Attribute readers
# ---------------------------------------------------------------------------

def _first_attr(shader, candidates):
    for n in candidates:
        if cmds.attributeQuery(n, node=shader, exists=True):
            return n
    return None


def _scalar_value(shader, candidates):
    attr = _first_attr(shader, candidates)
    if attr is None:
        return None
    try:
        v = cmds.getAttr(shader + "." + attr)
    except (RuntimeError, ValueError):
        return None
    if isinstance(v, (list, tuple)):
        if v and isinstance(v[0], (list, tuple)):
            return float(v[0][0])
        if v:
            return float(v[0])
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _color_value(shader, candidates):
    attr = _first_attr(shader, candidates)
    if attr is None:
        return None
    try:
        v = cmds.getAttr(shader + "." + attr)
    except (RuntimeError, ValueError):
        return None
    if isinstance(v, (list, tuple)) and v:
        first = v[0]
        if isinstance(first, (list, tuple)) and len(first) >= 3:
            return [float(first[0]), float(first[1]), float(first[2])]
        if len(v) >= 3 and not isinstance(first, (list, tuple)):
            return [float(v[0]), float(v[1]), float(v[2])]
    return None


def _is_connected(shader, candidates):
    attr = _first_attr(shader, candidates)
    if attr is None:
        return False
    return bool(cmds.listConnections(shader + "." + attr, source=True,
                                     destination=False))


def _bool_attr(shader, name):
    if not cmds.attributeQuery(name, node=shader, exists=True):
        # If a StingrayPBS lacks the use_* flag, default to "consider it on"
        # so a connected map still exports. Returning True is the safer choice.
        return True
    try:
        return bool(cmds.getAttr(shader + "." + name))
    except (RuntimeError, ValueError):
        return True


# ---------------------------------------------------------------------------
# Texture / file-node tracing
# ---------------------------------------------------------------------------

def _connected_file(shader, candidates):
    """Walk upstream from shader.<attr> to find a Maya `file` node. Returns the
    file node name or None. Traverses through common intermediary nodes
    (bump2d, aiNormalMap, aiImage, reverse, multiplyDivide, gammaCorrect)."""
    attr = _first_attr(shader, candidates)
    if attr is None:
        return None
    return _trace_to_file(shader + "." + attr, depth=0)


def _trace_to_file(plug, depth):
    if depth > 8:
        return None
    srcs = cmds.listConnections(plug, source=True, destination=False,
                                plugs=False) or []
    for src in srcs:
        if not cmds.objExists(src):
            continue
        ntype = cmds.nodeType(src)
        if ntype == "file":
            return src
        if ntype == "aiImage":
            return src  # treated like a file (has .filename)
        # Walk through known pass-through utility nodes.
        for in_attr in ("bumpValue", "input", "inputX", "input1", "value",
                         "color", "inColor", "outValue", "normalCamera"):
            if cmds.attributeQuery(in_attr, node=src, exists=True):
                found = _trace_to_file(src + "." + in_attr, depth + 1)
                if found:
                    return found
        # Generic: probe every incoming connection one level deeper.
        for up in cmds.listConnections(src, source=True, destination=False) or []:
            if cmds.objExists(up) and cmds.nodeType(up) in ("file", "aiImage"):
                return up
    return None


def _file_texture_path(file_node):
    """Return the resolved fileTextureName (or aiImage.filename) for a node."""
    if not file_node or not cmds.objExists(file_node):
        return None
    ntype = cmds.nodeType(file_node)
    attr = "fileTextureName" if ntype == "file" else "filename"
    if not cmds.attributeQuery(attr, node=file_node, exists=True):
        return None
    try:
        path = cmds.getAttr(file_node + "." + attr)
    except (RuntimeError, ValueError):
        return None
    return path or None


def _intern_image(path, image_cache, name=None):
    import os
    key = os.path.normcase(os.path.abspath(path))
    if key in image_cache:
        return image_cache[key]
    img = GX.ImageRef(file_path=path, name=name)
    image_cache[key] = img
    return img


# Texture files a material points at that are not on disk. The exporter clears
# the list when it starts and reports it in its result.
MISSING_TEXTURES = []


def _file_image_through(file_node, image_cache):
    """file node -> deduped ImageRef (or None).

    A texture file that is not on disk is left out: embedding it would stop
    the whole export, and a reference to it would give a file that does not
    load. The material is written without that map."""
    import os
    path = _file_texture_path(file_node)
    if not path:
        return None
    if not os.path.isfile(path):
        if path not in MISSING_TEXTURES:
            MISSING_TEXTURES.append(path)
            _warn("texture file '%s' (%s) is missing; the material is written "
                  "without it" % (path, file_node))
        return None
    return _intern_image(path, image_cache)


def _texture_for(shader, candidates, image_cache):
    """Return a GX.TextureRef if shader.<attr> is driven by a file, else None."""
    fnode = _connected_file(shader, candidates)
    img = _file_image_through(fnode, image_cache)
    if img is None:
        return None
    return GX.TextureRef(img)


def _normal_texture_for(shader, candidates, image_cache):
    """Resolve a normal map. Returns (TextureRef or None, scale_float).

    Handles the bump2d / aiNormalMap indirection used on import: the shader's
    normal input connects to a utility whose own input is the file. We also
    pull a scale from bump2d.bumpDepth / aiNormalMap.strength when present.
    """
    # Prefer the candidate that is actually plugged (openPBR has both
    # geometryNormal and normalCamera on some Maya versions).
    wired = [c for c in candidates if _is_connected(shader, (c,))]
    candidates = tuple(wired) or candidates
    attr = _first_attr(shader, candidates)
    if attr is None:
        return None, 1.0

    scale = 1.0
    srcs = cmds.listConnections(shader + "." + attr, source=True,
                                destination=False) or []
    for src in srcs:
        if not cmds.objExists(src):
            continue
        ntype = cmds.nodeType(src)
        if ntype == "bump2d":
            s = _scalar_value(src, ("bumpDepth",))
            if s is not None:
                scale = s
        elif ntype == "aiNormalMap":
            s = _scalar_value(src, ("strength",))
            if s is not None:
                scale = s

    fnode = _connected_file(shader, candidates)
    img = _file_image_through(fnode, image_cache)
    if img is None:
        return None, scale
    return GX.TextureRef(img), scale


# ---------------------------------------------------------------------------
# Shared post-processing
# ---------------------------------------------------------------------------

def _assign_metal_rough_textures(mdef, metal_tex, rough_tex):
    """glTF reads metal from B and rough from G of ONE texture, multiplied by
    metallicFactor / roughnessFactor. The texture is written as-is (no
    repacking). A textured channel gets factor 1.0; an untextured channel keeps
    its Maya value as the factor — e.g. a grey roughness map with metalness 0
    exports roughnessFactor 1 + metallicFactor 0, so readers get metal 0."""
    if metal_tex and rough_tex:
        same = (metal_tex.image.file_path and rough_tex.image.file_path and
                _samefile(metal_tex.image.file_path, rough_tex.image.file_path))
        if same:
            mdef.metallic_roughness_texture = metal_tex
            mdef.metallic_factor = 1.0
            mdef.roughness_factor = 1.0
            return
        _warn("metalness and roughness use two different files; glTF holds "
              "both in one image. Exported the roughness map; metalness "
              "exported as its value only.")
        mdef.metallic_roughness_texture = rough_tex
        mdef.roughness_factor = 1.0
    elif metal_tex:
        mdef.metallic_roughness_texture = metal_tex
        mdef.metallic_factor = 1.0
        if mdef.roughness_factor > 0.0:
            _warn("only a metalness map is connected; glTF will also read its "
                  "green channel as roughness (x %.3f)." % mdef.roughness_factor)
    elif rough_tex:
        mdef.metallic_roughness_texture = rough_tex
        mdef.roughness_factor = 1.0
        if mdef.metallic_factor > 0.0:
            _warn("only a roughness map is connected; glTF will also read its "
                  "blue channel as metalness (x %.3f)." % mdef.metallic_factor)


def _samefile(a, b):
    import os
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _infer_alpha_mode(mdef):
    """If baseColor alpha < 1 or a baseColor texture likely carries alpha, set
    BLEND. Conservative: only flips to BLEND when the factor alpha < 1.0. We
    don't sniff texture alpha channels (would require decoding the image)."""
    if mdef.alpha_mode != "OPAQUE":
        return
    if len(mdef.base_color_factor) >= 4 and mdef.base_color_factor[3] < 1.0:
        mdef.alpha_mode = "BLEND"


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def _warn(msg):
    try:
        import maya.api.OpenMaya as om
        om.MGlobal.displayWarning("[glb_io] export: " + msg)
    except Exception:
        pass
