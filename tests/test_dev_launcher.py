import unittest
from unittest.mock import Mock, patch

from dcrai import dev


class DevLauncherTests(unittest.TestCase):
    def test_default_is_two_services_and_one_current_bundle(self):
        args = dev._arguments([])
        self.assertEqual(args.service, 'all')
        self.assertEqual((args.app_port, args.retrieval_port), (8080, 8090))
        self.assertEqual(args.bundle.name, 'current')

    def test_port_conflict_does_not_stop_existing_process(self):
        with patch('dcrai.dev.socket.socket') as socket:
            socket.return_value.__enter__.return_value.bind.side_effect = OSError('busy')
            with self.assertRaisesRegex(ValueError, 'Port 8080 is in use'):
                dev._port_available(8080)

    def test_shutdown_only_targets_owned_child_processes(self):
        running, ended = Mock(), Mock()
        running.poll.return_value = None
        ended.poll.return_value = 0
        dev._stop([running, ended])
        running.terminate.assert_called_once()
        ended.terminate.assert_not_called()
