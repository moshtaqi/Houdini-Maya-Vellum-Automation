# -*- coding: utf-8 -*-
"""Validate the Maya-side runtime without opening or exporting a scene."""

from __future__ import print_function, unicode_literals

import os
import sys


HERE = os.path.dirname(os.path.abspath(__file__))


def compile_file(filename):
    path = os.path.join(HERE, filename)
    with open(path, "rb") as source_file:
        source = source_file.read()
    compile(source, path, "exec")
    print("Syntax OK: {}".format(filename))


def main():
    if sys.version_info < (2, 7):
        print("ERROR: Python 2.7 or newer is required.")
        return 1

    print("Embedded Python: {}".format(sys.version.split()[0]))
    compile_file("maya_alembic_exporter.py")
    compile_file("config.example.py")
    if os.path.isfile(os.path.join(HERE, "config.py")):
        compile_file("config.py")

    import maya.standalone

    initialized = False
    try:
        maya.standalone.initialize(name="python")
        initialized = True

        import maya.cmds as cmds

        print("Maya version: {}".format(cmds.about(version=True)))
        for plugin in ("AbcExport", "AbcImport"):
            if not cmds.pluginInfo(plugin, query=True, loaded=True):
                cmds.loadPlugin(plugin, quiet=True)
            print("Plugin OK: {}".format(plugin))
    except Exception as error:
        print("ERROR: Maya runtime validation failed: {}".format(error))
        return 1
    finally:
        if initialized:
            try:
                maya.standalone.uninitialize()
            except Exception:
                pass

    print("Maya runtime validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
