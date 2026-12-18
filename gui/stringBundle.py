#!/usr/bin/env python
# -*- coding: utf-8 -*-
import re
import os
import locale
from gui import qt_resources

qt_resources.load()

from PySide6.QtCore import *


class StringBundle:

    __create_key = object()

    def __init__(self, create_key, localeStr):
        assert (
            create_key == StringBundle.__create_key
        ), "StringBundle must be created using StringBundle.getBundle"
        self.idToMessage = {}
        paths = self.__createLookupFallbackList(localeStr)
        for path in paths:
            self.__loadBundle(path)

    @classmethod
    def getBundle(cls, localeStr=None):
        if localeStr is None:
            try:
                localeStr = (
                    locale.getlocale()[0]
                    if locale.getlocale() and len(locale.getlocale()) > 0
                    else os.getenv("LANG")
                )
            except Exception:
                localeStr = "en"
        return StringBundle(cls.__create_key, localeStr)

    def getString(self, stringId):
        assert stringId in self.idToMessage, "Missing string id : " + stringId
        return self.idToMessage[stringId]

    def __createLookupFallbackList(self, localeStr):
        resultPaths = []
        basePath = ":/strings"
        resultPaths.append(basePath)
        if localeStr is not None:
            # Don't follow standard BCP47. Simple fallback
            tags = re.split("[^a-zA-Z]", localeStr)
            for tag in tags:
                lastPath = resultPaths[-1]
                resultPaths.append(lastPath + "-" + tag)

        return resultPaths

    def __loadBundle(self, path):
        """Load properties from resource file"""
        f = QFile(path)
        if not f.exists():
            return

        if not f.open(QIODevice.ReadOnly | QFile.Text):
            return

        text = QTextStream(f)
        text.setEncoding(QStringConverter.Utf8)

        while not text.atEnd():
            line = text.readLine().strip()
            if line and "=" in line:
                parts = line.split("=", 1)  # Split only on first =
                if len(parts) == 2:
                    key = parts[0].strip()
                    value = parts[1].strip().strip('"')
                    self.idToMessage[key] = value

        f.close()
