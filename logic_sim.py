import sys
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QPushButton, QLabel, QTableWidget, 
                             QTableWidgetItem, QSplitter, QMessageBox, QFrame)
from PyQt5.QtCore import Qt, QPoint, QRect, QTimer
from PyQt5.QtGui import QPainter, QPen, QBrush, QColor, QFont, QPainterPath

# --- КОНСТАНТЫ И НАСТРОЙКИ ---
NODE_WIDTH = 80
NODE_HEIGHT = 50
PORT_RADIUS = 6
TRASH_HEIGHT = 60
COLORS = {
    'bg': QColor(30, 30, 30),
    'node_bg': QColor(50, 50, 50),
    'node_border': QColor(200, 200, 200),
    'text': QColor(255, 255, 255),
    'high': QColor(46, 204, 113),  # Зеленый (1)
    'low': QColor(231, 76, 60),    # Красный (0)
    'line_off': QColor(100, 100, 100),
    'line_hover': QColor(231, 76, 60), # Красный при наведении
    'trash': QColor(40, 0, 0)
}

# --- КЛАССЫ ЛОГИКИ ---

class Port:
    def __init__(self, node, is_output, index=0, total=1):
        self.node = node
        self.is_output = is_output
        self.index = index
        self.total = total
        self.pos = QPoint(0, 0)
        self.value = 0

    def update_position(self):
        # Расчет позиции порта относительно блока
        x = self.node.rect.right() if self.is_output else self.node.rect.left()
        # Центрирование портов по вертикали
        step = self.node.rect.height() / (self.total + 1)
        y = self.node.rect.top() + step * (self.index + 1)
        self.pos = QPoint(int(x), int(y))

class Node:
    def __init__(self, name, x, y):
        self.name = name
        self.rect = QRect(x, y, NODE_WIDTH, NODE_HEIGHT)
        self.inputs = []
        self.outputs = []
        self.value = 0 # Текущее выходное значение
        self.init_ports()

    def init_ports(self):
        # Переопределяется в подклассах
        pass

    def evaluate(self):
        return 0

    def move(self, dx, dy):
        self.rect.translate(dx, dy)
        for p in self.inputs + self.outputs:
            p.update_position()

class InputNode(Node):
    def __init__(self, label, x, y):
        self.label = label # A, B, C, D
        super().__init__("INPUT", x, y)
        
    def init_ports(self):
        self.outputs = [Port(self, True)]
        
    def toggle(self):
        self.value = 1 if self.value == 0 else 0
        
    def evaluate(self):
        return self.value

class OutputNode(Node):
    def __init__(self, x, y):
        super().__init__("OUTPUT", x, y)
        self.input_val = 0
        
    def init_ports(self):
        self.inputs = [Port(self, False)]
        
    def evaluate(self):
        # Значение устанавливается извне при трассировке
        self.value = self.input_val
        return self.value

class AndNode(Node):
    def init_ports(self):
        self.inputs = [Port(self, False, 0, 2), Port(self, False, 1, 2)]
        self.outputs = [Port(self, True)]
        
    def evaluate(self):
        v1 = self.inputs[0].value
        v2 = self.inputs[1].value
        self.value = 1 if (v1 and v2) else 0
        return self.value

class OrNode(Node):
    def init_ports(self):
        self.inputs = [Port(self, False, 0, 2), Port(self, False, 1, 2)]
        self.outputs = [Port(self, True)]
        
    def evaluate(self):
        v1 = self.inputs[0].value
        v2 = self.inputs[1].value
        self.value = 1 if (v1 or v2) else 0
        return self.value

class NotNode(Node):
    def init_ports(self):
        self.inputs = [Port(self, False)]
        self.outputs = [Port(self, True)]
        
    def evaluate(self):
        self.value = 1 if not self.inputs[0].value else 0
        return self.value

# --- ВИДЖЕТ ХОЛСТА (CANVAS) ---

