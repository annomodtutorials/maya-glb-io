"""File > Import Specifics UI for the glTF 2.0 importer.

Maya calls a MEL global proc registered as `optionsScript` when building
the Import dialog's File Type Specific Options panel. That MEL proc is a
thin wrapper that delegates here (see plug-ins/maya_glb_io.py for the
mel.eval-defined proc).

The MEL proc invokes us with one of three actions:
    "post"  - build UI in the given parent formLayout
    "query" - read UI state, serialise to options string, call back to Maya

When user clicks Import, Maya stores the queried options string and
hands it back to file_translator.reader() as the optionsString parameter.

The same UI is reused for the standalone Preferences dialog (with a
Save/Cancel button row, no Maya formLayout integration).
"""
from __future__ import annotations

from maya import cmds, mel

from maya_glb_io import _prefs


# Stable widget names so the query side can find them
_PANEL_PREFIX = "glbIO_opt_"
_W_TARGET = _PANEL_PREFIX + "target"
_W_SCALE = _PANEL_PREFIX + "scale"
_W_USE_NAMESPACE = _PANEL_PREFIX + "useNamespace"
_W_SKIP_MATS = _PANEL_PREFIX + "skipMaterials"
_W_SKIP_SKIN = _PANEL_PREFIX + "skipSkinning"
_W_IMPORT_ANIM = _PANEL_PREFIX + "importAnimation"
_W_CENTER_PIVOT = _PANEL_PREFIX + "centerPivot"
_W_CENTER_ORIGIN = _PANEL_PREFIX + "centerOnOrigin"
_W_DROP_FLOOR = _PANEL_PREFIX + "dropToFloor"
_W_BAKE = _PANEL_PREFIX + "bakeTransforms"
_W_SPECGLOSS = _PANEL_PREFIX + "convertSpecGloss"
_W_MAT_PREFIX = _PANEL_PREFIX + "materialPrefix"
_W_EMISSION_LUM = _PANEL_PREFIX + "emissionLuminance"


# Shader-target dropdown mapping. Empty string == "use the persisted preference".
TARGET_OPTIONS = [
    ("Use Default Preference", ""),
    ("Auto (by Maya version)", "auto"),
    ("StingrayPBS",            "stingray"),
    ("openPBR",                "openpbr"),
    ("Phong (legacy)",         "phong"),
    ("Arnold (aiStandardSurface)", "arnold"),
]


SCALE_OPTIONS = [
    ("Auto (detect scene unit)", "auto"),
    ("1.0 (glTF native meters)", "1.0"),
    ("100.0 (meters -> cm)",     "100.0"),
]


# Export-side widget names — a distinct prefix so they never collide with the
# import panel widgets (both can exist at once if both windows are open).
_EXP_PREFIX = "glbIO_expopt_"
_WX_FORMAT = _EXP_PREFIX + "format"
_WX_EMBED = _EXP_PREFIX + "embedTextures"
_WX_CONVERT_UNITS = _EXP_PREFIX + "convertUnits"
_WX_COPY_TEX = _EXP_PREFIX + "copyTextures"
_WX_APPLY_XFORM = _EXP_PREFIX + "applyTransforms"
_WX_EXPORT_SKIN = _EXP_PREFIX + "exportSkin"
_WX_EXPORT_ANIM = _EXP_PREFIX + "exportAnimation"
_WX_REDUCE_KEYS = _EXP_PREFIX + "reduceKeys"
_WX_YUP = _EXP_PREFIX + "yUp"
_WX_NORMAL_STYLE = _EXP_PREFIX + "normalMapStyle"


FORMAT_OPTIONS = [
    ("glTF Binary (.glb)", "glb"),
    ("glTF + .bin (.gltf)", "gltf"),
]

NORMAL_STYLE_OPTIONS = [
    ("OpenGL - Maya / Blender / Substance OpenGL", "opengl"),
    ("DirectX - Unreal / Substance DirectX", "directx"),
]


