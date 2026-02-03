import sys, asyncio, time, threading, httpx, json, os
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, 
                             QLineEdit, QPushButton, QTextEdit, QLabel, QGroupBox, QFrame)
from PySide6.QtCore import Qt, Signal, QObject
from PySide6.QtGui import QColor, QFont

class WorkerSignals(QObject):
    # 发送数据格式: { "index": 0, "step": "login/query", "status": "ok/error", "msg": "..." , "data": "..."}
    step_update = Signal(dict)
    finished = Signal()

class TrackApp(QWidget):
    def __init__(self):
        super().__init__()
        self.config = self.load_config()
        self.init_ui()
        self.signals = WorkerSignals()
        self.signals.step_update.connect(self.update_ui_step)
        self.signals.finished.connect(lambda: self.search_btn.setEnabled(True))

    def load_config(self):
        config_path = "config.json"
        default_config = {
            "api_a": {"login": "https://api-a.com/login", "data": "https://api-a.com/query"},
            "api_b": {"login": "https://api-b.com/login", "data": "https://api-b.com/query"},
            "timeout": 30
        }
        if not os.path.exists(config_path):
            with open(config_path, "w", encoding="utf-8") as f: json.dump(default_config, f, indent=4)
            return default_config
        with open(config_path, "r", encoding="utf-8") as f: return json.load(f)

    def init_ui(self):
        self.setWindowTitle("双步验证查询工具 (Login + Query)")
        self.resize(1000, 750)
        layout = QVBoxLayout(self)

        # 顶部输入
        top_layout = QHBoxLayout()
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("输入运单号并回车...")
        self.search_btn = QPushButton("双链路安全查询")
        self.search_btn.clicked.connect(self.start_search)
        top_layout.addWidget(self.input_field)
        top_layout.addWidget(self.search_btn)
        layout.addLayout(top_layout)

        # 结果区域
        res_layout = QHBoxLayout()
        self.interface_widgets = []
        for name in ["接口 A", "接口 B"]:
            box = self.create_interface_column(name)
            res_layout.addWidget(box["group"])
            self.interface_widgets.append(box)
        layout.addLayout(res_layout)

    def create_interface_column(self, title):
        group = QGroupBox(title)
        layout = QVBoxLayout()
        
        # 步骤显示
        step_box = QHBoxLayout()
        login_label = QLabel("① 登录验证: 等待")
        query_label = QLabel("② 数据查询: 等待")
        step_box.addWidget(login_label)
        step_box.addWidget(query_label)
        
        time_label = QLabel("总耗时: --")
        content_area = QTextEdit()
        content_area.setReadOnly(True)
        content_area.setPlaceholderText("返回内容将显示在此...")

        layout.addLayout(step_box)
        layout.addWidget(time_label)
        layout.addWidget(content_area)
        group.setLayout(layout)
        
        return {"group": group, "login": login_label, "query": query_label, "time": time_label, "content": content_area}

    def start_search(self):
        track_no = self.input_field.text().strip()
        if not track_no: return
        self.search_btn.setEnabled(False)
        
        # 重置UI
        for w in self.interface_widgets:
            w["login"].setText("① 登录验证: ⏳")
            w["login"].setStyleSheet("color: black")
            w["query"].setText("② 数据查询: ⏳")
            w["query"].setStyleSheet("color: black")
            w["content"].clear()

        threading.Thread(target=self.run_task, args=(track_no,), daemon=True).start()

    def run_task(self, track_no):
        async def process_interface(index, cfg):
            start_time = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=self.config['timeout']) as client:
                    # 步骤 1: 登录
                    self.signals.step_update.emit({"index": index, "step": "login", "status": "running"})
                    login_res = await client.post(cfg['login'], json={"user": "admin", "pw": "123"}) # 示例参数
                    
                    if login_res.status_code != 200:
                        raise Exception(f"登录失败 HTTP {login_res.status_code}")
                    
                    token = login_res.json().get("token", "") # 假设返回token
                    self.signals.step_update.emit({"index": index, "step": "login", "status": "ok"})

                    # 步骤 2: 查询
                    self.signals.step_update.emit({"index": index, "step": "query", "status": "running"})
                    data_res = await client.get(cfg['data'], params={"sn": track_no}, headers={"Authorization": f"Bearer {token}"})
                    
                    duration = f"{time.perf_counter() - start_time:.2f}s"
                    self.signals.step_update.emit({
                        "index": index, "step": "query", "status": "ok", 
                        "data": data_res.text, "time": duration
                    })

            except Exception as e:
                duration = f"{time.perf_counter() - start_time:.2f}s"
                self.signals.step_update.emit({
                    "index": index, "step": "error", "msg": str(e), "time": duration
                })

        async def main_logic():
            await asyncio.gather(
                process_interface(0, self.config['api_a']),
                process_interface(1, self.config['api_b'])
            )
            self.signals.finished.emit()

        asyncio.run(main_logic())

    def update_ui_step(self, info):
        idx = info["index"]
        w = self.interface_widgets[idx]
        
        if info["step"] == "login":
            if info["status"] == "ok":
                w["login"].setText("① 登录验证: ✅")
                w["login"].setStyleSheet("color: green")
            else:
                w["login"].setText("① 登录验证: 🔄")
        
        elif info["step"] == "query":
            if info["status"] == "ok":
                w["query"].setText("② 数据查询: ✅")
                w["query"].setStyleSheet("color: green")
                w["content"].setPlainText(info["data"])
                w["time"].setText(f"总耗时: {info['time']}")

        elif info["step"] == "error":
            # 判断是在哪一步报错（简单逻辑：如果登录还没好就报错，那就是登录错）
            if "登录" in info["msg"]:
                w["login"].setText("① 登录验证: ❌")
                w["login"].setStyleSheet("color: red")
            else:
                w["query"].setText("② 数据查询: ❌")
                w["query"].setStyleSheet("color: red")
            
            w["content"].setPlainText(f"错误信息: {info['msg']}")
            w["time"].setText(f"总耗时: {info['time']}")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = TrackApp()
    window.show()
    sys.exit(app.exec())