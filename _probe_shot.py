"""把预览对话框真正渲染成图片，肉眼检查布局 ✓"""
import pathlib, traceback
try:
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import pandas as pd
    from core import state_gateway
    frame = pd.DataFrame({
        "Site": ["铜钱"]*6 + ["红铜"]*6,
        "206Pb/204Pb": [17.5,17.6,17.7,17.8,17.9,18.0, 17.55,17.65,17.75,17.85,17.95,18.05],
        "207Pb/204Pb": [15.52,15.54,15.55,15.56,15.58,15.60, 15.50,15.53,15.55,15.57,15.59,15.61],
        "208Pb/204Pb": [38.2,38.3,38.4,38.5,38.6,38.7, 38.25,38.35,38.45,38.55,38.65,38.75],
    })
    state_gateway.set_dataframe_and_source(frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(["Site"], ["206Pb/204Pb","207Pb/204Pb","208Pb/204Pb"])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    from ui.panels.export.preview_controls import _build_export_controls
    from PyQt5.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QScrollArea, QWidget
    dlg = QDialog()
    dlg.setWindowTitle("导出预览")
    controls = _build_export_controls("png", 10, 8, {"dpi":300,"tight_bbox":True,"pad_inches":0.02,"transparent":False},
                                      48, "science_single", 9, 12)
    layout = QVBoxLayout(dlg)
    scroll = QScrollArea(); scroll.setWidget(controls.widget); scroll.setWidgetResizable(True)
    scroll.setMinimumWidth(400); scroll.setMaximumWidth(520)
    body = QHBoxLayout()
    from ui.panels.export.preview_canvas import PreviewCanvasHost
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg, NavigationToolbar2QT
    fig = Figure(figsize=(6,4), dpi=100); ax = fig.add_subplot(111)
    ax.scatter([1,2,3],[2,3,4]); ax.set_xlabel("206Pb/204Pb"); ax.set_ylabel("207Pb/204Pb")
    canvas = FigureCanvasQTAgg(fig); toolbar = NavigationToolbar2QT(canvas, dlg)
    host = PreviewCanvasHost(canvas, toolbar, 1004, 723, dlg)
    left = QWidget(); ll = QVBoxLayout(left); ll.addWidget(host); ll.addStretch(1)
    body.addWidget(left, 1); body.addWidget(scroll, 0)
    layout.addLayout(body, 1)
    dlg.resize(1175, 720)
    dlg.show(); app.processEvents()
    dlg.grab().save("_preview_check.png")
    pathlib.Path("_probe_out.txt").write_text("saved %dx%d" % (dlg.width(), dlg.height()), encoding="utf-8")
except Exception:
    pathlib.Path("_probe_out.txt").write_text(traceback.format_exc(), encoding="utf-8")