# ---------------------------------------------------------------------------
# MEL-callable entry
# ---------------------------------------------------------------------------

def handle(parent, action, initial_settings, result_callback):
    """Dispatch from the MEL optionsScript proc."""
    if action == "post":
        build_ui(parent, initial_settings)
    elif action == "query":
        result = query_ui()
        # Escape backslashes / double quotes for the MEL eval round-trip
        escaped = result.replace("\\", "\\\\").replace('"', '\\"')
        mel.eval(result_callback + ' "' + escaped + '"')
    return 1


# ---------------------------------------------------------------------------
# UI build / query
# ---------------------------------------------------------------------------

def build_ui(parent, initial_settings):
    """Import option widgets. Used by File > Import's options panel and by the
    GLB I/O > Import option box window."""
    opts = _resolve_initial_options(initial_settings)

    cmds.setParent(parent)
    outer = cmds.columnLayout(adjustableColumn=True, rowSpacing=2)

    _section("Materials")
    _option_menu(_W_TARGET, "Shader", TARGET_OPTIONS, opts.get("target", ""))
    _checkbox(_W_SKIP_MATS, "Skip materials (geometry only)", opts.get("skipMaterials", False))
    _checkbox(_W_SPECGLOSS, "Convert spec-gloss to metal-rough",
              opts.get("convertSpecGloss", True))
    _text_field(_W_MAT_PREFIX, "Name prefix", opts.get("materialPrefix", ""))
    _text_field(_W_EMISSION_LUM, "Emission (nits)",
                str(opts.get("emissionLuminance", "1000.0")))
    _end_section()

    _section("Placement")
    _option_menu(_W_SCALE, "Unit scale", SCALE_OPTIONS, opts.get("scale", "auto"))
    _checkbox(_W_DROP_FLOOR, "Drop to floor", opts.get("dropToFloor", True))
    _checkbox(_W_CENTER_ORIGIN, "Center on origin", opts.get("centerOnOrigin", False))
    _checkbox(_W_CENTER_PIVOT, "Center pivot", opts.get("centerPivot", False))
    _checkbox(_W_BAKE, "Bake transforms (clean hierarchy)", opts.get("bakeTransforms", True))
    _checkbox(_W_USE_NAMESPACE, "Use namespace", opts.get("useNamespace", False))
    _end_section()

    _section("Rigging & Animation")
    _checkbox(_W_SKIP_SKIN, "Skip skinning", opts.get("skipSkinning", False))
    _checkbox(_W_IMPORT_ANIM, "Import animation", opts.get("importAnimation", True))
    _end_section()

    cmds.setParent("..")  # outer
    return outer


def query_ui():
    """Read every UI widget, return the serialised options string."""
    opts = {
        "target":           _query_option_menu(_W_TARGET, TARGET_OPTIONS),
        "scale":            _query_option_menu(_W_SCALE, SCALE_OPTIONS),
        "useNamespace":     _query_checkbox(_W_USE_NAMESPACE),
        "skipMaterials":    _query_checkbox(_W_SKIP_MATS),
        "skipSkinning":     _query_checkbox(_W_SKIP_SKIN),
        "importAnimation":  _query_checkbox(_W_IMPORT_ANIM),
        "centerPivot":      _query_checkbox(_W_CENTER_PIVOT),
        "centerOnOrigin":   _query_checkbox(_W_CENTER_ORIGIN),
        "dropToFloor":      _query_checkbox(_W_DROP_FLOOR),
        "bakeTransforms":   _query_checkbox(_W_BAKE),
        "convertSpecGloss": _query_checkbox(_W_SPECGLOSS),
        "materialPrefix":   _query_text_field(_W_MAT_PREFIX),
        "emissionLuminance": _query_text_field(_W_EMISSION_LUM),
    }
    return _prefs.serialize(opts)


# ---------------------------------------------------------------------------
# Widget helpers — Maya option-window style: one label column on the left,
# check boxes sit in the control column with their text to the right.
# ---------------------------------------------------------------------------

