"""Never let UI regression tests touch the user's persistent application state."""
import os
import tempfile
import pytest

_test_state = tempfile.TemporaryDirectory(prefix='rhythmmodified-tests-')
os.environ['RHYTHMMODIFIED_DATA_DIR'] = _test_state.name
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


@pytest.fixture(scope='session')
def qt_app():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def pytest_unconfigure(config):
    import sys
    module = sys.modules.get('extended_ui')
    services = getattr(module, '_services', None)
    repository = getattr(services, 'repository', None)
    if repository and hasattr(repository, 'close'):
        repository.close()
    _test_state.cleanup()
