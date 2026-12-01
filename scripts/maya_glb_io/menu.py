"""Top-level 'GLB I/O' menu installed in Maya's main window."""
from __future__ import annotations

from maya import cmds, mel


MENU_ID = "glbIO_glTFMenu"
MENU_LABEL = "GLB I/O"

_CMD = "from maya_glb_io import commands; commands.{0}()"


def install():
    if cmds.menu(MENU_ID, exists=True):
        cmds.deleteUI(MENU_ID, menu=True)

    main_window = mel.eval("$tmp = $gMainWindow")
    cmds.menu(MENU_ID, parent=main_window, label=MENU_LABEL, tearOff=True)

    cmds.menuItem(
        parent=MENU_ID,
        label="Import...",
        annotation="Import a .glb / .gltf file with your saved import options",
        command=_CMD.format("show_import_dialog"),
    )
    cmds.menuItem(
        parent=MENU_ID, optionBox=True,
        annotation="Import options",
        command=_CMD.format("show_import_window"),
    )
    cmds.menuItem(
        parent=MENU_ID,
        label="Batch Import...",
        annotation="Import several glTF files in one go",
        command=_CMD.format("show_batch_import_dialog"),
    )

    cmds.menuItem(parent=MENU_ID, divider=True)

    cmds.menuItem(
        parent=MENU_ID,
        label="Export...",
        annotation="Export the selection or the whole scene to .glb / .gltf",
        command=_CMD.format("show_export_dialog"),
    )
    cmds.menuItem(
        parent=MENU_ID, optionBox=True,
        annotation="Export options",
        command=_CMD.format("show_export_window"),
    )

    cmds.menuItem(parent=MENU_ID, divider=True)

    tools = cmds.menuItem(parent=MENU_ID, label="Tools", subMenu=True, tearOff=False)
    cmds.menuItem(
        parent=tools,
        label="Material Variants Switch",
        annotation="Re-arm + select the 'Material Variant' switch after reopening "
                   "a saved scene (scriptJobs don't persist across save/load).",
        command=_CMD.format("select_variant_control"),
    )
    cmds.menuItem(
        parent=tools,
        label="Install Draco Decoder...",
        annotation="Pre-install the DracoPy decoder needed for Draco-compressed "
                   "glTFs (common on Sketchfab). Import installs it on first use "
                   "too; doing it here avoids a pause mid-import.",
        command=_CMD.format("install_draco_decoder"),
    )

    cmds.menuItem(parent=MENU_ID, divider=True)

    cmds.menuItem(
        parent=MENU_ID,
        label="Check for Updates...",
        annotation="Check GitHub for a newer version of Maya GLB I/O.",
        command=_CMD.format("check_for_updates"),
    )
    cmds.menuItem(
        parent=MENU_ID,
        label="About",
        command=_CMD.format("show_about"),
    )


def remove():
    if cmds.menu(MENU_ID, exists=True):
        cmds.deleteUI(MENU_ID, menu=True)