_LABEL_W = 140
_CTRL_W = 260


def _section(label):
    cmds.frameLayout(label=label, collapsable=True, collapse=False,
                     marginHeight=6, marginWidth=4)
    cmds.columnLayout(adjustableColumn=True, rowSpacing=3)


def _end_section():
    cmds.setParent("..")  # columnLayout
    cmds.setParent("..")  # frameLayout


def _option_menu(name, label, options, current_value):
    """options = [(label_text, internal_value), ...]."""
    if cmds.optionMenuGrp(name, exists=True):
        cmds.deleteUI(name)
    cmds.optionMenuGrp(name, label=label, columnWidth2=(_LABEL_W, _CTRL_W),
                       columnAlign2=("right", "left"))
    sel_idx = 1
    for i, (label_text, value) in enumerate(options, start=1):
        cmds.menuItem(label=label_text)
        if value == current_value:
            sel_idx = i
    cmds.optionMenuGrp(name, edit=True, select=sel_idx)


def _query_option_menu(name, options):
    if not cmds.optionMenuGrp(name, exists=True):
        return options[0][1]
    sel = cmds.optionMenuGrp(name, query=True, select=True) or 1
    return options[sel - 1][1]


def _checkbox(name, label, value):
    if cmds.checkBoxGrp(name, exists=True):
        cmds.deleteUI(name)
    cmds.checkBoxGrp(name, label="", label1=label, value1=bool(value),
                     numberOfCheckBoxes=1, columnWidth2=(_LABEL_W, _CTRL_W))


def _query_checkbox(name):
    if not cmds.checkBoxGrp(name, exists=True):
        return False
    return bool(cmds.checkBoxGrp(name, query=True, value1=True))


def _text_field(name, label, value):
    if cmds.textFieldGrp(name, exists=True):
        cmds.deleteUI(name)
    cmds.textFieldGrp(name, label=label, text=value or "",
                      columnWidth2=(_LABEL_W, _CTRL_W),
                      columnAlign2=("right", "left"))


def _query_text_field(name):
    if not cmds.textFieldGrp(name, exists=True):
        return ""
    return cmds.textFieldGrp(name, query=True, text=True) or ""


def _resolve_initial_options(initial_settings):
    """If `initial_settings` is non-empty, parse it. Otherwise pull the saved
    settings (from the GLB I/O > Import option box)."""
    if initial_settings:
        return _prefs.parse(initial_settings)
    return _prefs.get_all()


def _option_window(win_id, title, build, action_label, on_action, on_apply,
                   on_reset, height):
    """Maya-style option window: settings on top, [Action] [Apply] [Close] at
    the bottom, plus Edit > Reset Settings in the menu bar."""
    for w in (IMPORT_WIN_ID, EXPORT_WIN_ID):
        if cmds.window(w, exists=True):
            cmds.deleteUI(w)

    cmds.window(win_id, title=title, widthHeight=(460, height),
                sizeable=True, menuBar=True)
    cmds.menu(label="Edit")
    cmds.menuItem(label="Reset Settings", command=on_reset)

    form = cmds.formLayout()
    scroll = cmds.scrollLayout(childResizable=True)
    build(cmds.columnLayout(adjustableColumn=True))
    cmds.setParent(form)

    b1 = cmds.button(label=action_label, height=28, command=on_action)
    b2 = cmds.button(label="Apply", height=28, command=on_apply)
    b3 = cmds.button(label="Close", height=28,
                     command=lambda *a: cmds.deleteUI(win_id))
    cmds.formLayout(
        form, edit=True,
        attachForm=[(scroll, "top", 4), (scroll, "left", 4), (scroll, "right", 4),
                    (b1, "left", 4), (b1, "bottom", 4),
                    (b2, "bottom", 4), (b3, "bottom", 4), (b3, "right", 4)],
        attachControl=[(scroll, "bottom", 4, b1)],
        attachPosition=[(b1, "right", 2, 33), (b2, "left", 2, 33),
                        (b2, "right", 2, 67), (b3, "left", 2, 67)],
        attachNone=[(b1, "top"), (b2, "top"), (b3, "top")],
    )
    cmds.showWindow(win_id)