class CircuitCanvas(QWidget):
    def __init__(self, parent_window):
        super().__init__()
        self.parent_window = parent_window
        self.nodes = []
        self.wires = [] # (start_port, end_port)
        
        self.dragging_node = None
        self.drag_offset = QPoint()
        
        self.temp_wire_start = None # Port
        self.temp_wire_end = QPoint()
        
        self.hovered_wire = None
        
        self.setMouseTracking(True)
        self.setMinimumSize(600, 400)

    # --- УПРАВЛЕНИЕ УЗЛАМИ ---
    
    def add_node(self, node_type):
        # Проверка лимитов
        inputs = [n for n in self.nodes if isinstance(n, InputNode)]
        outputs = [n for n in self.nodes if isinstance(n, OutputNode)]
        
        if node_type == "INPUT":
            if len(inputs) >= 4:
                return # Лимит
            # Логика именования: ищем первую свободную букву
            used_names = sorted([n.label for n in inputs])
            next_label = 'A'
            for char_code in range(ord('A'), ord('E')):
                char = chr(char_code)
                if char not in used_names:
                    next_label = char
                    break
            node = InputNode(next_label, 50, 50 + len(inputs)*60)
            
        elif node_type == "OUTPUT":
            if len(outputs) >= 3:
                return # Лимит
            node = OutputNode(500, 50 + len(outputs)*60)
        elif node_type == "AND":
            node = AndNode("AND", 250, 100)
        elif node_type == "OR":
            node = OrNode("OR", 250, 100)
        elif node_type == "NOT":
            node = NotNode("NOT", 250, 100)
        else:
            return

        node.rect.moveTopLeft(QPoint(50, 50)) # Default spawn
        # Раскидать, чтобы не слипались
        while any(n.rect.intersects(node.rect) for n in self.nodes):
            node.rect.translate(10, 10)
            
        node.move(0, 0) # Update ports
        self.nodes.append(node)
        self.update_circuit()
        self.update()

    def delete_node(self, node):
        # Удалить все связи с этим узлом
        self.wires = [w for w in self.wires if w[0].node != node and w[1].node != node]
        self.nodes.remove(node)
        self.update_circuit()
        self.update()

    # --- СОБЫТИЯ МЫШИ ---

    def mousePressEvent(self, event):
        pos = event.pos()
        
        # 1. Проверка клика по портам (начало провода)
        for node in self.nodes:
            # Выходные порты для начала соединения
            for port in node.outputs:
                dist = (port.pos - pos).manhattanLength()
                if dist < 15:
                    self.temp_wire_start = port
                    self.temp_wire_end = pos
                    return
        
        # 2. Удаление провода при клике
        if self.hovered_wire:
            self.wires.remove(self.hovered_wire)
            self.hovered_wire = None
            self.update_circuit()
            self.update()
            return

        # 3. Клик по узлу (Drag или Toggle)
        for node in reversed(self.nodes): # Сверху вниз по Z-order
            if node.rect.contains(pos):
                if isinstance(node, InputNode):
                    node.toggle()
                    self.update_circuit()
                    self.update()
                
                self.dragging_node = node
                self.drag_offset = pos - node.rect.topLeft()
                return

    def mouseMoveEvent(self, event):
        pos = event.pos()
        
        # Перетаскивание узла
        if self.dragging_node:
            new_pos = pos - self.drag_offset
            # Ограничение рабочей областью (не залезать слишком глубоко в мусорку при движении)
            self.dragging_node.rect.moveTopLeft(new_pos)
            self.dragging_node.move(0, 0) # Обновить порты
            self.update_circuit() # Обновлять линии в реальном времени
            self.update()
            return

        # Рисование временной линии
        if self.temp_wire_start:
            self.temp_wire_end = pos
            self.update()
            return
            
        # Подсветка линий (Hit testing)
        min_dist = 10
        closest_wire = None
        for w in self.wires:
            p1 = w[0].pos
            p2 = w[1].pos
            dist = self.dist_point_segment(pos, p1, p2)
            if dist < min_dist:
                min_dist = dist
                closest_wire = w
        
        if closest_wire != self.hovered_wire:
            self.hovered_wire = closest_wire
            self.update()

    def mouseReleaseEvent(self, event):
        pos = event.pos()
        
        # Завершение перетаскивания узла (Check Trash)
        if self.dragging_node:
            trash_rect = QRect(0, self.height() - TRASH_HEIGHT, self.width(), TRASH_HEIGHT)
            if self.dragging_node.rect.intersects(trash_rect):
                self.delete_node(self.dragging_node)
            self.dragging_node = None
            self.update()
            return

        # Завершение соединения
        if self.temp_wire_start:
            # Ищем входной порт под курсором
            for node in self.nodes:
                for port in node.inputs:
                    if (port.pos - pos).manhattanLength() < 15:
                        # Валидация: нельзя соединять вход с выходом того же узла (циклы тут простые не ловим, но хотя бы базовое)
                        if port.node != self.temp_wire_start.node:
                            # Удалить существующие соединения в этот вход (один вход - один провод)
                            self.wires = [w for w in self.wires if w[1] != port]
                            self.wires.append((self.temp_wire_start, port))
            
            self.temp_wire_start = None
            self.update_circuit()
            self.update()

    # --- МАТЕМАТИКА И ОТРИСОВКА ---

    def dist_point_segment(self, p, a, b):
        # Дистанция от точки p до отрезка ab
        px = b.x() - a.x()
        py = b.y() - a.y()
        norm = px*px + py*py
        if norm == 0: return (p - a).manhattanLength()
        
        u = ((p.x() - a.x()) * px + (p.y() - a.y()) * py) / float(norm)
        if u > 1: u = 1
        elif u < 0: u = 0
        
        x = a.x() + u * px
        y = a.y() + u * py
        
        dx = x - p.x()
        dy = y - p.y()
        return (dx*dx + dy*dy)**0.5

    def update_circuit(self):
        # 1. Сброс входных значений портов
        for node in self.nodes:
            for port in node.inputs:
                port.value = 0
        
        # 2. Топологическая сортировка или многократный проход для распространения сигнала
        # Для простоты и надежности в интерактивном режиме сделаем N проходов (глубина сети)
        # Это неэффективно для огромных схем, но отлично для симулятора < 50 блоков.
        for _ in range(len(self.nodes) + 1):
            # Передача по проводам
            for start, end in self.wires:
                end.value = start.value
            
            # Вычисление блоков
            for node in self.nodes:
                if isinstance(node, OutputNode):
                    if node.inputs:
                        node.input_val = node.inputs[0].value
                
                # Сохраняем вычисленное значение в выходные порты
                res = node.evaluate()
                for port in node.outputs:
                    port.value = res

        # Обновляем таблицу и UI счетчики
        self.parent_window.update_stats()
        self.parent_window.generate_truth_table()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        # Фон
        painter.fillRect(self.rect(), COLORS['bg'])
        
        # Мусорка
        trash_rect = QRect(0, self.height() - TRASH_HEIGHT, self.width(), TRASH_HEIGHT)
        painter.fillRect(trash_rect, COLORS['trash'])
        painter.setPen(Qt.white)
        painter.drawText(trash_rect, Qt.AlignCenter, "TRASH CAN (Drop here to delete)")

        # Провода
        for start, end in self.wires:
            color = COLORS['line_hover'] if (start, end) == self.hovered_wire else COLORS['line_off']
            if (start, end) != self.hovered_wire and start.value == 1:
                color = COLORS['high'] # Активный провод
                
            pen = QPen(color, 3)
            painter.setPen(pen)
            painter.drawLine(start.pos, end.pos)

        # Временный провод
        if self.temp_wire_start:
            pen = QPen(COLORS['line_off'], 2, Qt.DashLine)
            painter.setPen(pen)
            painter.drawLine(self.temp_wire_start.pos, self.temp_wire_end)

        # Узлы
        font = QFont("Arial", 10, QFont.Bold)
        painter.setFont(font)
        
        for node in self.nodes:
            # Цвет узла зависит от состояния (для In/Out)
            bg_color = COLORS['node_bg']
            text_color = COLORS['text']
            
            if isinstance(node, InputNode) or isinstance(node, OutputNode):
                if node.value == 1:
                    bg_color = COLORS['high']
                    text_color = Qt.black
                else:
                    bg_color = COLORS['low']
            
            # Тело узла
            painter.setBrush(QBrush(bg_color))
            painter.setPen(QPen(COLORS['node_border'], 2))
            painter.drawRoundedRect(node.rect, 8, 8)
            
            # Текст
            painter.setPen(text_color)
            label = node.label if isinstance(node, InputNode) else node.name
            painter.drawText(node.rect, Qt.AlignCenter, label)
            
            # Порты
            painter.setBrush(Qt.white)
            painter.setPen(Qt.NoPen)
            for port in node.inputs + node.outputs:
                painter.drawEllipse(port.pos, PORT_RADIUS, PORT_RADIUS)


