from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *

from gui.lib import labelValidator

BB = QDialogButtonBox


class LabelDialog(QDialog):

    def __init__(self, text="Select class label", parent=None, listItem=None):
        super(LabelDialog, self).__init__(parent)

        self.selected_text = None

        layout = QVBoxLayout()

        # Add instruction label
        instruction = QLabel("Select a class from the list:")
        layout.addWidget(instruction)

        # Create list widget for class selection
        if listItem is not None and len(listItem) > 0:
            self.listWidget = QListWidget(self)
            for item in listItem:
                list_item = QListWidgetItem(item)
                self.listWidget.addItem(list_item)
                # Pre-select the current label if it exists
                if item == text:
                    list_item.setSelected(True)
                    self.listWidget.setCurrentItem(list_item)

            self.listWidget.itemClicked.connect(self.listItemClick)
            self.listWidget.itemDoubleClicked.connect(self.listItemDoubleClick)
            layout.addWidget(self.listWidget)

            # Set a reasonable size for the list
            self.listWidget.setMinimumHeight(150)
            self.listWidget.setMaximumHeight(300)
        else:
            # Fallback to text input if no classes are available
            no_classes_label = QLabel("No classes available. Please load a classes file first.")
            layout.addWidget(no_classes_label)

            self.edit = QLineEdit()
            self.edit.setText(text)
            self.edit.setValidator(labelValidator())
            layout.addWidget(self.edit)

        # Add buttons
        bb = BB(BB.Ok | BB.Cancel, Qt.Horizontal, self)
        bb.accepted.connect(self.validate)
        bb.rejected.connect(self.reject)
        layout.addWidget(bb)

        self.setLayout(layout)

    def validate(self):
        # Check if we have a list widget (class selection mode)
        if hasattr(self, "listWidget"):
            current_item = self.listWidget.currentItem()
            if current_item and current_item.text().strip():
                self.selected_text = current_item.text().strip()
                self.accept()
        elif hasattr(self, "edit"):
            # Fallback to text input mode
            if self.edit.text().strip():
                self.selected_text = self.edit.text().strip()
                self.accept()

    def popUp(self, text="", move=True):
        # Pre-select the current text in the list if available
        if hasattr(self, "listWidget"):
            for i in range(self.listWidget.count()):
                item = self.listWidget.item(i)
                if item.text() == text:
                    self.listWidget.setCurrentItem(item)
                    item.setSelected(True)
                    break
            self.listWidget.setFocus(Qt.PopupFocusReason)
        elif hasattr(self, "edit"):
            # Fallback to text input mode
            self.edit.setText(text)
            self.edit.setSelection(0, len(text))
            self.edit.setFocus(Qt.PopupFocusReason)

        if move:
            self.move(QCursor.pos())

        return self.selected_text if self.exec() else None

    def listItemClick(self, tQListWidgetItem):
        text = tQListWidgetItem.text().strip()
        self.selected_text = text

    def listItemDoubleClick(self, tQListWidgetItem):
        self.listItemClick(tQListWidgetItem)
        self.validate()
