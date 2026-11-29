# PyInstaller recipe. macOS: dist/CleanSpeX.app; Windows and Linux: dist/CleanSpeX/ (one folder).
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

from cleanspex import __version__

hidden = ["matplotlib.backends.backend_qtagg", "matplotlib.backends.backend_agg",
          "matplotlib.backends.backend_pdf", "matplotlib.backends.backend_svg", "docx", "patsy"]
hidden += collect_submodules("statsmodels.regression") + collect_submodules("statsmodels.stats")
datas = collect_data_files("docx")  # the empty document python-docx starts from
datas += [("../cleanspex/resources", "cleanspex/resources"),
          ("../cleanspex/locale", "cleanspex/locale"),
          # the user manual (Help > CleanSpeX User Manual) with its screenshots
          ("../docs/MANUAL.md", "docs"), ("../docs/screenshots", "docs/screenshots")]
a = Analysis(
    ["launcher.py"],
    pathex=[".."],
    hiddenimports=hidden,
    datas=datas,
    excludes=["tkinter", "PyQt5", "PyQt6", "IPython", "pytest", "PySide6.QtWebEngineCore",
              "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtMultimedia",
              "PySide6.QtPdf", "PySide6.QtCharts", "PySide6.QtDataVisualization"],
    noarchive=False,
)
pyz = PYZ(a.pure)
icon = "CleanSpeX.icns" if sys.platform == "darwin" else "CleanSpeX.ico"
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CleanSpeX", console=False,
          target_arch=None, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, name="CleanSpeX")
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="CleanSpeX.app",
        icon="CleanSpeX.icns",
        bundle_identifier="local.cleanspex.app",
        version=__version__,
        info_plist={
            "CFBundleDisplayName": "CleanSpeX",
            "CFBundleShortVersionString": __version__,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "LSApplicationCategoryType": "public.app-category.education",
            # double click on a project opens it; PlantEye files can be opened with the app
            "CFBundleDocumentTypes": [
                {"CFBundleTypeName": "CleanSpeX project", "CFBundleTypeRole": "Editor",
                 "LSHandlerRank": "Owner", "LSItemContentTypes": ["local.cleanspex.project"],
                 "CFBundleTypeIconFile": "CleanSpeX.icns"},
                {"CFBundleTypeName": "PlantEye CSV", "CFBundleTypeRole": "Viewer",
                 "LSHandlerRank": "Alternate", "LSItemContentTypes": ["public.comma-separated-values-text"]},
            ],
            "UTExportedTypeDeclarations": [
                {"UTTypeIdentifier": "local.cleanspex.project",
                 "UTTypeDescription": "CleanSpeX project",
                 "UTTypeConformsTo": ["public.data", "public.zip-archive"],
                 "UTTypeTagSpecification": {"public.filename-extension": ["cleanspex"]}},
            ],
        },
    )
