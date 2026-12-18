#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Dialogs Module - Handles file dialogs and user interaction dialogs
"""
import os

from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *

from libs.constants import TXT_EXT


class DialogsMixin:
    """Mixin class for dialog operations"""

    def saveFileDialog(self, removeExt=True):
        """Show save file dialog"""
        caption = "%s - Choose File" % self.windowTitle()
        filters = "File (*%s)" % TXT_EXT
        openDialogPath = self.currentPath()
        dlg = QFileDialog(self, caption, openDialogPath, filters)
        dlg.setDefaultSuffix(TXT_EXT[1:])
        dlg.setAcceptMode(QFileDialog.AcceptSave)
        filenameWithoutExtension = os.path.splitext(self.filePath)[0]
        dlg.selectFile(filenameWithoutExtension)
        dlg.setOption(QFileDialog.DontUseNativeDialog, True)
        if dlg.exec():
            fullFilePath = dlg.selectedFiles()[0]
            if removeExt:
                return os.path.splitext(fullFilePath)[0]
            else:
                return fullFilePath
        return ""

    def errorMessage(self, title, message):
        """Show error message dialog"""
        return QMessageBox.critical(self, title, "<p><b>%s</b></p>%s" % (title, message))

    def mayContinue(self):
        """Check if operation may continue (handles unsaved changes)"""
        return not (self.dirty and not self.discardChangesDialog())

    def discardChangesDialog(self):
        """Show discard changes dialog"""
        yes, no = QMessageBox.Yes, QMessageBox.No
        msg = "You have unsaved changes, proceed anyway?"
        return yes == QMessageBox.warning(self, "Attention", msg, yes | no)

    def showFileListContextMenu(self, point):
        """Show context menu for file list with copy path option"""
        item = self.fileListWidget.itemAt(point)
        if item is None:
            return

        try:
            currIndex = self.mImgList.index(item.text())
            if currIndex < len(self.mImgList):
                filename = self.mImgList[currIndex]
            else:
                return
        except (ValueError, IndexError):
            return

        # Create context menu
        menu = QMenu(self)

        from gui.lib import newIcon

        # Add copy path action
        copyPathAction = QAction("Copy File Path", self)
        copyPathAction.setIcon(newIcon("copy"))
        copyPathAction.triggered.connect(lambda: self.copyFilePathToClipboard(filename))
        menu.addAction(copyPathAction)

        # Add copy filename action
        copyFilenameAction = QAction("Copy File Name", self)
        copyFilenameAction.setIcon(newIcon("copy"))
        copyFilenameAction.triggered.connect(
            lambda: self.copyFilePathToClipboard(os.path.basename(filename))
        )
        menu.addAction(copyFilenameAction)

        menu.exec(self.fileListWidget.mapToGlobal(point))

    def copyFilePathToClipboard(self, text):
        """Copy text to system clipboard"""
        clipboard = QApplication.clipboard()
        clipboard.setText(text)
        self.statusBar().showMessage(f"Copied to clipboard: {text}", 2000)