# --- ГЛАВНОЕ ОКНО ---

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PyQt5 Logic Simulator")
        self.resize(1000, 700)

        # Основной layout
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QHBoxLayout(main_widget)

        # Панель инструментов (Слева)
        tools_layout = QVBoxLayout()
        self.lbl_inputs = QLabel("Inputs: 0/4")
        self.lbl_outputs = QLabel("Outputs: 0/3")
        tools_layout.addWidget(QLabel("<b>Blocks:</b>"))
        
        btns = [
            ("Add INPUT", "INPUT"),
            ("Add OUTPUT", "OUTPUT"),
            ("Add AND", "AND"),
            ("Add OR", "OR"),
            ("Add NOT", "NOT")
        ]
        
        for text, type_ in btns:
            btn = QPushButton(text)
            btn.clicked.connect(lambda ch, t=type_: self.canvas.add_node(t))
            tools_layout.addWidget(btn)
            
        tools_layout.addStretch()
        tools_layout.addWidget(QLabel("<b>Limits:</b>"))
        tools_layout.addWidget(self.lbl_inputs)
        tools_layout.addWidget(self.lbl_outputs)
        
        # Сплиттер для Canvas и Таблицы
        splitter = QSplitter(Qt.Vertical)
        
        self.canvas = CircuitCanvas(self)
        splitter.addWidget(self.canvas)
        
        # Таблица истинности
        self.table = QTableWidget()
        splitter.addWidget(self.table)
        splitter.setSizes([500, 200])

        # Сборка
        content_layout = QVBoxLayout()
        content_layout.addWidget(splitter)
        
        main_layout.addLayout(tools_layout, 1)
        main_layout.addLayout(content_layout, 5)

    def update_stats(self):
        inputs = len([n for n in self.canvas.nodes if isinstance(n, InputNode)])
        outputs = len([n for n in self.canvas.nodes if isinstance(n, OutputNode)])
        self.lbl_inputs.setText(f"Inputs: {inputs}/4")
        self.lbl_outputs.setText(f"Outputs: {outputs}/3")

    def generate_truth_table(self):
        # 1. Найти входы и выходы
        inputs = sorted([n for n in self.canvas.nodes if isinstance(n, InputNode)], key=lambda x: x.label)
        outputs = sorted([n for n in self.canvas.nodes if isinstance(n, OutputNode)], key=lambda x: x.rect.y()) # Сортировка по высоте
        
        if not inputs:
            self.table.clear()
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            return

        # 2. Настройка таблицы
        headers = [n.label for n in inputs] + [f"Out {i+1}" for i in range(len(outputs))]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        
        rows = 2 ** len(inputs)
        self.table.setRowCount(rows)

        # 3. Сохранение текущего состояния схемы (чтобы не моргало в UI)
        saved_input_values = {n: n.value for n in inputs}

        # 4. Симуляция всех вариантов
        for i in range(rows):
            # Установка входов (битовая маска)
            for bit, node in enumerate(inputs):
                # i >> (len-1-bit) & 1 для порядка A=MSB или просто i >> bit & 1
                val = (i >> (len(inputs) - 1 - bit)) & 1 
                node.value = val
                
                # Запись в таблицу (Входы)
                item = QTableWidgetItem(str(val))
                item.setBackground(QColor(220, 255, 220) if val else QColor(255, 220, 220))
                self.table.setItem(i, bit, item)
            
            # Просчет схемы БЕЗ перерисовки Canvas
            self.simulate_logic_only()
            
            # Запись выходов
            for idx, out_node in enumerate(outputs):
                val = out_node.value
                item = QTableWidgetItem(str(val))
                item.setFont(QFont("Arial", 9, QFont.Bold))
                self.table.setItem(i, len(inputs) + idx, item)

        # 5. Восстановление реального состояния
        for node, val in saved_input_values.items():
            node.value = val
        self.simulate_logic_only() # Вернуть значения выходов

    def simulate_logic_only(self):
        # Копия логики из update_circuit, но без update() UI
        # Сброс входов внутр. портов
        for node in self.canvas.nodes:
            for port in node.inputs:
                port.value = 0
                
        # Проход
        for _ in range(len(self.canvas.nodes) + 1):
            for start, end in self.canvas.wires:
                end.value = start.value
            for node in self.canvas.nodes:
                if isinstance(node, OutputNode):
                    if node.inputs:
                        node.input_val = node.inputs[0].value
                res = node.evaluate()
                for port in node.outputs:
                    port.value = res

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())