# ---------------------------------------------------------------------------
# Import option box (menu: GLB I/O > Import... [option box])
# ---------------------------------------------------------------------------

IMPORT_WIN_ID = "glbIOImportOptions"


def show_import_window():
    _option_window(
        IMPORT_WIN_ID, "GLB I/O Import Options",
        lambda parent: build_ui(parent, ""),
        "Import", _import_action, _import_apply, _import_reset, 520)


def _import_apply(*args):
    for k, v in _prefs.parse(query_ui()).items():
        _prefs.set_(k, v)


def _import_action(*args):
    _import_apply()
    cmds.deleteUI(IMPORT_WIN_ID)
    from maya_glb_io import commands
    commands.show_import_dialog()


def _import_reset(*args):
    _prefs.reset_all()
    show_import_window()


# ---------------------------------------------------------------------------
# Export option box (menu: GLB I/O > Export... [option box])
# ---------------------------------------------------------------------------
#
# NOTE: Maya's MPxFileTranslator shares ONE optionsScript between import and
# export, so File > Export has no Specifics panel of ours. These saved settings
# are used by GLB I/O > Export... and by File > Export All / Export Selection.

EXPORT_WIN_ID = "glbIOExportOptions"
_WX_SCOPE = _EXP_PREFIX + "scope"


def build_export_ui(parent, opts):
    cmds.setParent(parent)
    outer = cmds.columnLayout(adjustableColumn=True, rowSpacing=2)

    _section("General")
    if cmds.radioButtonGrp(_WX_SCOPE, exists=True):
        cmds.deleteUI(_WX_SCOPE)
    cmds.radioButtonGrp(
        _WX_SCOPE, label="Export", numberOfRadioButtons=2,
        labelArray2=["Selection", "Whole scene"],
        select=2 if opts.get("scope", "selection") == "scene" else 1,
        columnWidth3=(_LABEL_W, 90, 120), columnAlign=(1, "right"))
    _option_menu(_WX_FORMAT, "File format", FORMAT_OPTIONS, opts.get("format", "glb"))
    _end_section()

    _section("Textures")
    _option_menu(_WX_NORMAL_STYLE, "Normal maps are", NORMAL_STYLE_OPTIONS,
                 opts.get("normalMapStyle", "opengl"))
    _checkbox(_WX_EMBED, "Embed textures in file", opts.get("embedTextures", False))
    _checkbox(_WX_COPY_TEX, "Copy textures next to file", opts.get("copyTextures", True))
    _end_section()

    _section("Geometry")
    _checkbox(_WX_CONVERT_UNITS, "Convert units to metres", opts.get("convertUnits", True))
    _checkbox(_WX_APPLY_XFORM, "Bake transforms into vertices",
              opts.get("applyTransforms", False))
    _end_section()

    _section("Rigging & Animation")
    _checkbox(_WX_EXPORT_SKIN, "Skinning", opts.get("exportSkin", True))
    _checkbox(_WX_EXPORT_ANIM, "Animation", opts.get("exportAnimation", True))
    _checkbox(_WX_REDUCE_KEYS, "Reduce keys (drop the ones interpolation gives)",
              opts.get("reduceKeys", True))
    _end_section()

    cmds.setParent("..")  # outer
    return outer


