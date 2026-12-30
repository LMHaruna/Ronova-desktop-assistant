"""The workspace library expansion keeps its transparent animation backing."""
from types import SimpleNamespace
import unittest

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout

from client_panels import ModelFoldout
from client_theme import set_theme
from client_workspace_controls import LibrarySection, ProjectSidebar


class LibraryFoldoutThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_dark_expansion_snapshot_has_no_white_backing(self):
        set_theme('dark')
        try:
            for name,entries in (('MCP',[SimpleNamespace(name='Example',source='local')]),('Skills',[])):
                with self.subTest(name=name):
                    sidebar=ProjectSidebar(); sidebar.resize(196,400)
                    layout=QVBoxLayout(sidebar)
                    section=LibrarySection(name,'<path d="M4 4h8"/>')
                    layout.addWidget(section); section.set_entries(entries)
                    sidebar.show(); section.show(); section.header.setChecked(True)
                    QTest.qWait(50)
                    foldout=section.findChild(ModelFoldout)
                    self.assertIsNotNone(foldout._snapshot)
                    self.assertEqual(foldout._snapshot.toImage().pixelColor(0,0).alpha(),0)
                    QTest.qWait(500)
                    self.assertIsNone(foldout._snapshot)
                    sidebar.close()
        finally:
            set_theme('light')


if __name__=='__main__': unittest.main()
