"""Injected Accessibility fixtures; real macOS/TCC behavior needs a Mac trial."""
import time
import unittest
from types import SimpleNamespace

from desktop_companion.macos import Accessibility, MacApps


class FakeAccessibility(Accessibility):
    def __init__(self):
        self.permission = True
        self.records, self.open_windows, self.values_read, self.actions = {}, [], [], []
        self.equal = lambda left, right: left is right
        self.ax = SimpleNamespace(
            kAXErrorAttributeUnsupported=-25205,
            AXUIElementSetMessagingTimeout=lambda element, timeout: 0,
            AXUIElementCopyAttributeValue=self.copy,
            AXUIElementCopyAttributeValues=lambda element, name, start, limit, _: (0,
                                                                                   self.records[element].get(name, [])[
                                                                                       start:start + limit]),
            AXUIElementCopyActionNames=lambda element, _: (0, self.records[element].get('actions', [])),
            AXUIElementPerformAction=lambda element, action: self.action(element, action),
            AXUIElementIsAttributeSettable=lambda element, name, _: (0, self.records[element].get('settable', False)),
            AXUIElementSetAttributeValue=lambda element, name, text: self.action(element, text),
        )

    def copy(self, element, name, _):
        self.values_read.append((element, name))
        record = self.records[element]
        return (0, record[name]) if name in record else (-25205, None)

    def action(self, element, action):
        self.actions.append((element, action))
        return 0

    def trusted(self, prompt=False):
        return self.permission

    def list_windows(self):
        return [(7, element) for element in self.open_windows]

    def element(self, role, parent=None, **attributes):
        element = object()
        self.records[element] = {'AXRole': role, 'AXParent': parent, 'AXSubrole': None,
                                 'AXEnabled': True, **attributes}
        return element


class MacAppsTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeAccessibility()
        self.window = self.backend.element('AXWindow', AXTitle='Synthetic Mac fixture')
        self.edit = self.backend.element('AXTextField', self.window, AXTitle='Message', AXValue='hello', settable=True)
        self.button = self.backend.element('AXButton', self.window, AXTitle='Save', actions=['AXPress'])
        self.password = self.backend.element('AXTextField', self.window, AXSubrole='AXSecureTextField',
                                             AXValue='never expose')
        self.secret_child = self.backend.element('AXStaticText', self.password, AXValue='never expose child')
        self.backend.records[self.window]['AXChildren'] = [self.edit, self.button, self.password, self.secret_child]
        self.backend.open_windows = [self.window]
        self.process = SimpleNamespace(pid=7, exe=lambda: '/Applications/Fixture.app/Contents/MacOS/Fixture',
                                       create_time=lambda: 1)
        self.apps = MacApps(self.backend, lambda pid: self.process)
        self.chosen = self.apps.candidates()[0]

    def command(self, action, **extra):
        return {'action': action, 'window_id': self.chosen.handle, 'expires_at': time.time() + 60, **extra}

    def observe(self):
        self.apps.select([self.chosen])
        return self.apps.read(self.chosen.handle)['elements']

    def test_requires_local_selection_and_accessibility_permission(self):
        self.assertEqual(self.apps.windows()['windows'], [])
        with self.assertRaises(ValueError): self.apps.read(self.chosen.handle)
        self.backend.permission = False
        with self.assertRaises(PermissionError): self.apps.candidates()

    def test_password_controls_children_and_unknown_protection_are_never_read(self):
        del self.backend.records[self.edit]['AXSubrole']
        elements = self.observe()
        self.assertEqual([item['name'] for item in elements], ['Save'])
        for control in (self.password, self.secret_child, self.edit):
            self.assertNotIn((control, 'AXValue'), self.backend.values_read)

    def test_plain_text_and_press_are_single_use_and_require_new_readback(self):
        elements = self.observe()
        self.apps.execute(self.command('set_value', element_id=elements[0]['element_id'], text='{ENTER} literal'))
        self.assertEqual(self.backend.actions, [(self.edit, '{ENTER} literal')])
        with self.assertRaises(ValueError): self.apps.execute(
            self.command('invoke', element_id=elements[1]['element_id']))
        fresh = self.apps.read(self.chosen.handle)['elements']
        self.apps.execute(self.command('invoke', element_id=fresh[1]['element_id']))
        self.assertEqual(self.backend.actions[-1], (self.button, 'AXPress'))

    def test_changed_process_closed_window_and_replacement_window_are_denied(self):
        self.observe()
        self.process.create_time = lambda: 2
        with self.assertRaises(ValueError): self.apps.read(self.chosen.handle)
        self.process.create_time = lambda: 1
        replacement = self.backend.element('AXWindow', AXTitle='Synthetic Mac fixture')
        self.backend.open_windows = [replacement]
        with self.assertRaises(ValueError): self.apps.read(self.chosen.handle)

    def test_permission_revocation_stop_and_reparenting_block_observed_actions(self):
        for change in ('permission', 'stop', 'parent'):
            with self.subTest(change=change):
                self.setUp()
                reference = self.observe()[0]['element_id']
                if change == 'permission':
                    self.backend.permission = False
                elif change == 'stop':
                    self.apps.select([])
                else:
                    self.backend.records[self.edit]['AXParent'] = self.backend.element('AXWindow')
                with self.assertRaises((ValueError, PermissionError)):
                    self.apps.execute(self.command('set_value', element_id=reference, text='blocked'))
                self.assertEqual(self.backend.actions, [])
                if change == 'permission':
                    self.backend.permission = True
                    self.assertEqual(self.apps.windows()['windows'], [])

    def test_expiry_readonly_and_disabled_controls_cannot_mutate(self):
        for change in ('expiry', 'readonly', 'disabled'):
            with self.subTest(change=change):
                self.setUp()
                reference = self.observe()[0]['element_id']
                if change == 'expiry':
                    record = self.apps.observed[reference]
                    self.apps.observed[reference] = (*record[:2], 0, *record[3:])
                else:
                    self.backend.records[self.edit]['settable' if change == 'readonly' else 'AXEnabled'] = False
                with self.assertRaises(ValueError):
                    self.apps.execute(self.command('set_value', element_id=reference, text='blocked'))
                self.assertEqual(self.backend.actions, [])

    def test_traversal_and_values_are_bounded_even_with_cycles(self):
        self.apps.max_elements = 2
        self.backend.records[self.edit]['AXChildren'] = [self.edit, self.button]
        self.backend.records[self.edit]['AXValue'] = 'a' * 10000
        elements = self.observe()
        self.assertLessEqual(len(elements), 2)
        self.assertEqual(len(elements[0]['value']), 2000)