def query_export_ui():
    """Read every export UI widget, return the serialised options string."""
    sel = cmds.radioButtonGrp(_WX_SCOPE, query=True, select=True) \
        if cmds.radioButtonGrp(_WX_SCOPE, exists=True) else 1
    opts = {
        "scope":           "scene" if sel == 2 else "selection",
        "format":          _query_option_menu(_WX_FORMAT, FORMAT_OPTIONS),
        "normalMapStyle":  _query_option_menu(_WX_NORMAL_STYLE, NORMAL_STYLE_OPTIONS),
        "embedTextures":   _query_checkbox(_WX_EMBED),
        "convertUnits":    _query_checkbox(_WX_CONVERT_UNITS),
        "copyTextures":    _query_checkbox(_WX_COPY_TEX),
        "applyTransforms": _query_checkbox(_WX_APPLY_XFORM),
        "exportSkin":      _query_checkbox(_WX_EXPORT_SKIN),
        "exportAnimation": _query_checkbox(_WX_EXPORT_ANIM),
        "reduceKeys":      _query_checkbox(_WX_REDUCE_KEYS),
    }
    return _prefs.serialize(opts)


def show_export_window():
    _option_window(
        EXPORT_WIN_ID, "GLB I/O Export Options",
        lambda parent: build_export_ui(parent, _prefs.get_all_export()),
        "Export", _export_action, _export_apply, _export_reset, 470)


def _export_apply(*args):
    for k, v in _prefs.parse(query_export_ui()).items():
        _prefs.set_export(k, v)


def _export_action(*args):
    _export_apply()
    cmds.deleteUI(EXPORT_WIN_ID)
    from maya_glb_io import commands
    commands.show_export_dialog()


def _export_reset(*args):
    _prefs.reset_all_export()
    show_export_window()


# ---------------------------------------------------------------------------
# Material Variants switcher window (KHR_materials_variants)
# ---------------------------------------------------------------------------

VARIANTS_WIN_ID = "glbIOMaterialVariantsWindow"
_W_VARIANT_MENU = "glbIO_variantMenu"


def show_variants_window():
    """Open a small window to switch the scene's active KHR_materials_variants
    variant. Lists the variants found across all imported shapes; picking one
    and clicking Apply reassigns every variant-aware shape to that variant's
    stored shading group.
    """
    # Import lazily to avoid an import cycle (commands imports _options_ui).
    from maya_glb_io import commands

    if cmds.window(VARIANTS_WIN_ID, exists=True):
        cmds.deleteUI(VARIANTS_WIN_ID)

    cmds.window(
        VARIANTS_WIN_ID,
        title="glTF Material Variants",
        widthHeight=(360, 150),
        sizeable=True,
    )

    cmds.columnLayout(adjustableColumn=True, rowSpacing=8, columnAttach=("both", 12))
    cmds.separator(height=6, style="none")

    variants = commands.list_material_variants()

    if not variants:
        cmds.text(
            label="No material variants in this scene.",
            align="left",
            wordWrap=True,
            height=40,
        )
        cmds.separator(height=6, style="none")
        cmds.button(label="Close", command=_close_variants_window)
        cmds.showWindow(VARIANTS_WIN_ID)
        return

    cmds.text(
        label="Switch the active material variant for all imported geometry:",
        align="left",
        wordWrap=True,
        height=30,
    )

    if cmds.optionMenu(_W_VARIANT_MENU, exists=True):
        cmds.deleteUI(_W_VARIANT_MENU)
    cmds.optionMenu(_W_VARIANT_MENU, label="Variant")
    for v in variants:
        cmds.menuItem(label=v)

    cmds.separator(height=6, style="none")
    cmds.button(label="Apply", height=28, command=_apply_variant)

    cmds.showWindow(VARIANTS_WIN_ID)


def _apply_variant(*args):
    from maya_glb_io import commands

    if not cmds.optionMenu(_W_VARIANT_MENU, exists=True):
        return
    selected = cmds.optionMenu(_W_VARIANT_MENU, query=True, value=True)
    if not selected:
        return
    count = commands.set_active_material_variant(selected)
    cmds.confirmDialog(
        title="Material Variant",
        message="Variant '{0}' applied to {1} shape(s).".format(selected, count),
        button=["OK"],
    )


def _close_variants_window(*args):
    if cmds.window(VARIANTS_WIN_ID, exists=True):
        cmds.deleteUI(VARIANTS_WIN_ID)
